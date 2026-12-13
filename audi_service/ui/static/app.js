"use strict";
/* audi-service status page: polls the local API, ranks modules like a departure board,
   holds changed rows lit until acknowledged, and runs CLI actions through /api/run. */

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const S = { status: null, modules: [], selected: null, detail: null, job: null, lastJobId: null, lastJobState: null, okAt: 0 };
const ACK_KEY = "audi-service.ack.v1";
const SEL_KEY = "audi-service.selected";

function store(key, val) { try { if (val === undefined) return JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(val)); } catch { return null; } }

/* ---------- time ---------- */
function hhmm(ts) { if (!ts) return "—"; const d = new Date(ts); return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); }
function ago(ts) {
  if (!ts) return "never";
  const s = Math.round((Date.now() - new Date(ts)) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  const d = new Date(ts), today = new Date();
  if (d.toDateString() === today.toDateString()) return `today ${hhmm(ts)}`;
  return d.toLocaleDateString([], { day: "2-digit", month: "short" }) + " " + hhmm(ts);
}
function tick() { $("clock").textContent = new Date().toLocaleTimeString([], { hour12: false }); }

/* ---------- API ---------- */
async function api(path, body) {
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `request failed (${r.status})`);
  return data;
}

function toast(msg, bad) {
  const t = $("toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 5000);
}

/* ---------- pass: adapter, battery, car ---------- */
function portState(st) {
  const p = st.port, job = st.job;
  if (job && job.state === "running") return { word: "In use · this page", tone: "warn", sub: p.path || "" };
  if (!p.present) return { word: "Not plugged in", tone: "warn", sub: "No /dev/cu.usbserial port. Plug the OBDLink EX into USB." };
  if (p.holder) return { word: "In use", tone: "warn", sub: `Held by ${p.holder.command} (pid ${p.holder.pid}). Close it first.` };
  return { word: "Ready", tone: "", sub: p.path.replace("/dev/", "") };
}
function canRun() { const st = S.status; return !!st && st.port.present && !st.port.holder && !(st.job && st.job.state === "running"); }

function renderPass() {
  const st = S.status; if (!st) return;
  const v = st.vehicle;
  $("veh-model").textContent = v ? v.model : "No vehicle recorded";
  $("veh-sub").textContent = v ? `Type ${v.type} · ${String(v.year).split(" ")[0]} · ${v.vin}` : "Run Check now with the ignition on.";
  $("top-veh").textContent = v ? `${v.vin}` : "";

  const ps = portState(st);
  $("ad-state").textContent = ps.word; $("seg-adapter").dataset.tone = ps.tone;
  $("ad-sub").textContent = st.adapter ? `${ps.sub}${ps.sub ? " · " : ""}${st.adapter.chip}` : ps.sub;

  const b = st.battery;
  if (b) {
    $("batt").textContent = `${b.volts.toFixed(1)} V`;
    const vs = b.history.map((h) => h[1]);
    const range = vs.length > 1 ? ` · 24 h ${Math.min(...vs).toFixed(1)}–${Math.max(...vs).toFixed(1)} V` : "";
    const fresh = Date.now() - new Date(b.ts) < 120000;
    const state = b.volts >= 13.2 ? "engine running" : b.volts >= 12.0 ? "engine off" : "below the 12.0 V write floor";
    $("batt-sub").textContent = fresh ? `${state}${range}` : `measured ${ago(b.ts)} (${state})${range}`;
    $("seg-batt").dataset.tone = b.volts < 12.0 ? "warn" : (fresh && st.port.present ? "" : "stale");
    $("batt-lbl").textContent = fresh && st.port.present ? "Battery" : "Battery · last known";
    drawTrace(b.history);
  } else { $("batt").textContent = "—"; $("batt-sub").textContent = "not measured yet"; }

  const c = st.car;
  if (c && c.last_module_reply) {
    const ls = c.last_session;
    const failed = ls && ls.result === "error";
    const live = st.port.present && Date.now() - new Date(c.last_module_reply) < 120000;
    $("car-state").textContent = failed ? "Last read failed" : live ? "Answering" : "Not checked now";
    $("seg-car").dataset.tone = failed ? "warn" : live ? "" : "stale";
    $("car-sub").textContent = failed ? (ls.error || "see adapter output") : `last module reply ${ago(c.last_module_reply)}`;
  } else { $("car-state").textContent = "Not reached"; $("car-sub").textContent = "No module has answered yet."; $("seg-car").dataset.tone = ""; }
  $("check-sub").textContent = !st.port.present ? "Plug in the adapter to check" : st.port.holder ? "Adapter busy in another program" : st.adapter ? `adapter seen ${ago(st.adapter.last_seen)}` : roles().gateway ? `reads adapter and gateway ${roles().gateway}` : "reads the adapter";
  const why = !st.port.present ? "Plug in the adapter to read or write." : st.port.holder ? `Adapter held by ${st.port.holder.command}. Close it to continue.` : (st.job && st.job.state === "running") ? "An action is running. Wait for it to finish." : "";
  document.querySelectorAll(".why").forEach((n) => { n.textContent = why; n.hidden = !why; });

  const run = canRun();
  document.querySelectorAll("[data-act], #btn-check, #btn-scan, #grp-form button").forEach((b) => { b.disabled = !run || (b.closest(".side") && !S.selected); });
  updateConfirms();
  renderSetup();
}

function drawTrace(hist) {
  const svg = $("batt-trace"); svg.replaceChildren();
  if (!hist || hist.length < 2) { svg.setAttribute("hidden", ""); return; }
  svg.removeAttribute("hidden");
  const ns = "http://www.w3.org/2000/svg", W = 200, H = 34;
  const vs = hist.map((h) => h[1]), lo = Math.min(11.5, ...vs), hi = Math.max(14.5, ...vs);
  const t0 = new Date(hist[0][0]).getTime(), t1 = new Date(hist[hist.length - 1][0]).getTime() || t0 + 1;
  const x = (t) => ((new Date(t).getTime() - t0) / Math.max(1, t1 - t0)) * (W - 40) + 2;
  const y = (v) => H - 3 - ((v - lo) / (hi - lo)) * (H - 6);
  const mk = (tag, attrs) => { const n = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v)); return n; };
  svg.append(mk("line", { class: "floor", x1: 2, x2: W - 38, y1: y(12), y2: y(12) }));
  svg.append(mk("polyline", { class: "line", points: hist.map((h) => `${x(h[0]).toFixed(1)},${y(h[1]).toFixed(1)}`).join(" ") }));
  const lbl = mk("text", { x: W - 34, y: y(12) + 3 }); lbl.textContent = "12.0"; svg.append(lbl);
}

