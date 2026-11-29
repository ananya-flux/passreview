"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const primary = ["bus_voltage", "battery_temp", "solar_power", "link_margin"];
  const passes = [];
  const imported = new Set();
  const reviewUpdates = typeof BroadcastChannel === "function" ? new BroadcastChannel("passreview-local-audit") : null;
  const title = text => text.slice(0, 1).toUpperCase() + text.slice(1).toLowerCase();
  let bootstrap, active, channels, slots, history, historyError;
  let chartObserver, draws = [], toastTimer, compareTimer, comparisonVersion = 0, historyVersion = 0;

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function notify(message) {
    $("toast").textContent = message;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $("toast").textContent = "", 5000);
  }
  async function api(path, body) {
    const url = path.startsWith("/api/") ? path : "/api/" + path.replace(/^\/+/, "");
    const response = await fetch(url, body === undefined ? {cache:"no-store"} : {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "The local server could not complete this request.");
    return result;
  }
  function emit(name, detail) {
    document.dispatchEvent(new CustomEvent("passreview:" + name, {bubbles:true, detail}));
  }
  function source(pass) {
    const {id, title, rows, note} = pass;
    return {id, title, rows, note};
  }
  function time(t) {
    return Math.floor(t/60) + ":" + String(t % 60).padStart(2,"0");
  }
  function measurement(key,value) {
    return value.toLocaleString("en-US", {maximumFractionDigits:6,useGrouping:false}) + " " + channels[key].unit;
  }
  function remap(rows) {
    const indexed = new Map(rows.map(row => [row.t,row]));
    return slots.map(t => indexed.get(t) || {t});
  }
  function readable(text) {
    return text.replace(/\b[a-z]+(?:_[a-z]+)+\b/g, key => channels[key]?.label.toLowerCase() || key.replaceAll("_"," "));
  }
  function evidenceLabel(result) {
    const labels = ["Evidence " + result.evidence_label.toLowerCase()];
    if (result.limit_driven) labels.push("Limit-driven");
    if (result.uncertain) labels.push("Uncertain");
    if (result.low !== result.high) labels.push("Range " + title(result.low) + " – " + title(result.high));
    return labels.join(" · ");
  }
  function findingText(finding) {
    if (finding.kind === "note") return finding.text;
    const text = readable(finding.text);
    if (finding.kind === "context") return text.replace(/^SUPPRESSED because /,"The low-voltage warning was suppressed because ");
    return text;
  }
  function block(target, heading, paragraphs, className) {
    if (!paragraphs.length) return;
    const box = el("div", undefined, className);
    box.append(el("h3",heading), ...paragraphs.map(line => el("p",line)));
    target.append(box);
  }
  function renderEvidence(result) {
    const hard = $("hard-hits");
    hard.replaceChildren();
    for (const key of Object.keys(channels)) {
      const hits = result.findings.filter(f => f.kind === "limit" && f.channel === key);
      if (!hits.length) continue;
      const first = hits[0], heading = channels[key].label + " hard limit " + first.op + " " + measurement(key,first.limit);
      const box = el("div", undefined, "hard-callout");
      box.append(el("h3", heading), el("p", measurement(key, first.value) + " at " + time(first.t) + " elapsed"));
      if (hits.length > 1) {
        const details = el("details");
        details.append(el("summary", "Inspect all " + hits.length + " flagged readings"));
        hits.forEach(hit => details.append(el("p", measurement(key,hit.value) + " at " + time(hit.t))));
        box.append(details);
      }
      hard.append(box);
    }
    $("conflicts").replaceChildren();
    block($("conflicts"),"Note and telemetry disagree",result.conflicts.map(readable),"uncertainty-block");
    const entries = result.findings.filter(f => !["limit","conflict"].includes(f.kind) && (f.kind !== "note" || f.level !== "ROUTINE"));
    $("evidence").replaceChildren(...entries.map(f => el("li", findingText(f))));
    $("unknowns").replaceChildren();
    block($("unknowns"),"What remains uncertain",result.uncertainty_reasons.map(readable),"uncertainty-block");
  }
  function renderNote(parsed) {
    const claims = parsed.claims || [];
    const tags = [...new Set(claims.filter(c => c.kind !== "unknown").flatMap(c =>
      c.kind === "context" && c.context_tags.length ? c.context_tags : [readable(c.kind)]))];
    $("note-signals").textContent = tags.length ? "Recognised in note · " + tags.join(" · ") : "";
    $("parsed-claims").replaceChildren(...claims.map(c => {
      const quote = el("p", "“" + c.quote + "”", "claim");
      quote.append(el("span", [c.subsystem, c.kind, c.tense, c.polarity, c.certainty, ...c.context_tags].map(readable).join(" · ")));
      return quote;
    }));
    if (parsed.needs_clarification) $("parsed-claims").append(el("p","Ask the operator to clarify the handover.","claim"));
  }
  function selectPass(id) {
    const next = passes.find(pass => pass.id === id);
    if (!next) return false;
    active = next;
    $("pass-select").value = id;
    $("pass-title").textContent = active.title;
    $("pass-id").textContent = active.id;
    $("source-label").textContent = imported.has(id) ? "Imported pass" : "Synthetic pass";
    document.querySelectorAll(".dialog-pass").forEach(node => node.textContent = active.id);
    const result = active.assessment;
    $("assessment").dataset.state = title(result.severity);
    $("severity").textContent = title(result.severity);
    $("certainty").textContent = evidenceLabel(result);
    $("certainty").title = "Sensitivity range · " + title(result.low) + " to " + title(result.high);
    $("action").textContent = readable(result.action);
    $("original-note").textContent = active.note || "No note supplied.";
    renderNote(result.parsed);
    renderEvidence(result);
    renderTelemetry();
    renderHistory();
    if ($("compare-dialog").open) openCompare();
    if ($("review-dialog").open) $("review-dialog").close();
    emit("select", active);
    return true;
  }
  function renderTelemetry() {
    chartObserver?.disconnect();
    draws = [];
    const grid = $("charts"), additional = $("additional-charts");
    grid.replaceChildren();
    additional.replaceChildren();
    const rows = remap(active.rows);
    const ordered = [...primary, ...Object.keys(channels).filter(key => !primary.includes(key))];
    for (const key of ordered) {
      const config = channels[key];
      const numbers = rows.map(row => row[key]).filter(Number.isFinite);
      const card = el("div", undefined, "chart");
      const heading = el("div", undefined, "chart-top");
      heading.append(el("h3",config.label), el("span",numbers.length + " / " + slots.length,"chart-meta"));
      const canvas = el("canvas");
      canvas.setAttribute("role","img");
      const description = numbers.length ? measurement(key,Math.min(...numbers)) + " to " + measurement(key,Math.max(...numbers)) : "No valid readings";
      canvas.setAttribute("aria-label",config.label + ", " + description + ". Full readings in sample table.");
      const limit = bootstrap.limits[key];
      const limits = limit ? [{op:limit.op,limit:limit.value}] : [];
      const caption = (numbers.length ? "Range " + description : description) + (limit ? " · limit " + limit.op + " " + measurement(key,limit.value) : "");
      card.append(heading, canvas, el("span",caption,"chart-range"));
      (primary.includes(key) ? grid : additional).append(card);
      draws.push(() => draw(canvas,key,rows,limits,numbers));
    }
    const redraw = () => draws.forEach(fn => fn());
    redraw();
    if (typeof ResizeObserver === "function") {
      chartObserver = new ResizeObserver(redraw);
      chartObserver.observe(grid);
      chartObserver.observe(additional);
    }
    const table = el("table");
    const top = table.createTHead().insertRow();
    ["Time", ...ordered.map(key => channels[key].label + " (" + channels[key].unit + ")")].forEach(name => top.append(el("th",name)));
    const body = table.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      tr.append(el("td",time(row.t)));
      ordered.forEach(k => tr.append(el("td",Number.isFinite(row[k]) ? String(row[k]) : "Missing")));
    }
    $("samples").replaceChildren(table);
  }
  function draw(canvas,key,rows,limits,numbers) {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    ctx.scale(scale,scale);
    const span = [...numbers,...limits.map(l => l.limit)];
    const min = span.length ? Math.min(...span) : 0;
    const max = span.length ? Math.max(...span) : 1;
    const pad = Math.max((max-min)*.13,Math.abs(max)*.015,.1);
    const low = min-pad, high = max+pad;
    const left=34, right=width-5, top=10, bottom=height-19;
    const step=(right-left)/Math.max(1,slots.length-1);
    const x = i => left+i*step;
    const y = n => bottom-(n-low)/(high-low)*(bottom-top);
    const overlays = $("chart-overlays").checked;
    const episodes = overlays ? active.assessment.findings.filter(f => f.kind === "trend" && f.channel === key) : [];
    if (overlays) {
      ctx.fillStyle = "#e6e6f3";
      rows.forEach((row,i) => {
        if (!Number.isFinite(row[key]) || !Number.isFinite(row.solar_power) || row.solar_power > bootstrap.shadow_max_w) return;
        const start = Math.max(left,x(i)-step/2), end = Math.min(right,x(i)+step/2);
        ctx.fillRect(start,top,end-start,bottom-top);
      });
    }
    ctx.font = '10px "Segoe UI", sans-serif';
    ctx.fillStyle="#4a6576";
    ctx.textAlign="right";
    for (const n of [low,(high+low)/2,high]) {
      ctx.beginPath();ctx.strokeStyle="#dae3e8";ctx.moveTo(left,y(n));ctx.lineTo(right,y(n));ctx.stroke();
      ctx.fillText(n.toFixed(1),left-4,y(n)+3,30);
    }
    rows.forEach((row,i) => {
      if (Number.isFinite(row[key])) return;
      const start = Math.max(left,x(i)-step/2), end=Math.min(right,x(i)+step/2);
      ctx.save();ctx.beginPath();ctx.rect(start,top,end-start,bottom-top);ctx.clip();
      ctx.fillStyle="#eef2f4";ctx.fillRect(start,top,end-start,bottom-top);ctx.strokeStyle="#c2d0d9";ctx.lineWidth=.7;
      for(let j=start-(bottom-top);j<end;j+=5) {ctx.beginPath();ctx.moveTo(j,bottom);ctx.lineTo(j+bottom-top,top);ctx.stroke();}
      ctx.restore();
    });
    ctx.strokeStyle="#ab4752";ctx.setLineDash([4,3]);
    for (const l of limits) {ctx.beginPath();ctx.moveTo(left,y(l.limit));ctx.lineTo(right,y(l.limit));ctx.stroke();}
    ctx.setLineDash([]);ctx.lineWidth=2;ctx.strokeStyle="#147682";ctx.beginPath();
    let connected=false;
    rows.forEach((row,i) => {
      if (!Number.isFinite(row[key])) {connected=false;return;}
      if (connected) ctx.lineTo(x(i),y(row[key])); else ctx.moveTo(x(i),y(row[key]));
      connected=true;
    });
    ctx.stroke();
    rows.forEach((row,i) => {
      if (!Number.isFinite(row[key])) return;
      const breach = limits.some(l => l.op === "<=" ? row[key] <= l.limit : row[key] >= l.limit);
      ctx.fillStyle=breach?"#ab3442":"#147682";ctx.beginPath();ctx.arc(x(i),y(row[key]),breach?2.8:1.5,0,2*Math.PI);ctx.fill();
      if (!breach && episodes.some(f => f.start <= row.t && row.t <= f.end)) {
        ctx.strokeStyle="#986115";ctx.lineWidth=1.4;ctx.beginPath();ctx.arc(x(i),y(row[key]),3,0,2*Math.PI);ctx.stroke();
      }
    });
    ctx.fillStyle="#4a6576";ctx.textAlign="left";ctx.fillText("0:00",left,height-4);
    ctx.textAlign="right";ctx.fillText(time(slots[slots.length-1]),right,height-4);
  }

  function comparisonResult(node, result) {
    const wrapper = el("div",undefined,"result-summary");
    wrapper.dataset.state = title(result.severity);
    wrapper.append(el("span",title(result.severity),"pill"), el("span",evidenceLabel(result),"certainty"), el("p",readable(result.action)));
    const findings = el("ul",undefined,"compact-list");
    result.findings.forEach(f => findings.append(el("li",findingText(f))));
    wrapper.append(findings);
    block(wrapper,"What remains uncertain",result.uncertainty_reasons.map(readable),"uncertainty-block");
    node.replaceChildren(wrapper);
  }
  async function updateComparison(version) {
    try {
      const result = await api("/api/compare", {pass:source(active),note:$("alternate-note").value});
      if (version !== comparisonVersion || !$("compare-dialog").open) return;
      comparisonResult($("alternative-result"),result.alternative);
      const changed = result.original.severity !== result.alternative.severity;
      const foot = $("comparison-change");
      const identical = result.changes.length === 1 && result.changes[0] === "Both notes produced the same evidence and decision.";
      const summary = changed ? title(result.original.severity) + " → " + title(result.alternative.severity) :
        (identical ? "Same recommendation and reasoning" : "Priority holds at " + title(result.alternative.severity));
      foot.replaceChildren(el("span",summary + ". Original pass retained."));
      if (!identical) {
        const detail = el("details",undefined,"comparison-changes");
        detail.append(el("summary","Inspect reasoning changes"));
        result.changes.forEach(change => detail.append(el("p",change)));
        foot.append(detail);
      }
    } catch (error) {
      if (version === comparisonVersion) $("comparison-change").textContent = error.message;
    }
  }
  function queueComparison(delay) {
    const version = ++comparisonVersion;
    clearTimeout(compareTimer);
    $("alternative-result").replaceChildren();
    $("comparison-change").textContent = "Comparing notes…";
    compareTimer = setTimeout(() => updateComparison(version),delay);
  }
  function openCompare() {
    if (!active) return;
    $("alternate-note").value = active.note;
    $("compare-original").textContent = active.note || "No note supplied.";
    comparisonResult($("original-result"),active.assessment);
    if (!$("compare-dialog").open) $("compare-dialog").showModal();
    queueComparison(0);
  }

  function matchesSource(record) {
    if (record.pass_id !== active.id) return false;
    if (!record.source) return true; // Older records identify the contact only by ID.
    if (record.source.title !== active.title || record.source.note !== active.note) return false;
    const recorded = remap(record.source.rows), current = remap(active.rows);
    return current.every((row,i) => Object.keys(channels).every(key => (row[key] ?? null) === (recorded[i][key] ?? null)));
  }
  function matchingHistory() {
    return (history?.entries || []).filter(matchesSource);
  }
  function renderHistory() {
    if (!active) return;
    const records = matchingHistory();
    const issue = historyError || (history?.intact === false && "The audit chain failed verification. Review records need inspection.");
    $("history").hidden = !records.length && !issue;
    $("export-review").disabled = !records.length || Boolean(issue);
    if (issue) $("review-status").textContent = "Review history unavailable";
    else if (records.length) $("review-status").textContent = "Last decision · " + title(records[records.length-1].decision);
    else $("review-status").textContent = history ? "Human confirmation required" : "Loading review history…";
    const items = records.slice().reverse().map(record => {
      const item = el("article",undefined,"history-item");
      const stamp = el("time",new Date(record.timestamp).toLocaleString());
      stamp.dateTime = record.timestamp;
      item.append(el("strong",record.action + " · " + title(record.decision) + " · " + record.initials),stamp);
      item.append(el("p","Original recommendation · " + title(record.system_severity) + (record.reason ? "  |  Operator note · " + record.reason : "")));
      if (record.acknowledged_hard_limit) item.append(el("p","Operator acknowledged the measured hard-limit crossing."));
      const detail = el("details");
      detail.append(el("summary","Audit record"), el("p", "Record hash · " + record.hash), el("p","Previous hash · " + record.previous_hash));
      if (!record.source) detail.append(el("p","Legacy review matched by pass ID. Source snapshot unavailable."));
      item.append(detail);
      return item;
    });
    if (issue) items.unshift(el("p",issue,"notice"));
    $("history-list").replaceChildren(...items);
  }
  async function refreshHistory() {
    const version = ++historyVersion;
    try {
      const result = await api("/api/history");
      if (version !== historyVersion) return;
      history = result;
      historyError = "";
    } catch (error) {
      if (version !== historyVersion) return;
      historyError = "Could not load the review history. " + error.message;
    }
    renderHistory();
  }
  function reviewMode() {
    const result = active.assessment;
    const override = $("decision-level").value !== result.severity;
    $("decision-reason").required = override;
    $("decision-reason").minLength = override ? 10 : 0;
    $("reason-label").textContent = override ? "Reason for override (at least 10 characters)" : "Review note (optional)";
    $("hard-ack-row").hidden = !(override && result.limit_driven);
    $("hard-ack").required = !$("hard-ack-row").hidden;
    if (!$("hard-ack").required) $("hard-ack").checked = false;
    $("decision-help").textContent = override ? "Your decision and the original recommendation will both appear in the audit record." :
      "Your initials and confirmation will be saved with the original recommendation.";
    $("save-decision").textContent = override ? "Record override" : "Confirm assessment";
    $("review-error").textContent = "";
  }
  function openReview() {
    if (!active) return;
    const result = active.assessment;
    $("review-form").reset();
    $("decision-level").value = result.severity;
    $("review-context").textContent = "Original recommendation · " + title(result.severity) + ". " + readable(result.action);
    reviewMode();
    if (!$("review-dialog").open) $("review-dialog").showModal();
  }
  $("review-form").addEventListener("submit",async event => {
    event.preventDefault();
    if ($("save-decision").disabled) return;
    $("save-decision").disabled = true;
    $("review-error").textContent = "";
    try {
      await api("/api/review", {
        pass:source(active), initials:$("review-initials").value.trim(), decision:$("decision-level").value,
        reason:$("decision-reason").value.trim(), ack:$("hard-ack").checked
      });
      $("review-dialog").close();
      reviewUpdates?.postMessage("saved");
      await refreshHistory();
      emit("review", active);
      notify("Review saved to the local audit log.");
    } catch (error) {
      $("review-error").textContent = error.message;
    } finally {
      $("save-decision").disabled = false;
    }
  });
  function addPass(pass) {
    passes.push(pass);
    const option = el("option",pass.title + " · " + pass.id);
    option.value = pass.id;
    $("pass-select").append(option);
  }
  $("export-review").addEventListener("click",() => {
    const records = matchingHistory();
    if (!records.length || !history?.intact || historyError) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(records,null,2)],{type:"application/json"}));
    const a = el("a");
    a.href = url;
    a.download = active.id + "-reviews.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url),1000);
  });
  $("pass-select").addEventListener("change",() => selectPass($("pass-select").value));
  $("compare-toggle").addEventListener("click",openCompare);
  $("review-toggle").addEventListener("click",openReview);
  $("decision-level").addEventListener("change",reviewMode);
  $("alternate-note").addEventListener("input",() => queueComparison(160));
  for (const [id,getText] of [["reset-example",() => "Repeated resets observed."],["restore-note",() => active.note]]) {
    $(id).addEventListener("click",() => { $("alternate-note").value = getText(); queueComparison(0); });
  }
  $("additional-channels").addEventListener("toggle",() => draws.forEach(redraw => redraw()));
  $("chart-overlays").addEventListener("change",() => {
    document.querySelectorAll(".overlay-key").forEach(key => key.hidden = !$("chart-overlays").checked);
    draws.forEach(redraw => redraw());
  });
  $("import-open").addEventListener("click",() => {
    $("pass-file").value = "";
    $("import-status").textContent = "";
    $("import-dialog").showModal();
  });
  $("pass-file").addEventListener("change",async () => {
    const file = $("pass-file").files[0];
    if (!file) return;
    $("pass-file").disabled = true;
    try {
      if (file.size > 256 * 1024) throw Error("File exceeds 256 KiB.");
      const raw = JSON.parse(await file.text());
      const result = await api("/api/import",{pass:raw});
      if (passes.some(pass => pass.id === result.pass.id)) throw Error("This pass ID is already in the picker. Give the imported pass a unique ID.");
      imported.add(result.pass.id);
      addPass(result.pass);
      selectPass(result.pass.id);
      $("import-dialog").close();
      notify("Pass imported for this session.");
    } catch (error) {
      $("import-status").textContent = error instanceof SyntaxError ? "Could not read JSON. Check the file syntax." : error.message;
      $("pass-file").value = "";
    } finally {
      $("pass-file").disabled = false;
    }
  });
  document.querySelectorAll("[data-close]").forEach(button => button.addEventListener("click",() => button.closest("dialog").close()));
  window.addEventListener("focus",() => { if (active) refreshHistory(); });
  reviewUpdates?.addEventListener("message",() => { if (active) refreshHistory(); });
  async function initialize() {
    const controls = ["import-open","tool-menu-toggle","review-toggle","compare-toggle","pass-select"].map($);
    controls.forEach(control => control.disabled = true);
    try {
      bootstrap = await api("/api/bootstrap");
      channels = bootstrap.channels;
      slots = Array.from({length:bootstrap.slots},(_,i) => i * bootstrap.cadence);
      document.querySelector(".unit-tag").textContent = bootstrap.cadence + " s cadence";
      for (const level of ["ROUTINE","WATCH","REVIEW","URGENT"]) {
        const option = el("option",title(level));
        option.value = level;
        $("decision-level").append(option);
      }
      bootstrap.passes.forEach(addPass);
      window.PassReview = {api, active:() => active, passes:() => passes.slice(), selectPass, openCompare, openReview, notify, bootstrap};
      selectPass(passes.find(p => p.id === "GS-101")?.id || passes[0].id);
      controls.forEach(control => control.disabled = false);
      emit("ready", bootstrap);
      await refreshHistory();
    } catch (error) {
      $("pass-title").textContent = "Could not open Pass Review";
      $("action").textContent = "Start the local project launcher, then reload this page. " + error.message;
    }
  }
  initialize();
})();
