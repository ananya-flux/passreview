(() => {
  "use strict";

  const $ = (selector, scope = document) => scope.querySelector(selector);
  const product = () => window.PassReview;
  const channels = {bus_voltage: ["Bus voltage", "V"], battery_temp: ["Battery temperature", "°C"],
    link_margin: ["Link margin", "dB"], reset_counter: ["Reset counter", "counts"]};
  const words = s => String(s).replaceAll("_", " ");
  const level = s => s ? s[0].toUpperCase() + s.slice(1).toLowerCase() : "—";
  const source = ({id, title, note, rows}) => ({id, title, note, rows});
  const message = err => err.message || String(err);
  let dialog;

  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function div(cls, ...kids) {
    const n = el("div", undefined, cls);
    n.append(...kids);
    return n;
  }
  function btn(label, id, click, cls = "tool-button") {
    const n = el("button", label, cls);
    n.type = "button";
    if (id) n.id = id;
    n.addEventListener("click", click);
    return n;
  }
  function select(id, items, current) {
    const n = el("select");
    n.id = id;
    for (const [value, label] of items) n.add(new Option(label, value));
    if (current !== undefined) n.value = current;
    return n;
  }
  function field(label, control) {
    const n = el("label", label, "tool-field");
    n.htmlFor = control.id;
    n.append(control);
    return n;
  }
  function table(headers, rows) {
    const t = el("table");
    for (const [group, values, tag] of [["thead", [headers], "th"], ["tbody", rows, "td"]]) {
      const part = el(group);
      for (const items of values) {
        const tr = el("tr");
        for (const v of items) {
          const cell = el(tag);
          if (tag === "th") cell.scope = "col";
          cell.append(v ?? "—");
          tr.append(cell);
        }
        part.append(tr);
      }
      t.append(part);
    }
    return div("tool-table", t);
  }
  function disclosure(label, content) {
    const d = el("details", undefined, "tool-details");
    d.append(el("summary", label), content);
    return d;
  }
  function intro(parent, description) {
    parent.append(el("p", description, "tool-description"));
  }
  function muted(text) { return el("p", text, "tool-muted"); }
  function pill(s) {return el("span", level(s), "tool-pill tool-" + String(s).toLowerCase());}
  function feedback(id) {
    const n = div("tool-result");
    n.id = id;
    n.setAttribute("aria-live", "polite");
    return n;
  }
  async function request(slot, path, payload, paint) {
    const ticket = String((Number(slot.dataset.ticket) || 0) + 1);
    slot.dataset.ticket = ticket;
    slot.setAttribute("aria-busy", "true");
    slot.replaceChildren(muted("Loading…"));
    const valid = () => slot.isConnected && slot.dataset.ticket === ticket;
    try {
      const result = await product().api("/api/" + path, payload);
      if (valid()) {
        slot.replaceChildren();
        paint(result);
      }
    } catch (err) {
      if (valid()) slot.replaceChildren(el("p", message(err), "tool-error"));
    } finally {
      if (valid()) slot.removeAttribute("aria-busy");
    }
  }

  function injector(host) {
    intro(host, "Change a copy of a contact and compare the resulting priority and evidence.");
    const passes = product().passes();
    const base = select("fault-base", passes.map(p => [p.id, p.id + " · " + p.title]), product().active().id);
    const faults = product().bootstrap.faults;
    const family = select("fault-family", Object.entries(faults).map(([k, f]) => [k, f.label]));
    const scale = el("input");
    Object.assign(scale, {id: "fault-magnitude", type: "range", min: 0, max: 2, step: 0.1, value: 1});
    const scaleLabel = field("Magnitude", scale);
    const multiplier = el("output");
    multiplier.htmlFor = scale.id;
    scaleLabel.append(multiplier);
    const note = el("textarea");
    Object.assign(note, {id: "fault-note", rows: 2, maxLength: 8000});
    const out = feedback("fault-output");
    host.append(div("tool-grid", field("Base contact", base), field("Fault family", family)),
      div("tool-grid tool-inject-controls", scaleLabel, field("Simulated handover note", note)), out);
    let debounce;
    const chosen = () => passes.find(p => p.id === base.value);
    function run() {
      clearTimeout(debounce);
      multiplier.value = Number(scale.value).toFixed(1) + "×";
      const original = chosen();
      const channel = faults[family.value].channel;
      request(out, "inject", {pass: source(original), family: family.value, magnitude: Number(scale.value), note: note.value},
        ({assessment, rows}) => {
          const before = div("tool-stat", el("span", "Original priority"), pill(original.assessment.severity));
          const after = div("tool-stat", el("span", "Injected priority"), pill(assessment.severity));
          out.append(div("tool-pair", before, after), el("p", assessment.action, "tool-action"));
          const changed = rows.flatMap((r, i) => {
            const old = original.rows[i]?.[channel] ?? null;
            return r[channel] === old ? [] : [[r.t + " s", old ?? "Missing", r[channel] ?? "Missing"]];
          });
          const title = (channels[channel] || [words(channel)])[0];
          out.append(changed.length ? disclosure("Changed samples · " + title + " (" + changed.length + ")",
            table(["Elapsed time", "Original", "Injected"], changed)) : muted("All samples on " + title.toLowerCase() + " match the original."));
          const list = el("ul", undefined, "tool-findings");
          for (const f of assessment.findings || []) list.append(el("li", f.text));
          out.append(list.children.length ? list : muted("The detector found no priority-raising evidence."));
        });
    }
    function schedule() {
      multiplier.value = Number(scale.value).toFixed(1) + "×";
      out.dataset.ticket = String((Number(out.dataset.ticket) || 0) + 1);
      clearTimeout(debounce);
      debounce = setTimeout(() => {if (out.isConnected) run();}, 160);
    }
    function resetBase() { note.value = chosen().note || ""; run(); }
    base.addEventListener("change", resetBase);
    family.addEventListener("change", run);
    scale.addEventListener("input", schedule);
    note.addEventListener("input", schedule);
    resetBase();
  }

  function driftPlot(seq, channel) {
    const ns = "http://www.w3.org/2000/svg";
    function svg(tag, attrs, text) {
      const n = document.createElementNS(ns, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
      if (text !== undefined) n.textContent = text;
      return n;
    }
    const rows = seq.observations;
    const label = channels[channel];
    const chart = svg("svg", {viewBox: "0 0 580 166", class: "tool-chart", role: "img",
      "aria-label": label[0] + " in " + label[1] + " across " + rows.length + " contacts for " + seq.id});
    const values = rows.map(r => r[channel]).filter(Number.isFinite);
    if (!values.length) return muted("No measurements for this channel.");
    const min = Math.min(...values), max = Math.max(...values);
    const pad = Math.max((max - min) * 0.15, 0.04);
    const lo = min - pad, hi = max + pad;
    const x = i => 49 + i * 505 / Math.max(1, rows.length - 1);
    const y = v => 125 - 103 * (v - lo) / (hi - lo);
    for (let i = 0; i < 3; i++) {
      const val = lo + (hi - lo) * i / 2;
      chart.append(svg("line", {x1: 47, x2: 555, y1: y(val), y2: y(val), class: "tool-gridline"}),
        svg("text", {x: 40, y: y(val) + 4, "text-anchor": "end"}, val.toFixed(2)));
    }
    let trace = "", continuous = false;
    rows.forEach((r, i) => {
      const v = r[channel];
      if (Number.isFinite(v)) {
        trace += (continuous ? " L" : " M") + x(i) + " " + y(v);
        continuous = true;
      } else continuous = false;
      if (i === 0 || i === rows.length - 1 || r.pass_no % 2 === 0)
        chart.append(svg("text", {x: x(i), y: 143, "text-anchor": "middle"}, r.pass_no));
    });
    chart.append(svg("path", {d: trace, class: "tool-trace"}));
    for (const f of seq.flags.filter(f => f.channel === channel)) {
      const i = rows.findIndex(r => r.pass_no === f.pass_no);
      if (i >= 0) chart.append(svg("line", {x1: x(i), x2: x(i), y1: 15, y2: 126, class: "tool-marker"}),
        svg("text", {x: x(i), y: 11, "text-anchor": "middle", class: "tool-mark-label"}, "Flag " + f.pass_no));
    }
    rows.forEach((r, i) => {
      if (!Number.isFinite(r[channel])) return;
      const dot = svg("circle", {cx: x(i), cy: y(r[channel]), r: 3, class: "tool-dot"});
      dot.append(svg("title", {}, "Contact " + r.pass_no + " · " + r[channel] + " " + label[1]));
      chart.append(dot);
    });
    chart.append(svg("text", {x: 300, y: 162, "text-anchor": "middle"}, "Contact number"));
    return chart;
  }
  function drift(host) {
    intro(host, "Compare channel summaries over successive synthetic contacts. A flag marks the first sustained change the tracker detected.");
    const out = feedback("drift-output"); host.append(out);
    request(out, "drift", undefined, data => {
      const fleet = data.sequences;
      if (!fleet.length) {out.append(muted("No contact sequences available.")); return;}
      const first = fleet.find(s => s.flags.length) || fleet[0];
      const vehicle = select("drift-spacecraft", fleet.map(s => [s.id, s.id]), first.id);
      const channel = select("drift-channel", ["bus_voltage", "battery_temp", "link_margin"].map(k => [k, channels[k][0]]));
      const plot = div("tool-drift");
      out.append(div("tool-grid", field("Spacecraft", vehicle), field("Summary channel", channel)), plot);
      function draw() {
        const seq = fleet.find(s => s.id === vehicle.value);
        const key = channel.value, [title, unit] = channels[key];
        plot.replaceChildren(el("h4", title + " (" + unit + ") · " + seq.observations.length + " contacts"), driftPlot(seq, key));
        for (const f of seq.flags) plot.append(muted((channels[f.channel]?.[0] || words(f.channel)) + " first flagged on contact " +
          f.pass_no + " · slope " + f.slope + " " + (channels[f.channel]?.[1] || "") + " per contact."));
        if (!seq.flags.length) plot.append(muted("The tracker found no sustained drift on this spacecraft."));
        if (seq.delay != null) plot.append(muted("Detection delay after simulated onset · " + seq.delay + " contacts"));
        plot.append(disclosure("Inspect contact values", table(["Contact", title + " (" + unit + ")"],
          seq.observations.map(r => [r.pass_no, r[key] ?? "Missing"]))));
      }
      function changeVehicle() {
        const seq = fleet.find(s => s.id === vehicle.value);
        channel.value = seq.flags[0]?.channel || "bus_voltage"; draw();
      }
      vehicle.addEventListener("change", changeVehicle); channel.addEventListener("change", draw); changeVehicle();
      out.append(disclosure("Fleet detection summary", table(["Spacecraft", "First flag", "Detection delay"],
        fleet.map(s => [s.id, s.first_flag ?? "None", s.delay != null ? s.delay + " contacts" : "—"]))));
      if (data.mean_delay != null) out.append(muted("Mean delay across detected target drifts · " + Number(data.mean_delay).toFixed(1) + " contacts"));
    });
  }

  function evidence(host) {
    const active = product().active();
    intro(host, active.id + " · " + active.title + ". Inspect how the original decision responds to a small change.");
    function add(label, description, endpoint, paint) {
      const slot = feedback(endpoint + "-output");
      const button = btn(label, "tool-" + endpoint, () => request(slot, endpoint, {pass: source(active)}, data => paint(slot, data)));
      host.append(div("tool-probe", button, muted(description), slot));
    }
    add("What could change the decision?", "Find the smallest tested changes to the evidence that affect this assessment.",
      "counterfactual", (slot, d) => {
        const list = el("ul", undefined, "tool-findings");
        for (const change of d.changes) list.append(el("li", change));
        slot.append(list.children.length ? list : muted("No tested change altered the decision."));
      });
    add("Test robustness", "Replay fixed measurement noise and a spelling variation in the operator note.",
      "robustness", (slot, d) => slot.append(muted("Priority held in " + d.stable_count + " of " + d.total + " trials."),
        table(["Trial", "Priority", "Note used"], d.cases.map(c => [c.name, pill(c.severity), c.note || "(empty)"]))));
    add("Check novelty", "Compare the measured extrema with a reference of simulated nominal contacts.",
      "novelty", (slot, d) => {
        slot.append(muted(d.text));
        if (d.score != null) slot.append(el("p", "Signed model margin · " + Number(d.score).toFixed(3), "tool-action"));
      });
  }

  function evaluation(host) {
    intro(host, "Replay the same synthetic contacts under three decision policies. Expected priorities come from the scenario design.");
    const out = feedback("evaluation-output"); host.append(out);
    request(out, "evaluation", undefined, d => {
      const policies = {P1: "Hard limits", P2: "Limits, trends and coverage", P3: "Full policy with notes"};
      const rows = Object.entries(d.policies).map(([k, p]) => [k + " · " + policies[k], p.matched + " / " + p.n,
        p.urgent_caught + " / " + p.urgent_total, Number(p.false_per_100).toFixed(1)]);
      out.append(table(["Policy", "Exact matches", "Urgent caught", "False escalations / 100 routine"], rows));
      const p = d.policies.P3, n = d.note_effect, u = d.uncertainty;
      out.append(el("h4", "Alert fatigue and uncertainty"), muted("The full policy escalated " + p.routine_escalated +
        " of " + p.routine_total + " expected routine contacts. Notes changed " + n.changed + " decisions, moving " + n.toward +
        " closer to the expected priority and " + n.away + " farther away."),
        muted("Uncertainty was flagged on " + u.count + " of " + u.n + " contacts. The reported sensitivity range contained the expected priority in " +
          u.contains_expected + " cases."));
      if (d.design && d.splits) {
        const sample = d.design;
        const splitRows = Object.entries(d.splits).map(([k, v]) => [words(k), v.P3.matched + " / " + v.P3.n]);
        out.append(disclosure("Data and test design", div("tool-stack", muted(sample.primary_n + " primary contacts across " + sample.primary_families +
          " scenario families. Each complete contact has " + sample.slots + " slots at a " + sample.cadence_s + "-second cadence."),
          table(["Wording split", "Full-policy matches"], splitRows))));
      }
      const failures = el("ul", undefined, "tool-failures");
      for (const f of d.failures) {
        const row = el("li");
        row.append(el("strong", f.id + " · " + level(f.expected) + " expected, " + level(f.actual) + " returned"), muted(f.explanation));
        failures.append(row);
      }
      out.append(disclosure("Inspect failures (" + d.failures.length + ")", failures));
      const c = d.challenger;
      if (c?.model) out.append(disclosure("Text-only challenger", div("tool-stack",
        muted("A TF-IDF classifier trained on development notes predicts the intended priority from the held-out wording alone."),
        table(["Method", "Held-out exact matches"], [["Text-only model", c.model.matched + " / " + c.model.n],
          ["Training-majority baseline", c.baseline.matched + " / " + c.model.n]]),
        muted("The operational recommendation comes from the explicit evidence rules."))));
    });
  }

  function download(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], {type}));
    const link = el("a");
    link.href = url; link.download = name; link.hidden = true;
    document.body.append(link);
    link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  function handover(host) {
    intro(host, "Inspect recorded decisions and prepare a handover for the next operator.");
    const ranks = product().bootstrap.levels;
    const ordered = product().passes().slice().sort((a, b) => ranks[b.assessment.severity].rank - ranks[a.assessment.severity].rank);
    const queue = ordered.map(p => {
      const a = p.assessment;
      const flags = [a.limit_driven && "Hard limit", a.uncertain && "Uncertainty", a.conflicts?.length && "Evidence conflict"].filter(Boolean);
      const link = btn(p.id, null, () => { dialog.close(); product().selectPass(p.id); }, "text-button");
      return [link, p.title, pill(a.severity), flags.join(" · ") || "—"];
    });
    host.append(disclosure("Pass queue by system priority", table(["Pass", "Contact", "Priority", "Flags"], queue)));
    const out = feedback("audit-output"); host.append(out);
    request(out, "history", undefined, ({entries, intact, candidates}) => {
      const confirmed = entries.filter(e => e.action === "Confirm").length;
      out.append(div("tool-chain" + (intact ? "" : " tool-error"),
        el("strong", intact ? "Audit chain verified" : "Audit chain integrity check failed"),
        el("span", confirmed + " confirmations · " + (entries.length - confirmed) + " overrides")));
      if (entries.length) {
        const history = entries.slice().reverse().map(e => {
          const meta = el("details", undefined, "tool-audit-entry");
          meta.append(el("summary", e.action), muted(e.reason || "No review note."),
            muted("Review hash · " + e.hash), muted("Previous hash · " + e.previous_hash));
          return [new Date(e.timestamp).toLocaleString(), e.pass_id, e.initials, pill(e.system_severity), pill(e.decision), meta];
        });
        out.append(table(["Time", "Pass", "Operator", "System", "Decision", "Record"], history));
      } else out.append(muted("No decisions recorded yet. Use Review decision on a contact to add the first entry."));
      if (!intact) return;
      const summary = feedback("handover-output");
      const generate = btn("Prepare shift handover", "handover-button", () =>
        request(summary, "handover", {passes: product().passes().map(source)}, d => {
          const text = el("textarea"); Object.assign(text, {id: "handover-text", rows: 8, readOnly: true, value: d.summary});
          summary.append(field("Shift summary", text),
            btn("Download summary", "export-handover", () => download("shift-handover.txt", d.summary, "text/plain")));
        }), "primary");
      const exportBtn = btn("Export override candidates (" + candidates.length + ")", "export-candidates",
        () => download("candidate_review_set.json", JSON.stringify(candidates, null, 2), "application/json"));
      exportBtn.disabled = !candidates.length;
      out.append(div("tool-actions", generate, exportBtn), summary);
      if (candidates.length) out.append(muted("Exported overrides include the original contact and a blank field for an independent reviewer’s label."));
    });
  }
  function init() {
    const toggle = $("#tool-menu-toggle");
    if (dialog || !product()?.bootstrap?.passes || !toggle) return;
    const wrap = $("#tool-menu-wrap");
    const menu = $("#tool-menu");
    const items = Array.from(menu.querySelectorAll("button[data-tool]"));
    const renderers = {inject: injector, drift, evidence, evaluation, audit: handover};

    dialog = el("dialog");
    dialog.id = "tools-dialog";
    dialog.setAttribute("aria-labelledby", "tools-heading");
    const heading = el("h2");
    heading.id = "tools-heading";
    const closer = btn("×", "tools-close", () => dialog.close(), "close");
    closer.setAttribute("aria-label", "Close tool");
    const body = div("tool-body");
    dialog.append(div("dialog-head", heading, closer), body);
    document.body.append(dialog);
    dialog.addEventListener("close", () => {
      body.replaceChildren();
      toggle.focus({preventScroll: true});
    });

    function setMenu(open) {
      menu.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      if (open) items[0].focus({preventScroll: true});
    }
    toggle.addEventListener("click", () => setMenu(menu.hidden));
    for (const item of items) {
      item.addEventListener("click", () => {
        setMenu(false);
        heading.textContent = item.textContent.trim();
        const page = div("tool-page");
        body.replaceChildren(page);
        renderers[item.dataset.tool](page);
        dialog.showModal();
        dialog.scrollTop = 0;
      });
    }

    document.addEventListener("click", event => {
      if (!menu.hidden && !wrap.contains(event.target)) setMenu(false);
    });
    wrap.addEventListener("focusout", event => {
      if (!menu.hidden && event.relatedTarget && !wrap.contains(event.relatedTarget)) setMenu(false);
    });
    wrap.addEventListener("keydown", event => {
      if (event.key === "Escape" && !menu.hidden) {
        event.preventDefault();
        setMenu(false);
        toggle.focus();
      }
    });
    const params = new URLSearchParams(location.search);
    const linked = items.find(item => item.dataset.tool === params.get("tool"));
    if (linked) linked.click();
    else if (params.get("tools") === "1") setMenu(true);
  }
  document.addEventListener("passreview:ready", init);
  init();
})();
