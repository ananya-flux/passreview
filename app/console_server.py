"""Serve the original Pass Review interface and its Python assessment engine on loopback."""
import argparse
from functools import cached_property
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import RLock
from urllib.parse import urlsplit
import webbrowser

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from passreview import advisory, audit, explain, handover
from passreview.config import config, read_json
from passreview.engine import assess
from passreview.importer import load_pass
from passreview.inject import inject

HEALTH = {"app": "passreview-classic", "version": 1}
ASSETS = {"index.html": "text/html", "style.css": "text/css", "tools.css": "text/css",
          "app.js": "text/javascript", "tools.js": "text/javascript"}
LABELS = {"bus_voltage": "Bus voltage", "battery_temp": "Battery temperature",
          "solar_power": "Solar power", "link_margin": "Link margin",
          "bus_current": "Bus current", "pointing_error": "Pointing error", "reset_counter": "Reset counter"}
ALIASES = {"voltage": "bus_voltage", "temperature": "battery_temp", "power": "solar_power", "link": "link_margin"}
MAX_BODY = 2 * 1024 * 1024


def unique_keys(pairs):
    item = {}
    for key, value in pairs:
        if key in item:
            raise ValueError(f"Duplicate JSON field: {key}.")
        item[key] = value
    return item


def invalid_constant(value):
    raise ValueError(f"{value} is not a JSON number. Use null for a missing reading.")


def text_field(item, key, limit, default=None):
    value = item.get(key, default)
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"Provide text up to {limit} characters for {key}.")
    return value


def source_pass(item):
    """Support the two published sample schemas; let the shared importer validate the clock."""
    if not isinstance(item, dict):
        raise ValueError("Provide a pass object with id, title, note and rows.")
    result = {key: text_field(item, key, limit) for key, limit in (("id", 100), ("title", 200), ("note", 8000))}
    rows = item.get("rows")
    if not isinstance(rows, list) or len(rows) > config("settings")["slots"]:
        raise ValueError("Provide a rows array covering at most one contact.")
    result["rows"] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each sample must be an object.")
        normalized = {}
        for name, value in row.items():
            key = ALIASES.get(name, name)
            if key != "t" and key not in LABELS:
                raise ValueError(f"Unknown sample field: {name}.")
            if key in normalized:
                raise ValueError(f"Provide {key} only once in each sample.")
            normalized[key] = value
        result["rows"].append(normalized)
    return load_pass(result)


def assessed(source):
    return {**source, "assessment": assess(source["rows"], source["note"])}