/* ---------- first-run setup ---------- */
const SKIP_KEY = "audi-service.setup-skipped";
const STEPS = [
  ["adapter", "Adapter", "Port and serial number of the OBDLink."],
  ["power", "Ignition", "Battery voltage, to make sure the car is awake."],
  ["vin", "VIN", "The vehicle identification number, over OBD-II."],
  ["modules", "Modules", "Every address from 00 to EF, asked who it is."],
  ["roles", "What's what", "Which module runs the engine, the tyres and the gateway."],
  ["oil", "Oil level", "Whether the engine reports its oil level."],
];
function maskMid(v, keep = 6) { return v && v.length > keep + 4 ? `${v.slice(0, keep)}…${v.slice(-3)}` : v; }
function setupEvents() {
  const j = S.job; if (!j || j.action !== "setup") return [];
  return j.log.filter((l) => l.startsWith("{")).map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
}
function stepValue(e) {
  const v = e.value || {};
  if (e.step === "adapter" && e.state === "ok") return [v.port, v.serial ? `serial ${maskMid(v.serial, 3)}` : null].filter(Boolean).join(" · ");
  if (e.step === "power" && v.volts != null) return `${Number(v.volts).toFixed(1)} V`;
  if (e.step === "vin" && v.vin) return maskMid(v.vin);
  if (e.step === "roles") return [v.engines && v.engines.length ? `engine ${v.engines.join(", ")}` : null, v.tpms ? `tyres ${v.tpms}` : null, v.gateway ? `gateway ${v.gateway}` : null, v.cluster ? `instruments ${v.cluster}` : null].filter(Boolean).join(" · ");
  if (e.step === "oil" && v.group) return `group ${String(v.group).padStart(3, "0")}`;
  if (e.step === "modules" && e.state === "ok" && v.modules) return `${v.modules.length} modules`;
  return "";
}

