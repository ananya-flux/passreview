"""Resolve project files from this module so commands can run from any directory."""
from functools import lru_cache
from pathlib import Path
import json
import yaml

ROOT = Path(__file__).resolve().parents[2]

@lru_cache(maxsize=None)
def config(name):
    with (ROOT / "config" / f"{name}.yaml").open(encoding="utf-8") as source:
        return yaml.safe_load(source)

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def write_json(path, value):
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