class Console:
    def __init__(self, audit_path=audit.LOG):
        self.audit_path = audit_path
        self.audit_lock = RLock()
        items = read_json(PROJECT / "data/original_passes.json") + read_json(PROJECT / "data/demos.json")
        self.sources = {source["id"]: source for source in map(source_pass, items)}

    @cached_property
    def metrics(self):
        return read_json(PROJECT / "results/metrics.json")

    @cached_property
    def bootstrap(self):
        settings = config("settings")
        units = {**settings["channels"], "battery_temp": "°C"}
        return {"passes": [assessed(source) for source in self.sources.values()],
                "channels": {key: {"label": label, "unit": units[key]} for key, label in LABELS.items()},
                "limits": config("limits"), "faults": config("faults"), "levels": config("severity"),
                "shadow_max_w": config("policy")["shadow_max_w"],
                "cadence": settings["cadence"], "slots": settings["slots"]}

    def history(self):
        with self.audit_lock:
            try:
                entries = audit.read_log(self.audit_path)
                intact = audit.validate(entries)
            except (ValueError, TypeError, AttributeError):
                entries, intact = [], False
        return {"intact": intact, "entries": entries, "candidates": audit.candidate_reviews(entries) if intact else []}

    def get(self, route):
        if route == "health":
            return HEALTH
        if route == "bootstrap":
            return self.bootstrap
        if route == "history":
            return self.history()
        if route == "drift":
            return self.metrics["drift"]
        if route == "evaluation":
            keys = ("policies", "failures", "design", "uncertainty", "note_effect", "splits")
            return {**{key: self.metrics[key] for key in keys},
                    "challenger": read_json(PROJECT / "results/challenger.json")}
        raise LookupError("Unknown API route.")

    def verified_entries(self):
        history = self.history()
        if not history["intact"]:
            raise ValueError("Audit chain failed verification. Preserve the log for inspection.")
        return history["entries"]

    def check_identity(self, source, entries):
        existing = self.sources.get(source["id"])
        if existing is None:
            existing = next((r["source"] for r in entries if r["pass_id"] == source["id"] and r.get("source")), None)
        if existing is not None and existing != source:
            raise ValueError("This pass ID already identifies different data. Give the new contact a unique ID.")

    def post(self, route, body):
        if not isinstance(body, dict):
            raise ValueError("Provide a JSON object.")
        if route == "handover":
            items = body.get("passes")
            if not isinstance(items, list):
                raise ValueError("Provide a passes array.")
            entries = self.verified_entries()
            by_id = {}
            for item in items:
                source = source_pass(item)
                if source["id"] in by_id:
                    raise ValueError("Duplicate pass ID in handover.")
                self.check_identity(source, entries)
                by_id[source["id"]] = source
            for record in entries:
                if record.get("source"):
                    by_id.setdefault(record["pass_id"], record["source"])
            decisions = {key: assess(value["rows"], value["note"]) for key, value in by_id.items()}
            return {"summary": handover.summary(decisions, entries, self.metrics["drift"])}
        if route not in {"import", "compare", "review", "inject", "counterfactual", "robustness", "novelty"}:
            raise LookupError("Unknown API route.")
        source = source_pass(body.get("pass"))
        rows, note = source["rows"], source["note"]
        if route == "import":
            if source["id"] in self.sources:
                raise ValueError("This ID belongs to a bundled pass. Give the imported contact a unique ID.")
            self.check_identity(source, self.verified_entries())
            return {"pass": assessed(source)}
        if route == "compare":
            return explain.compare_notes(rows, note, text_field(body, "note", 8000))
        if route == "review":
            ack = body.get("ack", False)
            if type(ack) is not bool:
                raise ValueError("ack must be true or false.")
            with self.audit_lock:
                self.check_identity(source, self.verified_entries())
                record = audit.append_review(source["id"], assess(rows, note), text_field(body, "initials", 12),
                                             text_field(body, "decision", 30), text_field(body, "reason", 8000, ""),
                                             ack, self.audit_path, source)
            return {"record": record}
        if route == "inject":
            family = text_field(body, "family", 100)
            magnitude = body.get("magnitude")
            if family not in config("faults") or type(magnitude) not in (int, float) or not 0 <= magnitude <= 2:
                raise ValueError("Choose a configured fault and a numeric magnitude from 0 to 2.")
            changed = inject(rows, family, magnitude)
            return {"assessment": assess(changed, text_field(body, "note", 8000, note)), "rows": changed}
        if route == "counterfactual":
            return {"changes": explain.counterfactuals(rows, note)}
        if route == "robustness":
            return advisory.robustness(rows, note)
        return advisory.novelty(rows)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, content, mime="application/json"):
        if mime == "application/json":
            content = json.dumps(content, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def local_request(self, writing=False):
        # A local bind alone would still accept a remote web page's rebinding hostname.
        host = self.headers.get("Host", "").lower()
        allowed = {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}
        if self.server.server_port == 80:
            allowed.update(("127.0.0.1", "localhost"))
        if host not in allowed or len(self.headers.get_all("Host", [])) != 1:
            self.reply(403, {"error": "Open the console at its local address."})
            return False
        if writing:
            origins = self.headers.get_all("Origin", [])
            if (origins and origins != ["http://" + host]) or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.reply(403, {"error": "This operation requires the local console."})
                return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            self.dispatch(self.server.console.get, path[5:])
            return
        name = "index.html" if path == "/" else path[1:]
        if name in ASSETS:
            asset = PROJECT / "app/classic" / name
            if asset.is_file():
                self.reply(200, asset.read_bytes(), ASSETS[name])
                return
        self.reply(404, {"error": "File not found."})

    def do_POST(self):
        if not self.local_request(writing=True):
            return
        path = urlsplit(self.path).path
        if not path.startswith("/api/"):
            self.reply(404, {"error": "Unknown API route."})
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, {"error": "Send application/json."})
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not 0 < size <= MAX_BODY:
            self.reply(413 if size > MAX_BODY else 400, {"error": "Invalid JSON body length."})
            return
        try:
            body = json.loads(self.rfile.read(size).decode("utf-8"), object_pairs_hook=unique_keys,
                              parse_constant=invalid_constant)
        except (ValueError, RecursionError) as error:
            self.reply(400, {"error": f"Invalid JSON: {error}"})
            return
        self.dispatch(self.server.console.post, path[5:], body)

    def dispatch(self, action, *arguments):
        try:
            result = action(*arguments)
            self.reply(200, result)
        except LookupError as error:
            self.reply(404, {"error": str(error)})
        except (ValueError, OverflowError) as error:
            self.reply(400, {"error": str(error)})
        except Exception as error:
            self.log_error("%s", error)
            self.reply(500, {"error": "The local service encountered a problem. See the launcher window for details."})


class LocalServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR can let a second server take traffic from the first.
    allow_reuse_address = False


def running_console(port):
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        return response.status == 200 and json.loads(response.read(2048)) == HEALTH
    except (OSError, ValueError, HTTPException, EOFError):
        return False
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local port (default 8765)")
    parser.add_argument("--no-browser", action="store_true", help="serve without opening a browser window")
    options = parser.parse_args()
    if not 0 <= options.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    try:
        server = LocalServer(("127.0.0.1", options.port), Handler)
    except OSError as error:
        if options.port and running_console(options.port):
            url = f"http://127.0.0.1:{options.port}/"
            print(f"Pass Review is already running at {url}", flush=True)
            if not options.no_browser:
                webbrowser.open(url)
            return 0
        print(f"Could not open local port {options.port}: {error}. Try --port 8766.", file=sys.stderr)
        return 1
    with server:
        server.console = Console()
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Pass Review is ready at {url}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
        if not options.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