function renderSetup() {
  const box = S.su || (S.su = { mods: $("su-mods"), found: $("su-found"), bar: $("su-bar") });
  const st = S.status; if (!st) return;
  const evs = setupEvents(), job = S.job;
  const running = !!job && job.action === "setup" && job.state === "running";
  if (S.setupView === undefined) S.setupView = !st.setup.done && !store(SKIP_KEY);
  if (running) S.setupView = true;
  document.body.classList.toggle("onboarding", !!S.setupView);
  $("setup").hidden = !S.setupView;
  $("btn-setup").hidden = !st.setup.done || !!S.setupView;
  if (!S.setupView) return;

  const p = st.port, pre = (k, ok, note) => { const li = document.querySelector(`[data-pre="${k}"]`); li.dataset.s = ok ? "ok" : "wait"; if (note != null) li.querySelector("[data-note]").textContent = note; };
  pre("usb", p.present, p.present ? `Found on ${p.path.replace("/dev/", "")}` : "Not found yet. Plug it in; this list updates by itself.");
  const pw = evs.filter((e) => e.step === "power" && e.state !== "run").pop();
  const car = document.querySelector('[data-pre="car"]'); car.dataset.s = pw ? (pw.state === "ok" ? "ok" : "fail") : "wait";
  if (pw && pw.state !== "ok") car.querySelector("[data-note]").textContent = pw.text;
  pre("free", p.present && !p.holder, p.holder ? `Held by ${p.holder.command} (pid ${p.holder.pid}). Close it first.` : p.present ? "Free" : "");

  const last = {}; evs.forEach((e) => { last[e.step] = e; });
  const done = !!job && job.action === "setup" && job.state !== "running" && evs.length > 0;
  const seen = new Set([...box.found.children].map((n) => n.dataset.id));
  const ol = $("su-steps"); ol.replaceChildren();
  STEPS.forEach(([k, title, hint]) => {
    const e = last[k], li = el("li"), d = el("div");
    if (e) li.dataset.s = e.state; else if (done) li.dataset.s = "wait";
    const mk = document.createElementNS("http://www.w3.org/2000/svg", "svg"); mk.setAttribute("class", "mk");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", e && e.state === "warn" ? "#i-warn" : e && e.state === "fail" ? "#i-fail" : "#i-ok"); mk.append(use);
    d.append(el("b", null, title));
    const val = e ? stepValue(e) : "";
    if (val) d.append(el("span", "val", val));
    const text = !e ? (done ? "Not reached." : hint) : e.state === "ok" && val ? "" : (e.step === "modules" && e.state === "run" ? `${(e.value && e.value.found) || 0} found so far` : e.text);
    if (text) d.append(el("span", "sub", text.replace(/WUA\w{14}|\b[A-HJ-NPR-Z0-9]{17}\b/g, (v) => maskMid(v))));
    if (k === "modules") d.append(box.mods);
    li.append(mk, d); ol.append(li);
  });

  /* modules appear as they answer */
  const found = evs.filter((e) => e.step === "modules" && e.value && e.value.module).map((e) => e.value.module);
  const prog = evs.filter((e) => e.step === "modules" && e.value && e.value.at != null).pop();
  box.mods.hidden = !found.length && !prog;
  if (prog) {
    const v = prog.value, pct = last.modules && last.modules.state !== "run" ? 100 : Math.round(((v.at - v.lo) / Math.max(1, v.hi - v.lo)) * 100);
    box.bar.firstElementChild.style.width = `${pct}%`; box.bar.setAttribute("aria-valuenow", pct);
  }
  const r = last.roles && last.roles.value ? last.roles.value : {};
  box.found.replaceChildren(...found.map((m) => {
    const li = el("li", seen.has(m.id) || reduceMotion ? "" : "new"); li.dataset.id = m.id;
    const isRole = m.id === r.tpms || m.id === r.gateway || m.id === r.cluster || (r.engines || []).includes(m.id);
    if (isRole) li.classList.add("role");
    const flap = el("span", "flap"); [...m.id].forEach((ch) => flap.append(el("b", null, ch)));
    li.append(flap, el("span", null, m.component || m.part_number || "answers, no name")); li.title = [m.part_number, m.component].filter(Boolean).join(" · ");
    return li;
  }));

  $("su-state").textContent = running ? "running" : done ? (job.state === "ok" ? "done" : "stopped") : "";
  const startBtn = $("btn-setup-start");
  startBtn.textContent = running ? "Setup running…" : done ? "Run setup again" : "Start setup";
  startBtn.disabled = running || !canRun();
  $("btn-setup-skip").hidden = running || (done && job.state === "ok");
  $("su-end").hidden = !done;
  if (done) {
    const ok = job.state === "ok", n = found.length;
    $("su-end-text").textContent = ok ? `Done. ${n} modules answered. The values are saved in .env on this computer.`
      : (last.done && last.done.text) || "Setup stopped. Fix the step marked in red, then run it again.";
    $("btn-setup-open").hidden = !ok;
    $("su-end").dataset.s = ok ? "ok" : "fail";
  }
}

/* ---------- board ---------- */
function signature(m) { return [m.state, m.faults.map((f) => f.code).join(","), m.coding || "", m.part || ""].join("|"); }
function acks() { return store(ACK_KEY) || {}; }
function isChanged(m) { const a = acks(); return a[m.id] !== undefined && a[m.id] !== signature(m); }
function ack(id) { const a = acks(); const m = S.modules.find((x) => x.id === id); if (m) { a[id] = signature(m); store(ACK_KEY, a); renderBoard(); } }
function baseline() { const a = acks(); let dirty = false; S.modules.forEach((m) => { if (a[m.id] === undefined) { a[m.id] = signature(m); dirty = true; } }); if (dirty) store(ACK_KEY, a); }

function statusWord(m) {
  if (m.state === "faults") return [`Faults ${m.faults.length}`, "st-faults"];
  if (m.state === "unread") return ["Faults ?", "st-unread"];
  return ["OK", "st-ok"];
}

function rowFor(m) {
  const li = el("li", "row"); li.dataset.id = m.id; li.tabIndex = 0;
  if (S.selected === m.id) li.setAttribute("aria-current", "true");
  const flap = el("span", "flap"); [...m.id].forEach((ch) => flap.append(el("b", null, ch)));
  const d = describe(m), plain = d ? d[0] : m.name;
  const name = el("span", "r-name" + (plain ? "" : " unknown"), plain || `Module ${m.id}`);
  if (plain && m.name && plain !== m.name) name.title = m.name;
  const part = el("span", "r-mono r-part" + (m.part ? "" : " r-dim"), m.part || "—");
  const cod = el("span", "r-mono r-cod" + (m.coding ? "" : " r-dim"), m.coding || "—");
  const faults = el("span", "r-mono r-flt" + (m.fault_read ? "" : " r-dim"), m.fault_read ? String(m.faults.length) : "–");
  const read = el("span", "r-mono r-read" + (m.fault_read ? "" : " r-dim"), m.fault_read ? hhmm(m.fault_read) : "—");
  const [word, cls] = statusWord(m);
  const stc = el("span");
  const changed = isChanged(m);
  stc.append(el("span", "status " + cls, changed ? "Changed" : word));
  if (m.state === "faults") li.classList.add("faulty");
  if (changed) { const b = el("button", "ack", "Ack"); b.type = "button"; b.title = `Acknowledge: now ${word}`; b.addEventListener("click", (e) => { e.stopPropagation(); ack(m.id); }); stc.append(b); li.classList.add("changed"); }
  li.append(flap, name, part, cod, faults, read, stc);
  li.addEventListener("click", () => select(m.id, true));
  li.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(m.id, true); } if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const sib = e.key === "ArrowDown" ? li.nextElementSibling : li.previousElementSibling; if (sib) sib.focus(); } });
  return li;
}

function rank(ms) {
  const r = { faults: 0, ok: 1, unread: 2 };
  return [...ms].sort((a, b) => (isChanged(b) - isChanged(a)) || (r[a.state] - r[b.state]) || a.id.localeCompare(b.id));
}

function renderBoard() {
  const ol = $("rows");
  const before = new Map([...ol.children].map((n) => [n.dataset.id, { top: n.getBoundingClientRect().top, sig: n.dataset.sig }]));
  const focused = document.activeElement && document.activeElement.closest(".row") ? document.activeElement.closest(".row").dataset.id : null;
  ol.replaceChildren(...rank(S.modules).map((m) => { const li = rowFor(m); li.dataset.sig = signature(m); return li; }));
  $("rows-empty").hidden = S.modules.length > 0;
  const faults = S.modules.filter((m) => m.state === "faults").length, unread = S.modules.filter((m) => m.state === "unread").length;
  $("board-meta").textContent = S.modules.length ? `${S.modules.length} modules · ${faults} with faults · ${unread} not read` : "";
  if (focused) { const n = ol.querySelector(`[data-id="${focused}"]`); if (n) n.focus({ preventScroll: true }); }
  if (reduceMotion || before.size === 0) return;
  /* FLIP: rows keep their identity while they rerank */
  [...ol.children].forEach((n) => {
    const prev = before.get(n.dataset.id); if (!prev) return;
    const dy = prev.top - n.getBoundingClientRect().top;
    if (prev.sig !== n.dataset.sig) n.classList.add("flip");
    if (Math.abs(dy) < 1) return;
    n.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration: 280, easing: "cubic-bezier(.16,1,.3,1)" });
  });
}

/* ---------- selected module ---------- */
async function select(id, userPick) {
  S.selected = id; store(SEL_KEY, id);
  document.querySelectorAll(".row").forEach((r) => r.toggleAttribute("aria-current", r.dataset.id === id));
  renderSide();
  if (userPick && matchMedia("(max-width: 1180px)").matches) { $("mpass").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" }); $("mpass").focus({ preventScroll: true }); }
  try { S.detail = await api(`/api/module/${id}`); } catch { S.detail = null; }
  renderSide();
}

/* What each module is, in plain words. Names are what the modules report about themselves;
   purposes only for modules this project has worked with. */
const KNOWN = {
  "0C": ["Damping control", "Adjusts the shock absorbers (magnetic ride)."],
  "22": ["Door control", "Window, mirror and lock electronics in one door."],
  "23": ["Door control", "Window, mirror and lock electronics in the other door."],
  "2C": ["Climate control", "Heating, ventilation and air conditioning."],
  "2D": ["Parking aid", "The parking sensors and their beeps."],
  "52": ["Navigation (RNS-E)", "The navigation and radio unit."],
  "5B": ["Navigation (RNS-E)", "A second address of the navigation unit."],
  "53": ["Sound amplifier", "Drives the speakers."],
};
/* Roles come from setup (.env): which logical id is the engine, the tyre module and so on. */
function roles() { return (S.status && S.status.roles) || { engines: [] }; }
function isTpms(m) { return !!m && m.id === roles().tpms; }
function isOilEngine(m) { const r = roles(); return !!m && !!r.oil_group && r.engines[0] === m.id; }
function describe(m) {
  const r = roles(), e = r.engines.indexOf(m.id);
  if (m.id === r.tpms) return ["Tyre pressure", "Listens to the four wheel sensors and warns when a tyre loses pressure. After fitting other wheels it has to learn their sensors."];
  if (e === 0) return [r.engines.length > 1 ? "Engine bank 1" : "Engine", r.engines.length > 1 ? "Runs the engine (one of two engine computers). Look here when the engine light is on." : "Runs the engine. Look here when the engine light is on."];
  if (e > 0) return [`Engine bank ${e + 1}`, "The second engine computer, for the other cylinder bank."];
  if (m.id === r.gateway) return ["Gateway", "Connects the car's networks. This tool reaches every other module through it."];
  if (m.id === r.cluster) return ["Instruments", "The dashboard display in front of the driver."];
  return KNOWN[m.id] || null;
}

const CODES = { "01521": "Tyre pressure sensor", "02214": "Tyre pressure warning" };
const TPMS_CODING = { "0422426": "Target 2.4 bar front · 2.6 bar rear (433 MHz sensors, rest-of-world)" };
const SENSOR = /(\d\.\d{3}\.\d{3}\.\d{3})/;

function groupOf(n) { return ((S.detail && S.detail.groups) || []).find((g) => g.group === n); }

function renderTyres(m) {
  const box = $("tyres");
  box.hidden = !isTpms(m);
  if (box.hidden) return;
  const slots = [3, 6, 9, 12].map((n, i) => {
    const g = groupOf(n), id = g && (String(g.text).match(SENSOR) || [])[1];
    return { i: i + 1, id: id && id !== "0.000.000.000" ? id : null, ts: g && g.ts };
  });
  const read = slots.some((s) => s.ts);
  const learned = slots.filter((s) => s.id).length;
  $("t-learned").textContent = read ? `${learned} of 4 sensors learned` : "Not read yet";
  $("t-learned").className = "t-big" + (read && learned < 4 ? " warn" : "");
  const ol = $("t-list"); ol.replaceChildren();
  if (read) slots.forEach((s) => { const li = el("li"); li.append(el("span", "t-n", `Sensor ${s.i}`), el("span", s.id ? "t-id" : "t-id muted", s.id || "empty, learning")); ol.append(li); });
  const newest = slots.reduce((a, s) => (s.ts && s.ts > a ? s.ts : a), "");
  if (newest) ol.append(el("li", "t-note", `Which wheel each sensor sits on is not known. Read ${ago(newest)}.`));

  const heard = groupOf(16), hb = $("t-heard"); hb.replaceChildren();
  const ht = heard ? String(heard.text) : "";
  const bar = ht.match(/(\d+\.\d+)\s*bar/), hid = ht.match(SENSOR);
  if (bar) {
    hb.append(el("span", "lbl", "Last pressure heard"), el("span", "t-bar", `${bar[1]} bar`),
      el("span", "sub", `from sensor ${hid ? hid[1] : "?"} · ${/niO/.test(ht) ? "reported not OK" : "reported OK"} · ${ago(heard.ts)}`));
  }
  $("t-target").textContent = TPMS_CODING[m.coding] || "";
}

const STATUS = { confirmed: ["Confirmed", "fs-ok"], hypothesis: ["Likely", "fs-likely"], open: ["Open question", "fs-open"] };
const TOPICS = { tpms: "Tyre pressure", oil: "Oil level", adapter: "Adapter", protocol: "Protocol" };

function findingItem(f) {
  const li = el("li"), d = el("details"), s = el("summary");
  const [word, cls] = STATUS[f.status] || [f.status, "fs-likely"];
  s.append(el("span", "fs " + cls, word), el("span", "f-title", f.title));
  d.append(s, el("p", "f-body", f.body || "No details recorded."));
  li.append(d);
  return li;
}

function renderOil(m) {
  const box = $("oil"), oil = (S.detail && S.detail.oil) || [];
  box.hidden = !isOilEngine(m);
  if (box.hidden) return;
  const last = oil[oil.length - 1];
  $("oil-mm").textContent = last ? `${last.mm.toFixed(1)} mm` : "Not read yet";
  $("oil-sub").textContent = last ? `${ago(last.ts)} · engine idling${last.coolant != null ? `, coolant ${last.coolant.toFixed(0)} °C` : ""}` : "Press Read now with the engine running.";
  const tb = $("oil-log").tBodies[0]; tb.replaceChildren();
  [...oil].reverse().slice(0, 6).forEach((o) => {
    const tr = el("tr"); tr.append(el("td", null, hhmm(o.ts)), el("td", null, `${o.mm.toFixed(1)} mm`), el("td", null, o.coolant != null ? `${o.coolant.toFixed(0)} °C` : "—")); tb.append(tr);
  });
  $("oil-log").hidden = oil.length < 2;
}

function renderKnown(m) {
  const fs = (S.detail && m && S.detail.findings) || [];
  $("known").hidden = !fs.length;
  $("known-n").textContent = fs.length ? `${fs.length} ${fs.length === 1 ? "finding" : "findings"}` : "";
  $("known-list").replaceChildren(...fs.map(findingItem));
}

function renderFindings(rows) {
  const wrap = $("find-groups"); wrap.replaceChildren();
  $("find-n").textContent = rows.length ? `· ${rows.length}` : "";
  const by = {};
  rows.forEach((f) => (by[f.topic] = by[f.topic] || []).push(f));
  Object.keys(by).sort((a, b) => by[b].length - by[a].length).forEach((t) => {
    const sec = el("section", "fgroup");
    sec.append(el("h3", null, `${TOPICS[t] || t} · ${by[t].length}`));
    const ul = el("ul", "flist"); ul.append(...by[t].map(findingItem)); sec.append(ul);
    wrap.append(sec);
  });
  if (!rows.length) wrap.append(el("p", "muted", "No findings recorded yet."));
}

function renderSide() {
  const m = S.modules.find((x) => x.id === S.selected);
  const known = m && describe(m);
  $("mp-id").textContent = m ? m.id : "--";
  $("mp-name").textContent = m ? (known ? known[0] : (m.name || `Module ${m.id}`)) : "Select a module";
  $("mp-sub").textContent = m ? [known && m.name ? `reports itself as “${m.name}”` : null, `last answered ${ago(m.seen)}`].filter(Boolean).join(" · ") : "Pick a row on the board.";
  $("mp-purpose").textContent = m ? (known ? known[1] : "No description for this module yet.") : "";

  renderTyres(m);
  renderOil(m);
  renderKnown(m);

  const fl = $("mp-faults"); fl.replaceChildren();
  if (!m) fl.append(el("li", "muted", "—"));
  else if (!m.fault_read) fl.append(el("li", "muted", "Not read yet. Press Read now."));
  else if (!m.faults.length) { const li = el("li", "ok"); li.append(el("span", null, "None stored"), el("span", "muted", `read ${ago(m.fault_read)}`)); fl.append(li); }
  else m.faults.forEach((x) => { const li = el("li", "code"); li.append(el("span", null, `${x.code}${CODES[x.code] ? " · " + CODES[x.code] : ""}`), el("span", "muted", x.status || "")); fl.append(li); });

  const acts = (S.detail && m && S.detail.actions) || [];
  const hist = acts.slice(0, 2).map((a) => {
    if (a.kind === "clear_dtc") { const codes = String(a.before || "").match(/\b\d{5}\b/g); return `You cleared ${codes ? codes.join(", ") : "the codes"} ${ago(a.ts)}`; }
    if (a.kind === "coding_write") return `You re-sent the coding ${ago(a.ts)} (${a.result || "?"})`;
    return `${a.kind} ${ago(a.ts)}`;
  });
  $("mp-hist").textContent = hist.length ? hist.join(" · ") + ". If codes come back, the problem is still there." : "";
  $("mp-hist").hidden = !hist.length;

  $("refresh-sub").textContent = isTpms(m) ? "Reads fault codes, the learned sensors and the last pressure heard."
    : isOilEngine(m) ? "Reads identity, fault codes and the oil level. Engine running." : "Reads identity and fault codes.";

  /* repair actions */
  const is29 = isTpms(m);
  $("steps").hidden = !is29;
  $("w-recode").hidden = !(m && m.coding);
  $("w-coding").textContent = m && m.coding ? m.coding : "";
  $("w-recode-effect").textContent = is29
    ? "Makes the module forget its learned sensors so it learns the fitted wheels while you drive (took 13 minutes on 13 Dec). The tyre warning stays on until then."
    : "Writes the module's own coding back unchanged. What that resets depends on the module; only do it if you know why.";
  const none = m && m.fault_read && !m.faults.length;
  $("w-faults").textContent = m ? (m.fault_read ? (none ? "nothing to clear" : `${m.faults.length} stored`) : "read first") : "";
  $("f-clear").hidden = !m || !m.fault_read || none;
  $("c-recode-word").textContent = m && m.coding ? `RECODE ${m.coding}` : "";
  $("c-clear-word").textContent = m ? `CLEAR ${m.id}` : "";

  /* technical details */
  const f = $("mp-fields"); f.replaceChildren();
  if (m) [["Part", m.part], ["Software", m.sw], ["Coding", m.coding], ["Address", `${m.id} · CAN 0x${m.tx ? m.tx.toString(16).toUpperCase() : "?"}`]].forEach(([k, v]) => { const d = el("div"); d.append(el("dt", null, k), el("dd", null, v || "—")); f.append(d); });
  const gl = $("mp-groups"); gl.replaceChildren();
  const groups = (S.detail && m && S.detail.groups) || [];
  const shown = groups.filter((g) => !String(g.text).startsWith("error"));
  const failed = groups.filter((g) => String(g.text).startsWith("error")).map((g) => g.group);
  const newest = shown.reduce((a, g) => (g.ts > a ? g.ts : a), "");
  $("mp-groups-ts").textContent = newest ? `· newest ${ago(newest)}` : "";
  if (!shown.length) gl.append(el("li", "muted", m ? "None read yet." : "—"));
  shown.forEach((g) => { const li = el("li"); li.append(el("b", null, String(g.group).padStart(3, "0")), el("span", null, String(g.text).replace(/\s+%$/, ""))); gl.append(li); });
  if (failed.length) gl.append(el("li", "muted", `Not supported by this module: ${failed.join(", ")}`));
  if (m && !$("grp-in").dataset.touched) $("grp-in").value = "1";
  renderPass();
}

function updateConfirms() {
  const m = S.modules.find((x) => x.id === S.selected), run = canRun();
  const rw = m && m.coding ? `RECODE ${m.coding}` : null;
  document.querySelector('[data-act="recode-dry"]').disabled = !run || !rw;
  $("c-recode").disabled = !run; $("c-clear").disabled = !run;
  $("f-recode").querySelector("button").disabled = !run || !rw || $("c-recode").value.trim() !== rw;
  $("f-clear").querySelector("button").disabled = !run || !m || $("c-clear").value.trim() !== `CLEAR ${m.id}`;
}

/* ---------- actions ---------- */
async function run(action, extra = {}, label) {
  if (!canRun()) { toast("The adapter is not free right now.", true); return; }
  try {
    const job = await api("/api/run", { action, label: label || action, ...extra });
    S.job = job; renderJob(); poll();
  } catch (e) { toast(e.message, true); }
}

function renderJob() {
  const j = S.job, st = $("job-state"), log = $("job-log");
  if (!j) return;
  st.textContent = j.state === "running" ? `running · ${j.label}` : j.state === "ok" ? `done · ${j.label}` : `failed · ${j.label}`;
  st.className = "job-state " + j.state;
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  log.classList.remove("empty-log");
  log.textContent = j.log.join("\n") || "starting…";
  if (atBottom) log.scrollTop = log.scrollHeight;
  if (S.lastJobId === j.id && S.lastJobState === "running" && j.state !== "running") {
    toast(j.state === "ok" ? `${j.label}: done` : `${j.label}: failed, see adapter output`, j.state !== "ok");
    if (j.action === "recode-dry" && j.state === "ok") { $("lane").open = true; $("f-recode").hidden = false; $("c-recode").focus(); }
    if (j.action === "recode" || j.action === "clear") { $("c-recode").value = ""; $("c-clear").value = ""; $("f-recode").hidden = true; }
    refreshData();
  }
  S.lastJobId = j.id; S.lastJobState = j.state;
}

function bind() {
  $("btn-setup-start").addEventListener("click", () => run("setup", {}, "first-run setup"));
  $("btn-setup-skip").addEventListener("click", () => { store(SKIP_KEY, true); S.setupView = false; renderSetup(); });
  $("btn-setup-open").addEventListener("click", async () => { store(SKIP_KEY, null); S.setupView = false; await poll(); await refreshData(); window.scrollTo(0, 0); });
  $("btn-setup").addEventListener("click", () => { S.setupView = true; renderSetup(); window.scrollTo(0, 0); });
  $("btn-check").addEventListener("click", () => run("check", {}, "check adapter and gateway"));
  $("btn-scan").addEventListener("click", () => run("scan", {}, "scan all modules"));
  document.querySelector('[data-act="refresh"]').addEventListener("click", () => run("refresh", { id: S.selected }, `read module ${S.selected}`));
  $("btn-back").addEventListener("click", () => { const r = document.querySelector(`.row[data-id="${S.selected}"]`) || $("rows"); r.scrollIntoView({ block: "center" }); if (r.focus) r.focus({ preventScroll: true }); });
  document.querySelector('[data-act="recode-dry"]').addEventListener("click", () => {
    const m = S.modules.find((x) => x.id === S.selected); if (!m || !m.coding) return;
    run("recode-dry", { id: m.id, expect: m.coding }, `dry run recode ${m.id}`);
  });
  $("grp-in").addEventListener("input", (e) => { e.target.dataset.touched = "1"; });
  $("grp-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const groups = $("grp-in").value.split(/[\s,]+/).filter(Boolean).map(Number).filter((n) => Number.isInteger(n) && n > 0 && n < 256);
    if (!groups.length) { toast("Enter measuring group numbers, e.g. 3 6 9 12.", true); return; }
    run("blocks", { id: S.selected, groups }, `read groups ${groups.join(" ")} of ${S.selected}`);
  });
  ["c-recode", "c-clear"].forEach((id) => $(id).addEventListener("input", updateConfirms));
  $("f-recode").addEventListener("submit", (e) => {
    e.preventDefault(); const m = S.modules.find((x) => x.id === S.selected); if (!m) return;
    run("recode", { id: m.id, expect: m.coding, confirm: $("c-recode").value.trim() }, `recode ${m.id} (${m.coding})`);
  });
  $("f-clear").addEventListener("submit", (e) => {
    e.preventDefault(); const m = S.modules.find((x) => x.id === S.selected); if (!m) return;
    run("clear", { id: m.id, confirm: $("c-clear").value.trim() }, `clear fault codes ${m.id}`);
  });
}

/* ---------- history ---------- */
function renderHistory(rows) {
  const tb = $("hist"); tb.replaceChildren();
  rows.forEach((r) => {
    const tr = el("tr");
    const cmd = (r.command || "").replace(/^audi-service\s+/, "").replace(/--db \S+\s*/, "").replace(/--note .*? (?=vag-|info|scan)/, "");
    tr.append(el("td", null, ago(r.started_at)), el("td", "cmd", cmd), el("td", "c-n", String(r.readings)), el("td", "c-n", String(r.writes)),
      el("td", r.result === "ok" ? "res-ok" : r.result === "error" ? "res-error" : "", r.result === "error" ? `error: ${r.error || ""}` : (r.result || "—")));
    tb.append(tr);
  });
  if (!rows.length) { const tr = el("tr"); const td = el("td", "muted", "No sessions recorded yet."); td.colSpan = 5; tr.append(td); tb.append(tr); }
}

/* ---------- polling ---------- */
async function refreshData() {
  try {
    const [mods, hist, finds] = await Promise.all([api("/api/modules"), api("/api/sessions?limit=12"), api("/api/findings")]);
    S.modules = mods; baseline(); renderBoard(); renderHistory(hist); renderFindings(finds);
    if (S.selected) { try { S.detail = await api(`/api/module/${S.selected}`); } catch { /* keep old */ } }
    renderSide();
  } catch (e) { toast(`Could not load the history: ${e.message}`, true); }
}

async function poll() {
  try {
    S.status = await api("/api/status"); S.okAt = Date.now();
    if (S.status.job) { S.job = S.status.job; renderJob(); }
    $("poll-state").textContent = "page live"; $("poll-state").className = "poll";
    renderPass();
  } catch {
    $("poll-state").textContent = "page server stopped"; $("poll-state").className = "poll stale";
  }
}

async function start() {
  bind(); tick(); setInterval(tick, 1000);
  await poll(); await refreshData();
  const saved = new URLSearchParams(location.search).get("m") || store(SEL_KEY);
  const first = S.modules.find((m) => m.id === saved) || S.modules[0];
  if (first) select(first.id);
  /* poll faster while an action runs, so its output and progress stay live */
  const loop = async () => { await poll(); setTimeout(loop, (S.job && S.job.state === "running") ? 1000 : 2000); };
  setTimeout(loop, 1000);
  setInterval(() => { if (!(S.job && S.job.state === "running")) refreshData(); }, 15000);
}
start();
