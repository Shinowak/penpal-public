/* PenPal – window logic. Plain JavaScript, no framework.
   Python side: window.pywebview.api.*   Events from Python: PenPal.onEvents([...]) */
"use strict";

// ================================================================ helpers
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = () => window.pywebview.api;
const S = {
  state: null, lang: "en", ref: null, classes: [], view: { type: "home" },
  tab: {}, sel: {}, task: null, thumbs: new Map(), wizard: null, comparing: new Set(), busyPupils: {}, pupilJobs: {}, dropFails: new Set(),
  chatText: {},  // the question being written, per assignment
  origSide: (() => { try { return !!localStorage.getItem("pp_origSide"); } catch { return false; } })(),  // original beside the assessment
};
// The open assignment. Every time it comes from PenPal, its saved state is kept (as text – cheap) for undo
// and as the base of the next template edit; fields are later changed in place while the teacher works.
{
  let cur = null;
  Object.defineProperty(S, "a", { enumerable: true, get: () => cur, set: v => {
    if (v && S.view?.type === "assignment" && v.id !== S.view.id) return;  // a late answer for one the teacher has left
    cur = v;
    if (!v) return;
    const json = JSON.stringify({ id: v.id, template: v.template, submissions: v.submissions, consistency: v.consistency ?? null });
    let parsed = null;
    UNDO.saved = { id: v.id, get template() { return (parsed ||= JSON.parse(json)).template; },
      get submissions() { return (parsed ||= JSON.parse(json)).submissions; },
      get consistency() { return (parsed ||= JSON.parse(json)).consistency; } };
    if (v.template) TPL.set(v.template, { saved: UNDO.saved });
    for (const show of SENDING.values()) show?.();  // being saved, then typed since: this answer does not know it yet
    for (const run of PENDING) run.show();
  } });
}

function pluralise(s, n) {
  return s.replace(/([A-Za-zÄÖÜäöüß:]+)\((s|e|n|en|nen|er)\)/g, (_, base, suf) => n === 1 ? base : base + suf);
}
function t(key, vars = {}) {
  const L = window.I18N[S.lang] || window.I18N.en;
  let s = L[key] ?? window.I18N.en[key] ?? key;
  if (typeof s !== "string") return s;
  // singular or plural by the count {n}: "Schüler:in(nen)", "Seite(n)", "Text(e)", "photo(s)" (#138)
  if (typeof vars.n === "number") s = pluralise(s, vars.n);
  return s.replace(/\{(\w+)\}/g, (_, k) => {
    const v = vars[k];
    // decimals in the reader's language (16,1 GB in German); whole numbers stay as they are (no "2.026" for a year)
    if (typeof v === "number" && !Number.isInteger(v)) return v.toLocaleString(S.lang === "de" ? "de-DE" : "en-GB", { maximumFractionDigits: 2, useGrouping: false });
    return v ?? `{${k}}`;
  });
}
// One entry of the AI log in words. Some entries store a code (how an inconsistency was resolved) – translate it.
// why a reading was changed or is offered: the AI's own reason, or – after Apple read first – "the AI reads it like this"
const fixWhy = f => (f.by === "recheck" ? t("rc_why") : f.by === "party" ? t("rc_why_party") : f.why || "");
function logText(e) {
  const p = { ...(e.p || {}) };
  if (e.key === "cons_resolved_log" && p.way) p.way = t("cons_way_" + p.way);
  return t(e.key, p);
}
function nm(obj) { return obj ? (obj[S.lang] || obj.en || "") : ""; }

// The DOM's own append()/replaceChildren() would print "null" for an empty slot (cond ? el : null) – everywhere
// in PenPal, empty slots are skipped and lists flattened, exactly as in h() below.
if (typeof Element !== "undefined") for (const fn of ["append", "prepend", "replaceChildren"]) {
  const orig = Element.prototype[fn];
  Element.prototype[fn] = function (...kids) { return orig.apply(this, kids.flat(Infinity).filter(k => k != null && k !== false)); };
}
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {  // children may be nested lists at any depth
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

const ICONS = {
  home: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
  keys: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  more: '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.6-3.2 3-5 6-5s5.4 1.8 6 5"/><path d="M16 5.2a3 3 0 0 1 0 5.6M18 14c1.6.7 2.6 2.4 3 5"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 16l-5-5-8 9"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17.5v.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  shield: '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  wifioff: '<path d="M3 3l18 18"/><path d="M8.5 16.5a5 5 0 0 1 7 0M5 13a10 10 0 0 1 5.2-2.8M19 13a10 10 0 0 0-2.4-1.7M2 9.5a15 15 0 0 1 4.2-2.8M22 9.5A15 15 0 0 0 11 5.1"/><path d="M12 20h.01"/>',
  code: '<path d="M8 8l-5 4 5 4M16 8l5 4-5 4M14 4l-4 16"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  memory: '<rect x="3" y="7" width="18" height="10" rx="1.5"/><path d="M7 7v10M11 7v10M15 7v10M3 20h18"/>',
  gpu: '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="9" cy="12" r="3"/><path d="M15 10h4M15 14h4"/>',
  disk: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  sparkle: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  pin: '<path d="M9 3.5h6M10 3.5v5.5l-3 3.5h10l-3-3.5V3.5"/><path d="M12 12.5V20.5"/>',
  left: '<path d="M15 6l-6 6 6 6"/>', right: '<path d="M9 6l6 6-6 6"/>', down: '<path d="M6 9l6 6 6-6"/>', up: '<path d="M6 15l6-6 6 6"/>',
  redo: '<path d="M15 14l5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.2-2.4 3.7"/><path d="M12 17h.01"/>',
  rotl: '<path d="M4 9a8 8 0 1 1 1.6 6.6"/><path d="M4 4v5h5"/>', rotr: '<path d="M20 9a8 8 0 1 0-1.6 6.6"/><path d="M20 4v5h-5"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.9-3M4 5v4h4M4 13a8 8 0 0 0 14.9 3M20 19v-4h-4"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19a2 2 0 0 1 2-2h13"/>',
  clipboard: '<rect x="6" y="4" width="12" height="17" rx="2"/><path d="M9 4V3h6v1M9 11l2 2 4-4M9 17h6"/>',
  bell: '<path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9z"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M4 12h16"/>',
  wand: '<path d="M4 20L16 8M14 6l2-2 4 4-2 2"/><path d="M6 4v2M5 5h2M19 14v2M18 15h2M10 3v1"/>',
  printer: '<path d="M7 9V3h10v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
  mask: '<path d="M3 7c3-1.5 15-1.5 18 0 0 6-3 10-9 10S3 13 3 7z"/><circle cx="8.5" cy="10" r="1.3"/><circle cx="15.5" cy="10" r="1.3"/>',
  brain: '<path d="M9 4a3 3 0 0 0-3 3v.5A3 3 0 0 0 4 10.5a3 3 0 0 0 1 2.3V14a3 3 0 0 0 3 3h1v3M15 4a3 3 0 0 1 3 3v.5a3 3 0 0 1 2 3 3 3 0 0 1-1 2.3V14a3 3 0 0 1-3 3h-1v3M9 4a3 3 0 0 1 3 1 3 3 0 0 1 3-1M12 5v12"/>',
  scale: '<path d="M12 3v18M7 21h10M5 7h14M5 7l-3 6a3 3 0 0 0 6 0zM19 7l-3 6a3 3 0 0 0 6 0z"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  palette: '<circle cx="12" cy="12" r="9"/><circle cx="8" cy="10" r="1.2"/><circle cx="12" cy="7.5" r="1.2"/><circle cx="16" cy="10" r="1.2"/><path d="M12 21a3 3 0 0 1 0-6h2"/>',
  expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  shrink: '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
  pointer: '<path d="M5 3l14 7-6 2-2 6z"/>',
  marker: '<path d="M14 4l6 6-9 9H5v-6z"/><path d="M4 21h16" opacity=".5"/>',
  eraser: '<path d="M16 4l5 5-10 10H6l-3-3z"/><path d="M11 19h10"/>',
  undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
  pause: '<path d="M9 5v14M15 5v14"/>',
  play: '<path d="M7 5l12 7-12 7z"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 18v1a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1"/>',
  up: '<path d="M6 15l6-6 6 6"/>',
  down: '<path d="M6 9l6 6 6-6"/>',
  // drawn for the setup (explainer cards, what PenPal brings) – same 24-grid, round strokes, no fill
  pen: '<path d="M15 4l5 5-9.5 9.5H6v-4.5z"/><path d="M13 6l5 5"/><path d="M3 21c2-1.4 4-1.4 6 0s4 1.4 6 0"/>',
  pages: '<rect x="3" y="7" width="11" height="14" rx="1.5"/><path d="M7 7V4.5A1.5 1.5 0 0 1 8.5 3h11A1.5 1.5 0 0 1 21 4.5v11a1.5 1.5 0 0 1-1.5 1.5H14"/><path d="M6 11h5M6 14h5M6 17h3"/>',
  checklist: '<path d="M3.5 6l1.6 1.6L8 4.8M3.5 12l1.6 1.6L8 10.8M3.5 18l1.6 1.6L8 16.8"/><path d="M11 6.5h9.5M11 12.5h9.5M11 18.5h6"/>',
  speech: '<path d="M4 4.5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1v-10a1 1 0 0 1 1-1z"/><path d="M7 9h10M7 12h6"/>',
  talk: '<circle cx="9" cy="8" r="4"/><path d="M2.5 21c.5-4 3.2-6 6.5-6s6 2 6.5 6"/><path d="M17 5.5a4 4 0 0 1 0 5M19.5 3a7.5 7.5 0 0 1 0 10"/>',
  chart: '<path d="M3.5 20.5h17"/><path d="M6.5 20.5v-6M10.5 20.5v-11M14.5 20.5v-8M18.5 20.5V5"/>',
  target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12h.01"/>',
  package: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9M8 5.2l8 4.6"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3L21 21"/>',
  camera: '<path d="M4 7.5h3L8.5 5h7L17 7.5h3a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8.5a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
  loop: '<path d="M12 12c-2-2.7-3.6-4-5.5-4a4 4 0 0 0 0 8c1.9 0 3.5-1.3 5.5-4zm0 0c2 2.7 3.6 4 5.5 4a4 4 0 0 0 0-8c-1.9 0-3.5 1.3-5.5 4z"/>',
  bolt: '<path d="M13 2.5L5 13.5h6.5L10.5 21.5l8-11H12z"/>',
  smile: '<circle cx="12" cy="12" r="9"/><path d="M8.3 14.2c1.9 2.3 5.5 2.3 7.4 0"/><path d="M9 9.5h.01M15 9.5h.01"/>',
  teacher: '<rect x="9.5" y="3" width="11.5" height="9" rx="1"/><path d="M12 9l2-2 1.8 1.4L18.5 6"/><circle cx="5.5" cy="8.5" r="2.3"/><path d="M2 21v-4a3.5 3.5 0 0 1 7 0v4M8.3 13.6l3.2-1.6"/>',
  mail: '<rect x="3" y="5.5" width="18" height="13" rx="1.5"/><path d="M3.5 6.5l8.5 6.5 8.5-6.5"/>',
  clock: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M10 2.5h4M12 2.5V5"/>',
};
function icon(name, cls = "ico") {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("class", cls);
  s.innerHTML = ICONS[name] || "";
  return s;
}
// the symbol of an explainer card or value: a drawn icon by name (older texts: the character itself)
function sym(e, cls = "ico") { return ICONS[e] ? icon(e, cls) : document.createTextNode(e || ""); }
// (!) next to a field: hover or focus shows explanation + example
function hint(key) {
  return h("span", { class: "hint", tabindex: 0, "data-tip": key, "aria-label": t(key).split("|")[0] }, "?");  // "!" means a warning everywhere else
}
function fmtDate(iso) {  // "2026-11-06" → "06.11.2026" (de) / "06/11/2026" (en)
  return /^\d{4}-\d\d-\d\d/.test(iso || "") ? iso.slice(0, 10).split("-").reverse().join(S.lang === "de" ? "." : "/") : (iso || "");
}
// Dates always as TT.MM.JJJJ (DD/MM/YYYY in English) – the browser's own date field follows the computer's
// language (an English Windows shows mm/dd/yyyy). Only digits can be typed; the dots are set automatically.
// .iso() gives "2027-07-12", "" when empty; onchange gets the same once the date is complete and valid.
function dateField(iso, onchange) {
  const sep = S.lang === "de" ? "." : "/";
  const inp = h("input", { type: "text", inputmode: "numeric", maxlength: 10, style: "width:140px",
    placeholder: S.lang === "de" ? "TT.MM.JJJJ" : "DD/MM/YYYY", value: iso ? iso.split("-").reverse().join(sep) : "" });
  const parse = () => {
    const d = inp.value.replace(/\D/g, "");
    if (!d) return "";
    if (d.length !== 8) return null;
    const [dd, mm, yy] = [d.slice(0, 2), d.slice(2, 4), d.slice(4)];
    const dt = new Date(+yy, +mm - 1, +dd);
    return dt.getDate() === +dd && dt.getMonth() === +mm - 1 ? `${yy}-${mm}-${dd}` : null;  // 31.02. is not a date
  };
  const show = d => [d.slice(0, 2), d.slice(2, 4), d.slice(4)].filter(Boolean).join(sep);
  inp.addEventListener("paste", e => {  // "2026-11-06" or "6.11.2026" pasted → shown as 06.11.2026
    const txt = (e.clipboardData?.getData("text") || "").trim();
    const m = txt.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/) || txt.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/);
    if (!m) return;
    e.preventDefault();
    const [dd, mm, yy] = m[1].length === 4 ? [m[3], m[2], m[1]] : [m[1], m[2], m[3]];
    inp.value = show(dd.padStart(2, "0") + mm.padStart(2, "0") + yy);
    inp.dispatchEvent(new Event("input"));
  });
  inp.addEventListener("input", () => {
    const d = inp.value.replace(/\D/g, "").slice(0, 8);
    // only tidy up while typing at the end – editing in the middle keeps the caret where it is
    if (inp.selectionStart === inp.value.length) inp.value = show(d);
    const v = parse();
    inp.classList.toggle("bad", v === null && d.length === 8);
    if (v !== null) onchange?.(v);
  });
  inp.iso = () => parse() || "";
  inp.valid = () => { const ok = parse() !== null; inp.classList.toggle("bad", !ok); return ok; };  // empty counts as valid
  return inp;
}
// A menu as in Office/macOS: "…" opens a short list; secondary actions live here instead of crowding the page.
// items: {label, icon?, on, checked?, danger?, hint?} – checked: true/false shows a tick (a switch inside a menu)
function menu(label, items, { iconOnly = false } = {}) {
  const wrap = h("div", { class: "menu" });
  const close = () => { wrap.classList.remove("open"); document.removeEventListener("mousedown", outside, true); };
  const outside = e => { if (!wrap.contains(e.target)) close(); };
  const btnEl = h("button", { class: "btn sm" + (iconOnly ? " iconbtn" : ""), title: label, "aria-haspopup": "menu",
    onclick: () => { const o = !wrap.classList.contains("open"); wrap.classList.toggle("open", o); if (o) document.addEventListener("mousedown", outside, true); } },
    icon("more"), iconOnly ? null : label);
  const list = h("div", { class: "menulist", role: "menu" }, items.filter(Boolean).map(it => h("button", {
    class: "menuitem" + (it.danger ? " danger" : ""), role: it.checked == null ? "menuitem" : "menuitemcheckbox", disabled: it.disabled,
    onclick: () => { close(); it.on(); } },
    h("span", { class: "mi-ico" }, it.checked != null ? (it.checked ? icon("check") : null) : it.icon ? icon(it.icon) : null),
    h("span", { class: "grow" }, it.label), it.hint ? h("span", { class: "small muted" }, it.hint) : null)));
  wrap.addEventListener("keydown", e => { if (e.key === "Escape" && wrap.classList.contains("open")) { e.stopPropagation(); close(); } });
  wrap.append(btnEl, list);
  return wrap;
}
function F(text, key, control, extra = "") {
  return h("label", { class: "f " + extra }, h("span", { class: "lt" }, text, key ? hint(key) : null), control);
}
function setupTooltips() {
  const tip = h("div", { class: "tip", role: "tooltip" });
  document.body.append(tip);
  const show = el => {
    const [expl, ex] = t(el.dataset.tip, el.dataset.tipArgs ? JSON.parse(el.dataset.tipArgs) : undefined).split("|");
    tip.replaceChildren(...[h("div", {}, expl), ex ? h("span", { class: "ex" }, h("b", {}, t("ex") + ": "), ex) : null].filter(Boolean));
    tip.classList.add("show");
    const r = el.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight;
    let x = Math.min(Math.max(8, r.left + r.width / 2 - tw / 2), innerWidth - tw - 8);
    let y = r.bottom + 8;
    if (y + th > innerHeight - 8) y = r.top - th - 8;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  };
  const hide = () => tip.classList.remove("show");
  document.addEventListener("mouseover", e => { const el = e.target.closest?.("[data-tip]"); el ? show(el) : hide(); });
  document.addEventListener("focusin", e => { const el = e.target.closest?.("[data-tip]"); if (el) show(el); });
  document.addEventListener("focusout", hide);
  document.addEventListener("scroll", hide, true);
}
const COLORS = ["#3B6FE0", "#14A0A0", "#2E9E5B", "#84A31A", "#D99A00", "#E06A1F", "#D64545", "#D14C8F", "#7C5CD6", "#64748B"];
function classColor(c) {
  if (c?.color) return c.color;
  const i = Math.max(0, S.classes.findIndex(x => x.id === c?.id));
  return COLORS[i % COLORS.length];
}
function cdot(c) { return h("span", { class: "cdot", style: `background:${classColor(c)}` }); }
// Names and pseudonyms as small "badges": real name = rounded tag with initials, pseudonym = dashed tag
const TAG_TONES = ["#5B6BD6", "#1E8C9E", "#3B8C5A", "#A77A1C", "#C4643E", "#B0477F", "#7558C9", "#5A6577"];
function ptag(label, opts = {}) {
  const text = String(label || "?");
  const pseudo = /^(S-|#)\d+$/.test(text) || text.includes("▇");
  if (pseudo) return h("span", { class: "ptag pseudo" + (opts.big ? " big" : ""), title: opts.title || null }, icon("mask", "ico"), text);
  const parts = text.split(/\s+/).filter(Boolean);
  const ini = ((parts[0] || "?")[0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
  let hsh = 0; for (const ch of text) hsh = (hsh * 31 + ch.charCodeAt(0)) >>> 0;
  return h("span", { class: "ptag" + (opts.big ? " big" : ""), title: opts.title || null },
    h("span", { class: "pav", style: `background:${TAG_TONES[hsh % TAG_TONES.length]}` }, ini), text);
}
function btn(label, opts = {}) {
  return h("button", { class: "btn " + (opts.cls || ""), id: opts.id, onclick: opts.on, disabled: opts.disabled, title: opts.title },
    opts.icon ? icon(opts.icon) : null, label);
}
function toast(msg, ms = 2600) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), ms);
}
// a number or grade label in the spelling of the language (#78): point in English, comma in German – the same rule
// as grading.num_text in the core; text that is no number stays as it is
function numText(v) {
  if (v == null || v === "") return "–";
  const s = String(v);
  if (!/^-?\d+([.,]\d+)?$/.test(s.trim())) return s;
  return S.lang === "de" ? s.replace(".", ",") : s.replace(",", ".");
}
function fmtBytes(b) {
  if (!b) return "0 MB";
  const gb = b / 1024 ** 3;
  return gb >= 1 ? `${gb.toFixed(1).replace(".", S.lang === "de" ? "," : ".")} GB` : `${Math.round(b / 1024 ** 2)} MB`;
}
function fmtDur(s) {
  s = Math.max(0, Math.round(s || 0));
  if (s < 60) return S.lang === "de" ? `${s} Sek.` : `${s} sec`;
  const m = Math.round(s / 60);
  if (m < 60) return S.lang === "de" ? `${m} Min.` : `${m} min`;
  const hh = Math.floor(m / 60), mm = m % 60;
  return S.lang === "de" ? `${hh} Std. ${mm} Min.` : `${hh} h ${mm} min`;
}
function debounce(fn, ms) { let tm; return (...a) => { clearTimeout(tm); tm = setTimeout(() => fn(...a), ms); }; }
// For patches: changes made within the wait are combined, not dropped (✓ in A1, then ✗ in A2 → both are saved)
function mergeDeep(a, b) {
  if (!a || typeof a !== "object" || Array.isArray(a) || !b || typeof b !== "object" || Array.isArray(b)) return b;
  const out = { ...a };
  for (const [k, v] of Object.entries(b)) out[k] = mergeDeep(a[k], v);
  return out;
}
// Every save that waits for a pause in typing or drawing goes through here: it carries what it was typed for (pupil, page,
// assignment) and is sent before anything goes elsewhere, checks, undoes, closes or fetches (flushSaves, afterSaves).
// show(p) writes the waiting changes into what the window holds: a redraw meanwhile shows them, not the state before.
// fn(p, answered) calls answered() before it takes over PenPal's answer: from there on the answer holds the change.
const PENDING = new Set(), SENDING = new Map();
let SAVED = 0;  // answers taken over so far (freshAssignment)
function debouncePatch(fn, ms, show = null) {
  let tm, acc = null, last = null;
  const run = () => {
    clearTimeout(tm); PENDING.delete(run);
    if (!acc) return last || Promise.resolve();
    const x = acc, before = last;
    acc = null;
    const p = (async () => {
      try { if (before) await before.catch(() => {}); return await fn(x, () => { SAVED++; SENDING.set(p, null); }); }  // one after the other
      catch (e) { saveFailed(e); throw e; }
      finally { SENDING.delete(p); if (last === p) last = null; }
    })();
    SENDING.set(last = p, show && (() => show(x)));
    return p;
  };
  run.show = () => { if (acc && show) show(acc); };
  return p => { acc = mergeDeep(acc, p); run.show(); clearTimeout(tm); PENDING.add(run); tm = setTimeout(run, ms); };
}
// told here, once, however the save was started: whoever waits for it only learns that it failed
const TOLD = new WeakSet();
function saveFailed(e) {
  if (e instanceof Object) TOLD.add(e);
  console.error(e);
  const msg = String(e?.message || e);
  if (msg.includes("locked")) return pinDialog();
  if (e?.name === "KeyMissing" || msg.includes("KeyMissing")) return keyMissing();  // #240
  tell(saveProblem(e), {}, 9000);
}
// an edit with an unclear ▇▇▇ has its own way out (#241); for the rest it matters most that it is not saved
function saveProblem(e) { return errorKey(e) === "err_mask_unmatched" ? "err_mask_unmatched" : "err_not_saved"; }
async function flushSaves() {  // also waits for saves already on their way – never call it from inside a save
  let failed = null;  // the others are still saved
  const done = p => p.catch(e => { failed = e; });
  while (PENDING.size || SENDING.size) { for (const run of [...PENDING]) await done(run()); await Promise.all([...SENDING.keys()].map(done)); }
  if (failed) throw failed;
}
// for what goes ahead even if a save failed (the teacher has been told): locking, going elsewhere, bringing the view up to date
const triedSaves = () => flushSaves().catch(() => {});
// The assignment as it is now: fetched again if a change was saved while it was on its way
async function freshAssignment(id) {
  for (;;) {
    await triedSaves();
    const n = SAVED, a = await api().get_assignment(id);
    if (n === SAVED) return a;
  }
}
// api() for actions that rest on what was typed, or answer with it: everything waiting is saved first
const AFTER_SAVES = new Proxy({}, { get: (_, name) => async (...args) => { await flushSaves(); return api()[name](...args); } }), afterSaves = () => AFTER_SAVES;
// Checking a text and confirming an assessment are for the pupil on the screen: what is drawn there is noted
// (nowShown), and onScreen() says no to what the teacher cannot have seen – the second half of a double click falls on
// the next pupil, a finished job may have brought an assessment that is not drawn yet.
const SHOWN = { key: "", at: 0 };
function shownKey() {
  const a = S.a, tab = tabOf(), sid = S.sel[a.id], sub = a.submissions[sid];
  return [a.id, tab, !!S.focus, sid, ...(tab === "assess" ? [!!sub?.assessment, needsFirst(a, sub)] : [])].join("|");
}
function nowShown() { const key = shownKey(); if (key !== SHOWN.key) Object.assign(SHOWN, { key, at: Date.now() }); }
function onScreen() {
  if (SHOWN.key !== shownKey()) { rerenderCheck(!!S.focus); return false; }
  return Date.now() - SHOWN.at >= 400;
}
// a double click runs it only once (a second class, a second rule …)
function once(fn) {
  let busy = false;
  return async (...args) => { if (busy) return; busy = true; try { return await fn(...args); } finally { busy = false; } };
}

// ================================================================ modal & lightbox
// One dialog slot – but a dialog that only asks for something (PIN) is stacked on top of the open one,
// so the form underneath (with everything typed in) comes back afterwards.
const modalStack = [];
function modal(build, cls = "", { stack = false } = {}) {
  const m = $("#modal"), open = $("#modalBg").classList.contains("open");
  if (stack && open) modalStack.push({ kids: [...m.childNodes], cls: m.className, view: m.dataset.view });
  else modalStack.length = 0;
  const kids = [].concat(build()).flat(Infinity).filter(x => x != null && x !== false);
  // the same dialog drawn again (a switch or choice inside it): it stays where it was – scroll, sections, focus
  const title = kids.find(k => k?.tagName === "H2")?.textContent || "";
  const key = `${cls}|${title}`, again = open && !stack && m.dataset.view === key;
  const place = again ? placeOf(m) : null, focus = again ? focusOf(m) : null;
  m.className = "modal " + cls;
  m.replaceChildren(h("button", { class: "btn iconbtn x", onclick: closeModal, "aria-label": t("close") }, icon("x")), ...kids);
  m.dataset.view = key;
  $("#modalBg").classList.add("open");
  if (again) { restorePlace(m, place, true); restoreFocus(m, focus); requestAnimationFrame(() => restorePlace(m, place, true)); return; }
  m.scrollTop = 0;
  const first = m.querySelector("input, textarea, select");
  if (first) setTimeout(() => first.focus({ preventScroll: true }), 30);
}
function closeModal() {
  const prev = modalStack.pop();
  if (prev) { const m = $("#modal"); m.className = prev.cls; m.replaceChildren(...prev.kids); m.dataset.view = prev.view || ""; return; }
  $("#modalBg").classList.remove("open");
}
// Deleting a class or an assignment is final (no bin – pupils' data is not kept longer than the teacher wants).
// So the question is asked with everything that would be lost, and the delete button only works after a tick.
// a question before an action, in PenPal's own dialog instead of the browser's grey one (#138): "Abbrechen" first
// and focused (Enter never confirms by accident); danger = something is removed – the button says so in red;
// Esc or a click beside it is "no" – the caller never waits for ever
const modalCancels = [];
function cancelModal() {
  const cancel = modalCancels.pop();
  if (cancel) cancel(); else closeModal();
}
function ask(text, danger = false, okLabel = null, otherLabel = null) {  // → true, false or "other" (a second way to go on)
  return new Promise(done => {
    let settled = false;
    const end = ok => { if (settled) return; settled = true; const i = modalCancels.indexOf(no); if (i >= 0) modalCancels.splice(i, 1); closeModal(); done(ok); };
    const no = () => end(false);
    const cancel = btn(t("cancel"), { cls: danger ? "primary" : "", on: no });
    modal(() => [h("p", { style: "margin-top:0;white-space:pre-line" }, text),
      h("div", { class: "row end", style: "margin-top:var(--sp-3);gap:var(--sp-2)" }, cancel,
        otherLabel ? btn(otherLabel, { on: () => end("other") }) : null,
        btn(okLabel || t(danger ? "delete" : "ask_go"), { cls: danger ? "danger strong" : "primary", icon: danger ? "trash" : "check", on: () => end(true) }))],
      "", { stack: true });
    modalCancels.push(no);
    $("#modal .x").onclick = no;
    cancel.focus();
  });
}
function confirmDelete(kind, name, lost, classId = null) {
  return new Promise(done => {
    let settled = false;
    const end = ok => { if (settled) return; settled = true; const i = modalCancels.indexOf(no); if (i >= 0) modalCancels.splice(i, 1); closeModal(); done(ok); };
    const no = () => end(false);
    modalCancels.push(no);
    const tick = h("input", { type: "checkbox" });
    const del = btn(t("del_final"), { cls: "danger strong", icon: "trash", on: () => end(true) });
    del.disabled = true;
    tick.onchange = () => { del.disabled = !tick.checked; };
    modal(() => [h("h2", { class: "lt" }, icon("alert"), t("del_title_" + kind, { n: name })),
      h("div", { class: "note danger" }, icon("alert"), h("div", {}, h("b", {}, t("del_never")), h("div", {}, t("del_no_bin")))),
      h("p", { style: "margin-bottom:var(--sp-1)" }, t("del_lost")),
      h("ul", { style: "margin-top:0" }, lost.filter(Boolean).map(x => h("li", {}, x)),
        h("li", {}, t(S.state.settings.output_dir ? "del_lost_out_kept" : "del_lost_out"))),
      kind === "assignment" ? h("p", { class: "small muted" }, t("del_states_stay")) : null,
      classId ? h("div", { class: "note", style: "align-items:center" }, icon("download"), h("span", { style: "flex:1" }, t("del_backup_first")),
        btn(t("dp_backup"), { cls: "sm", icon: "download", on: () => { end(false); backupClass(classId); } })) : null,
      h("label", { class: "check", style: "margin-top:var(--sp-3)" }, tick, h("span", {}, t("del_understood"))),
      h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("del_keep"), { cls: "primary", on: () => end(false) }), del)],
      "", { stack: true });
    $("#modal .x").onclick = () => end(false);
  });
}
const classLost = c => { const as = c.assignments || [], sum = k => as.reduce((n, a) => n + (a.progress?.[k] || 0), 0);
  return [as.length ? t("del_l_assignments", { n: as.length }) : null, t("del_l_pupils", { n: c.students.length }), sum("photos") ? t("del_l_work", { n: sum("photos") }) : null,
    sum("assessed") ? t("del_l_assessed", { n: sum("assessed"), c: sum("confirmed") }) : null, (c.curricula || []).length ? t("del_l_curricula", { n: c.curricula.length }) : null, t("del_l_states")]; };
async function lightbox(aid, pid, pids = null) {  // pids: all pages of a typed document, one under the other
  const lb = $("#lightbox");
  const list = pids?.length ? pids : [pid];
  const imgs = list.map(() => h("img", { alt: "" }));
  lb.replaceChildren(list.length > 1 ? h("div", { class: "lbdoc" }, imgs) : imgs[0]);
  lb.classList.add("open");
  await Promise.all(list.map(async (x, i) => { imgs[i].src = await coverNames(await api().page_image(aid, x, 2000), x); }));
}

// ================================================================ theme & language
const THEMES = ["system", "light", "dark"];
// accent palette – deliberately different hues from the class colours (similar tones are fine)
const ACCENTS = [["indigo", "#4F5BD5"], ["ocean", "#0B7A8F"], ["forest", "#2F7D4E"], ["amber", "#B7791F"],
                 ["coral", "#D9603B"], ["berry", "#B83280"], ["violet", "#6B46C1"], ["slate", "#475569"]];
// Compact (default): only what is needed. Explanation mode: the guiding texts and explanation boxes as well.
// The button "Explanations" opens a short menu: explanation texts on/off and the tutorial on/off.
function applyExplain() {
  const on = !!S.state.settings.explain_mode, tour = !!S.state.settings.tutorial_mode;
  document.body.classList.toggle("compact", !on);
  const b = $("#explainBtn");
  b.replaceChildren(icon("help"), h("span", {}, t(on || tour ? "ex_btn_on" : "ex_btn")));
  b.classList.toggle("on", on || tour);
  b.title = t("ex_menu_tip");
  $("#helpList").replaceChildren(...[
    ["ex_item", on, async () => {
      S.state.settings = await api().set_setting("explain_mode", !on); applyExplain(); toast(t(!on ? "ex_on" : "ex_off"), 2500); }],
    ["tu_item", tour, () => setTutorial(!tour)],
  ].map(([k, checked, act]) => h("button", { class: "menuitem", role: "menuitemcheckbox", "aria-checked": String(checked),
    onclick: () => { helpMenu(false); act(); } },
    h("span", { class: "mi-ico" }, checked ? icon("check") : null),
    h("span", { class: "grow" }, h("div", {}, t(k)), h("div", { class: "small muted" }, t(k + "_sub"))))));
}
function helpMenu(open) {
  const w = $("#helpWrap");
  w.classList.toggle("open", open);
  document.removeEventListener("mousedown", helpOutside, true);
  if (open) document.addEventListener("mousedown", helpOutside, true);
}
function helpOutside(e) { if (!$("#helpWrap").contains(e.target)) helpMenu(false); }
async function setTutorial(on) {
  S.state.settings = await api().set_setting("tutorial_mode", on);
  applyExplain();
  TOUR.key = null;
  tourUpdate();
  if (!on) toast(t("tu_off"), 3000);
  else if (!document.querySelector("#tourBubble")) toast(t("tu_on"), 4000);
}
// Design variants: PenPal's own look, or the look of Windows (Fluent) / macOS – "auto" follows the computer
const VARIANT_ACCENT = { penpal: "#2F6BFF", windows: "#0F6CBD", mac: "#007AFF" };
function variantOf() {
  const v = S.state.settings.variant || "auto";
  return v !== "auto" ? v : { windows: "windows", mac: "mac" }[S.state.os] || "penpal";
}
// Size of everything (text, buttons, pictures) for different screens: 80–150 %; Ctrl + / Ctrl − / Ctrl 0 as in a browser
const ZOOMS = [80, 90, 100, 110, 125, 150];
function applyZoom() {
  const z = +(S.state?.settings?.ui_zoom || 100);
  document.documentElement.style.zoom = z === 100 ? "" : String(z / 100);
}
async function setZoom(z) {
  z = Math.min(150, Math.max(80, Math.round(z)));
  S.state.settings = await api().set_setting("ui_zoom", z);
  applyZoom();
  toast(t("zoom_now", { z }), 1200);
}
document.addEventListener("keydown", e => {
  if (!(e.ctrlKey || e.metaKey) || !S.state) return;
  const cur = +(S.state.settings.ui_zoom || 100), i = ZOOMS.indexOf(cur);
  if (e.key === "+" || e.key === "=") { e.preventDefault(); setZoom(ZOOMS[Math.min(ZOOMS.length - 1, (i < 0 ? 2 : i) + 1)]); }
  else if (e.key === "-") { e.preventDefault(); setZoom(ZOOMS[Math.max(0, (i < 0 ? 2 : i) - 1)]); }
  else if (e.key === "0") { e.preventDefault(); setZoom(100); }
});
function applyTheme() {
  applyZoom();
  const th = S.state.settings.theme || "system";
  const v = variantOf();
  document.documentElement.dataset.theme = th;
  document.documentElement.dataset.style = S.state.settings.style || "mono";
  document.documentElement.dataset.variant = v;
  document.documentElement.style.setProperty("--accent-base", S.state.settings.accent || VARIANT_ACCENT[v]);
  $("#themeBtn").replaceChildren(icon(th === "light" ? "sun" : th === "dark" ? "moon" : "monitor"));
  $("#themeBtn").title = t("set_theme") + ": " + t("th_" + th);
}
async function setTheme(th) {
  S.state.settings = await api().set_setting("theme", th);
  applyTheme();
}
function applyStatic() {  // everything around the view that speaks: at the start and when the language is switched
  document.documentElement.lang = S.lang;
  $$("[data-t]").forEach(el => (el.textContent = t(el.dataset.t)));
  $("#aboutBtn").replaceChildren(icon("info"));
  bellShow();
  $("#keysBtn").replaceChildren(icon("keys"));
  $("#keysBtn").title = t("keys_title") + " (?)";
  $("#newClassBtn").replaceChildren(icon("plus"));
  $("#aboutBtn").title = t("about");
  $("#localPill").title = t("pv_title");
  $("#actStop").textContent = t("act_stop");
  $("#actStop").title = t("act_stop_tip");
  $("#actPause").replaceChildren(icon("pause"), " ", t("act_pause"));
  $("#actPause").title = t("act_pause_tip");
  $("#libBtn").replaceChildren(icon("folder"), h("span", { class: "grow" }, t("set_library")));
  $("#sideArrow").replaceChildren(icon("right", "ico side-chev"), h("span", { class: "grow" }, t("side_close_short")));
  $("#sidePin").replaceChildren(icon("pin"));
  sideApply(S.side || sideStart());
  sideTitles();
  $("#settingsNav").replaceChildren(icon("gear"), h("span", { class: "grow" }, t("settings")));  // bottom left, like most programs
  $("#tfBtn").replaceChildren(icon("clipboard"), h("span", { class: "grow" }, t("tf_nav")), h("span", { class: "meta", id: "tfCount" }));
  $("#learnBtn").replaceChildren(icon("brain"), h("span", { class: "grow" }, t("ln_nav")), h("span", { class: "meta", id: "learnBadge" }));
  $("#homeNav").replaceChildren(icon("home"), h("span", { class: "grow" }, t("hm_nav")));
  $("#quickBtn").replaceChildren(icon("plus"));
  $("#quickBtn").title = t("ph_add");
  for (const [id, key] of [["#quickBtn", "ph_add"], ["#newClassBtn", "new_class"], ["#keysBtn", "keys_title"], ["#aboutBtn", "about"]]) $(id).setAttribute("aria-label", t(key));
  applyExplain();
  updateTraceBtn();
  privacyShow();
  MOD.last ? aiSwitchShow(MOD.last) : aiSwitchRefresh();  // at the start it is asked for: never a button without a word
  drawLoad();
  queueBox(S.queue);
  pausedBox(S.paused);
  renderTrace();
  if ($("#chatPanel")?.classList.contains("open")) renderChat();
  const sel = $("#langSel");
  sel.replaceChildren(...Object.entries(window.I18N).map(([k, v]) => h("option", { value: k, selected: k === S.lang }, v._name)));
}
async function setLang(l) {
  S.lang = l;
  S.state.settings = await api().set_setting("language", l);
  applyStatic();
  applyTheme();
  if (S.wizard) renderWizard(); else { renderSidebar(); renderView(); }
}

// ================================================================ private / public mode
S.priv = { private: true, has_pin: false };
// names hidden (code names). Shown to the teacher as "Privat" – green, closed lock; names visible = "Öffentlich",
// red, open lock (needs the PIN). Internally still called public/private (settings, API).
function isPublic() { return S.priv.has_pin && !S.priv.private; }
function privacyShow() {
  const b = $("#privBtn");
  // closed lock = private (everything visible & traceable), open lock = public (pseudonyms only)
  const mins = Math.max(1, Math.ceil((S.priv.seconds_left || 0) / 60));
  b.replaceChildren(...[icon(isPublic() ? "lock" : "unlock"), h("span", {}, isPublic() ? t("pv_public") : t("pv_private")),
    S.priv.has_pin && !isPublic() ? h("span", { class: "pv-left" }, t("pv_left", { m: mins })) : null].filter(Boolean));
  b.classList.toggle("private", S.priv.has_pin && !isPublic());
  // window-wide indicator: a thin band along the top edge (amber = private, green = public)
  document.documentElement.dataset.priv = !S.priv.has_pin ? "none" : isPublic() ? "public" : "private";
  b.title = !S.priv.has_pin ? t("pv_no_pin") : isPublic() ? t("pv_public_tip") : t("pv_private_tip", { m: Math.ceil((S.priv.seconds_left || 0) / 60) });
}
async function refreshPrivacy(rerender = true) {
  const was = isPublic();
  S.priv = await api().privacy_state();
  privacyShow();
  const switched = was !== isPublic();
  if (switched) { renderTrace(); forgetNamesShown(); }
  if (rerender && switched && !S.wizard) { CV.imgs.clear(); S.thumbs.clear(); S.classes = await api().list_classes(); renderSidebar(); renderView(); }
}
// names stay visible as long as the teacher does something – what the window does by itself does not count (#242)
let activeAt = 0;
function teacherActive(e, now = Date.now()) {
  if (!e.isTrusted || !S.priv.has_pin || isPublic() || now - activeAt < 10000) return;
  activeAt = now;
  api().teacher_active().catch(console.error);
}
async function togglePrivacy() {
  if (!S.priv.has_pin) return pinSetup();
  if (isPublic()) return pinDialog();
  await triedSaves(); await api().lock(); await refreshPrivacy(); toast(t("pv_locked"));
}
function pinDialog(then = null) {
  const pin = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", maxlength: 8, class: "pin", placeholder: "••••" });
  const msg = h("div", { class: "small", style: "min-height:20px;margin-top:var(--sp-2)" });
  const go = async () => {
    const r = await api().unlock(pin.value);
    if (r.ok) { closeModal(); await refreshPrivacy(); toast(t("pv_unlocked", { m: S.priv.minutes })); if (then) then(); return; }
    pin.value = ""; msg.replaceChildren(icon("alert"), " ", r.wait ? t("pv_wait", { s: r.wait }) : t("pin_wrong"));
  };
  pin.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  modal(() => [h("h2", { class: "lt" }, icon("unlock"), t("pv_unlock_title")), h("p", { class: "muted small" }, t("pv_unlock_lead")),
    pin, msg, h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), btn(t("pv_unlock"), { cls: "primary", icon: "lock", on: go }))], "", { stack: true });
}
function pinSetup(change = false) {
  const old = h("input", { type: "password", inputmode: "numeric", maxlength: 8, class: "pin", placeholder: t("pin_old") });
  const a = h("input", { type: "password", inputmode: "numeric", maxlength: 8, class: "pin", placeholder: t("pin_new") });
  const b = h("input", { type: "password", inputmode: "numeric", maxlength: 8, class: "pin", placeholder: t("pin_repeat") });
  const msg = h("div", { class: "small", style: "min-height:20px" });
  modal(() => [h("h2", { class: "lt" }, icon("lock"), change ? t("pin_change") : t("pin_set_title")), h("p", { class: "muted small" }, t("pin_lead")),
    h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("info"), t("pin_disk")),
    h("div", { class: "stack" }, change ? old : null, a, b), msg,
    h("div", { class: "row between", style: "margin-top:var(--sp-3)" },
      change ? btn(t("pin_remove"), { cls: "ghost danger", on: async () => { const r = await api().remove_pin(old.value); if (r.ok) { closeModal(); refreshPrivacy(); toast(t("pin_removed")); } else msg.replaceChildren(icon("alert"), " ", r.wait ? t("pv_wait", { s: r.wait }) : t("pin_wrong")); } }) : h("span"),
      h("div", { class: "row" }, btn(t("cancel"), { on: closeModal }), btn(t("save"), { cls: "primary", on: async () => {
        if (a.value !== b.value) return msg.replaceChildren(icon("alert"), " ", t("pin_mismatch"));
        const r = await api().set_pin(a.value, old.value);
        if (!r.ok) return msg.replaceChildren(icon("alert"), " ", r.wait ? t("pv_wait", { s: r.wait }) : t(r.key));
        closeModal(); await refreshPrivacy(); toast(t("pin_saved"));
      } })))]);
}
// run something that needs private mode – asks for the PIN first if necessary
function needPrivate(fn) { return (...args) => (isPublic() ? pinDialog(() => fn(...args)) : fn(...args)); }

// ================================================================ start
window.addEventListener("pywebviewready", init);
// The status bar: details can be folded away (one line stays), or the bar sits small in the sidebar under
// "Settings" – both remembered on this computer
// small in the side bar only beside a pinned side bar (#91); 'make small' pins a narrow one for it (#153)
const statusDocked = (side, dock) => !!(dock && side?.pinned);
function statusDockClick(side, dock) {
  if (statusDocked(side, dock)) return { side, dock: false };   // back to full width, the side bar stays pinned
  return { side: side?.pinned ? side : sidePin(true), dock: true };
}
function statusLayout() {
  const get = k => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };
  const set = (k, on) => { try { localStorage.setItem(k, on ? "1" : ""); } catch {} };
  const fold = get("pp_actFold"), dock = statusDocked(S.side, get("pp_actDock"));
  document.body.classList.toggle("actfold", fold);
  document.body.classList.toggle("actdock", dock);
  const f = $("#actFold"), d = $("#actDock");
  f.replaceChildren(icon(fold ? "up" : "down")); f.title = t(fold ? "st_unfold" : "st_fold"); f.setAttribute("aria-label", f.title);
  d.replaceChildren(icon(dock ? "expand" : "shrink")); d.title = t(dock ? "st_undock" : "st_dock"); d.setAttribute("aria-label", d.title);
  f.onclick = () => { set("pp_actFold", !fold); statusLayout(); };
  d.onclick = () => {
    const r = statusDockClick(S.side, get("pp_actDock"));
    set("pp_actDock", r.dock);
    if (r.side !== S.side) sideApply(r.side);
    statusLayout();
  };
  if (window.pywebview?.api) syncLive();
}
// Feedback from testers: a note in a few seconds (where it happened is filled in), all notes in one report to mail
function whereNow() {
  const v = S.view, a = S.a;
  if (v.type === "assignment" && a) return `${a.class?.name || ""} · ${a.title} · ${t("tab_" + (S.tab[a.id] || "setup"))}`;
  if (v.type === "class") return S.classes.find(c => c.id === v.id)?.name || "";
  return v.type === "learned" ? t("ln_nav") : v.type === "home" ? t("hm_nav") : v.type;
}
async function testFeedback() {
  const draft = { kind: "bug", severity: 2, where: whereNow(), text: "", image: null, image_ok: false };
  const draw = async () => {
    const rows = await api().tf_notes();
    const c = $("#tfCount"); if (c) c.textContent = rows.length || "";
    const seg = (key, opts) => h("div", { class: "seg" }, opts.map(([v, lab]) => h("button", { class: draft[key] === v ? "on" : "",
      onclick: () => { draft[key] = v; draw(); } }, lab)));
    const text = h("textarea", { rows: 4, placeholder: t("tf_text_ph"), oninput: e => { draft.text = e.target.value; } }, draft.text);
    const where = h("input", { type: "text", value: draft.where, oninput: e => { draft.where = e.target.value; } });
    modal(() => [
      h("h2", { class: "lt" }, icon("clipboard"), t("tf_title"), hint("h_tf")),
      h("p", { class: "small muted" }, t("tf_lead")),
      F(t("tf_kind"), null, seg("kind", [["ui", t("tf_k_ui")], ["ux", t("tf_k_ux")], ["bug", t("tf_k_bug")], ["other", t("tf_k_other")]])),
      F(t("tf_where"), null, where),
      F(t("tf_text"), null, text),
      F(t("tf_sev"), null, seg("severity", [[1, t("tf_s1")], [2, t("tf_s2")], [3, t("tf_s3")]])),
      h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:wrap" },
        h("div", { class: "row", style: "gap:var(--sp-2)" }, btn(t("tf_image"), { cls: "sm ghost", icon: "image", on: async () => { draft.image = await api().tf_pick_image(); draw(); } }),
          draft.image ? h("span", { class: "small muted" }, draft.image.split(/[\\/]/).pop()) : h("span", { class: "small muted" }, t("tf_image_hint")),
          draft.image ? h("label", { class: "row small" }, h("input", { type: "checkbox", checked: !!draft.image_ok,
            onchange: e => { draft.image_ok = e.target.checked; } }), t("tf_image_ok")) : null),
        btn(t("tf_save"), { cls: "primary", icon: "check", on: async () => {
          if (!draft.text.trim()) { text.focus(); return; }
          await api().tf_add(draft); toast(t("tf_saved"), 2500);
          Object.assign(draft, { text: "", image: null, image_ok: false }); draw(); } })),
      h("hr", { class: "hr" }),
      h("div", { class: "row between" }, h("h3", {}, t("tf_list", { n: rows.length })),
        h("div", { class: "row", style: "gap:var(--sp-2)" },
          btn(t("tf_report"), { cls: "sm", icon: "file", disabled: !rows.length, on: async () => { const p = await api().tf_report(); toast(t("tf_report_done", { f: p.split(/[\\/]/).pop() }), 8000); } }),
          // #17: the mail program opens with the address – the tester attaches the report and sends it
          btn(t("tf_mail"), { cls: "sm primary", icon: "upload", disabled: !rows.length, on: async () => { const r = await api().tf_mail(); toast(t(r.opened ? "tf_mail_done" : "tf_mail_manual", r), 15000); } }))),
      rows.length ? h("div", { class: "stack small" }, rows.slice().reverse().map(r => h("div", { class: "row", style: "gap:var(--sp-2);align-items:flex-start" },
        h("span", { class: "badge" }, t("tf_k_" + r.kind)), h("span", { class: "muted" }, "●".repeat(r.severity)),
        h("div", { class: "grow" }, h("div", {}, r.text), h("div", { class: "muted" }, `${r.where} · ${r.at}`)),
        h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { await api().tf_delete(r.id); draw(); } }, icon("trash")))))
        : h("p", { class: "small muted" }, t("tf_none"))], "wide");
  };
  draw();
}
async function init() {
  S.state = await api().get_state();
  S.lang = S.state.settings.language || "en";
  S.ref = await api().reference();
  S.syl = await api().syllabus_options();
  applyStatic();
  applyTheme();
  $("#langSel").onchange = e => setLang(e.target.value);
  $("#themeBtn").onclick = () => setTheme(THEMES[(THEMES.indexOf(S.state.settings.theme || "system") + 1) % 3]);
  $("#explainBtn").onclick = () => helpMenu(!$("#helpWrap").classList.contains("open"));
  $("#helpWrap").addEventListener("keydown", e => { if (e.key === "Escape" && $("#helpWrap").classList.contains("open")) { e.stopPropagation(); helpMenu(false); } });
  tourStart();
  $("#aboutBtn").onclick = showAbout;
  $("#keysBtn").onclick = showKeys;
  $("#bellBtn").onclick = showNotices;
  bellRefresh();
  $("#settingsNav").onclick = showSettings;
  $("#tfBtn").onclick = () => testFeedback();
  document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "f") { e.preventDefault(); testFeedback(); } });
  api().tf_notes().then(n => { const c = $("#tfCount"); if (c) c.textContent = n.length || ""; });
  $("#localPill").onclick = showPrivacy;
  $("#privBtn").onclick = togglePrivacy;
  await refreshPrivacy(false);
  setInterval(() => refreshPrivacy(), 15000);
  for (const what of ["keydown", "pointerdown", "wheel"]) window.addEventListener(what, teacherActive, { capture: true, passive: true });
  loadMeter();
  window.addEventListener("unhandledrejection", e => {  // an action that failed and was not handled where it started
    const r = e.reason;
    e.preventDefault();
    if (String(r?.message || r).includes("locked")) return pinDialog();
    if (r?.name === "KeyMissing" || String(r?.message || r).includes("KeyMissing")) return keyMissing();  // #240: nothing is saved without the key
    if (r instanceof Object && TOLD.has(r)) return;
    const key = errorKey(r);
    if (key === "err_file_busy" || key === "err_unexpected") console.error(r);
    tell(key, {}, key === "err_file_busy" || key === "err_unexpected" ? 7000 : 12000);
  });
  $("#newClassBtn").onclick = () => classForm();
  $("#sideArrow").onclick = () => sideApply(S.side.open ? sideClosed() : { open: true, pinned: false },
    S.side.open && S.side.pinned);  // closing a pinned bar also unpins it
  $("#sidePin").onclick = () => sideApply(sidePin(!S.side.pinned));
  // not pinned, the open bar lies over the content: a click beside it, or the keyboard leaving it, slides it back in
  // (Escape: in the key handler below, after the layers above it). A click in a dialog or photo on top does not.
  document.addEventListener("pointerdown", e => {
    if (sideFloating() && !e.target.closest("#sidebar, .modal-bg, .lightbox")) sideApply(sideClosed());
  });
  $("#sidebar").addEventListener("focusout", e => {
    if (sideFloating() && e.relatedTarget && !$("#sidebar").contains(e.relatedTarget)) sideApply(sideClosed());
  });
  $("#homeNav").onclick = () => go({ type: "home" });
  $(".brand").style.cursor = "pointer";
  $(".brand").onclick = () => { if (!S.wizard) go({ type: "home" }); };
  $("#libBtn").onclick = () => api().open_library();
  $("#learnBtn").onclick = () => go({ type: "learned" });
  $("#quickBtn").onclick = () => { go({ type: "inbox" }); quickAdd(); };
  $("#actStop").onclick = () => api().cancel_task();
  aiSwitchSetup();
  $("#actPause").onclick = async () => { $("#actPause").disabled = true; if (!(await api().pause_task())) toast(t("act_pause_no"), 4000); };
  pausedBox(S.state.paused || []);
  if (S.state.paused_problem) tell(S.state.paused_problem, {}, 12000);  // #31
  settingsNote(S.state);
  queueBox(S.state.queue || []);
  $("#actTrace").onclick = () => $("#tracePanel")?.classList.contains("open") ? closeTrace() : openTrace();
  statusLayout();
  $("#actMsg").onclick = openTrace;
  $("#modalBg").addEventListener("click", e => { if (e.target.id === "modalBg") cancelModal(); });
  // the mouse leaves the window, perhaps to close it: what was typed last is saved at once
  document.documentElement.addEventListener("mouseleave", triedSaves);
  $("#lightbox").onclick = () => $("#lightbox").classList.remove("open");
  document.addEventListener("keydown", e => {  // undo / redo: page by page while checking texts, otherwise steps
    if (!(e.ctrlKey || e.metaKey) || ["TEXTAREA", "INPUT"].includes(document.activeElement?.tagName)) return;  // fields: their own undo
    if (S.doc || $("#modalBg").classList.contains("open")) return;
    if (!$(".checkview")) {
      if (S.view.type !== "assignment" || !S.a) return;
      const k = e.key.toLowerCase();
      if (k === "z" && !e.shiftKey) { e.preventDefault(); undoStep(true); }
      else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); undoStep(false); }
      return;
    }
    const k = e.key.toLowerCase();
    if (k === "z" && !e.shiftKey) { e.preventDefault(); histStep(true); }
    else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); histStep(false); }
  });
  document.addEventListener("keydown", e => {  // a key held down is one press – not one for each pupil that comes up
    if (e.repeat && e.key === "Enter" && (e.ctrlKey || e.metaKey || e.target.closest?.("button"))) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.addEventListener("keydown", e => {  // Ctrl+Enter = the main button of what is on screen (when not typing)
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.defaultPrevented && !["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement?.tagName)) {
      if (S.doc || $("#modalBg").classList.contains("open") || $("#lightbox").classList.contains("open")) return;
      const b = $(S.focus ? "#focusNext" : "#stepNext"); if (b) { e.preventDefault(); b.click(); }
    }
  });
  document.addEventListener("keydown", e => {
    const typing = ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement?.tagName);
    if (e.key === "?" && !typing && !$("#modalBg").classList.contains("open")) { e.preventDefault(); showKeys(); return; }
    // next / previous pupil while assessing (the texts tab has its own Ctrl+← / Ctrl+→)
    if ((e.ctrlKey || e.metaKey) && ["ArrowDown", "ArrowUp"].includes(e.key) && !typing && S.view.type === "assignment" && S.a?.id === S.view.id
        && !S.doc && !$("#modalBg").classList.contains("open") && !$(".menu.open") && tabOf() === "assess") {
      const studs = assessStudents(), i = studs.findIndex(x => x.id === S.sel[S.a.id]);
      const n = studs[i + (e.key === "ArrowDown" ? 1 : -1)];
      if (n) { e.preventDefault(); S.sel[S.a.id] = n.id; renderAssignment(); }
      return;
    }
    if (e.key === "Escape") {
      if ($("#modalBg").classList.contains("open") || $("#lightbox").classList.contains("open")) { cancelModal(); $("#lightbox").classList.remove("open"); }
      else if (S.doc) closeDoc();
      else if (S.focus) closeFocus();
      else if ($("#tracePanel")?.classList.contains("open")) closeTrace();
      else if ($("#chatPanel")?.classList.contains("open")) closeChat();
      else if (sideFloating()) sideApply(sideClosed());  // the open side bar over the content: last (#91)
    }
  });
  // stop the window from navigating to dropped files; Python receives the real paths
  ["dragover", "drop"].forEach(ev => document.addEventListener(ev, e => e.preventDefault()));
  document.addEventListener("dragover", fileDragOver);
  // dropped files go to Python through an empty helper element: pywebview copies the whole event – for a drop on the
  // page that is the whole page with every element (seconds on a long "Task & criteria" page, the window froze);
  // a fresh event on the helper only carries the file names
  document.addEventListener("drop", async e => {
    const sink = $("#dropSink");
    if (!sink || e.target === sink) return;
    if (dragKind(e) === "page") {  // a page thumbnail dropped on a pupil: assign it
      const act = dropAction(e.target, "page"), pid = e.dataTransfer.getData(PAGE_MIME);
      endFileDrag();
      if (act && pid && S.a) { S.a = await afterSaves().assign_page(S.a.id, pid, act.zone.dataset.sid); renderAssignment(); }
      return;
    }
    if (!e.dataTransfer?.files?.length) return;
    const act = dropAction(e.target);
    endFileDrag();
    if (!act) return;
    S.dropKind = act.kind;  // where it was dropped decides what the files become (onDropped)
    S.dropSid = act.zone?.dataset.sid || null;
    if (act.kind === "pupil") {  // seen at once at the pupil: a turning page while the files come in
      pupilBusy(S.dropSid, "drop");
      clearTimeout(S.dropWatch);  // nothing came through: the row says so (red, short shake) instead of nothing
      S.dropWatch = setTimeout(() => { if (S.busyPupils[S.dropSid] === "drop") dropFailed(S.dropSid); }, 6000);
    }
    sink.dispatchEvent(new DragEvent("drop", { dataTransfer: e.dataTransfer }));
  });

  setupTooltips();
  if (!S.state.settings.setup_done) startWizard();
  else {
    await openApp();
    lostNote(S.state.lost_jobs, true);  // what the last closing had to drop
    if (S.state.os === "linux" && !S.state.lost_jobs?.length) api().ollama_update_check().then(ollamaUpdateNote).catch(() => {});
    api().daily_snapshot();  // safety net: one saved state per day
    // The AI model is NOT loaded at start (≈ 19 GB of memory for nothing): the first job loads it, or the teacher
    // with the switch at the top. Once loaded it stays ready while it is used – after the idle minutes set in the
    // settings it leaves the memory again (keep_ai_warm only renews a model that is loaded, it never loads one).
    const beat = async () => { try { await api().keep_ai_warm(); aiSwitchShow(await api().modules()); } catch {} };
    setInterval(beat, 60 * 1000);
    setTimeout(beat, 4000);
  }
}

// ================================================================ the modules: button at the top + panel
// The button says in one word how the AI stands (ready · loading · working · paused · off); a click opens every part
// that can work – AI engine, each model, Handschrift-Turbo, Grafikkarten-Lernpaket, text recognition – with what it
// does right now and a switch. Switching off what a running job needs asks first.
const MOD = { last: null, timer: null };
function aiSwitchShow(st) {  // st: the result of api().modules()
  const box = $("#aiSwitch");
  if (!box || !st) return;
  MOD.last = st;
  box.classList.toggle("hidden", !S.state?.settings?.model);
  const models = st.rows.filter(r => r.id.startsWith("model:"));
  let state = st.paused ? "paused" : models.some(r => r.loading) ? "loading" : models.some(r => r.doing) ? "working"
    : models.length && models.some(r => r.on) ? "on" : "off";
  // a job has just started the AI engine (status line "KI wird gestartet…"): loading, until a model is on or the job
  // ends – never "KI aus" beside "KI wird gestartet" (#138)
  if (state === "off" && MOD.starting && Date.now() - MOD.starting < 180000) state = "loading";
  if (state !== "off" && state !== "loading") MOD.starting = null;
  // what else works besides the AI model – learning is AI too, so "off" alone would not be the whole truth
  const other = st.rows.filter(r => ["turbo", "party"].includes(r.id) && r.doing).map(r =>
    t(r.id === "turbo" ? (r.doing.kind === "turbo_train" ? "ai_sw_turbo_learns" : "ai_sw_turbo_reads")
      : (r.doing.kind === "second" ? "ai_sw_party_reads" : "ai_sw_party_learns")));
  // the light: green = an AI model is on · yellow = the model is off, but something else works · red = nothing runs
  const light = ["loading", "working", "on"].includes(state) ? "green" : other.length ? "yellow" : "red";
  box.dataset.state = state;
  box.dataset.light = light;
  $("#aiSwitchLab").textContent = [t("ai_sw_" + state), ...other].join(" · ");
  box.title = t("md_open") + " – " + t("ai_sw_light_" + light);
  if (state === "loading" && !MOD.fast) {  // loading at the start: look again soon, not only in a minute
    MOD.fast = setTimeout(async () => { MOD.fast = null; aiSwitchShow(await api().modules()); }, 3000);
  }
}
// the button follows every job start and end and every model change at once (not only the minute heartbeat)
const aiSwitchRefresh = debounce(async () => {
  try { aiSwitchShow(await api().modules()); renderModules(); } catch {}
}, 400);
function aiSwitchSetup() {
  const box = $("#aiSwitch");
  if (box) box.onclick = () => showModules();
}
function moduleDoing(d) {
  if (!d) return "";
  if (d.kind === "turbo_train") return t("md_turbo_train");
  const what = d.name && window.I18N[S.lang]["jn_" + d.name] ? t("jn_" + d.name) : t("job_" + d.kind) || d.kind;
  return [what, d.who, d.count ? t("md_count", { n: d.count }) : null].filter(Boolean).join(" · ");
}
function moduleRow(r, rows) {
  const k = r.id.startsWith("model:") ? "model" : r.id;
  const name = k === "model" ? `${t("md_model")} · ${r.name}` : k === "party" ? t("gp_name", { g: r.gpu }) : k === "ocr" ? t("md_ocr") : k === "engine" ? t("md_engine", { engine: r.label || "Ollama" }) : t("md_" + k);
  const roles = k === "model" ? h("div", { class: "small muted" }, t("md_roles", { r: r.roles.map(x => t("md_role_" + x)).join(" · ") })) : null;
  const status = r.loading ? t("md_loading") : k === "ocr" ? (r.engine ? t("md_ocr_" + r.engine) : t("md_ocr_none"))
    : !r.can && k === "engine" ? t("md_service") : !r.can && k === "model" ? t("md_need_engine") : !r.can && k === "party" ? t("md_party_small")
    : t(`md_${k}_${r.on ? "on" : "off"}`);
  // the engine runs whatever a model does – its own line only says so when no model line shows it
  const doing = k === "engine" && rows.some(x => x.id.startsWith("model:") && x.doing) ? "" : moduleDoing(r.doing);
  const on = !!(r.on || r.loading);  // the same lights as the button at the top
  return h("div", { class: "modrow" + (r.doing ? " busy" : "") },
    h("span", { class: "swdot", "data-light": on ? "green" : "red", "data-busy": r.doing || r.loading ? "1" : null, "aria-hidden": "true" }),
    h("div", { style: "flex:1;min-width:0" }, h("b", {}, name), roles,
      h("div", { class: "small muted" }, status),
      doing ? h("div", { class: "small modnow" }, r.loading ? null : h("span", { class: "spin sm" }), " ", t("md_now", { w: doing })) : null),
    r.can ? toggle("", null, !!(r.on || r.loading), on => moduleSet(r.id, on)) : null);
}
async function moduleSet(id, on, force = false) {
  const res = await api().module_set(id, on, force);
  if (res.ask) {
    const a = res.ask;
    modal(() => [h("h2", {}, t("md_ask_title")),
      h("p", {}, t("md_ask", { w: moduleDoing(a.job) })),
      h("p", { class: "small muted" }, t(a.pausable ? "md_ask_pause" : "md_ask_stop")),
      h("div", { class: "row end", style: "gap:var(--sp-2)" },
        btn(t("md_ask_keep"), { on: () => { closeModal(); renderModules(); } }),
        btn(t(a.pausable ? "md_ask_do_pause" : "md_ask_do_stop"), { cls: "primary", on: async () => { closeModal(); await moduleSet(id, on, true); } }))],
      "", { stack: true });
    return;
  }
  if (res.modules) { aiSwitchShow(res.modules); renderModules(); }
}
function renderModules() {
  const m = $("#modal");
  if (!m.classList.contains("modules") || !$("#modalBg").classList.contains("open") || !MOD.last) return;
  const rows = MOD.last.rows, place = placeOf(m), focus = focusOf(m);
  m.replaceChildren(h("button", { class: "btn iconbtn x", onclick: closeModal, "aria-label": t("close") }, icon("x")),
    h("h2", {}, t("md_title")), h("p", { class: "small muted" }, t("md_sub")),
    MOD.last.paused ? h("p", { class: "small" }, icon("info"), " ", t("md_paused")) : null,
    h("div", { class: "stack", style: "gap:var(--sp-2)" }, rows.map(r => moduleRow(r, rows))),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("tr_open"), { cls: "sm", icon: "eye", title: t("tr_title"), on: () => { closeModal(); openTrace(); } })));
  restorePlace(m, place, true);
  restoreFocus(m, focus);
}
async function showModules() {
  aiSwitchShow(await api().modules());
  modal(() => [], "modules");
  renderModules();
  clearInterval(MOD.timer);
  MOD.timer = setInterval(async () => {
    if (!$("#modal").classList.contains("modules") || !$("#modalBg").classList.contains("open")) { clearInterval(MOD.timer); return; }
    if (document.activeElement?.closest?.(".modrow")) return;  // not while a switch is being used
    aiSwitchShow(await api().modules()); renderModules();
  }, 2000);
}
// ================================================================ the bell: notices to look up (#191)
// What the teacher must know – lost, refused, kept, changed, failed, finished by the AI – for this session and the two
// before. tell() shows a message and keeps it there; toast() alone is for short confirmations ("saved").
const BELL = { unread: 0 };
function tell(key, p = {}, ms = 6000, { aid = null, tab = "" } = {}) {
  toast(t(key, p), ms);
  note(key, p, { aid, tab });
}
// what the teacher reads when an action failed and was not handled where it started
function errorKey(r) {
  if (r?.says) return r.says;  // where it failed it was clear what to tell
  const msg = String(r?.message || r), is = name => r?.name === name || msg.includes(name);
  if (is("InboxUnreadable")) return "err_inbox_unreadable";  // #31
  if (is("MaskUnmatched")) return "err_mask_unmatched";      // #241
  // never a button that silently does nothing: a file still open in Word, a read-only folder … say so
  return r?.name === "PermissionError" || /Errno (13|30)|being used by another process/.test(msg) ? "err_file_busy" : "err_unexpected";
}
function note(key, p = {}, { aid = null, tab = "" } = {}) { api().add_notice(key, p, aid, tab).catch(console.error); }
function bellShow() {
  const b = $("#bellBtn");
  if (!b) return;
  b.replaceChildren(...[icon("bell"), BELL.unread ? h("span", { class: "belldot", "aria-hidden": "true" }) : null].filter(Boolean));
  b.title = BELL.unread ? t("bell_new", { n: BELL.unread }) : t("bell_title");
  b.setAttribute("aria-label", b.title);
}
const bellRefresh = debounce(async () => { try { BELL.unread = (await api().notices()).unread; bellShow(); } catch (e) { console.error(e); } }, 400);
function noticeRow(n) {
  const who = n.who ? ` (${n.who})` : "";
  const text = (n.job ? `${jobName({ fn: n.job, kind: n.job })}: ` : "") + logText(n) + who;
  const where = [n.class, n.title].filter(Boolean).join(" · ");
  const inner = [h("span", { class: "small muted" }, new Date(n.at * 1000).toLocaleTimeString(S.lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" })),
    icon(n.warn ? "alert" : "check"),
    h("span", { style: "flex:1;min-width:0" }, text, where ? h("div", { class: "small muted" }, where) : null)];
  const cls = "ailogrow" + (n.new ? " new" : "");
  return n.aid ? h("button", { class: cls, title: t("bell_go"), onclick: () => { closeModal(); if (n.tab) S.tab[n.aid] = n.tab; go({ type: "assignment", id: n.aid }); } }, inner, icon("right"))
    : h("div", { class: cls + " plain" }, inner);
}
async function showNotices() {
  const st = await api().notices();
  const day = s => fmtDate(new Date(s.start * 1000 - new Date().getTimezoneOffset() * 60000).toISOString());
  const at = s => new Date(s.start * 1000).toLocaleTimeString(S.lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
  modal(() => [h("h2", { class: "lt" }, icon("bell"), t("bell_title")), h("p", { class: "small muted ex" }, t("bell_lead")),
    st.unreadable ? h("div", { class: "note warn" }, icon("alert"), h("span", {}, t("bell_unreadable"))) : null,
    h("div", { class: "bellbox" }, st.sessions.map(s => h("div", {},
      h("h4", {}, s.current ? t("bell_now", { t: at(s) }) : t("bell_before", { d: day(s), t: at(s) })),
      s.items.length ? h("div", { class: "ailog" }, s.items.map(noticeRow)) : h("p", { class: "small muted" }, t("bell_none"))))),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("log_save"), { cls: "sm", icon: "download", on: saveLogDialog }))], "wide");
  await api().notices_seen();
  BELL.unread = 0; bellShow();
}
function saveLogDialog() {
  const full = h("input", { type: "checkbox" });
  modal(() => [h("h2", { class: "lt" }, icon("download"), t("log_save")), h("p", {}, t("log_lead")),
    h("label", { class: "check" }, full, h("span", {}, t("log_full"))), h("p", { class: "small muted" }, t("log_full_sub")),
    h("div", { class: "row end", style: "margin-top:var(--sp-3);gap:var(--sp-2)" }, btn(t("cancel"), { on: closeModal }),
      btn(t("log_go"), { cls: "primary", icon: "download", on: async () => {
        const texts = Object.fromEntries(Object.entries(window.I18N[S.lang]).filter(([, v]) => typeof v === "string"));
        const f = await api().save_log(full.checked, texts);
        closeModal(); toast(t("log_done", { f: f.split(/[\\/]/).pop() }), 8000);
      } }))], "", { stack: true });
}
// ================================================================ events from Python
window.PenPal = {
  onDragNames(names) { S.dragNames = names; },  // files coming into the window (Linux) – shown at the pointer
  onEvents(list) { for (const ev of list) { try { handleEvent(ev); } catch (e) { console.error(e); } } },
  async onDropped(items) {
    const kind = S.dropKind;  // set by the drop: the zone (or page) the files were dropped on – see dropAction
    S.dropKind = null;
    if (!kind || S.wizard) return;
    const docs = items.documents, scans = [...items.photos, ...(items.pdfs || [])];
    const files = [...docs, ...items.photos];  // documents of the task: Word, text, PDF and photographed sheets
    const left = (items.left || []).join(", ");  // what can be no pupil's work: said here if nothing else came (#235)
    if (kind === "photos") {  // PDFs count as scans of pupils' work here (whole class sets from the copier)
      if (scans.length || items.typed?.length || left) await quickAddPaths(items.dropped); else toast(t("dz_nothing"), 4000);
    } else if (kind === "work" || kind === "pupil") {  // Word/text files and typed PDFs are typed pupils' work
      const work = scans.length || items.typed?.length ? items.dropped : [];  // as dropped: the import names what it leaves out
      // dropped on a pupil: the pages are that pupil's at once
      const sid = kind === "pupil" ? S.dropSid : null;
      clearTimeout(S.dropWatch);
      if (work.length && !sid && S.a?.id === S.view.id) uploadDialog(work);  // several files: assign them right away
      else if (work.length) {
        let job;
        try { job = await api().add_photos(S.view.id, work, sid); } catch (e) { if (sid) dropFailed(sid); throw e; }
        if (sid && job) {
          S.pupilJobs[job] = sid; pupilBusy(sid, job);
          if (JOB_ENDS.has(job)) pupilJobEnds({ id: job, state: JOB_ENDS.get(job) });  // over before its number was known here
        } else if (sid) pupilBusy(sid, null);
        setTab("subs");
      } else {
        if (sid) dropFailed(sid);
        if (left) tell("act_import_skipped", { name: left }, 12000, { aid: S.view.id });
        if (left && docs.length) toast(t("act_import_skipped", { name: left }) + " " + t("drop_docs"), 12000);  // e.g. slides
        else if (!left) toast(t("dz_nothing"), 4000);
      }
    } else if (!files.length) toast(t("dz_nothing"), 4000);
    else if (kind === "doc") docKindDialog(files);  // "Task & criteria" outside a section: ask what it is
    else if (kind === "tasks") afterSaves().add_task_sheet(S.a.id, files);
    else if (kind === "scheme") afterSaves().add_material(S.a.id, files);
    else if (kind === "content") { afterSaves().add_content(S.a.id, files); if (files.length > 1) toast(t("multi_queued", { n: files.length }), 4000); }
    else if (kind === "curriculum") curriculumDialog(docs.length ? docs : files);
  },
};
// ================================================================ dropping files: one look everywhere
// Places that take files carry data-drop="<what>" and show dropHint() (or are a .drop box). While files are dragged
// over the window all of them are marked, the one under the pointer stronger, and a label at the pointer says what
// the files will become – or that nothing can be dropped there (the pointer then shows "not allowed" too).
// Pages inside PenPal (thumbnails) can be dragged onto a pupil the same way – same marks, same label.
const PAGE_MIME = "application/x-penpal-page";
function dragKind(e) {  // "page" (a page thumbnail of PenPal), "files" (from outside the window) or null
  const types = [...(e.dataTransfer?.types || [])];
  if (types.includes(PAGE_MIME)) return "page";
  return types.some(x => x === "Files" || x === "text/uri-list") ? "files" : null;
}
const isFileDrag = e => dragKind(e) === "files";
function dropAction(target, kind = "files") {  // → { kind, label, zone } or null; the zone under the pointer first, else the page
  if (S.wizard || $("#modalBg")?.classList.contains("open")) return null;
  const zone = target?.closest?.("[data-drop]");
  if (zone?.dataset.drop === "pupil")
    return { kind: "pupil", zone, label: t(kind === "page" ? "dz_assign" : "dz_pupil", { n: zone.dataset.name }) };
  if (kind === "page") return null;  // a page can only go to a pupil
  if (zone) return { kind: zone.dataset.drop, zone, label: t("dz_" + zone.dataset.drop) };
  const v = S.view.type, page = k => ({ kind: k, zone: null, label: t("dz_" + k) });
  if (!v || v === "home" || v === "inbox" || v === "photos") return page("photos");
  if (v === "assignment") return page(tabOf() === "setup" ? "doc" : "work");
  if (v === "class") return page("curriculum");
  return null;
}
// 'Maybe overlooked?': party (Grafikkarten-Lernpaket) reads the pupil's pages once more on the graphics card; where it
// reads a word differently, a suggestion appears with the others. Without the Lernpaket: greyed, with the reason.
function missedButton(a, sid, pages) {
  const st = S.state, free = !!a.submissions[sid]?.free_text;  // free text: no lines to compare with
  const ready = st.second_reader === "ready" && !free;
  const why = free && st.second_reader === "ready" ? "t_missed_free" : "t_missed_" + (st.second_reader || "none");
  const acc = st.party_accuracy, args = { a: Math.round((acc || 0) * 100) };
  const done = pages.filter(p => p.second_read), n = done.reduce((k, p) => k + (p.second_read.n || 0), 0);
  return h("span", { class: "row", style: "gap:var(--sp-1)" },
    h("button", { class: "btn ghost sm", disabled: !ready, "aria-label": t("t_missed"),
      onclick: async () => { await afterSaves().second_read(a.id, sid); } }, icon("eye"), t("t_missed")),
    ready && done.length === pages.length ? h("span", { class: "small muted" }, t("t_missed_done", { n })) : null,
    h("span", { class: "hint", tabindex: 0, "data-tip": ready && acc ? "t_missed_acc" : why, "data-tip-args": JSON.stringify(args),
      "aria-label": t(ready && acc ? "t_missed_acc" : why, args) }, "?"));
}
// the bin: deleted files and pages, each with whose it was and how long it stays – one click brings it all back
function trashCard(a) {
  const items = (a.trash || []).slice().reverse();
  if (!items.length) return null;
  const days = 30, who = sid => a.class.students.find(s => s.id === sid)?.name;
  return h("details", { class: "card trash" },
    h("summary", { style: "cursor:pointer" }, icon("trash"), h("b", {}, t("bin_title")), h("span", { class: "pcount inline" }, items.length)),
    h("div", { class: "small muted", style: "margin:var(--sp-2) 0" }, t("bin_note", { d: days })),
    h("div", { class: "stack", style: "gap:var(--sp-2)" }, items.map(e => {
      const left = Math.max(1, Math.ceil(days - (Date.now() / 1000 - e.at) / 86400));
      const sids = [...new Set(e.pages.map(p => p.student_id).filter(Boolean))];
      return h("div", { class: "row between trashrow" },
        h("div", { class: "row", style: "gap:var(--sp-2);min-width:0" }, icon(e.pages.some(p => p.typed) ? "file" : "image"),
          h("span", { class: "ell", title: e.name }, e.name || "–"),
          sids.map(sid => who(sid) ? ptag(who(sid)) : null),
          h("span", { class: "small muted" }, t("bin_left", { d: left }))),
        btn(t("bin_restore"), { cls: "sm", icon: "undo", on: async () => { S.a = await afterSaves().restore_trash(a.id, e.id); renderAssignment(); } }));
    })));
}
// a pupil the teacher just dropped files on: a turning page in the row until the pages are there
function pupilBusy(sid, why) {
  if (why) S.busyPupils[sid] = why; else delete S.busyPupils[sid];
  if (S.view.type === "assignment" && tabOf() === "subs") renderAssignment();
}
function dropFailed(sid) {
  S.dropFails.add(sid);  // the row stays marked when the view is drawn again meanwhile
  pupilBusy(sid, null);
  setTimeout(() => { S.dropFails.delete(sid); $(`tr[data-sid="${CSS.escape(sid)}"]`)?.classList.remove("dropfail"); }, 1600);
}
// The job with the files dropped on a pupil is over, in whichever lane it ran. How the last jobs ended is kept: a quick
// one can be over before the window knows that it belongs to this pupil.
const JOB_ENDS = new Map();
function pupilJobEnds(ev) {
  if (!["done", "cancelled", "error", "dropped"].includes(ev.state)) return;
  JOB_ENDS.set(ev.id, ev.state);
  if (JOB_ENDS.size > 50) JOB_ENDS.delete(JOB_ENDS.keys().next().value);
  const sid = S.pupilJobs[ev.id];
  if (!sid) return;
  delete S.pupilJobs[ev.id];
  ev.state === "done" ? pupilBusy(sid, null) : dropFailed(sid);
}
// typed pages of one file belong together (shown as one block, moved together)
const docKey = p => p?.typed ? (p.doc || "name:" + p.original) : null;
const docPages = (a, p) => { const k = docKey(p); return k ? a.pages.filter(x => docKey(x) === k).sort((x, y) => (x.doc_page ?? x.order) - (y.doc_page ?? y.order)) : [p]; };
// a typed file is ONE card: its first page, the file name below, the number of pages at the corner;
// a click opens the whole document, dragging it hands the whole file to another pupil
function docThumb(a, p, pids) {
  const img = thumbImg(p.id);
  img.onclick = () => lightbox(a.id, p.id, pids);
  return img;
}
function pageChips(a, pids, sid) {
  const out = [], seen = new Set();
  for (const pid of pids) {
    const p = a.pages.find(x => x.id === pid) || { id: pid };
    const k = docKey(p);
    if (!k) { out.push(draggablePage(h("div", { class: "pagechip", title: p.original || "" }, thumbImg(pid)), p)); continue; }
    if (seen.has(k)) continue;
    seen.add(k);
    const all = docPages(a, p).map(x => x.id);
    out.push(draggablePage(h("div", { class: "docchip", title: p.original || "" },
      h("div", { class: "pagechip" }, docThumb(a, p, all), all.length > 1 ? h("span", { class: "pcount" }, all.length) : null),
      h("span", { class: "dname" }, icon("file"), h("span", {}, p.original || "")) ), p));
  }
  if (S.busyPupils[sid]) out.push(h("div", { class: "pagechip busy", "aria-busy": "true", title: t("act_queued") }, h("span", { class: "spin" })));
  return out;
}
const dropHint = (key = "dz_hint") => h("div", { class: "drophint" }, icon("upload"), t(key));
let dropTimer = null, dropOver = null;
function endFileDrag() {
  clearTimeout(dropTimer);
  document.body.classList.remove("filedrag", "pagedrag");
  dropOver?.classList.remove("dropover");
  dropOver = null;
  S.dragNames = null;
  $("#dropBadge")?.classList.remove("show");
}
// a page thumbnail that can be dragged onto a pupil (unsorted pages, a pupil's pages)
function draggablePage(el, p) {
  el.setAttribute("draggable", "true");
  el.addEventListener("dragstart", e => {
    e.dataTransfer.setData(PAGE_MIME, p.id);
    e.dataTransfer.effectAllowed = "move";
    S.dragPage = p.id;
    S.dragPageName = p.original || "";
  });
  el.addEventListener("dragend", () => { S.dragPage = null; endFileDrag(); });
  return el;
}
function fileDragOver(e) {  // comes many times a second while dragging – kept cheap
  const kind = dragKind(e);
  if (!kind) return;  // moving things inside the page (sections, rows) has its own look
  e.preventDefault();
  const act = dropAction(e.target, kind);
  e.dataTransfer.dropEffect = act ? (kind === "page" ? "move" : "copy") : "none";
  document.body.classList.add(kind === "page" ? "pagedrag" : "filedrag");
  const zone = act?.zone || null;
  if (zone !== dropOver) { dropOver?.classList.remove("dropover"); zone?.classList.add("dropover"); dropOver = zone; }
  const b = $("#dropBadge");
  // Linux: the names of files come from the window (onDragNames), elsewhere none; a page shows its file's name
  const names = kind === "page" ? [S.dragPageName].filter(Boolean) : S.dragNames || [];
  b.replaceChildren(icon(act ? (kind === "page" ? "arrow" : "upload") : "x"), h("div", {}, h("b", {}, act ? act.label : t(kind === "page" ? "dz_page_none" : "dz_none")),
    names.length ? h("div", { class: "dn" }, names.slice(0, 3).map(n => h("div", { class: "ell" }, n)),
      names.length > 3 ? h("div", {}, t("dz_more", { n: names.length - 3 })) : null) : null));
  b.classList.toggle("no", !act);
  b.classList.add("show");
  const x = Math.min(e.clientX + 18, innerWidth - b.offsetWidth - 8), y = Math.min(e.clientY + 20, innerHeight - b.offsetHeight - 8);
  b.style.transform = `translate(${x}px, ${y}px)`;
  clearTimeout(dropTimer);
  dropTimer = setTimeout(endFileDrag, 250);  // no more dragover: the files left the window or the drag was given up
}

function handleEvent(ev) {
  if (ev.type === "chat") return chatEvent(ev);
  if (ev.type === "setup") return wizardEvent(ev);
  if (ev.type === "task") return taskEvent(ev);
  if (ev.type === "trace") return traceEvent(ev);
  if (ev.type === "ai_model") return aiModelEvent(ev);
  if (ev.type === "ai_failed") { if (ev.why) tell("ai_failed_why", { why: ev.why }, 12000); else tell(ev.key, {}, 12000); return aiSwitchRefresh(); }  // switched on, but it did not start (#249)
  if (ev.type === "paused") { if (ev.problem) tell(ev.problem, {}, 12000); return pausedBox(ev.jobs); }  // #31
  if (ev.type === "notices") return bellRefresh();
  if (ev.type === "lost") return lostNote(ev.jobs);
  if (ev.type === "queue") return queueBox(ev.jobs);
  if (ev.type === "notice") return toast(t(ev.key + "_" + ev.state, { what: jobName({ fn: ev.what, kind: ev.kind }) }), 4000);
}

// ================================================================ the queue: what the AI does now and next, in order
const jobName = j => {
  const known = k => k in (window.I18N[S.lang] || {}) || k in window.I18N.en;
  const n = known("jn_" + j.fn) ? t("jn_" + j.fn) : known("pz_k_" + j.kind) ? t("pz_k_" + j.kind) : j.kind;
  const unit = j.fn === "assess_students" ? "jq_pupils" : ["transcribe_pages", "read_inbox", "import_photos", "quickcheck"].includes(j.fn) ? "jq_pages" : null;
  return unit && j.count ? `${n} (${t(unit, { n: j.count })})` : n;
};
function queueBox(jobs) {
  S.queue = (jobs || []).filter(j => j.lane !== "fast");  // the fast lane has its own line (fastEvent)
  const box = $("#actQueue");
  if (!box) return;
  const waiting = S.queue.filter(j => j.state === "waiting");
  box.classList.toggle("hidden", !waiting.length);
  if (!waiting.length) return box.replaceChildren();
  const open = box.open;
  // waiting jobs can be moved up and down (0 = next); a moved job keeps its place – new jobs line up behind it
  const mv = (j, to, ico, tip, off) => h("button", { class: "btn iconbtn", title: t(tip), "aria-label": t(tip), disabled: off,
    onclick: e => { e.preventDefault(); api().move_job(j.id, to); } }, icon(ico));
  const row = (j, i) => h("li", { class: j.state === "running" ? "run" : "" },
    h("span", { class: "jq-n" }, j.state === "running" ? icon("sparkle") : `${i}.`),
    h("div", { class: "grow" }, h("span", {}, jobName(j)),
      j.who ? h("b", {}, ` · ${isPublic() ? j.who.pseudonym : j.who.name}`) : null,  // whose work – to check what was clicked
      j.context ? h("span", { class: "muted" }, ` · ${j.context}`) : null,
      j.state === "running" ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, t("jq_running")) : null,
      j.background ? h("span", { class: "small muted" }, ` · ${t("jq_ahead")}`) : null,
      j.moved ? h("span", { class: "small muted" }, ` · ${t("jq_moved")}`) : null),
    j.state === "waiting" ? [mv(j, i - 2, "up", "jq_up", i === 1), mv(j, i, "down", "jq_down", i === waiting.length),
      h("button", { class: "btn iconbtn", title: t("jq_remove"), onclick: e => { e.preventDefault(); api().remove_job(j.id); } }, icon("x"))] : null);
  let k = 0;
  const small = S.state.settings.queue_small_first !== false;
  box.replaceChildren(
    h("summary", {}, h("b", {}, t("jq_title", { n: waiting.length })), " ", h("span", { class: "muted" }, t("jq_next", { what: jobName(waiting[0]) }))),
    h("ol", {}, S.queue.map(j => row(j, j.state === "waiting" ? ++k : 0))),
    toggle(t("jq_small_first"), "h_jq_small_first", small, async on => { S.state.settings = await api().set_setting("queue_small_first", on); }),
    h("div", { class: "small muted ex" }, t("jq_hint")));
  box.open = open;
}

// Work that had to be dropped (it cannot be continued after a pause, a switch or PenPal's end): said in a dialog
// that stays until it is read – with what it was, so it can be started again.
function lostNote(jobs, atStart = false) {
  if (!jobs?.length) return;
  note("bell_lost", { jobs: jobs.map(j => jobName(j) + (j.context ? ` · ${j.context}` : "")).join(", ") });
  modal(() => [h("h2", { class: "lt" }, icon("alert"), t("lost_title")),
    h("p", {}, t(atStart ? "lost_lead_start" : "lost_lead")),
    h("ul", {}, jobs.map(j => h("li", {}, jobName(j), j.context ? h("span", { class: "muted" }, ` · ${j.context}`) : null))),
    h("p", { class: "small muted" }, t("lost_again")),
    h("div", { class: "row end" }, btn(t("lost_ok"), { cls: "primary", on: closeModal }))], "", { stack: true });
}

// Linux, Ollama from ollama.com's script: nothing else updates it – offer the update (asked at most once a week)
function ollamaUpdateNote(u) {
  if (!u) return;
  const run = async () => {
    closeModal();
    toast(t("ou_running"), 4000);
    const r = await api().ollama_update();
    if (r.ok) return toast(t("ou_done", { v: r.v || u.latest }), 4000);
    modal(() => [h("h2", { class: "lt" }, icon("alert"), t("ou_failed")),
      h("p", {}, t(r.key)), r.key === "err_linux_manual" || r.key === "err_install" ? h("code", {}, u.command) : null,
      h("div", { class: "row end" }, btn(t("lost_ok"), { cls: "primary", on: closeModal }))], "", { stack: true });
  };
  modal(() => [h("h2", {}, t("ou_title")),
    h("p", {}, t("ou_lead", { cur: u.current, new: u.latest })),
    h("p", { class: "small muted" }, t("ou_why")),
    h("div", { class: "row end" }, btn(t("ou_later"), { on: closeModal }), btn(t("ou_now"), { cls: "primary", on: run }))], "", { stack: true });
}

// ================================================================ paused AI work – kept until the teacher goes on
function pausedBox(jobs) {
  S.paused = jobs || [];
  const box = $("#actPaused");
  if (!box) return;
  box.classList.toggle("hidden", !S.paused.length);
  if (!S.paused.length) return box.replaceChildren();
  $("#activity").classList.remove("hidden");
  if (!S.runKind) $("#activity").classList.add("idle");  // nothing runs: no spinner, no stop button – only the note
  const first = S.paused[0];
  const when = first.at ? new Date(first.at * 1000).toLocaleString(S.lang === "de" ? "de-DE" : "en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "";
  const name = t("pz_k_" + first.kind) || first.kind;
  box.replaceChildren(icon("pause"),
    h("div", { class: "grow" }, h("b", {}, t(first.on_exit ? "pz_title_exit" : "pz_title", { what: name })), " ",
      h("span", { class: "small muted" }, [t("pz_saved"), first.done ? t("pz_done", { n: first.done }) : "",
        S.paused.length > 1 ? t("pz_more", { n: S.paused.length - 1 }) : "", when ? t("pz_when", { t: when }) : ""].filter(Boolean).join(" · "))),
    btn(t("pz_resume"), { cls: "sm primary", icon: "play", on: () => api().resume_tasks() }),
    btn(t("pz_discard"), { cls: "sm ghost", on: async () => { if (await ask(t("pz_discard_q"), true, t("pz_discard"))) api().discard_paused(); } }));
}

// ================================================================ which model works right now – and why
// Shown in the activity bar whenever the AI works. A switch between the reading and the assessing model is said
// out loud, with its reason (both do not fit into the memory at the same time).
const memWord = (accel, mem) => t(accel === "apple" ? "mem_apple" : accel === "gpu" ? "mem_gpu" : "mem_ram", { mem });
function aiModelText(a) {
  if (!a) return "";  // which model works, for what – whether it is loaded shows the switch at the top
  const roles = a.roles || [a.role];
  const key = roles.length > 1 ? "ai_now_all" : roles[0] === "assess" ? "ai_now_assess" : roles[0] === "read_fix" ? "ai_now_read_fix" : roles[0] === "opinion" ? "ai_now_opinion" : "ai_now_read";
  return t(key, { m: a.name });
}
function aiModelEvent(ev) {
  aiSwitchRefresh();
  S.aiActive = ev;
  if (S.state) S.state.ai_active = ev;
  const el = $("#actModel");
  if (el) el.textContent = aiModelText(ev);
  if (ev.swap) {
    const msg = t("ai_swap", { from: ev.swap.from, to: ev.name, mem: memWord(ev.swap.accel, ev.swap.mem) });
    const w = $("#actWhat"); if (w) w.textContent = msg;
    S.lastSwap = { at: Date.now(), msg };
    if ($("#activity")?.classList.contains("hidden")) toast(msg, 9000);  // otherwise the activity bar already says it
  }
}

// ================================================================ the call line in the status bar
// What the AI does at this moment, from the model calls themselves: which model, how many photos, how long already,
// how much it has written (and how fast), whether it is still thinking – and the end of what it is writing.
const AC = { id: null, t0: 0, n: 0, timer: null, model: "", images: 0, out: "", think: "", end: null };
function readableTail(s) {  // answers in a fixed form (JSON): only the words, not the brackets and field names
  return s.replace(/\\n/g, " ").replace(/"[A-Za-z_]+"\s*:/g, " ").replace(/[{}\[\]",]+/g, " ").replace(/\s+/g, " ").trim().slice(-200);
}
function callLine() {
  const el = $("#actCall");
  if (!el) return;
  if (!AC.id) { el.textContent = ""; return; }
  const words = n => Math.round(n / 5);
  const secs = Math.round(((AC.end ? AC.end.at : Date.now()) - AC.t0) / 1000);
  const parts = [AC.images ? t("tr_photos", { n: AC.images }) : null];  // the model is named in the line above
  if (AC.end) parts.push(t("ac_done", { s: secs, w: words(AC.out.length) }));
  else if (!AC.out && AC.think) parts.push(t("ac_thinking", { s: secs, w: words(AC.think.length) }));
  else if (!AC.out) parts.push(t("ac_waiting", { s: secs }));
  else parts.push(t("ac_writing", { s: secs, w: words(AC.out.length), r: secs ? Math.round(words(AC.out.length) / secs * 10) / 10 : "–" }));
  el.textContent = (AC.n > 1 ? t("ac_call_n", { n: AC.n }) + " · " : "") + parts.filter(Boolean).join(" · ");
  // the end of what it writes – unless the step shows the text itself (reading a page: clean, without the form)
  const tail = $("#actTail");
  if (tail) tail.textContent = isPublic() || AC.end || AC.clean ? "" : readableTail(AC.out || AC.think);
}
function callEvent(ev) {
  if (ev.ev === "start") {
    if (!S.runTask) return;  // the assistant's own answers (chat) are not a job of the status bar
    AC.n = AC.id && S.runTask === AC.task ? AC.n + 1 : 1;
    Object.assign(AC, { id: ev.id, task: S.runTask, t0: Date.now(), model: ev.model || "", images: ev.images || 0, out: "", think: "", end: null, clean: false });
    clearInterval(AC.timer);
    AC.timer = setInterval(callLine, 1000);
  } else if (ev.ev === "text" && ev.id === AC.id) {
    AC.out += ev.text || ""; AC.think += ev.think || "";
  } else if (ev.ev === "end" && ev.id === AC.id) {
    if (ev.out != null) AC.out = ev.out;
    AC.end = { at: Date.now() };
    clearInterval(AC.timer);
  } else return;
  callLine();
}
function callLineReset() { clearInterval(AC.timer); AC.id = null; AC.n = 0; callLine(); const tail = $("#actTail"); if (tail) tail.textContent = ""; }
// the answer arrives piece by piece only while someone looks: the live view is open or the status bar unfolded
function syncLive() {
  const on = k => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };
  const fold = on("pp_actFold") || statusDocked(S.side, on("pp_actDock"));
  api().trace_live(!!$("#tracePanel")?.classList.contains("open") || !fold);
}

// ================================================================ "What is the AI doing?" – live view
// Every model call: what PenPal hands over (instructions, text, photos), what the model writes as it writes it,
// and what PenPal notices while checking the answer. Kept in memory only (last 60 entries), never saved.
const TR = { items: [], unseen: 0, open: new Map() };
function traceEvent(ev) {
  callEvent(ev);
  const open = $("#tracePanel")?.classList.contains("open");
  if (ev.ev === "start") {
    TR.items.push({ kind: "call", ...ev, label: $("#actMsg")?.textContent || "", out: "", think: "", t0: Date.now() });
  } else if (ev.ev === "text") {  // only sent while the panel is open
    const c = TR.items.findLast(x => x.id === ev.id);
    if (!c) return;
    const firstThought = !c.think && ev.think;
    c.out += ev.text; c.think += ev.think || "";
    if (!open || isPublic()) return;
    if (firstThought) return renderTrace();  // the thinking section appears
    const box = $("#trList"), near = box && box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    const set = (id, text) => { const el = $(`#${id}-${CSS.escape(ev.id)}`); if (el) el.textContent = text; };
    set("tr-out", c.out.slice(-6000));
    set("tr-think", c.think.slice(-3000));
    set("tr-cnt", t("tr_writing", { n: Math.round(c.out.length / 5) }));
    if (near) box.scrollTop = box.scrollHeight;
    return;
  } else if (ev.ev === "end") {
    const c = TR.items.findLast(x => x.id === ev.id);
    if (c) {
      Object.assign(c, { end: ev, secsWall: Math.round((Date.now() - c.t0) / 100) / 10 });
      if (ev.out != null) { c.out = ev.out; c.think = ev.think || c.think; }
      c.pretty = prettyOut(c.out);  // formatted once, not on every redraw
    }
  } else if (ev.ev === "note") {
    TR.items.push({ kind: "note", key: ev.key, p: ev.p || {}, at: Date.now() });
    if (!open) TR.unseen++;
  }
  if (TR.items.length > 60) TR.items.splice(0, TR.items.length - 60);
  if (open) renderTrace(); else updateTraceBtn();
}
function updateTraceBtn() {
  const b = $("#actTrace");
  if (b) b.replaceChildren(...[icon("eye"), t("tr_open"), TR.unseen ? h("span", { class: "trbadge" }, TR.unseen) : null].filter(Boolean));
}
function openTrace() {
  closeChat();
  let p = $("#tracePanel");
  if (!p) { p = h("aside", { id: "tracePanel", class: "chatpanel tracepanel", "aria-label": t("tr_title") }); document.body.append(p); }
  p.classList.add("open");
  document.body.classList.add("chatopen");
  syncLive();
  TR.unseen = 0; updateTraceBtn();
  renderTrace();
}
function closeTrace() {
  const p = $("#tracePanel");
  if (!p?.classList.contains("open")) return;
  p.classList.remove("open");
  syncLive();
  if (!$("#chatPanel")?.classList.contains("open")) document.body.classList.remove("chatopen");
}
// sections the teacher opened or closed stay that way when the list is redrawn
function trSec(key, dflt, summary, ...body) {
  const open = TR.open.has(key) ? TR.open.get(key) : dflt;
  return h("details", { class: "trsec", open, ontoggle: e => TR.open.set(key, e.target.open) }, h("summary", { class: "small" }, summary), ...body);
}
function prettyOut(s) { try { return JSON.stringify(JSON.parse(s), null, 2); } catch { return s; } }
function traceCall(c, last) {
  const running = !c.end;
  const hidden = isPublic();
  const e = c.end || {};
  const words = Math.round((e.tokens || c.out.length / 4) * .75);
  const badges = [c.model, c.images ? t("tr_photos", { n: c.images }) : null, c.json ? t("tr_json") : null, c.tools ? t("tr_tools") : null,
    c.thinks ? t("tr_thinks_" + c.thinks) : null]
    .filter(Boolean).map(x => h("span", { class: "badge" }, x));
  return h("div", { class: "trcall" + (running ? " running" : "") },
    h("div", { class: "row", style: "gap:var(--sp-2);align-items:flex-start" }, running ? h("span", { class: "spin" }) : icon(e.done ? "check" : "x"),
      h("div", { style: "flex:1;min-width:0" }, h("b", { class: "small" }, c.label || t("tr_call")),
        h("div", { class: "row", style: "gap:var(--sp-1);flex-wrap:wrap;margin-top:var(--sp-1)" }, badges))),
    h("div", { class: "small muted", style: "margin:var(--sp-1) 0 0 var(--sp-5)", id: `tr-cnt-${c.id}` }, running ? t("tr_writing", { n: Math.round(c.out.length / 5) })
      : e.done ? t("tr_stats", { w: words, s: e.secs ?? c.secsWall, tps: e.tps ?? "–", i: e.in_tokens ?? "–" }) : t("tr_stopped", { s: c.secsWall })),
    hidden ? h("div", { class: "small muted", style: "margin:var(--sp-2) 0 0 var(--sp-5)" }, icon("lock"), " ", t("tr_hidden")) : [
      trSec(c.id + "g", false, t("tr_given"),
        c.system ? [h("div", { class: "small muted" }, t("tr_rules")), h("pre", { class: "trpre" }, c.system)] : null,
        h("div", { class: "small muted" }, t("tr_task") + (c.images ? " · " + t("tr_photos", { n: c.images }) : "")), h("pre", { class: "trpre" }, c.prompt + (c.cut ? "\n…" : ""))),
      c.think ? trSec(c.id + "t", false, t("tr_think"), h("pre", { class: "trpre", id: `tr-think-${c.id}` }, c.think.slice(-3000))) : null,
      trSec(c.id + "o", running || last, t(running ? "tr_out_live" : "tr_out"),
        h("pre", { class: "trpre out", id: `tr-out-${c.id}` }, running ? c.out.slice(-6000) : c.pretty ?? c.out))]);
}
function renderTrace() {
  const p = $("#tracePanel");
  if (!p) return;
  const calls = TR.items.filter(x => x.kind === "call");
  const lastCall = calls[calls.length - 1];
  const list = h("div", { class: "chatmsgs", id: "trList" },
    TR.items.length ? TR.items.map(it => it.kind === "note"
      ? h("div", { class: "trnote small" }, icon("info"), h("span", {}, t(it.key, isPublic() ? { q: "…", wrong: "…", right: "…" } : it.p)))
      : traceCall(it, it === lastCall)) : h("div", { class: "chatempty small muted" }, t("tr_empty")));
  p.replaceChildren(
    h("div", { class: "chathead" }, icon("eye"), h("div", { style: "flex:1;min-width:0" }, h("b", {}, t("tr_title")), h("div", { class: "small ell" }, $("#actMsg")?.textContent || t("tr_idle"))),
      h("button", { class: "btn iconbtn", title: t("tr_clear"), onclick: () => { TR.items = []; TR.open.clear(); S.trScroll = null; renderTrace(); } }, icon("trash")),
      h("button", { class: "btn iconbtn", title: t("close"), onclick: closeTrace }, icon("x"))),
    h("div", { class: "chatnote small ex" }, t("tr_note")),
    list);
  // stay where the teacher is reading; follow the newest entry only when already at the end
  const old = S.trScroll;
  list.scrollTop = !old || old.atEnd ? list.scrollHeight : old.top;
  list.addEventListener("scroll", () => { S.trScroll = { top: list.scrollTop, atEnd: list.scrollHeight - list.scrollTop - list.clientHeight < 80 }; });
}

// ================================================================ activity bar
// A step that cannot count (loading the AI, understanding a file) moves with the time it took on this computer before
// (penpal/steptimes.py, #11); the first time it says that the duration is not known yet.
const CLOCKS = new Map();
function stopClock(pb) { clearInterval(CLOCKS.get(pb)); CLOCKS.delete(pb); }
function stepClock(pb, eta, ev) {
  stopClock(pb); eta.dataset.timed = "1";
  if (!ev.usual) { pb.classList.add("indet"); pb.firstChild.style.width = "0"; eta.textContent = t("act_time_unknown"); return; }
  const start = Date.now() - (ev.spent || 0) * 1000;
  const draw = () => {
    const left = ev.usual - (Date.now() - start) / 1000;
    pb.classList.remove("indet");
    pb.firstChild.style.width = `${Math.min(95, Math.round((1 - left / ev.usual) * 100))}%`;  // full only when it is done
    eta.textContent = left > 0 ? t("act_left", { t: fmtDur(Math.max(1, Math.round(left))) }) : t("act_time_over");
  };
  draw(); CLOCKS.set(pb, setInterval(draw, 1000));
}
const liveText = { page: null, text: "", full: "" };
// The fast lane (Apple's text recognition, importing photos) runs NEXT TO the AI: its own small line under the AI's,
// so the two never overwrite each other's progress
function fastEvent(ev) {
  const box = $("#actFast"), msg = $("#actFastMsg"), pb = $("#actFastBar");
  const setBar = (i, n) => { stopClock(pb); pb.classList.toggle("indet", !n); pb.firstChild.style.width = n ? `${Math.round(i / n * 100)}%` : "0"; };
  if (ev.state === "queued" || ev.state === "dropped") return;
  $("#activity").classList.remove("hidden");
  box.classList.remove("hidden");
  clearTimeout(S.fastHide);
  if (ev.state === "running") {
    const st = ev.step, name = isPublic() ? "" : ev.name || "";
    if (st === "import") { msg.textContent = t("fl_import", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "read") { msg.textContent = t(ev.reader === "turbo" ? "fl_turbo_read" : "fl_read", { i: ev.i + 1, n: ev.n, name }); setBar(ev.i, ev.n); }
    else if (st === "turbo_prep") { msg.textContent = t("fl_turbo_prep", { i: ev.i, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "turbo_train") { msg.textContent = t("fl_turbo_train", { n: ev.n }); setBar(0, 0); }
    else if (st === "turbo_done") outcomeKept("fl_turbo_done", { acc: ev.acc }, 8000, ev.aid);
    else if (st === "turbo_few") outcomeKept("fl_turbo_few", { n: ev.n }, 6000, ev.aid);
    else if (st === "turbo_failed") outcomeKept("fl_turbo_failed", {}, 8000, ev.aid);
    else if (st === "sorted") msg.textContent = ev.unsorted ? t("act_sorted_left", { u: ev.unsorted }) : t("act_sorted");
    else if (!st) { msg.textContent = t("fl_start"); setBar(0, 0); }
    if (ev.spent != null) stepClock(pb, $("#actFastEta"), ev); else if (st) $("#actFastEta").textContent = "";
    if (ev.refresh) refreshSoon(true);
    return;
  }
  // the fast lane says what it finished too ("14 files taken over · 14 pages read with Handschrift-Turbo")
  const fsaid = [...new Set((ev.summary || []).filter(x => x.key in window.I18N[S.lang] || x.key in window.I18N.en).map(x => t(x.key, x.p || {})))].join(" · ");
  msg.textContent = ev.state === "error" ? `${t("act_error")} ${t(ev.key)}`
    : ev.state === "cancelled" ? (fsaid ? t("act_until", { what: fsaid }) + " " : "") + t("act_cancelled") : fsaid || t("fl_done");
  setBar(1, 1); $("#actFastEta").textContent = "";
  refreshSoon();
  S.fastHide = setTimeout(() => box.classList.add("hidden"), 6000);
}
function taskEvent(ev) {
  if (["running", "done", "cancelled", "error", "paused"].includes(ev.state) && !ev.step) aiSwitchRefresh();
  pupilJobEnds(ev);
  if (ev.lane === "fast") return fastEvent(ev);
  const bar = $("#activity");
  bar.classList.remove("hidden");
  const msg = $("#actMsg"), eta = $("#actEta"), live = $("#actLive"), pb = $("#actBar"), what = $("#actWhat");
  // in plain words: what the AI (or PenPal) is doing right now – and a patience note if an answer takes long
  // the general explanation of a step sits behind the "?" next to it – the lines below say what happens right now
  const whyEl = $("#actWhy");
  const why = key => {
    if (!key || !window.I18N[S.lang]["why_" + key]) return;
    S.whyKey = key; whyEl.dataset.tip = "why_" + key; whyEl.setAttribute("aria-label", t("why_" + key)); whyEl.classList.remove("hidden");
  };
  if (ev.state === "running") what.textContent = "";
  else { S.whyKey = null; whyEl.classList.add("hidden"); what.textContent = ""; }
  const setBar = (i, n) => { stopClock(pb); pb.classList.toggle("indet", !n); pb.firstChild.style.width = n ? `${Math.round(i / n * 100)}%` : "0"; };

  if (ev.state === "dropped" || (ev.state === "paused" && S.runTask !== ev.id)) return;  // waiting jobs: stopped or set aside
  bar.classList.remove("idle");
  // which job RUNS is tracked by its own id: a job queued meanwhile must not hide the end of the running one
  // (otherwise the interface would think it still runs after a stop and keep its button locked)
  if (ev.state === "running") { S.runKind = ev.kind; S.runTask = ev.id; }
  else if (["done", "cancelled", "error", "paused"].includes(ev.state) && ev.id === S.runTask) { S.runKind = null; S.runTask = null; }
  if (ev.kind === "deviation" && ["cancelled", "error", "paused"].includes(ev.state)) S.comparing.clear();
  if (S.curTask !== ev.id) { S.curTask = ev.id; S.lastOutcome = null; }
  if (ev.state === "queued") { if (!S.runTask) { msg.textContent = t("act_queued"); setBar(0, 0); } return; }  // a running job keeps its line
  if (ev.state === "running") {
    $("#actSpin").classList.remove("hidden");
    $("#actStop").classList.remove("hidden");
    if ("pausable" in ev) { $("#actPause").classList.toggle("hidden", !ev.pausable); $("#actPause").disabled = false; }
    const st = ev.step;
    let text = null;
    if (S.aiActive?.loading && st && !["engine", "loading"].includes(st)) S.aiActive.loading = false;  // loaded by now
    $("#actModel").textContent = aiModelText(S.aiActive);
    why(st);  // steps with a why_* text explain themselves; others keep the last explanation
    if (st === "ready") { text = t("act_ready"); setBar(1, 1); }
    else if (st === "context_fix") { text = t("act_context_fix", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); live.textContent = ev.found ? t("act_found", { n: ev.found, last: "" }) : ""; }
    else if (st === "qc_tasks") text = t("act_qc_tasks");
    else if (st === "deviation") text = t("act_deviation");
    else if (st === "deviation_done") { S.comparing.delete(ev.student); outcome(t("act_deviation_done"), 3000); }
    else if (st === "guidance_done") outcomeKept(ev.chars ? "act_guidance_done" : "act_guidance_empty", {}, 5000, ev.aid);
    else if (st === "encrypt") { text = t(ev.on ? "act_encrypt" : "act_decrypt", { i: ev.i, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "encrypt_done") { if (ev.failed) toast(t("enc_failed", { n: ev.failed, files: ev.files }), 12000); outcomeKept(ev.on ? "enc_done_on" : "enc_done_off", { n: ev.n }, 6000, ev.aid); }
    else if (st === "read_line") text = t("act_read_line", { n: ev.n });
    else if (st === "line_done") outcome(t("act_line_done", { n: ev.n }), 4000);
    else if (st === "reassess") text = t("act_reassess", { n: ev.n });
    else if (st === "figure") text = t("act_figure");
    else if (st === "qc_done") { outcomeKept("act_qc_done", { n: ev.n }, 6000, ev.aid); S.assessView = "sheet"; }
    else if (st === "context_done") outcome(t("act_context_done", { n: ev.n }), 5000);
    else if (st === "recheck") { text = t("act_recheck", { i: ev.i + 1, n: ev.n, name: isPublic() ? "" : ev.name }); setBar(ev.i, ev.n); }
    else if (st === "recheck_done") outcome(t("act_recheck_out", { n: ev.n }), 5000);
    else if (st === "second_read") { text = t("act_second", { i: ev.i + 1, n: ev.n, name: isPublic() ? "" : ev.name }); setBar(ev.i, ev.n); }
    else if (st === "second_done") outcome(t("act_second_out", { n: ev.n }), 6000);
    else if (st === "second_none") outcomeKept("act_second_none", {}, 6000, ev.aid);
    else if (st === "party_prep") { text = t("act_party_prep", { i: ev.i, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "party_train") { text = t("act_party_train", { n: ev.n }); setBar(0, 0); }
    else if (st === "party_done") outcomeKept("act_party_done", { acc: ev.acc }, 8000, ev.aid);
    else if (st === "party_few") outcomeKept("act_party_few", { n: ev.n }, 6000, ev.aid);
    else if (st === "party_failed") outcomeKept("act_party_failed", {}, 8000, ev.aid);
    else if (st === "names") { text = t("act_names", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "names_done") outcomeKept("act_names_done", { n: ev.n }, 5000, ev.aid);
    else if (st === "engine") {  // the switch on top says the same as the status line: loading, not "off" (#138)
      text = t("act_engine"); setBar(0, 0); MOD.starting = Date.now(); if (MOD.last) aiSwitchShow(MOD.last); aiSwitchRefresh();
    }
    else if (st === "move") { text = t("act_move", { what: t("pl_k_" + ev.what), pct: Math.round(100 * ev.done / Math.max(ev.total, 1)) }); setBar(ev.done, ev.total); }
    else if (st === "places_done") { outcomeKept("act_places_done", {}, 5000, ev.aid); S.state = null; api().get_state().then(x => { S.state = x; if (x.key_missing) keyMissing(); }); }
    else if (st === "loading") { text = t("act_loading"); setBar(0, 0); }
    else if (st === "import") { text = t("act_import", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "import_fail") outcomeKept("act_import_fail", { name: ev.name }, 6000, ev.aid);  // names hidden: the core has masked it
    else if (st === "import_skipped") outcomeKept("act_import_skipped", { name: ev.name }, 12000, ev.aid);
    else if (st === "read") {
      text = t(ev.reader === "apple" ? "act_read_apple" : ev.reader === "turbo" ? "act_read_turbo" : "act_read", { i: ev.i + 1, n: ev.n, name: isPublic() ? "" : ev.name }); setBar(ev.i, ev.n);
      liveText.page = ev.page; liveText.text = ""; liveText.full = ""; live.textContent = "";
      eta.textContent = ev.eta ? t("act_left", { t: fmtDur(ev.eta) }) : "";
    }
    else if (st === "token") {
      AC.clean = true;  // this step shows the text as it is read – the call line's own tail stays out
      if (liveText.page === ev.page && !isPublic()) {  // the text being read may contain the pupil's name
        liveText.text = (liveText.text + ev.text).slice(-220); live.textContent = liveText.text.replace(/\s+/g, " ");
        liveText.full += ev.text;
        const q = $("#qcLive"); if (q) q.textContent = liveText.full;
      }
    }
    else if (st === "retry") outcome(t("act_retry"), 4000);
    else if (st === "blocks") { text = t("act_blocks", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "blocks_done") outcomeKept("act_blocks_done", { n: ev.n }, 5000, ev.aid);
    else if (st === "grouping") { text = t("act_grouping", { i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "sorted") text = ev.unsorted ? t("act_sorted_left", { u: ev.unsorted }) : t("act_sorted");
    else if (st === "extract") { text = t("act_extract"); setBar(0, 0); }
    else if (st === "understand") { text = t(ev.tasks ? "act_understand_tasks" : "act_understand"); if (ev.tokens) live.textContent = t("act_words", { n: Math.round(ev.tokens * .75) }); }
    else if (st === "curriculum") {
      text = t("act_curriculum", { i: Math.min(ev.i + 1, ev.n), n: ev.n, a: ev.pfrom ?? "", b: ev.pto ?? "" }); setBar(ev.i, ev.n);
      live.textContent = ev.found ? t("act_found", { n: ev.found, last: (ev.last || []).join(" · ") }) : "";
    }
    else if (st === "organise") { text = t("act_organise", { y: ev.year || t("s_curr_all_years") }); setBar(ev.i, ev.n); }
    else if (st === "organise_cells") { text = t("act_organise_cells", { p: ev.page, i: ev.i + 1, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "organise_done") outcomeKept("act_organise_done", { t: ev.topics, s: ev.skills }, 6000, ev.aid);
    else if (st === "curriculum_done") {
      note(ev.cached ? "act_curriculum_cached" : "act_curriculum_done", { n: ev.items }, { aid: ev.aid });
      if (ev.skipped) note("act_curriculum_skipped", { n: ev.skipped, p: ev.pages || "" }, { aid: ev.aid });
      outcome(t(ev.cached ? "act_curriculum_cached" : "act_curriculum_done", { n: ev.items }) + (ev.skipped ? " " + t("act_curriculum_skipped", { n: ev.skipped, p: ev.pages || "" }) : ""), 7000);
    }
    else if (st === "material_done") outcome(t(ev.tasks ? "act_tasks_done" : "act_material_done", { n: ev.parts }) + (ev.material ? " " + t("act_material_taken", { what: ev.material }) : ""), 7000);
    else if (st === "scheme") { why(ev.phase === "competences" ? "scheme_comp" : "scheme"); text = ev.phase === "competences" ? t("act_scheme_comp") : t("act_scheme"); setBar(0, 0); if (ev.tokens) live.textContent = "▍ " + t("act_words", { n: Math.round(ev.tokens * .75) }); }
    else if (st === "scheme_done") outcome(t("act_scheme_done", { n: ev.parts }), 6000);
    else if (st === "covered_head") outcomeKept("act_covered_head", { n: ev.n }, 6000, ev.aid);  // #61: the teacher is told
    else if (st === "content_done") outcome(t("act_content_done", { name: ev.name }), 5000);
    else if (st === "refs") { text = t("act_refs"); setBar(0, 0); }
    else if (st === "refs_done") outcome(t("act_refs_done", { n: ev.n ?? "" }), 5000);
    else if (st === "no_curriculum") outcomeKept("act_no_curriculum", {}, 4000, ev.aid);
    else if (st === "fetch") { text = t("act_fetch", { name: ev.name }); setBar(ev.i || 0, ev.n || 0); live.textContent = ev.i ? fmtBytes(ev.i) : ""; }
    else if (st === "no_catalog") outcomeKept("c_curr_no_catalog", {}, 4000, ev.aid);
    else if (st === "curriculum_edits_kept" || st === "curriculum_edits_replaced") outcomeKept("act_" + st, { name: ev.name || "" }, 10000, ev.aid);
    else if (st === "descriptors_missing") outcomeKept("c_curr_descr_missing", { name: ev.name || "" }, 8000, ev.aid);
    else if (st === "descriptors_doc") outcomeKept("c_curr_descr_doc", { name: ev.name || "" }, 6000, ev.aid);
    else if (st === "consistency") { text = t("act_consistency", { i: ev.i + 1, n: ev.n, part: ev.part }); setBar(ev.i, ev.n); }
    else if (st === "opinion") { text = t("act_opinion", { i: ev.i + 1, n: ev.n, part: ev.part }); setBar(ev.i, ev.n); }
    else if (st === "learning") { text = t("act_learning", { n: ev.n ?? "" }); setBar(0, 0); if (ev.tokens) live.textContent = "▍"; }
    else if (st === "learned") { if (ev.added || ev.updated) outcomeKept("ln_toast", { a: ev.added, u: ev.updated }, 6000); else outcome(t("ln_toast_none"), 6000); }
    else if (st === "consistency_done") outcome([ev.flags ? t("as_cons_title", { n: ev.flags }) : ev.done < ev.of ? "" : t("as_cons_ok_short"), ev.done < ev.of ? t("as_cons_stopped", { done: ev.done, of: ev.of }) : ""].filter(Boolean).join(" "), 5000);
    else if (st === "assess") {
      const what = ev.what === "part" ? t("what_part", { part: ev.part }) : t("what_" + ev.what, { part: ev.part });
      text = t("act_assess", { name: isPublic() ? ev.pseudo : ev.name, i: ev.i + 1, n: ev.n, what });
      why("assess_" + ev.what);
      setBar(ev.share, 1);  // by duration, over all pupils (the core's list of requests, #198)
      eta.textContent = ev.eta ? t("act_left", { t: fmtDur(ev.eta) }) : "";
      live.textContent = "";
    }
    else if (st === "assessed" && ev.share != null) setBar(ev.share, 1);
    else if (st === "assess_tokens") live.textContent = "▍ " + t("act_words", { n: Math.round(ev.tokens * .75) });
    else if (st === "export") { text = t("act_export", { i: ev.i, n: ev.n }); setBar(ev.i, ev.n); }
    else if (st === "exported") { S.lastExport = ev.folder; }
    else if (st === "party_wait") outcome(t("act_party_wait"), 6000);
    if (text) msg.textContent = text;
    if (ev.spent != null) stepClock(pb, eta, ev);
    else if (text && eta.dataset.timed) { stopClock(pb); delete eta.dataset.timed; if (!ev.eta) eta.textContent = ""; }
    if (ev.refresh) refreshSoon(true);
    return;
  }
  // finished
  $("#actSpin").classList.add("hidden");
  $("#actStop").classList.add("hidden");
  $("#actPause").classList.add("hidden");
  live.textContent = ""; eta.textContent = ""; delete eta.dataset.timed;
  if (ev.id === S.runTask || !S.runTask) callLineReset();
  MOD.starting = null; aiSwitchRefresh();  // the job is over: the switch shows the real state again (#138)
  setBar(1, 1);
  // the bar stays: what was done last, when, and with what result – until the next job starts
  const when = new Date().toLocaleTimeString(S.lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
  const job = window.I18N[S.lang]["job_" + ev.kind] ? t("job_" + ev.kind) : "";
  // what it was, in a word ("assessing", "exporting") – for jobs that did not finish
  const name = window.I18N[S.lang]["pz_k_" + ev.kind] ? t("pz_k_" + ev.kind) : "";
  const head = mark => h("b", {}, `${mark} ${t("act_last", { t: when })} `);
  // what the job itself said it finished, with numbers ("12 pages read · Pages sorted")
  const known = k => k in window.I18N[S.lang] || k in window.I18N.en;
  const said = [...new Set((ev.summary || []).filter(x => known(x.key)).map(x => t(x.key, x.p || {})))];
  if (ev.state === "error") {
    msg.replaceChildren(head("✗"), `${name ? name + " – " : ""}${t("act_error")} ${t(ev.key)}`);
    // the technical cause (often English, from the AI engine) only on hover – the line itself says what to do (#138)
    what.textContent = ""; live.textContent = ""; msg.title = ev.detail || "";
  } else if (ev.state === "paused" || ev.state === "cancelled") {  // not done: never the ✓ and never "did …"
    msg.replaceChildren(head(ev.state === "paused" ? "⏸" : "■"), name ? t(ev.state === "paused" ? "act_paused_what" : "act_cancelled_what", { what: name }) : "");
    what.textContent = (said.length ? t("act_until", { what: said.join(" · ") }) + " " : "") + t(ev.state === "paused" ? "act_paused" : "act_cancelled");
  } else {
    // always WHAT was done: the job in the line itself, its result with its numbers below – never a bare "Done."
    const res = said.join(" · ") || S.lastOutcome || (ev.kind === "export" ? t("act_exported") : "");
    msg.replaceChildren(head("✓"), job || res || t("act_done"));
    what.textContent = job && res ? res : "";
  }
  bar.classList.add("idle");
  refreshSoon();
}
// Bring the view up to date after work was done. While work streams in (a page read every few seconds), the view is
// rebuilt at most every 1.5 s, the class list in the sidebar only now and then (light = a step of a running job);
// the end of a job and the teacher's own actions refresh everything at once. Nothing is rebuilt if nothing changed.
const RF = { timer: null, last: 0, full: false, busy: false, classesAt: 0, seen: "" };
function refreshSoon(light = false) {
  RF.full = RF.full || !light;
  if (RF.timer) return;
  const wait = RF.full ? 350 : Math.max(350, 1500 - (Date.now() - RF.last));
  RF.timer = setTimeout(async () => {
    RF.timer = null;
    if (RF.busy) return refreshSoon(!RF.full);  // the last one is still on its way: once more after it
    if (S.wizard) return;
    const full = RF.full;
    RF.full = false; RF.busy = true;
    try {
      if (full || Date.now() - RF.classesAt > 15000) { S.classes = await api().list_classes(); RF.classesAt = Date.now(); renderSidebar(); }
      await triedSaves();
      if (S.view.type === "assignment") {
        const a = await freshAssignment(S.view.id), key = JSON.stringify(a);
        if (PENDING.size) return refreshSoon(!full);  // typed while it was fetched: it is out of date already
        const changed = key !== RF.seen || S.a?.id !== a.id;
        RF.seen = key; S.a = a;
        if (changed || full) renderAssignment(true);
      } else if (["class", "learned", "inbox", "photos"].includes(S.view.type)) {
        const field = document.activeElement;  // a rule being written is not taken away
        if (field?.tagName === "TEXTAREA" && $("#main").contains(field)) return refreshWhenLeft(field);
        const view = S.view, place = placeOf($("#main"));
        await renderView();
        requestAnimationFrame(() => { if (S.view === view) restorePlace($("#main"), place, true); });
      }
    } finally { RF.busy = false; RF.last = Date.now(); }
  }, wait);
}
// the view catches up once the teacher leaves the field
function refreshWhenLeft(field) {
  if (field.dataset.refreshLater) return;
  field.dataset.refreshLater = "1";
  field.addEventListener("focusout", async () => { await triedSaves(); refreshSoon(); }, { once: true });
}

// ================================================================ app shell
async function openApp() {
  if (S.wizard) S.state.key_missing = (await api().get_state()).key_missing;  // the data folder may have been chosen just now
  if (S.state.key_missing) return keyMissing();
  S.wizard = null;
  for (const x of await api().continue_interrupted()) tell(x.key, x.p, 12000);  // cut off by a power cut or the end of PenPal (#240)
  $("#sidebar").classList.remove("hidden");
  S.classes = await api().list_classes();
  api().broken_files().then(b => { if (b.length) tell("err_broken_files", { files: b.join(", ") }, 15000); });  // #31
  renderSidebar();
  // the start screen shows what PenPal did since the last visit; deletion deadlines are a hint there, no popup
  S.homeSince = S.state.settings.last_seen || 0;
  api().set_setting("last_seen", Date.now() / 1000);
  go({ type: "home" });
}
// Back and forward like a browser: the mouse's side buttons (and Alt+← / Alt+→) go through the views and the tabs of
// an assignment the teacher opened. A dialog that is open is closed first. Gone classes or assignments are skipped.
const NAV = { back: [], fwd: [], moving: false };
const navHere = () => S.view && { view: { ...S.view }, tab: S.view.type === "assignment" ? S.tab[S.view.id] || null : null };
const navSame = (x, y) => x && y && x.view.type === y.view.type && x.view.id === y.view.id && x.tab === y.tab;
function navPush() {
  const here = navHere();
  if (NAV.moving || !here || navSame(NAV.back.at(-1), here)) return;
  NAV.back.push(here);
  if (NAV.back.length > 50) NAV.back.shift();
  NAV.fwd.length = 0;
}
function navExists(v) {
  if (v.type === "class") return S.classes.some(c => c.id === v.id);
  if (v.type === "assignment") return S.classes.some(c => (c.assignments || []).some(a => a.id === v.id));
  return true;
}
function navGo(dir) {
  if ($("#modalBg")?.classList.contains("open")) { closeModal(); return; }
  const from = dir < 0 ? NAV.back : NAV.fwd, to = dir < 0 ? NAV.fwd : NAV.back;
  let e = from.pop();
  while (e && (!navExists(e.view) || navSame(e, navHere()))) e = from.pop();
  if (!e) return;
  to.push(navHere());
  NAV.moving = true;
  try {
    if (e.view.type === "assignment" && e.tab) S.tab[e.view.id] = e.tab;
    if (e.view.type === "assignment" && S.view.type === "assignment" && S.view.id === e.view.id) renderAssignment();
    else go(e.view);
  } finally { NAV.moving = false; }
}
document.addEventListener("mouseup", e => {
  if (e.button === 3 || e.button === 4) { e.preventDefault(); if (S.state && !S.wizard) navGo(e.button === 3 ? -1 : 1); }
});
document.addEventListener("mousedown", e => { if (e.button === 3 || e.button === 4) e.preventDefault(); });
document.addEventListener("keydown", e => {
  if (!e.altKey || e.ctrlKey || e.metaKey || !["ArrowLeft", "ArrowRight"].includes(e.key) || !S.state || S.wizard) return;
  if (e.target.closest?.("input, textarea, select, [contenteditable]")) return;  // Alt+arrows in a field stay the field's
  e.preventDefault();
  navGo(e.key === "ArrowLeft" ? -1 : 1);
});
function go(view) {
  if (S.side) { const st = sideAfterNavigation(S.side); if (st !== S.side) sideApply(st); }  // a choice in the open bar: back to the icons (#91)
  if (!(S.view && S.view.type === view.type && S.view.id === view.id)) navPush();
  if (view.type !== "assignment") closeChat();
  S.view = view;
  renderSidebar();
  renderView();
}
function currentClassId() {
  if (S.view.type === "class") return S.view.id;
  if (S.view.type === "assignment") return S.a?.class_id;
  return null;
}
async function updateLearnBadge() {
  try {
    const st = await api().learning_state();
    const n = st.rules.filter(r => r.suggested || r.new).length;
    $("#learnBadge").textContent = n ? t("ln_new_n", { n }) : "";
    $("#learnBtn").classList.toggle("on", S.view.type === "learned");
  } catch (e) { /* not critical */ }
}
// "Geschichte · Jg. 11" – shown wherever a class appears
function classTextLang(c) { return c?.text_language_eff || S.ref?.subjects.find(x => x.id === c?.subject)?.text_language || "de"; }
function subjOf(c) { const sj = S.ref?.subjects.find(x => x.id === c?.subject); return nm(sj?.short || sj?.name) || ""; }
// criterion codes of a task (European Schools: BK1 … / AO1 …), shown next to its title
function critBadge(p) {
  const codes = critCodes(p);
  return codes ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, codes) : null;
}
function critCodes(p) {
  const defs = S.a?.template?.criteria || [];
  return (p.criteria || []).map(id => defs.find(c => c.id === id)).filter(Boolean).map(c => nm(c.code)).join(" · ");
}
function sysOf(c) {
  const sy = S.syl?.systems[c?.system];
  const st = c?.school_type && Object.values(S.syl?.school_types || {}).map(g => g.types[c.school_type]).find(Boolean);
  const lv = sy?.levels?.[c?.level];
  const sys = sy && c.system !== "other" ? nm(sy.name) : "";
  // "Europäische Schulen, Europäische Schule": the school type only where it adds something (#138)
  const type = st && !(sys && sys.slice(0, 10) === nm(st).slice(0, 10)) ? nm(st) : "";
  return [sys, type, lv ? nm(lv) : ""].filter(Boolean).join(", ");
}
function classLabel(c) { return [c.name, subjOf(c)].filter(Boolean).join(" · "); }
// ---------------------------------------------------------------- side bar (#91)
// Narrow with icons. The arrow slides the labels out over the content; a choice there, a click beside it or Escape
// slides them back in. The pin keeps the bar open beside the content – remembered, so it opens that way next time.
const SIDE_KEY = "pp_sidePinned";
function sideStart() {
  let pinned = false;
  try { pinned = localStorage.getItem(SIDE_KEY) === "1"; } catch {}
  return { open: pinned, pinned };
}
function sidePin(on) {
  try { localStorage.setItem(SIDE_KEY, on ? "1" : ""); } catch {}
  return { open: true, pinned: !!on };
}
const sideClosed = () => ({ open: false, pinned: false });
const sideFloating = () => !!(S.side?.open && !S.side.pinned);  // open over the content
// after the teacher went somewhere: an open bar over the content slides back in, a pinned one stays
function sideAfterNavigation(st) { return st.open && !st.pinned ? sideClosed() : st; }
// narrow, the labels are hidden: every icon names itself on hover (DESIGN.md: icon and tooltip stay)
function sideTitles() {
  document.querySelectorAll("#sidebar .nav").forEach(b => {
    if (b.id === "sideArrow") return;
    const cls = b.querySelector(".cls2");
    const name = cls ? [...cls.children].map(x => x.textContent.trim()).filter(Boolean).join(" · ") : b.querySelector(".grow")?.textContent.trim();
    if (name) b.title = name;
  });
}
function sideApply(st, unpin = false) {
  if (unpin) sidePin(false);
  S.side = st;
  const root = document.documentElement, arrow = $("#sideArrow"), pin = $("#sidePin");
  root.classList.toggle("side-open", st.open);
  root.classList.toggle("side-pinned", st.pinned);
  if (!arrow || !pin) return;
  arrow.setAttribute("aria-expanded", st.open ? "true" : "false");
  arrow.setAttribute("aria-label", t(st.open ? "side_close_short" : "side_open_short"));  // the word on the button
  arrow.title = t(st.open ? "side_close" : "side_open");
  if ($("#actDock")) statusLayout();  // docked or wide, and the button says what a click does (#153)
  const pinSay = t(st.pinned ? "side_unpin" : "side_pin");
  pin.setAttribute("aria-pressed", st.pinned ? "true" : "false");
  pin.setAttribute("aria-label", pinSay); pin.title = pinSay;
  pin.tabIndex = st.open ? 0 : -1;
}
function renderPhotoNav() {
  const nav = $("#photoNav");
  if (!nav) return;
  setTimeout(sideTitles);  // its entries are built later than the rest of the bar
  nav.replaceChildren(
    h("button", { class: "nav" + (S.view.type === "inbox" ? " on" : ""), onclick: () => go({ type: "inbox" }) },
      icon("scan"), h("span", { class: "grow" }, t("ph_quick")), h("span", { class: "meta" }, S.inboxCount || "")),
    h("button", { class: "nav" + (S.view.type === "photos" ? " on" : ""), onclick: () => go({ type: "photos" }) },
      icon("image"), h("span", { class: "grow" }, t("ph_all"))));
}
function renderSidebar() {
  setTimeout(sideTitles);  // after the class and photo entries are built
  updateLearnBadge();
  $("#homeNav")?.classList.toggle("on", S.view.type === "home");
  renderPhotoNav();
  api().inbox_list().then(l => { S.inboxCount = l.length; renderPhotoNav(); });
  const list = $("#classList");
  const cid = currentClassId();
  list.replaceChildren(...S.classes.map(c => {
    const open = c.id === cid;
    return h("div", { class: "cls" },
      h("button", { class: "nav" + (S.view.type === "class" && S.view.id === c.id ? " on" : ""), onclick: () => go({ type: "class", id: c.id }) },
        cdot(c), h("span", { class: "grow cls2" }, h("span", { class: "ell" }, c.name),
          h("small", { class: "ell", title: [subjOf(c), c.year, sysOf(c)].filter(Boolean).join(" · ") }, [subjOf(c), c.year].filter(Boolean).join(" · "))), h("span", { class: "meta" }, c.students.length)),
      open ? c.assignments.map(a => h("button", {
        class: "nav sub" + (S.view.type === "assignment" && S.view.id === a.id ? " on" : ""),
        onclick: () => go({ type: "assignment", id: a.id }),
      }, h("span", { class: "grow" }, a.title),
        h("span", { class: "meta" }, `${a.progress.confirmed}/${c.students.length}`))) : null,
      open ? h("button", { class: "nav add", onclick: () => assignmentForm(c.id) }, "+ " + t("new_assignment")) : null);
  }));
}
// Drawing a view takes a while (it is fetched first): only the latest one asked for is put on the screen
let DRAWING = 0;
async function renderView() {
  const mine = ++DRAWING, overtaken = () => mine !== DRAWING || !!S.wizard;
  await triedSaves();  // what is fetched below holds everything typed so far
  if (overtaken()) return;
  const main = $("#main"), key = `${S.view.type}|${S.view.id || ""}`;
  const fetched = { home: homeView, learned: learnedView, inbox: inboxView, photos: photosView }[S.view.type];
  if (fetched) {
    const node = await fetched();
    return overtaken() ? undefined : swapView(main, node, key);
  }
  if (S.view.type === "class") {
    const c = S.classes.find(c => c.id === S.view.id);
    swapView(main, classView(c), key);
    if (c) checkTables(c.id);
    if (c) fillGrading(c);  // the assessment parts of the curricula (found by their headings, remembered)
    return;
  }
  if (S.view.type === "assignment") {
    const first = S.prepared !== S.view.id;
    const a = await freshAssignment(S.view.id);
    if (overtaken()) return;
    S.a = a;
    renderAssignment();
    checkTables(a.class.id);
    if (first) { S.prepared = S.view.id; api().prepare_assignment(S.view.id); api().mark_opened(S.view.id); }  // work ahead in the background
  }
}

// ================================================================ home (no classes yet)
// ================================================================ start screen
// Where do I stand, what did PenPal do meanwhile, what is next? One main button ("Continue"), the open work
// of all classes with its next step, PenPal's background work since the last visit, three quick actions and
// hints only when something is due. No statistics – they would distract from the next step.
function dueDialog(due) {
  modal(() => [h("h2", {}, t("dp_due_title")), h("p", { class: "muted ex" }, t("dp_due_lead")),
    due.map(d => h("div", { class: "row between", style: "padding:var(--sp-3) 0;border-top:1px solid var(--line)" },
      h("div", {}, h("b", {}, d.name), h("div", { class: "small muted" }, t("dp_due_since", { date: fmtDate(d.date) }))),
      h("div", { class: "row" }, btn(t("dp_backup"), { cls: "sm", icon: "download", on: () => backupClass(d.id) }),
        btn(t("delete"), { cls: "sm danger", icon: "trash", on: needPrivate(async () => { const c = S.classes.find(x => x.id === d.id); if (await confirmDelete("class", c?.name || d.name || "", c ? classLost(c) : [], d.id)) { await api().delete_class(d.id); closeModal(); S.classes = await api().list_classes(); renderSidebar(); renderView(); } }) })))),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("dp_later"), { on: closeModal }))]);
}
function greeting() {
  const hr = new Date().getHours();
  return t(hr < 11 ? "hm_morning" : hr < 18 ? "hm_day" : "hm_evening");
}
const isDone = a => { const p = a.progress; return p.texts > 0 && p.confirmed >= p.texts; };
function workRow(c, a) {
  return h("button", { class: "homerow", onclick: () => go({ type: "assignment", id: a.id }) },
    h("span", { class: "grow", title: `${c.name} · ${a.title}` }, h("span", { class: "ctag small" }, cdot(c), c.name), h("b", {}, " · " + a.title)),
    h("span", { class: "goalbar" }, (a.stages || []).map(g => h("i", { class: "g" + g }))),
    h("span", { class: "small muted homenext" }, nextStep(a.progress, c.students.length)), icon("right"));
}
async function homeView() {
  if (!S.classes.length) return h("div", { class: "page" }, h("div", { class: "empty" },
    icon("users"), h("h2", {}, t("empty_title")), h("p", { class: "muted ex" }, t("empty_lead")),
    btn(t("new_class"), { cls: "primary big", icon: "plus", id: "emptyNewClass", on: () => classForm() }),
    S.state.settings.tutorial_mode ? null : h("p", {}, h("button", { class: "link", onclick: () => setTutorial(true) }, t("tu_start")))),
    h("p", { class: "small muted", style: "text-align:center;margin-top:40px" }, t("credit", { author: S.state.author })));
  const [learn, due, inbox] = await Promise.all([api().learning_state(), api().due_for_deletion(), api().inbox_list()]);
  const all = S.classes.flatMap(c => c.assignments.map(a => ({ c, a })));
  const open = all.filter(x => !isDone(x.a)).sort((x, y) => (y.a.opened_at || 0) - (x.a.opened_at || 0) || (y.a.date || "").localeCompare(x.a.date || ""));
  const cont = all.filter(x => x.a.opened_at && !isDone(x.a)).sort((x, y) => y.a.opened_at - x.a.opened_at)[0] || open[0];
  // what PenPal finished in the background since the last visit
  const since = S.homeSince || 0;
  const news = all.flatMap(({ c, a }) => (a.log || []).filter(e => e.at > since).map(e => ({ c, a, e })))
    .sort((x, y) => y.e.at - x.e.at).slice(0, 5);
  const suggested = (learn.rules || []).filter(r => r.suggested && !r.active).length;
  const studs = x => x.c.students.length;
  const contCard = cont ? h("div", { class: "card homecont" },
    h("div", { class: "small muted" }, t("hm_continue")),
    h("div", { class: "row between", style: "align-items:flex-end;gap:var(--sp-4)" },
      h("div", { style: "flex:1;min-width:0" },
        h("h2", { class: "ctag", style: "margin:var(--sp-1) 0 var(--sp-2)" }, cdot(cont.c), `${cont.c.name} · ${cont.a.title}`),
        h("div", { class: "goalbar" }, (cont.a.stages || []).map(g => h("i", { class: "g" + g }))),
        h("div", { class: "small", style: "margin-top:var(--sp-2)" }, t("gl_done", { n: cont.a.progress.confirmed, m: studs(cont) }), " · ",
          h("b", {}, nextStep(cont.a.progress, studs(cont))))),
      // arrow after the word, exactly like the main button of the action bar
      h("button", { class: "btn next", id: "homeGo", onclick: () => go({ type: "assignment", id: cont.a.id }) }, h("span", {}, t("hm_go")), icon("arrow")))) : null;
  const newsBox = news.length || suggested ? h("div", { class: "homesec" },
    h("h3", {}, t("hm_news")),
    news.map(({ c, a, e }) => h("button", { class: "homerow", onclick: () => { S.tab[a.id] = e.tab; go({ type: "assignment", id: a.id }); } },
      icon("sparkle"), h("span", { class: "grow" }, h("span", { class: "muted" }, `${c.name} · ${a.title}: `), logText(e)), icon("right"))),
    suggested ? h("button", { class: "homerow", onclick: () => go({ type: "learned" }) },
      icon("sparkle"), h("span", { class: "grow" }, t("hm_rules", { n: suggested })), icon("right")) : null) : null;
  const others = open.filter(x => x !== cont);
  const openBox = others.length ? h("div", { class: "homesec" }, h("h3", {}, t("hm_open")), others.slice(0, 8).map(x => workRow(x.c, x.a))) : null;
  const firstClass = cont?.c || S.classes[0];
  const quick = h("div", { class: "row", style: "gap:var(--sp-2);margin-top:var(--sp-5)" },
    btn(t("new_assignment"), { icon: "plus", on: () => assignmentForm(firstClass.id) }),
    btn(t("qc_button"), { icon: "sparkle", on: () => quickcheck(firstClass.id) }),
    btn(t("ph_quick") + (inbox.length ? ` · ${t("hm_new_photos", { n: inbox.length })}` : ""), { icon: "scan", on: () => go({ type: "inbox" }) }));
  const hints = due.length ? h("div", { class: "note", style: "margin-top:var(--sp-4);align-items:center" }, icon("info"),
    h("span", { style: "flex:1" }, t("hm_due", { n: due.length, names: due.map(d => d.name).join(", ") })),
    h("button", { class: "link small", onclick: () => dueDialog(due) }, t("hm_look"))) : null;
  return h("div", { class: "page" },
    h("div", { class: "head" }, h("h1", {}, greeting()), h("div", { class: "muted" }, new Date().toLocaleDateString(S.lang === "de" ? "de-DE" : "en-GB", { weekday: "long", day: "numeric", month: "long" }))),
    contCard, newsBox, openBox, quick, hints);
}

// ================================================================ class
function scaleSelect(value) {
  const sel = h("select", {});
  const groups = {};
  for (const s of S.ref.scales) (groups[s.group] = groups[s.group] || []).push(s);
  for (const [g, list] of Object.entries(groups)) {
    sel.append(h("optgroup", { label: nm(S.ref.scale_groups[g]) },
      list.map(s => h("option", { value: s.id, selected: s.id === value }, nm(s.name)))));
  }
  return sel;
}
// What a class name says, e.g. "S3 Humanwissenschaften", "S6 History EN", "S4b Geo", "E-Phase Geschichte".
// Plain rules, instant while typing – a language model per keystroke would take seconds each time.
function guessClass(raw) {
  const s = ` ${raw.toLowerCase().replace(/[()\[\],;:/_]+/g, " ")} `;
  const tokens = s.split(/[^a-zäöüß0-9-]+/).filter(Boolean);
  const out = {};
  // year / level
  let m = s.match(/(?:^|\s)s\s?([1-7])[a-z]?(?=\s|-)/);
  if (m) {
    const n = +m[1];
    Object.assign(out, { year: `S${n}`, system: "es", school_type: "europaeisch",
      level: n <= 3 ? "s1-3" : n <= 5 ? "s4-5" : "s6-7", scale_id: n <= 3 ? "es-s1-3" : n <= 6 ? "es-s4-6" : "es-s7-pre" });
  } else if ((m = s.match(/(?:^|\s)(e-?phase|ef|e1|e2|q-?phase|q[1-4])(?=\s)/))) {
    Object.assign(out, { year: m[1].toUpperCase().replace("E-PHASE", "E-Phase").replace("EPHASE", "E-Phase"), system: "he", level: "go", scale_id: "de-np15-he" });
  } else if ((m = s.match(/(?:^|\s)(?:jg\.?\s?|klasse\s?)?(1[0-3]|[5-9])[a-z]?(?=\s)/))) {
    const n = +m[1];
    Object.assign(out, { year: String(n), scale_id: n >= 11 ? "de-np15-he" : "de-1-6-tend" });
  }
  // subject: whole words, abbreviations, or a word being typed (≥ 3 letters)
  const langWord = { en: ["en", "eng", "english", "englisch", "anglophone", "en-section", "en-sektion"], de: ["de", "dt", "deutsch", "german", "de-section", "de-sektion"] };
  // a European Schools subject only for a European Schools class ("10a Physik" stays a German class, #108); the
  // longest alias wins ("maths 6" before "maths", "art history" before "art"), on equal length the older subject
  const found = [];
  for (const sj of S.ref.subjects) {
    if (sj.group === "es" && out.system !== "es" && !["human_sciences", "integrated_science"].includes(sj.id)) continue;
    const hits = (sj.aliases || []).filter(al => al.includes(" ") ? s.includes(` ${al}`) : tokens.some(tk => tk === al || (tk.length >= 3 && al.length > 3 && al.startsWith(tk))));
    if (hits.length) found.push([sj.id, hits.sort((a, b) => b.length - a.length)[0]]);
  }
  found.sort((a, b) => b[1].length - a[1].length);
  // "S6 History EN": English is the section language, not the subject
  const content = found.filter(([id]) => id !== "english_l2");
  out.subject = (content[0] || found[0] || [])[0];
  // European Schools: science is "Integrated Science" in S1–S3, Biology (with the official criteria) from S4
  if (out.system === "es" && ["biology", "integrated_science"].includes(out.subject)) out.subject = out.level === "s1-3" ? "integrated_science" : "biology_es";
  if (out.subject && out.subject !== "english_l2") {
    for (const [l, words] of Object.entries(langWord)) if (tokens.some(tk => words.includes(tk))) out.lang = l;
  }
  return out;
}
// Before a changed class list is saved: pupils who leave the list but already have work (pages, assessments).
// The teacher decides per pupil – hand the work to another name (a duplicate, a corrected spelling) or put the
// pages back to 'not assigned'. Resolves with {pupil id: name to hand over to} or null (cancelled).
function pupilsLeaving(pv, text) {
  const names = [...new Set(text.replace(/;/g, "\n").split("\n").map(x => x.trim()).filter(Boolean))];
  return new Promise(resolve => {
    const picks = pv.removed.map(r => {
      const s = h("select", { "aria-label": t("lv_choice", { n: r.name }) },
        h("option", { value: "" }, t("lv_release")),
        names.map(n => h("option", { value: n, selected: n === r.suggest }, t("lv_to", { n }))));
      return [r, s];
    });
    const work = r => [r.pages ? t("lv_pages", { n: r.pages }) : null, r.assessed ? t("lv_assessed", { n: r.assessed }) : null]
      .filter(Boolean).join(", ") + " · " + r.assignments.join(", ");
    modal(() => [h("h2", { class: "lt" }, icon("alert"), t("lv_title")),
      pv.removed.length ? h("p", { class: "small" }, t("lv_lead")) : null,
      picks.map(([r, s]) => h("div", { class: "field" }, h("label", {}, h("b", {}, r.name), " – ", work(r)), s)),
      pv.renamed.length ? [h("p", { class: "small" }, t("lv_renamed")),
        h("ul", { class: "small" }, pv.renamed.map(x => h("li", {}, `${x.from} → ${x.to}`)))] : null,
      pv.removed.length ? h("p", { class: "small muted" }, t("lv_snapshot")) : null,
      h("div", { class: "row end" }, btn(t("cancel"), { on: () => { closeModal(); resolve(null); } }),
        btn(t("save"), { cls: "primary", on: () => {
          closeModal();
          resolve(Object.fromEntries(picks.filter(([, s]) => s.value).map(([r, s]) => [r.id, s.value])));
        } }))], "", { stack: true });
  });
}

// The form holds the list as text: the class is fetched after the PIN – the view may hold it with S-01, S-02 for the names
const editClass = needPrivate(async id => { const c = (await api().list_classes()).find(x => x.id === id); if (c) classForm(c); });
function classForm(c = null) {
  const name = h("input", { type: "text", value: c?.name || "", placeholder: t("f_name_ph") });
  // grouped: general subjects, then every subject of the European Schools (#108), each alphabetical
  // inside the European Schools group the name needs no "(European Schools)": the core sends it as in_group
  const subjLabel = s => nm(s.group === "es" ? s.in_group : s.name);
  // not finished yet: said in the list itself (#110)
  const subjOpt = s => h("option", { value: s.id, selected: s.id === c?.subject }, subjLabel(s) + (s.criteria_ready === false ? " – " + t("f_subj_wip") : ""));
  const subjGroup = g => S.ref.subjects.filter(s => (s.group || "general") === g).sort((a, b) => subjLabel(a).localeCompare(subjLabel(b)));
  const subj = h("select", {}, ["general", "es"].map(g => h("optgroup", { label: t("f_subj_group_" + g) }, subjGroup(g).map(subjOpt))));
  const year = h("input", { type: "text", value: c?.year || "", placeholder: t("f_year_ph") });
  const last = S.state.settings.class_defaults || { system: "es", school_type: "europaeisch", scale_id: "es-s4-6" };
  const scale = scaleSelect(c?.scale_id || last.scale_id || "es-s4-6");
  // rounding: only what the scale offers (#63) – S4–S6 down or up to half marks, one decimal only in S7, S7 final none
  const rounding = h("select", {});
  const roundingNote = h("div", { class: "small muted" });  // "up" differs from the official tables – said so
  const roundingField = F(t("f_rounding"), "h_rounding", h("div", { class: "stack", style: "gap:var(--sp-1)" }, rounding, roundingNote));
  let roundingFor = null;  // the scale the shown rounding belongs to – another scale starts from its own default
  const noteRounding = () => {
    const sc = S.ref.scales.find(x => x.id === scale.value);
    // a saved choice the scale no longer offers (one decimal on S4–S6, #63) – said, not dropped silently
    const gone = c?.rounding && roundingFor === c?.scale_id && scale.value === c?.scale_id && !(sc?.roundings || []).includes(c.rounding);
    roundingNote.textContent = gone ? t("rd_dropped", { r: t("rd_" + c.rounding) })
      : rounding.value === "half" && sc?.rounding_default === "half_down" ? t("rd_up_note") : "";
  };
  const showRounding = () => {
    const sc = S.ref.scales.find(x => x.id === scale.value);
    const offer = sc?.roundings || [];
    roundingField.style.display = offer.length ? "" : "none";
    const keep = roundingFor === scale.value ? rounding.value : (roundingFor ? "" : c?.rounding);
    // no default (S7): "as the scale" – its own steps or decimals, the same as the core without a choice
    rounding.replaceChildren(...(sc?.rounding_default ? [] : [h("option", { value: "" }, t("rd_scale"))]),
      ...offer.map(k => h("option", { value: k }, t("rd_" + k))));
    rounding.value = offer.includes(keep) ? keep : (sc?.rounding_default || "");
    roundingFor = scale.value;
    noteRounding();
  };
  rounding.addEventListener("change", noteRounding);
  scale.addEventListener("change", showRounding);
  const studs = h("textarea", { rows: 9, placeholder: t("f_students_ph") }, (c?.students || []).map(s => s.name).join("\n"));
  const impState = h("span", { class: "row small muted", style: "gap:var(--sp-2)" });
  const sys = h("select", {}, Object.entries(S.syl.groups).map(([g, gn]) => h("optgroup", { label: nm(gn) },
    Object.entries(S.syl.systems).filter(([, v]) => v.group === g).map(([k, v]) => h("option", { value: k, selected: k === (c?.system || last.system || "es") }, nm(v.name))))));
  const stype = h("select", {}, h("option", { value: "" }, "–"), Object.values(S.syl.school_types).map(g => h("optgroup", { label: nm(g.name) },
    Object.entries(g.types).map(([k, v]) => h("option", { value: k, selected: k === (c ? c.school_type || "" : last.school_type || "") }, nm(v))))));
  const lvl = h("select", {});
  const fillLevels = () => {
    const levels = S.syl.systems[sys.value]?.levels || {};
    lvl.replaceChildren(...Object.entries(levels).map(([k, v]) => h("option", { value: k, selected: k === (c ? c.level : last.level) }, nm(v))));
    lvl.disabled = !Object.keys(levels).length;
  };
  sys.onchange = fillLevels;
  // European Schools: the year range brings its scale – letters S1–S3, marks from S4 (#108)
  const scaleForLevel = () => {
    if (sys.value !== "es") return;
    const want = { "s1-3": "es-s1-3", "s4-5": "es-s4-6" }[lvl.value] || (scale.value === "es-s1-3" ? "es-s4-6" : null);
    if (want && S.ref.scales.some(x => x.id === want)) { scale.value = want; showRounding(); }
  };
  lvl.onchange = scaleForLevel;
  fillLevels();
  // language the pupils write in – only where the subject is taught in several (e.g. European Schools sections)
  const tlang = h("select", {});
  const tlangField = F(t("f_text_lang"), "h_text_lang", tlang);
  const fillLang = () => {
    const sj = S.ref.subjects.find(x => x.id === subj.value);
    const langs = sj?.text_languages || [sj?.text_language || "de"];
    const cur = langs.includes(tlang.value) ? tlang.value : (langs.includes(c?.text_language) ? c.text_language : sj?.text_language);
    tlang.replaceChildren(...langs.map(l => h("option", { value: l, selected: l === cur }, window.I18N[l]?._name || l)));
    tlangField.style.display = langs.length > 1 ? "" : "none";
  };
  // a subject with its own school system (Human Sciences → European Schools) pre-fills scale, system and level
  const base = { scale: scale.value, sys: sys.value, lvl: lvl.value, stype: stype.value };
  let preset = false;
  const applyDefaults = () => {
    const d = S.ref.subjects.find(x => x.id === subj.value)?.defaults || {};
    if (!Object.keys(d).length) {  // back to a subject without presets → undo ours
      if (preset) { scale.value = base.scale; showRounding(); sys.value = base.sys; fillLevels(); lvl.value = base.lvl; stype.value = base.stype; }
      preset = false;
      return;
    }
    preset = true;
    if (d.scale_id && S.ref.scales.some(x => x.id === d.scale_id)) { scale.value = d.scale_id; showRounding(); }
    if (d.system) { sys.value = d.system; fillLevels(); }
    if (d.level) { lvl.value = d.level; if (!d.scale_id) scaleForLevel(); }
    if (d.school_type) stype.value = d.school_type;
  };
  subj.onchange = () => { fillLang(); if (!c) applyDefaults(); };
  fillLang();
  const touched = new Set();
  [[subj, "subject"], [year, "year"], [scale, "scale"], [sys, "system"], [lvl, "level"], [stype, "stype"], [tlang, "lang"]]
    .forEach(([el, k]) => el.addEventListener("input", e => { if (e.isTrusted) { touched.add(k); el.classList.remove("sugg"); } }));
  const recog = h("div", { class: "recog small" });
  const setField = (key, el, value, after) => {
    if (value == null || touched.has(key) || ![...(el.options || [])].some(o => o.value === value) && el.tagName === "SELECT") return false;
    if (el.value !== value) { el.value = value; after?.(); }
    el.classList.add("sugg");
    return true;
  };
  const recognise = () => {
    const g = guessClass(name.value);
    const got = [];
    if (g.subject && setField("subject", subj, g.subject, () => { fillLang(); applyDefaults(); }))
      got.push(subjOf({ subject: g.subject }));
    if (g.year && !touched.has("year")) { year.value = g.year; year.classList.add("sugg"); got.push(g.year); }
    const sysOk = g.system && setField("system", sys, g.system, fillLevels);
    const lvlOk = g.level && setField("level", lvl, g.level);
    if (sysOk || lvlOk) got.push([nm(S.syl.systems[sys.value]?.name), lvlOk ? nm(S.syl.systems[sys.value]?.levels?.[g.level]).replace(/^(Sekundarstufe|Secondary)\s+/, "") : ""].filter(Boolean).join(" "));
    if (g.school_type) setField("stype", stype, g.school_type);
    if (g.scale_id && setField("scale", scale, g.scale_id, () => showRounding())) {  // "… (letter grades A–FX)" → "letter grades A–FX"
      const sn = nm(S.ref.scales.find(x => x.id === g.scale_id)?.name);
      got.push(sn.match(/\(([^)]+)\)/)?.[1] || sn);
    }
    if (g.lang && setField("lang", tlang, g.lang)) got.push(window.I18N[g.lang]?._name);
    recog.replaceChildren(...(got.length ? [icon("sparkle"), h("span", { style: "white-space:nowrap" }, t("cf_recognised")), h("b", { style: "flex:1" }, got.filter(Boolean).join(" · ")),
      hint("h_recognised")] : name.value.trim().length > 2 ? [h("span", { class: "muted" }, t("cf_none"))] : []));
  };
  if (!c) name.addEventListener("input", recognise);
  // an existing class: never change its subject silently – offer what the new name says
  const offer = () => {
    const g = guessClass(name.value);
    const diff = [g.subject && g.subject !== subj.value ? subjOf({ subject: g.subject }) : null, g.year && g.year !== year.value ? g.year : null,
      g.scale_id && g.scale_id !== scale.value ? nm(S.ref.scales.find(x => x.id === g.scale_id)?.name) : null].filter(Boolean);
    recog.replaceChildren(...(diff.length ? [icon("sparkle"), h("span", {}, t("cf_name_says")), h("b", { style: "flex:1" }, diff.join(" · ")),
      h("button", { type: "button", class: "link small", onclick: () => { recognise(); recog.replaceChildren(h("span", { class: "muted" }, t("cf_applied"))); } }, t("cf_apply"))] : []));
  };
  if (c) name.addEventListener("input", offer);
  if (!c) applyDefaults();
  showRounding();
  let color = c ? classColor(c) : COLORS[S.classes.length % COLORS.length];
  const swatches = h("div", { class: "swatches" }, COLORS.map(col => h("button", { type: "button", class: "swatch" + (col === color ? " on" : ""),
    style: `background:${col}`, "aria-label": col, onclick: e => { e.preventDefault(); color = col; $$(".swatch", swatches).forEach(b => b.classList.toggle("on", b === e.currentTarget)); } })));
  modal(() => [
    h("h2", {}, c ? t("edit") : t("new_class")),
    h("div", { class: "stack" },
      h("div", { class: "grid2" }, F(t("f_name"), "h_class_name", name), F(t("f_subject"), "h_subject", subj)),
      recog,
      h("div", { class: "grid2" }, F(t("f_year"), "h_year", year), F(t("f_scale"), "h_scale", scale)),
      roundingField,
      tlangField,
      h("div", { class: "grid3" }, F(t("f_system"), "h_system", sys), F(t("f_stype"), "h_stype", stype), F(t("f_level"), "h_level", lvl)),
      F(t("f_color"), "h_color", swatches),
      F(t("f_students"), "h_students", studs),
      h("div", { class: "row", style: "margin-top:-4px" },
        btn(t("c_import"), { cls: "sm", icon: "upload", on: needPrivate(async () => {
          const paths = await api().pick_class_lists();
          if (!paths.length) return;
          impState.replaceChildren(h("span", { class: "spin" }), t("c_import_busy"));
          // several lists (e.g. one per course) are merged: a name already there is not added again; inside one
          // list two pupils with the same name stay two – and the teacher is told (#33)
          const add = [], same = [], notes = [];
          const have = new Set(studs.value.split("\n").map(x => x.trim().toLowerCase()).filter(Boolean));
          for (const path of paths) {
            const r = await api().read_students(path);
            if (!r.ok) { impState.replaceChildren(icon("alert"), `${path.split(/[\\/]/).pop()}: `, t(r.key)); return; }
            add.push(...r.names.filter(n => !have.has(n.toLowerCase())));
            r.names.forEach(n => have.add(n.toLowerCase()));
            same.push(...(r.same || []));
            notes.push(...(r.notes || []).map(n => `${path.split(/[\\/]/).pop()}: ${t(n.key, n.p)}`));
          }
          studs.value = [studs.value.trim(), ...add].filter(Boolean).join("\n");
          impState.replaceChildren(icon(add.length ? "check" : "info"), add.length ? t("c_import_done", { n: add.length }) : t("c_import_none"),
            same.length ? h("div", { class: "small" }, t("c_import_same", { names: same.join(", ") })) : null,
            notes.map(n => h("div", { class: "note warn small" }, icon("alert"), h("span", {}, n))));
        }) }), hint("h_import"), impState),
      h("div", { class: "row end" }, btn(t("cancel"), { on: closeModal }),
        btn(c ? t("save") : t("create"), { cls: "primary", on: (c ? f => f : once)(async () => {  // (editing may end in a dialog left open)
          if (c) {
            const fields = { name: name.value, subject: subj.value, year: year.value, scale_id: scale.value, color, system: sys.value, level: lvl.value, school_type: stype.value, text_language: tlang.value, rounding: roundingField.style.display === "none" ? "" : rounding.value, students_text: studs.value };
            const pv = await api().students_preview(c.id, studs.value);
            if (pv.removed.length || pv.renamed.length) {
              const transfer = await pupilsLeaving(pv, studs.value);
              if (!transfer) return;
              fields.transfer = transfer;
            }
            const saved = await api().update_class(c.id, fields);
            if (saved?.works_to_check) toast(t("act_scale_check", { n: saved.works_to_check }), 12000);  // each also under the bell (#236)
          }
          const made = c ? null : await api().create_class(name.value, subj.value, year.value, scale.value, studs.value, color, sys.value, lvl.value, stype.value, tlang.value, roundingField.style.display === "none" ? "" : rounding.value);
          closeModal();
          if (!c) {
            S.state.settings = await api().set_setting("class_defaults", { system: sys.value, school_type: stype.value, scale_id: scale.value, level: lvl.value });
            if (S.syl.catalog.some(x => x.system === sys.value && x.level === lvl.value && x.subject === subj.value)) {
              api().fetch_curriculum(made.id);
              toast(t("cf_fetching"), 4000);
            }
          }
          S.classes = await api().list_classes();
          go({ type: "class", id: c ? c.id : made.id });
        }) }))),
  ]);
}
function classView(c) {
  if (!c) return homeView();
  const subj = S.ref.subjects.find(s => s.id === c.subject);
  const scale = S.ref.scales.find(s => s.id === c.scale_id);
  return h("div", { class: "page" },
    h("div", { class: "head" },
      h("div", {}, h("div", { class: "crumb" }, [nm(subj?.short || subj?.name), c.year, (subj?.text_languages || []).length > 1 ? window.I18N[classTextLang(c)]?._name : ""].filter(Boolean).join(" · ")), h("h1", { class: "ctag" }, cdot(c), c.name)),
      h("div", { class: "row" }, btn(t("c_edit_class"), { icon: "edit", on: () => editClass(c.id) }),
        // deleting: a quiet symbol (as in the assignment), not a big button next to "Edit"
        h("button", { class: "btn iconbtn danger", title: t("delete"), "aria-label": t("delete"), onclick: needPrivate(async () => {
          if (await confirmDelete("class", c.name, classLost(c), c.id)) { await api().delete_class(c.id); S.classes = await api().list_classes(); go(S.classes.length ? { type: "class", id: S.classes[0].id } : { type: "home" }); }
        }) }, icon("trash")))),
    // one column, full width: the assignments first, then the curricula – side by side the curricula's notes were
    // squeezed and the assignments' card stretched to their height
    h("div", { class: "classcards" },
      h("div", { class: "card" },
        h("div", { class: "row between" }, h("h3", {}, t("c_assignments")),
          h("div", { class: "row", style: "gap:var(--sp-2)" }, btn(t("qc_button"), { cls: "sm primary", icon: "sparkle", on: () => quickcheck(c.id) }), hint("h_qc"),
            btn(t("new_assignment"), { cls: "sm", icon: "plus", id: "newAssignBtn", on: () => assignmentForm(c.id) }))),
        c.assignments.length ? h("table", { class: "t", id: "assignList" }, h("tbody", {}, c.assignments.map(a => h("tr", { class: "click", onclick: () => go({ type: "assignment", id: a.id }) },
          h("td", {}, h("b", {}, a.title),  // the same goal strip as inside the assignment + the next step in words
            h("div", { class: "goalbar" }, (a.stages || []).map((g, i) => h("i", { class: "g" + g, title: `${c.students[i]?.name || ""}: ${t("gl_st_" + STAGES[g])}` }))),
            h("div", { class: "small muted" }, nextStep(a.progress, c.students.length))),
          h("td", { class: "muted small" }, fmtDate(a.date)),
          h("td", { class: "n small" }, `${a.progress.confirmed}/${c.students.length}`)))))
          : h("p", { class: "muted" }, t("c_no_assignments"))),
      h("div", { class: "card", "data-drop": "curriculum" },
        h("div", { class: "row between" }, h("h3", {}, t("c_curricula")), btn(t("c_curr_upload"), { cls: "sm", icon: "upload", on: () => curriculumDialog() })),
        // the subject's criteria are not done yet (#110): said where the curriculum is
        S.ref.subjects.find(x => x.id === c.subject)?.criteria_ready === false
          ? h("div", { class: "note warn small", style: "margin:var(--sp-2) 0" }, icon("alert"), h("span", {}, t("c_subj_wip"))) : null,
        dropHint(),
        explain("curr_lead", () => h("p", { class: "small muted ex", style: "margin:0 var(--sp-6) 0 0" }, t("c_curr_lead"))),
        officialOffer(c),
        c.curricula.length ? c.curricula.map(cu => [h("div", { class: "row between", style: "padding:var(--sp-3) 0;border-top:1px solid var(--line);align-items:flex-start" },
          h("div", { class: "row", style: "align-items:flex-start;flex:1;flex-wrap:nowrap" }, icon("book"), h("div", {}, h("b", {}, cu.title),
            h("div", { class: "small muted" }, cu.source?.descriptors_only ? t("c_curr_descr_only", { p: cu.pages })  // level descriptors only (#109)
              : t("c_curr_items", { n: cu.items.length, p: cu.pages }), cu.edited ? " · " + t("c_curr_edited") : "",
              cu.organised ? " · " + t("cu_summary", { t: cu.items.filter(x => x.kind === "topic").length, s: cu.items.filter(x => x.kind === "skill").length }) : ""),
            cu.items.length && !cu.organised && cu.complete !== false ? h("div", { class: "note", style: "margin-top:var(--sp-2);align-items:center" }, icon("info"),
              h("span", { style: "flex:1" }, t("cu_not_ordered")),
              btn(t("cu_order"), { cls: "sm", icon: "sparkle", on: () => api().organise_curriculum(c.id, cu.id) })) : null,
            !cu.source?.descriptors_only && (cu.complete === false || !cu.items.length) ? h("div", { class: "note", style: "margin-top:var(--sp-2);align-items:center" }, icon("alert"),
              h("span", { style: "flex:1" }, !cu.items.length ? t("c_curr_empty") : (cu.skipped || []).length
                ? t("c_curr_skipped", { p: cu.skipped.map(([a, b]) => a === b ? a : `${a}–${b}`).join(", ") }) : t("c_curr_incomplete")),
              btn(t("c_curr_reindex"), { cls: "sm primary", icon: "sparkle", on: () => api().reindex_curriculum(c.id, cu.id) })) : null,
            h("div", { class: "small muted" }, cu.source?.official
              ? [t("c_curr_official", { host: new URL(cu.source.url).host, date: cu.source.retrieved }), " ", h("button", { class: "link", onclick: () => api().open_url(cu.source.url) }, t("c_curr_open")),
                 // only in another language (Music: English, Ancient Greek: Greek) – the teacher is told (#108)
                 cu.source.lang && cu.source.lang !== c.text_language_eff ? h("div", {}, icon("info"), " ", t("c_curr_other_lang", { lang: langName(cu.source.lang) })) : null]
              : t("c_curr_uploaded")))),
          h("div", { class: "row", style: "gap:var(--sp-1)" },
            btn(t("c_curr_edit"), { cls: "sm", icon: "edit", on: () => curriculumEditor(c, cu) }),
            tablesLine(c, cu),
            h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { if (!await ask(t("confirm_delete_curriculum", { n: cu.title || "" }), true)) return; await api().remove_curriculum(c.id, cu.id); refreshSoon(); } }, icon("trash")))),
          h("div", { class: "gradbox", id: "grad-" + cu.id })])  // its assessment parts, full width below it
          // without an official curriculum to fetch, the note above already says to upload one – one note, not two (#138)
          : (S.syl.catalog.some(x => x.system === c.system && x.level === c.level && x.subject === c.subject) || !c.system || c.system === "other"
            ? h("div", { class: "note" }, icon("info"), t("c_curr_none")) : null),
        c.curricula.length ? h("div", { id: "gradMissing" }) : null)),
    h("div", { class: "card", style: "margin-top:var(--sp-4)" },
      h("div", { class: "row between" }, h("h3", {}, t("c_students", { n: c.students.length })), btn(t("c_edit_students"), { cls: "sm", icon: "edit", on: () => editClass(c.id) })),
      isPublic() ? h("div", {}, h("div", { class: "tags" }, c.students.length ? c.students.map(s => ptag(s.name)) : "–"), h("div", { class: "note", style: "margin-top:var(--sp-3)" }, icon("lock"), t("pv_names_hidden")))
        : pseudoTable(c)),
    privacyCard(c));
}
// The assessment parts of the curricula – descriptor tables, grading scales, marking sheets, operators – as their own
// category below each curriculum; a click shows the original pages. None anywhere: a note that they are often a
// separate document, with the upload at hand.
const GRAD_ICON = { descriptors: "scale", scale: "scale", sheet: "clipboard", operators: "book", general: "scale" };
async function fillGrading(c) {
  let g;
  try { g = await api().curriculum_grading(c.id); } catch { return; }
  if (S.view.type !== "class" || S.view.id !== c.id) return;  // another class is on the screen by now
  let any = false;
  for (const cu of c.curricula) {
    const box = document.getElementById("grad-" + cu.id), info = g[cu.id];
    if (!box || !info) continue;
    any = any || info.doc || info.sections.length > 0;
    if (!info.sections.length && !info.doc) continue;
    box.replaceChildren(
      h("div", { class: "lt small", style: "margin-top:var(--sp-2);font-weight:600" }, icon("scale"), t(info.doc ? "gr_doc" : "gr_title"), hint("h_grading")),
      h("div", { class: "gradlist" }, (info.sections.length ? info.sections : [{ title: cu.title, kind: "scale", pages: Array.from({ length: cu.pages }, (_, i) => i + 1) }]).map(sec =>
        h("button", { class: "gradchip", title: (sec.parts || []).join(" · ") || sec.title, onclick: () => gradingViewer(c, cu, sec) },
          icon(GRAD_ICON[sec.kind] || "scale"), h("span", { class: "ell" }, sec.title),
          h("span", { class: "small muted" }, t("gr_kind_" + sec.kind)),
          h("span", { class: "small muted" }, sec.pages.length > 1 ? t("gr_pages", { a: sec.pages[0], b: sec.pages[sec.pages.length - 1] }) : t("gr_page", { a: sec.pages[0] }))))));
  }
  const miss = document.getElementById("gradMissing");
  if (miss && !any) miss.replaceChildren(h("div", { class: "note", style: "margin-top:var(--sp-3);align-items:center" }, icon("scale"),
    h("span", { style: "flex:1" }, t("gr_missing")), btn(t("c_curr_upload"), { cls: "sm", icon: "upload", on: () => curriculumDialog() })));
}
// The pages one below the other in (nearly) the whole window, each at its full height; zoom as in the photo view:
// − / Seite / Breite / +, and Ctrl + mouse wheel. Opens at "Breite", so small table print can be read at once (#67).
let gradZoom = "width";
function gradingViewer(c, cu, sec) {
  const imgs = sec.pages.map(pg => h("figure", { class: "gradpage" }, h("div", { class: "spin" }), h("figcaption", { class: "small muted" }, t("gr_page", { a: pg }))));
  const box = h("div", { class: "gradpages" }, imgs);
  const fit = () => {  // each picture sized to the chosen zoom; wider than the window → scroll sideways
    const cs = getComputedStyle(box), pad = (a, b) => parseFloat(cs[a]) + parseFloat(cs[b]);
    const W = box.clientWidth - pad("paddingLeft", "paddingRight") - 2, H = box.clientHeight - pad("paddingTop", "paddingBottom") - 30;
    for (const im of box.querySelectorAll("img")) {
      const ar = (im.naturalWidth || 1) / (im.naturalHeight || 1);
      const page = Math.min(W, H * ar);
      im.style.width = Math.round(gradZoom === "page" ? page : gradZoom === "width" ? W : W * gradZoom) + "px";
    }
    for (const b of seg.querySelectorAll("[data-z]")) b.classList.toggle("on", b.dataset.z === String(gradZoom));
    pct.textContent = typeof gradZoom === "number" ? Math.round(gradZoom * 100) + " %" : "";
    pct.hidden = typeof gradZoom !== "number";
  };
  const step = d => { const now = typeof gradZoom === "number" ? gradZoom : 1; gradZoom = Math.min(4, Math.max(.5, Math.round((now + d) * 4) / 4)); fit(); };
  const pct = h("span", { class: "small muted", style: "min-width:3.5em;text-align:right" });
  const seg = h("div", { class: "seg" },
    h("button", { title: t("doc_zoom_out"), "aria-label": t("doc_zoom_out"), onclick: () => step(-.25) }, "−"),
    h("button", { "data-z": "page", onclick: () => { gradZoom = "page"; fit(); } }, t("ph_z_page")),
    h("button", { "data-z": "width", onclick: () => { gradZoom = "width"; fit(); } }, t("ph_z_width")),
    h("button", { title: t("doc_zoom_in"), "aria-label": t("doc_zoom_in"), onclick: () => step(.25) }, "+"));
  box.addEventListener("wheel", e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); step(e.deltaY < 0 ? .25 : -.25); }, { passive: false });
  modal(() => [
    h("h2", { class: "lt" }, icon(GRAD_ICON[sec.kind] || "scale"), sec.title),
    h("div", { class: "row between", style: "gap:var(--sp-3);flex-wrap:wrap" },
      h("p", { class: "small muted", style: "margin:0" }, cu.title, " · ", t("gr_kind_" + sec.kind), sec.parts?.length ? " · " + sec.parts.join(" · ") : ""),
      h("div", { class: "row", style: "gap:var(--sp-2)" }, pct, seg)),
    box], "wide docpages");
  fit();
  const onResize = () => { if (!box.isConnected) return removeEventListener("resize", onResize); fit(); };
  addEventListener("resize", onResize);
  (async () => {  // one page after the other: the first is there at once, the rest follow while reading
    for (const [i, pg] of sec.pages.entries()) {
      if (!imgs[i].isConnected) return;  // closed meanwhile
      const src = await api().curriculum_page(c.id, cu.id, pg).catch(() => null);
      const img = src ? h("img", { src, alt: t("gr_page", { a: pg }) }) : null;
      img?.addEventListener("load", fit);
      imgs[i].firstChild.replaceWith(img || h("div", { class: "note" }, t("gr_no_image")));
    }
  })();
}
// Pseudonym ↔ name: makes anonymised marking traceable (private mode only)
function pseudoTable(c) {
  const box = h("div", {}, h("div", { class: "tags" }, c.students.length ? c.students.map(s => ptag(s.name)) : "–"));
  if (!S.priv.has_pin && !c.students.length) return box;
  const det = h("details", { style: "margin-top:var(--sp-2)" }, h("summary", { class: "small", style: "cursor:pointer" }, h("span", { class: "lt" }, t("pv_table"), hint("h_pseudo"))));
  det.addEventListener("toggle", async () => {
    if (!det.open || det.querySelector("table")) return;
    const rows = await api().pseudonym_table(c.id);
    det.append(h("table", { class: "t", style: "margin-top:var(--sp-2);max-width:460px" }, h("tbody", {}, rows.map(r => h("tr", {}, h("td", {}, ptag(r.label)), h("td", { class: "muted", style: "width:24px;text-align:center" }, "↔"), h("td", {}, ptag(r.name)))))));
  });
  box.append(det);
  return box;
}
// Data protection helpers: backup, deletion date, delete photos only
// Earlier saved states of a class (automatic, daily and before big AI jobs) – put the class back with one click
async function snapshotsDialog(c) {
  const list = await api().list_snapshots(c.id);
  const reason = r => t("snap_" + (r || "daily").replace(/-/g, "_")) || r;
  modal(() => [h("h2", { class: "lt" }, icon("undo"), t("snap_title")), h("p", { class: "small muted ex" }, t("snap_lead")),
    list.length ? h("div", { class: "ailog" }, list.map(s => h("div", { class: "ailogrow" },
      h("span", { style: "min-width:150px" }, `${fmtDate(s.date)} ${s.time}`), h("span", { class: "small muted", style: "flex:1" }, reason(s.reason)),
      btn(t("snap_restore"), { cls: "sm", on: needPrivate(async () => {
        if (!await ask(t("snap_confirm", { d: `${fmtDate(s.date)} ${s.time}` }))) return;
        const r = await api().restore_snapshot(c.id, s.name); closeModal();
        S.classes = await api().list_classes(); renderView();
        const told = [["snap_done", 0], ["snap_done_no_photo", r.no_photo], ["snap_done_to_bin", r.to_bin]].filter(([k, n]) => n || k === "snap_done");
        told.forEach(([k, n]) => note(k, { n }));
        toast(told.map(([k, n]) => t(k, { n })).join(" "), told.length > 1 ? 12000 : 5000);
      }) }))))
    : h("p", { class: "muted" }, t("snap_none"))]);
}
// Backup to take away: with a password it is encrypted and opens on any computer with PenPal
function backupClass(classId) {
  const pw = h("input", { type: "password", placeholder: t("bk_pw_ph"), autocomplete: "new-password" });
  const go = async () => { closeModal(); const f = await api().backup_class(classId, pw.value); if (f) toast(t(pw.value ? "bk_done_pw" : "dp_backup_done", { f: f.split(/[\\/]/).pop() }), 8000); };
  pw.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  modal(() => [h("h2", { class: "lt" }, icon("download"), t("dp_backup")), h("p", { class: "small muted" }, t("bk_lead")),
    F(t("bk_pw"), "h_bk_pw", pw),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), btn(t("bk_save"), { cls: "primary", icon: "download", on: go }))]);
}
async function restoreBackup() {
  const b = await api().pick_backup();
  if (!b) return;
  const run = async pwd => {
    const r = await api().restore_class(b.path, pwd || "");
    if (!r.ok) { tell(r.key); return; }
    closeModal(); tell("dp_restored", { name: r.class.name }); openApp();
  };
  if (!b.password) return run("");
  const pw = h("input", { type: "password", placeholder: t("bk_pw_ph") });
  pw.addEventListener("keydown", e => { if (e.key === "Enter") run(pw.value); });
  modal(() => [h("h2", { class: "lt" }, icon("lock"), t("dp_restore")), F(t("bk_pw"), null, pw),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), btn(t("dp_restore"), { cls: "primary", on: () => run(pw.value) }))]);
}
// Encrypted data, but the key is not on this computer: load the saved copy (nothing can be read without it)
function keyMissing() {
  modal(() => [h("h2", { class: "lt" }, icon("lock"), t("enc_missing_title")), h("p", {}, t("enc_missing_lead")),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" },
      btn(t("enc_key_load"), { cls: "primary", icon: "upload", on: async () => {
        const r = await api().import_key();
        if (!r.ok) { if (r.key) tell(r.key); return; }
        S.state = await api().get_state(); closeModal();
        if (S.state.key_missing) return keyMissing();
        if (r.note) tell(r.note, {}, 10000); else toast(t("enc_key_loaded"), 4000);
        openApp();
      } }))]);
}
// Encryption at rest – on/off, and keeping the key safe
function encryptionBlock() {
  const box = h("div", { class: "stack" }, h("div", { class: "small muted" }, "…"));
  api().encryption_state().then(st => box.replaceChildren(
    h("div", { class: "row between" }, h("div", { style: "flex:1" }, h("h3", { class: "lt" }, t("enc_title"), hint("h_enc")),
      h("div", { class: "small muted" }, t(st.todo ? "enc_todo_" + st.todo : st.on ? "enc_on_sub" : "enc_off_sub")),
      st.failed && !st.todo ? h("div", { class: "small muted" }, t("enc_failed_sub", { n: st.failed })) : null),
      toggle(t(st.on ? "enc_on" : "enc_off"), null, st.on, needPrivate(async on => {
        if (!await ask(t(on ? "enc_confirm_on" : "enc_confirm_off"))) { showSettings(); return; }
        const r = await api().set_encryption(on); closeModal();
        if (!r.ok) tell(r.key, {}, 15000);
      }))),
    st.on || st.key ? h("div", { class: "note", style: "align-items:center" }, icon("alert"), h("span", { style: "flex:1" }, t("enc_key_warn")),
      btn(t("enc_key_save"), { cls: "sm", icon: "download", on: needPrivate(async () => { const f = await api().export_key(); if (f) toast(t("enc_key_saved"), 6000); }) }),
      btn(t("enc_key_load"), { cls: "sm ghost", icon: "upload", on: async () => { const r = await api().import_key(); if (r.ok) toast(t("enc_key_loaded"), 5000); else if (r.key) tell(r.key); } })) : null));
  return box;
}
function privacyCard(c) {
  const date = dateField(c.delete_after || "", async v => { await api().update_class(c.id, { delete_after: v }); S.classes = await api().list_classes(); toast(t("s_saved")); });
  return h("div", { class: "card", style: "margin-top:var(--sp-4)" },
    h("h3", { class: "lt" }, t("dp_title"), hint("h_dp")),
    h("div", { class: "row fields", style: "gap:var(--sp-3)" },
      F(t("dp_delete_after"), "h_dp_date", date),
      btn(t("dp_backup"), { icon: "download", on: needPrivate(() => backupClass(c.id)) }),
      btn(t("snap_btn"), { icon: "undo", on: () => snapshotsDialog(c) }), hint("h_snap"),
      h("div", { class: "spacer" }),  // deleting stands apart from saving
      btn(t("dp_photos"), { cls: "ghost danger", icon: "image", on: needPrivate(async () => {
        if (!await ask(t("dp_photos_confirm"), true)) return;
        const n = await api().delete_photos(c.id); toast(t("dp_photos_done", { n }), 4000);
      }) })));
}
// "Fetch the current official curriculum" – offered when the class's system/level/subject is in the catalogue
function langName(code) {
  try { return new Intl.DisplayNames([S.lang], { type: "language" }).of(code); } catch { return code; }
}
// the criteria and level descriptors a curriculum brings along (#110): read word for word, confirmed by the teacher
function tablesLine(c, cu) {
  const st = cu.descriptors_state, tabs = cu.descriptor_tables || [];
  const n = tabs.reduce((x, tb) => x + tb.criteria.length, 0);
  const again = btn(t("dtab_search"), { cls: "sm", icon: "search", on: async e => {  // also after none/error: correctable
    e.currentTarget.disabled = true; await api().read_curriculum_tables(c.id, cu.id); refreshSoon(); } });
  if (!st) return again;
  if (st === "error") return h("span", { class: "small row", title: cu.descriptors_error || "" }, icon("alert"), " ", t("dtab_error"), again);
  if (st === "none") return h("span", { class: "small muted row" }, t("dtab_none"), again);
  const label = st === "found" ? t("dtab_found", { n }) : st === "confirmed" ? t("dtab_confirmed", { n }) : t("dtab_rejected");
  const now = btn(label, { cls: st === "found" ? "sm primary" : "sm", icon: "list", on: () => tablesDialog(c, cu) });
  return cu.descriptor_tables_newer ? [now, btn(t("dtab_newer"), { cls: "sm primary", icon: "list", on: () => tablesDialog(c, cu, true) })] : now;
}
// Tables an older PenPal read are read again, once per session (#292): the teacher is told when the result is another one
const TABLES_CHECKED = new Set();
async function checkTables(cid) {
  if (TABLES_CHECKED.has(cid)) return;
  TABLES_CHECKED.add(cid);
  const { newer } = await api().check_curriculum_tables(cid);
  if (!newer.length) return;
  toast(t("dtab_newer_toast", { title: newer.join(", ") }), 9000);
  refreshSoon();
}
async function tablesDialog(c, cu, newer = false) {
  // every table found – also those left out before, so a choice can be changed (#110); newer: a better reading (#292)
  const before = cu.descriptor_tables_found || cu.descriptor_tables || [];
  const bands = await api().descriptor_bands(c.id), tabs = newer ? cu.descriptor_tables_newer : before;
  const keep = new Set((newer ? null : cu.descriptors_kept) ?? await api().suggested_curriculum_tables(c.id, cu.id, newer));
  const had = newer ? before.flatMap(tb => tb.criteria) : [];
  const old = (cr, b) => had.find(x => x.name === cr.name)?.descriptors[b];
  const other = cr => newer && Object.entries(cr.descriptors).some(([b, txt]) => old(cr, b) !== txt);
  modal(() => [h("h2", { class: "lt" }, t("dtab_title")),
    h("p", { class: "small muted" }, t("dtab_lead", { title: cu.title || "" })),
    newer ? h("div", { class: "note accent", style: "margin:var(--sp-2) 0" }, icon("info"), h("span", {}, t("dtab_newer_lead"))) : null,
    tabs.map((tb, i) => h("div", { class: "card", style: "margin:var(--sp-2) 0" },
      h("label", { class: "row" }, h("input", { type: "checkbox", checked: keep.has(i), onchange: e => e.target.checked ? keep.add(i) : keep.delete(i) }),
        h("b", {}, tb.criteria.map(cr => cr.name || "–").join(" · ")), h("span", { class: "small muted" }, " " + (tb.cycle ? t("dtab_cycle", { n: tb.cycle }) + " · " : "") + t("dtab_page", { p: tb.page }))),
      tb.criteria.map(cr => h("details", { class: "small" }, h("summary", { style: "cursor:pointer" }, cr.name || "–", other(cr) ? [" ", h("span", { class: "badge" }, t("dtab_other"))] : null),
        h("table", { class: "t" }, Object.entries(cr.descriptors).map(([b, txt]) =>
          h("tr", {}, h("td", { style: "white-space:nowrap;vertical-align:top" }, h("b", {}, bands[b] || b)), h("td", {}, txt || "–",
            newer && old(cr, b) !== undefined && old(cr, b) !== txt ? h("div", { class: "muted" }, t("dtab_before"), " ", old(cr, b) || "–") : null)))))))),
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:var(--sp-3)" },
      btn(t("cancel"), { on: closeModal }),
      newer ? btn(t("dtab_stay"), { on: async () => { await api().keep_curriculum_tables(c.id, cu.id); closeModal(); refreshSoon(); } }) : null,
      btn(t("dtab_keep"), { cls: "primary", icon: "check", on: async () => { await api().confirm_curriculum_tables(c.id, cu.id, [...keep], newer); closeModal(); refreshSoon(); } }))], "wide");
}
function officialOffer(c) {
  const e = S.syl.catalog.find(x => x.system === c.system && x.level === c.level && x.subject === c.subject);
  if (!e) return c.system && c.system !== "other" ? h("div", { class: "note", style: "margin:var(--sp-2) 0" }, icon("info"),
    t(c.system === "es" ? "c_curr_no_catalog_es" : "c_curr_no_catalog_for", { sys: sysOf(c) || "–" })) : null;
  const have = c.curricula.some(cu => cu.source?.official && cu.title === e.title);
  return h("div", { class: "note accent", style: "margin:var(--sp-2) 0;align-items:center" }, icon("download"),
    h("div", { style: "flex:1" }, h("b", {}, e.title), h("div", { class: "small ex" }, have ? t("c_curr_have") : t("c_curr_fetch_sub"))),
    btn(have ? t("c_curr_refetch") : t("c_curr_fetch"), { cls: have ? "sm" : "sm primary", icon: "download", on: () => api().fetch_curriculum(c.id) }),
    hint("h_fetch"));
}
// Teacher corrects what was found: edit codes/titles, delete, add (only with a sentence that is really in the document)
async function curriculumEditor(c, cu) {
  let items = JSON.parse(JSON.stringify(await api().curriculum_items(c.id, cu.id)));
  const list = h("div", { class: "checklist", style: "max-height:46vh" });
  const ordered = items.some(it => it.kind);
  // in order: per year the topics, each followed by its contents and skills; then what has no topic; then the rest
  const myYear = (c.year || "").replace(/\s/g, "").toUpperCase();
  const rank = it => (it.year && it.year.toUpperCase() === myYear ? 0 : it.year ? 1 : 2);
  const kindRank = { topic: 0, content: 1, skill: 1, assessment: 3, key: 4, other: 5 };
  const sorted = () => {
    if (!ordered) return items.map((it, i) => [it, i, 0]);
    const out = [], idx = new Map(items.map((it, i) => [it, i]));
    const byYear = [...items].sort((a, b) => rank(a) - rank(b) || (a.year || "").localeCompare(b.year || "", undefined, { numeric: true }) || (kindRank[a.kind] ?? 2) - (kindRank[b.kind] ?? 2) || a.page - b.page);
    for (const it of byYear) {
      if (it.kind === "topic") { out.push([it, idx.get(it), 0]); items.filter(k => k.parent === it.uid && k !== it).forEach(k => out.push([k, idx.get(k), 1])); }
    }
    for (const it of byYear) if (!out.some(r => r[0] === it)) out.push([it, idx.get(it), 0]);
    return out;
  };
  const topicsOf = it => items.filter(x => x.kind === "topic" && (x.year || "") === (it.year || "") && x !== it);
  const fill = () => list.replaceChildren(...sorted().map(([it, i, depth]) => h("div", { class: "row", style: `padding:var(--sp-2) var(--sp-3);border-bottom:1px solid var(--line);align-items:flex-start;flex-wrap:nowrap;${depth ? "padding-left:calc(var(--sp-3) + 24px)" : ""}` },
    h("input", { type: "text", value: it.code || "", placeholder: "E.3", style: "width:70px", oninput: e => (it.code = e.target.value) }),
    h("div", { style: "flex:1;min-width:0" }, h("input", { type: "text", value: it.title, oninput: e => (it.title = e.target.value) }),
      ordered ? h("div", { class: "row", style: "gap:var(--sp-2);margin-top:var(--sp-1)" },
        h("select", { class: "sm", title: t("cu_kind"), onchange: e => { it.kind = e.target.value; it.kind_by_teacher = true; if (it.kind === "topic") it.parent = null; fill(); } },
          ["topic", "content", "skill", "assessment", "key", "other"].map(k => h("option", { value: k, selected: it.kind === k }, t("cu_k_" + k)))),
        ["content", "skill"].includes(it.kind) ? h("select", { class: "sm", title: t("cu_topic"), style: "max-width:260px", onchange: e => { it.parent = e.target.value || null; it.parent_by_teacher = true; fill(); } },
          h("option", { value: "" }, t("cu_no_topic")), topicsOf(it).map(tp => h("option", { value: tp.uid, selected: it.parent === tp.uid }, tp.title))) : null,
        it.year ? h("span", { class: "badge" }, it.year) : null, it.weeks ? h("span", { class: "small muted" }, it.weeks) : null,
        it.strand ? h("span", { class: "small muted" }, it.strand) : null) : null,
      h("div", { class: "small muted", style: "margin-top:var(--sp-1)" }, `„${it.quote}“ · ${t("s_page", { p: it.page })}`)),
    h("button", { class: "btn iconbtn", title: t("delete"), onclick: () => { items.splice(i, 1); items.forEach(x => { if (x.parent === it.uid) x.parent = null; }); fill(); } }, icon("trash")))));
  fill();
  const nCode = h("input", { type: "text", placeholder: "E.3", style: "width:80px" });
  const nTitle = h("input", { type: "text", placeholder: t("c_ed_title_ph") });
  const nQuote = h("textarea", { rows: 2, placeholder: t("c_ed_quote_ph") });
  const msg = h("div", { class: "small" });
  modal(() => [h("h2", {}, t("c_curr_edit") + " – " + cu.title), h("p", { class: "small muted ex" }, t("c_ed_lead")), list,
    h("h3", { style: "margin-top:var(--sp-4)" }, t("c_ed_add")),
    h("div", { class: "row", style: "flex-wrap:nowrap" }, nCode, nTitle),
    F(t("c_ed_quote"), "h_ed_quote", nQuote), msg,
    h("div", { class: "row between", style: "margin-top:var(--sp-3)" },
      btn(t("c_ed_check_add"), { icon: "plus", on: async () => {
        const page = await api().check_quote(c.id, cu.id, nQuote.value);
        if (!page) { msg.replaceChildren(icon("alert"), " ", t("c_ed_not_found")); return; }
        items.push({ code: nCode.value.trim(), title: nTitle.value.trim() || nQuote.value.trim().slice(0, 80), quote: nQuote.value.trim(), page,
          ...(ordered ? { kind: "topic", kind_by_teacher: true } : {}) });
        nCode.value = nTitle.value = nQuote.value = ""; msg.replaceChildren(icon("check"), " ", t("c_ed_added", { p: page })); fill();
      } }),
      h("div", { class: "row" }, btn(t("cancel"), { on: closeModal }),
        btn(t("save"), { cls: "primary", on: async () => { await api().save_curriculum_items(c.id, cu.id, items); closeModal(); refreshSoon(); } })))], "wide");
}
async function curriculumDialog(path = null) {
  const paths = path ? [].concat(path) : await api().pick_documents();  // one path or several (dropped)
  if (!paths.length) return;
  const cid = currentClassId();
  if (paths.length > 1) {  // several curricula: each gets its file name as title (can be renamed later)
    for (const p of paths) await api().add_curriculum(cid, p, p.split(/[\\/]/).pop().replace(/\.[^.]+$/, ""));
    toast(t("multi_queued", { n: paths.length }), 4000);
    return;
  }
  path = paths[0];
  const title = h("input", { type: "text", placeholder: t("c_curr_title_ph"), value: path.split(/[\\/]/).pop().replace(/\.[^.]+$/, "") });
  modal(() => [h("h2", {}, t("c_curr_upload")), h("p", { class: "muted small ex" }, t("c_curr_lead")),
    F(t("a_title"), "h_curr_title", title),
    h("div", { class: "row end", style: "margin-top:var(--sp-4)" }, btn(t("cancel"), { on: closeModal }),
      btn(t("c_curr_upload"), { cls: "primary", icon: "upload", on: async () => { closeModal(); await api().add_curriculum(cid, path, title.value); } }))]);
}

// ================================================================ assignment
function assignmentForm(classId) {
  const title = h("input", { type: "text", placeholder: t("a_title_ph") });
  const date = dateField(new Date().toISOString().slice(0, 10));
  modal(() => [h("h2", {}, t("new_assignment")),
    h("div", { class: "grid2" }, F(t("a_title"), "h_assign_title", title), F(t("a_date"), "h_date", date)),
    h("div", { class: "row end", style: "margin-top:var(--sp-4)" }, btn(t("cancel"), { on: closeModal }),
      btn(t("create"), { cls: "primary", on: once(async () => {
        if (!date.valid()) { date.focus(); toast(t("date_invalid")); return; }  // a half-typed date is not silently dropped
        const a = await api().create_assignment(classId, title.value, date.iso());
        closeModal();
        S.classes = await api().list_classes();
        S.tab[a.id] = "setup";
        go({ type: "assignment", id: a.id });
      }) }))]);
}
function copyDialog(a) {
  const cls = h("select", {}, S.classes.map(c => h("option", { value: c.id, selected: c.id === a.class_id }, classLabel(c))));
  const title = h("input", { type: "text", value: a.title });
  const date = dateField(new Date().toISOString().slice(0, 10));
  modal(() => [h("h2", {}, t("cp_title")), h("p", { class: "small muted ex" }, t("cp_lead")),
    h("div", { class: "stack" }, F(t("cp_class"), "h_cp_class", cls), h("div", { class: "grid2" }, F(t("a_title"), "h_assign_title", title), F(t("a_date"), "h_date", date))),
    h("div", { class: "row end", style: "margin-top:var(--sp-4)" }, btn(t("cancel"), { on: closeModal }),
      btn(t("cp_do"), { cls: "primary", icon: "copy", on: once(async () => {
        if (!date.valid()) { date.focus(); toast(t("date_invalid")); return; }
        const n = await afterSaves().copy_assignment(a.id, cls.value, title.value, date.iso());
        closeModal(); S.classes = await api().list_classes(); S.tab[n.id] = "setup"; go({ type: "assignment", id: n.id }); toast(t("cp_done"));
      }) }))]);
}
const TABS = ["setup", "subs", "texts", "assess", "export"];
function tabOf() {
  const a = S.a;
  if (S.tab[a.id]) return S.tab[a.id];
  const p = a.progress;
  if (!a.pages.length) return hasExpectations(a) ? "subs" : "setup";
  if (p.texts > p.checked) return "texts";
  if (p.confirmed < Math.max(p.texts, 1)) return "assess";
  return "export";
}
function hasExpectations(a) { return a.template.blocks.some(b => b.kind === "parts" && b.parts.some(partReady)); }
// a part is ready to be assessed with expectations – or, in an official grid, with its levels (#44)
function partReady(p) { return !!((p.expectations || "").trim() || p.levels?.length); }
// the levels of an official grid criterion, folded (#44)
function gridLevels(p, save = null) {  // save: the teacher may change the wording and the points of a level (#135)
  if (save) return p.levels?.length ? h("details", { class: "small" }, h("summary", { class: "muted", style: "cursor:pointer" }, t("s_grid_levels")),
    p.levels.map(lv => h("div", { class: "row", style: "flex-wrap:nowrap;align-items:flex-start;margin-top:var(--sp-2)" },
      h("input", { type: "text", value: lv[0], style: "width:70px", "aria-label": t("s_max"), oninput: e => { lv[0] = e.target.value; save(); } }),
      h("textarea", { rows: 2, style: "flex:1", "aria-label": t("s_grid_levels"), oninput: e => { lv[1] = e.target.value; save(); } }, lv[1])))) : null;
  return p.levels?.length ? h("details", { class: "small" }, h("summary", { class: "muted", style: "cursor:pointer" }, t("s_grid_levels")),
    h("table", { class: "t" }, p.levels.map(([pts, text]) => h("tr", {}, h("td", { style: "white-space:nowrap" }, h("b", {}, pts)), h("td", {}, text))))) : null;
}
function setTab(tab) { if (S.tab[S.a.id] !== tab) navPush(); S.tab[S.a.id] = tab; renderAssignment(); }
// Keyboard shortcuts at a glance (like Office's list) – opened with "?" or the keyboard symbol
const modKey = () => S.state?.os === "mac" ? "⌘" : t("key_ctrl");
function showKeys() {
  const mod = modKey();
  const row = (keys, what) => h("tr", {}, h("td", { style: "white-space:nowrap;padding-right:var(--sp-4)" }, keys.map(k => h("kbd", {}, k.replace("Ctrl", mod)))), h("td", {}, t(what)));
  const sec = (title, rows) => [h("h4", {}, t(title)), h("table", { class: "keys" }, rows)];
  modal(() => [h("h2", { class: "lt" }, icon("keys"), t("keys_title")),
    sec("keys_all", [row(["Ctrl", "Enter"], "keys_next"), row(["Ctrl", "Z"], "keys_undo"), row(["Ctrl", "Y"], "keys_redo"), row(["Esc"], "keys_esc"), row(["?"], "keys_help"),
      row(["Alt", "←"], "keys_back"), row(["Alt", "→"], "keys_fwd")]),
    sec("tab_texts", [row(["Ctrl", "←"], "keys_prev_pupil"), row(["Ctrl", "→"], "keys_next_pupil"), row(["Ctrl", "Enter"], "keys_checked")]),
    sec("tab_assess", [row(["Ctrl", "↑"], "keys_prev_pupil"), row(["Ctrl", "↓"], "keys_next_pupil"), row(["Ctrl", "Enter"], "keys_confirm")]),
    sec("keys_doc", [row(["←", "→"], "keys_page"), row(["1"], "ph_l_original"), row(["2"], "ph_l_both"), row(["3"], "ph_l_text")])]);
}
// ---------------------------------------------------------------- undo / redo while assessing and setting up
// ("Check texts" has its own, page by page). The "before" of a step is the state last SAVED on the server –
// kept every time an assignment arrives from PenPal (S.a is set), because fields are changed in place while
// the teacher clicks. Undo puts the before back and keeps the current state for redo. Typing in one field counts
// as one step (a 2 s pause starts a new one). Undo works where the change is visible: tasks in "Task & criteria",
// assessments in "Assess".
const UNDO = { back: [], fwd: [], last: 0, key: "", saved: null };
const undoKind = () => ({ setup: "tpl", assess: "assess" })[tabOf()];
function pickAssess(sub) { return Object.fromEntries((S.state.undo_keys || []).map(k => [k, clone(sub?.[k] ?? null)])); }
function savedState(kind, sid) {
  const saved = UNDO.saved?.id === S.a.id ? UNDO.saved : null;
  if (kind === "tpl") return clone(saved ? saved.template : S.a.template);
  return pickAssess(saved ? saved.submissions[sid] : S.a.submissions[sid]);
}
// which task each label stands for in the saved state: a step finds its tasks although their labels changed since (#237)
function taskKeys() { return Object.fromEntries(allParts((UNDO.saved?.id === S.a.id ? UNDO.saved : S.a).template).map(p => [p.id, p.key])); }
function rememberStep(kind, sid = null) {
  const a = S.a, key = `${a.id}|${kind}|${sid}`;
  if (key === UNDO.key && Date.now() - UNDO.last < 2000) { UNDO.last = Date.now(); return; }
  UNDO.back.push({ aid: a.id, kind, sid, state: savedState(kind, sid), keys: taskKeys() });
  if (UNDO.back.length > 100) UNDO.back.shift();
  UNDO.fwd = []; UNDO.key = key; UNDO.last = Date.now();
  updateUndo();
}
async function undoStep(back = true) {
  const kind = undoKind();
  if (!kind) return;
  await flushSaves();  // an edit still waiting to be saved would otherwise come back after the undo
  const from = back ? UNDO.back : UNDO.fwd, to = back ? UNDO.fwd : UNDO.back;
  const i = from.findLastIndex(e => e.aid === S.a?.id && e.kind === kind);
  if (i < 0) return toast(t(back ? "un_nothing" : "re_nothing"));
  const [e] = from.splice(i, 1);
  const a = S.a;
  try { S.a = await restoreStep(e, to); }
  catch (err) {  // nothing to redo; a step whose names are unclear would only stand before the older ones (#241)
    const now = to.pop();
    let half = false;
    for (const sid of e.done || []) await api().restore_assessment(a.id, sid, now.state.subs[sid], now.keys).catch(x => { console.error(x); half = true; });
    if (half) err.says = "err_undo_half";
    else if (errorKey(err) === "err_mask_unmatched") err.says = "err_step_unmatched";
    if (err.says !== "err_step_unmatched") from.splice(i, 0, e);
    updateUndo();
    if (half) await api().get_assignment(a.id).then(x => { S.a = x; renderAssignment(); }).catch(console.error);  // show what is stored now
    throw err;
  }
  if (e.sid) S.sel[a.id] = e.sid;  // show what was undone
  toast(t(back ? "un_done" : "re_done"), 1500);
  renderAssignment();
}
// puts the state of step e back and keeps the present one in `to`; returns the assignment as it is then
async function restoreStep(e, to) {
  const a = S.a;
  UNDO.key = "";
  // "after": the template right after this step was saved – the base for turning back ONLY this step
  if (e.cons) {  // both pupils and the case list back
    to.push({ ...e, keys: taskKeys(), state: { subs: Object.fromEntries(e.sids.map(sid => [sid, pickAssess(a.submissions[sid])])), consistency: clone(a.consistency) } });
    e.done = [];  // the pupils already back, in case the rest fails
    for (const sid of e.sids) { await api().restore_assessment(a.id, sid, e.state.subs[sid], e.keys); e.done.push(sid); }
    return api().update_assignment(a.id, { consistency: e.state.consistency });
  }
  to.push({ ...e, keys: taskKeys(), state: e.kind === "assess" ? pickAssess(a.submissions[e.sid]) : clone(a.template), after: e.state });
  return e.kind === "assess" ? api().restore_assessment(a.id, e.sid, e.state, e.keys)
    // only the teacher's own change is turned back – what PenPal or the chat changed meanwhile stays (merge3)
    : api().update_assignment(a.id, { template: e.state, template_base: e.after || clone(a.template) });
}
// a decision on an inconsistency changes two pupils and the case list at once – one undo step for all of it
function rememberCons(i) {
  const a = S.a, f = a.consistency.flags[i], sids = [f.a, f.b].filter(Boolean).map(x => x.sid);
  const saved = UNDO.saved?.id === a.id ? UNDO.saved : a;
  UNDO.back.push({ aid: a.id, kind: "assess", cons: true, sids, keys: taskKeys(),
    state: { subs: Object.fromEntries(sids.map(sid => [sid, pickAssess(saved.submissions[sid])])), consistency: clone(saved.consistency ?? a.consistency) } });
  UNDO.fwd = []; UNDO.key = ""; updateUndo();
}
function updateUndo() {
  const kind = undoKind();
  const has = list => list.some(e => e.aid === S.a?.id && e.kind === kind);
  const u = $("#undoBtn"), r = $("#redoBtn");
  if (u) u.disabled = !has(UNDO.back);
  if (r) r.disabled = !has(UNDO.fwd);
}
// Redrawing keeps the teacher's place: scroll positions and opened/closed sections survive. Inside the pupil
// pane only while the same pupil is shown; the list, the page and everything else always.
const SCROLLERS = "[id], .lines, .pv, .list, .pane, .chatmsgs, .trpre";
function placeOf(root) {
  const seen = {}, key = el => { const k = el.id || el.className; seen[k] = (seen[k] || 0) + 1; return `${k}#${seen[k]}`; };
  const scroll = { "": root.scrollTop };
  root.querySelectorAll(SCROLLERS).forEach(el => { const k = key(el); if (el.scrollTop) scroll[k] = [el.scrollTop, !!el.closest(".pane")]; });
  const open = {}, dseen = {};
  root.querySelectorAll("details").forEach(d => { const k = d.querySelector("summary")?.textContent || ""; dseen[k] = (dseen[k] || 0) + 1; open[`${k}#${dseen[k]}`] = d.open; });
  return { scroll, open };
}
function restorePlace(root, place, samePane) {
  const seen = {}, key = el => { const k = el.id || el.className; seen[k] = (seen[k] || 0) + 1; return `${k}#${seen[k]}`; };
  const dseen = {};
  root.querySelectorAll("details").forEach(d => { const k = d.querySelector("summary")?.textContent || ""; dseen[k] = (dseen[k] || 0) + 1;
    const o = place.open[`${k}#${dseen[k]}`]; if (o != null && (samePane || !d.closest(".pane"))) d.open = o; });
  root.querySelectorAll(SCROLLERS).forEach(el => { const v = place.scroll[key(el)]; if (v && (samePane || !v[1])) el.scrollTop = v[0]; });
  root.scrollTop = place.scroll[""];
}
// The control the teacher just used keeps the focus after a redraw (the same kind of control at the same place) –
// without scrolling to it: nothing jumps when something is chosen, ticked or switched.
const FOCUSABLE = "input, button, select, textarea, [tabindex]";
function focusOf(root) {
  const a = document.activeElement;
  if (!a || !root.contains(a)) return null;
  return { i: [...root.querySelectorAll(FOCUSABLE)].indexOf(a), sig: focusSig(a) };
}
// what makes a control "the same one" after a redraw: its kind and what it says – not only its place in the page
const focusSig = el => [el.tagName, el.type || "", el.id, el.className, el.getAttribute("placeholder") || "", el.title || "",
  el.getAttribute("aria-label") || "", el.tagName === "BUTTON" ? el.textContent : ""].join("|");
function restoreFocus(root, f) {
  if (!f || f.i < 0) return;
  const el = root.querySelectorAll(FOCUSABLE)[f.i];
  if (el && focusSig(el) === f.sig && !el.classList.contains("askin")) el.focus({ preventScroll: true });  // (askin opens the chat)
}
// Swap the content of a view; drawn again as the same view (same key), the place and the focus stay
function swapView(root, node, key) {
  const same = key && root.dataset.view === key;
  const place = same ? placeOf(root) : null, focus = same ? focusOf(root) : null;
  root.replaceChildren(...[].concat(node));
  root.dataset.view = key || "";
  if (same) {
    restorePlace(root, place, true);
    restoreFocus(root, focus);
    requestAnimationFrame(() => restorePlace(root, place, true));  // again once pictures have their height
  }
}
// What is worked out from points, grades and progress (percent, grades, lists, the step button) is made with
// counted(draw). After a save or a job showCounted() draws all of it anew where it stands; the fields the teacher
// types in stay. draw reads S.a itself; what has not changed is left alone (a click under way still lands on it).
function counted(draw) {
  const el = draw() || h("span", { hidden: true });
  el.dataset.counted = ""; el.draw = draw;
  return el;
}
function showCounted() {
  if (S.view.type !== "assignment" || S.view.id !== S.a?.id) return;
  for (const el of $$("#main [data-counted]")) {
    if (!el.isConnected) continue;
    const now = counted(el.draw), top = el.scrollTop, focus = focusOf(el);
    if (now.isEqualNode(el)) continue;
    if (focus && ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName)) { refreshWhenLeft(document.activeElement); continue; }
    el.replaceWith(now);
    now.scrollTop = top;
    restoreFocus(now, focus);
  }
  updateUndo();
}
// Changing one pupil's assessment by typing: in the window at once, saved after a pause; then the numbers follow
// – unless the teacher has gone to another assignment meanwhile
function assessSaver(aid, sid, ms) {
  const show = p => { const sub = S.a?.id === aid && S.a.submissions[sid]; if (sub) sub.assessment = mergeDeep(sub.assessment, p); };
  const save = debouncePatch(async (p, answered) => {
    const a = await api().update_assessment(aid, sid, p);
    answered();
    if (S.a?.id === aid) { S.a = a; showCounted(); }
  }, ms, show);
  return p => { rememberStep("assess", sid); save(p); };
}
// ---------------------------------------------------------------- the goal in view: one feedback sheet per pupil
const STAGES = ["none", "photo", "read", "checked", "assessed", "done"];
function stageOf(sub) {
  if (sub?.confirmed) return 5;
  if (sub?.assessment) return 4;
  if (sub?.transcript_status === "checked") return 3;
  if (sub?.transcript) return 2;
  if (sub?.pages?.length) return 1;
  return 0;
}
// What is next for an assignment, in words (class overview)
function nextStep(p, n) {
  if (!p.photos) return t("nx_photos");
  if (p.unsorted) return t("nx_sort", { n: p.unsorted });
  if (p.texts > p.checked) return t("nx_check", { n: p.texts - p.checked });
  if (p.assessed < p.texts) return t("nx_assess", { n: p.texts - p.assessed });
  if (p.assessed > p.confirmed) return t("nx_confirm", { n: p.assessed - p.confirmed });
  return p.confirmed ? t("nx_done") : "";
}
// The progress of an assignment in words – the hover text of the thin progress line (#92), nothing of the former
// progress card left out: "Ziel: 6 Rückmeldebögen · 1 von 6 fertig · 1 bewertet (zu bestätigen) · …"
function goalText(a) {
  const studs = a.class.students, st = studs.map(s => stageOf(a.submissions[s.id]));
  const count = k => st.filter(x => x === k).length;
  return [t("gl_goal", { n: studs.length }), t("gl_done", { n: count(5), m: studs.length }),
    ...[[4, "gl_assessed"], [3, "gl_checked"], [2, "gl_read"], [1, "gl_photo"], [0, "gl_none"]]
      .filter(([k]) => count(k)).map(([k, key]) => t(key, { n: count(k) }))].join(" · ");
}
// one thin line under the head: a segment per pupil in the colour of the stage
function goalLine(a) {
  const studs = a.class.students;
  if (!studs.length) return null;
  const say = goalText(a);
  return h("div", { class: "goalline", role: "img", "aria-label": say, title: say },
    // the segments carry no hover text of their own, so pointing anywhere on the line shows the whole summary
    studs.map(s => h("i", { class: "g" + stageOf(a.submissions[s.id]) })));
}
// The feedback sheet as it will look – with placeholders, before (or without) any assessment
function sheetPreview(a) {
  const demo = "__preview__", dots = "…";
  const parts = a.template.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  const fake = {
    parts: Object.fromEntries(parts.map(p => [p.id, { points: dots, positives: [t("pv_pos")], negatives: [t("pv_neg")], comment: t("pv_comment", { id: p.id }) }])),
    feedback: { overall: t("pv_overall"), strengths: [t("pv_pos")], development: [t("pv_neg")],
      language: Object.fromEntries((a.template.language?.categories || []).map(c => [c.id, dots])) },
  };
  const res = { parts: Object.fromEntries(parts.map(p => [p.id, { points: dots, percent: dots, grade: { label: dots } }])),
    criteria: Object.fromEntries((a.template.criteria || []).map(c => [c.id, { percent: dots, band: dots, grade: { label: dots } }])),
    final: { label: dots, percent: dots } };
  const pa = { ...a, preview: true, submissions: { [demo]: { assessment: fake } }, results: { [demo]: res }, criteria_changed: {} };
  const sheet = feedbackSheet(pa, demo);
  modal(() => [h("h2", { class: "lt" }, icon("eye"), t("gl_preview_title")), h("p", { class: "small muted" }, t("gl_preview_lead")),
    h("div", { class: "sheetpreview" }, sheet)], "wide");
}

// the tabs of an assignment, each with how far it is
function tabBar(tab) {
  const a = S.a, p = a.progress, n = a.class.students.length;
  const withText = Object.values(a.submissions).filter(s => s.transcript).length;
  const counts = {
    setup: null, subs: `${p.photos}/${n}`, texts: `${p.checked}/${withText}`, assess: `${p.confirmed}/${withText}`, export: null,
  };
  const done = { setup: hasExpectations(a), subs: p.photos > 0 && !p.unsorted, texts: withText > 0 && p.checked === withText,
    assess: withText > 0 && p.confirmed === withText, export: false };
  return h("div", { class: "tabs" }, TABS.map((k, i) => h("button", { class: "tab" + (k === tab ? " on" : "") + (done[k] ? " done" : ""), onclick: () => setTab(k), title: t("tab_" + k) },
    h("span", { class: "step" }, done[k] ? icon("check", "ico") : i + 1), h("span", { class: "tl-full" }, t("tab_" + k)), h("span", { class: "tl-short" }, t("tabs_" + k)),
    counts[k] ? h("span", { class: "n" }, counts[k]) : null,
    k !== tab && aiNews(a, k).length ? h("span", { class: "newdot", title: t("ai_new_tab") }) : null)));
}
function renderAssignment(soft = false) {
  if (S.wizard || S.view.type !== "assignment" || S.view.id !== S.a?.id) return;  // the teacher has gone elsewhere meanwhile
  const a = S.a, tab = tabOf();
  S.tab[a.id] = tab;  // chosen once when the assignment is opened – background work never moves the teacher on
  const where = `${a.id}|${tab}`, who = S.sel[a.id];
  const place = S.place?.where === where ? placeOf($("#main")) : null, samePane = S.place?.who === who;
  // keep the user's place while typing: a background refresh never rebuilds the field being typed in
  // (focus and caret would be lost, and the rebuilt field would hold an older copy than the one being saved)
  const field = document.activeElement;
  if (soft && field && $("#main").contains(field) && ["TEXTAREA", "INPUT", "SELECT"].includes(field.tagName)) {
    showCounted();
    return refreshWhenLeft(field);
  }
  const page = h("div", { class: "page wide", style: "max-width:1280px" },
    // one row (#92): class and title · the tabs · the buttons; a thin progress line underneath
    h("div", { class: "head ahead" },
      h("div", { class: "atitle" }, h("div", { class: "crumb ctag", title: [a.class.name, subjOf(a.class), a.date ? fmtDate(a.date) : ""].filter(Boolean).join(" · ") }, cdot(a.class), h("button", { class: "link", onclick: () => go({ type: "class", id: a.class_id }) }, a.class.name), " · ", subjOf(a.class), a.date ? " · " + fmtDate(a.date) : ""), h("h1", { title: a.title }, a.title)),
      counted(() => tabBar(tab)),
      h("div", { class: "row" },
        h("button", { class: "btn iconbtn", title: t("gl_preview"), "aria-label": t("gl_preview"), onclick: () => sheetPreview(a) }, icon("eye")),
        counted(() => aiNewsChip(S.a, tab)),
        // undo where the change can be seen ("Check texts" has its own, page by page)
        ["setup", "assess"].includes(tab) ? h("button", { class: "btn iconbtn", id: "undoBtn", title: `${t("un_title")} (${modKey()}+Z)`, onclick: () => undoStep(true) }, icon("undo")) : null,
        ["setup", "assess"].includes(tab) ? h("button", { class: "btn iconbtn", id: "redoBtn", title: `${t("re_title")} (${modKey()}+Y)`, onclick: () => undoStep(false) }, icon("redo")) : null,
        h("button", { class: "btn iconbtn", title: t("cp_title"), onclick: () => copyDialog(a) }, icon("copy")),
        h("button", { class: "btn iconbtn", title: t("delete"), onclick: needPrivate(async () => {
          const pr = a.progress, lost = [a.pages.length ? t("del_l_pages", { n: a.pages.length }) : null, pr.texts ? t("del_l_texts", { n: pr.texts, c: pr.checked }) : null,
            pr.assessed ? t("del_l_assessed", { n: pr.assessed, c: pr.confirmed }) : null, t("del_l_setup")];
          if (await confirmDelete("assignment", a.title, lost)) { await api().delete_assignment(a.id); S.classes = await api().list_classes(); go({ type: "class", id: a.class_id }); }
        }) }, icon("trash")))),
    counted(() => goalLine(S.a)),
    { setup: setupTab, subs: subsTab, texts: textsTab, assess: assessTab, export: exportTab }[tab](),
    stepBar(tab));
  const focus = place ? focusOf($("#main")) : null;
  $("#main").replaceChildren(page);
  $("#main").dataset.view = `assignment|${a.id}`;
  if (place) {  // at once (no flash of the top), and again once the line pictures have their height
    restorePlace($("#main"), place, samePane);
    restoreFocus($("#main"), focus);
    requestAnimationFrame(() => restorePlace($("#main"), place, samePane));
  }
  updateUndo();  // after the layout, so heights are known
  S.place = { where, who };
  if (!S.focus) nowShown();
  markSeen(a, tab);  // what the AI did in this tab has now been seen
  if ($("#chatPanel")?.classList.contains("open") && S.chatFor !== chatKey()) openChat(false);  // another assignment or submission → its own conversation
  else { refreshCards(); refreshLog(); }
}
// ---------------------------------------------------------------- quickcheck: files + one sentence → feedback sheets
async function quickcheck(classId) {
  const paths = await api().pick_any();
  if (!paths.length) return;
  const say = h("input", { type: "text", placeholder: t("qc_say_ph") });
  let th = await api().thinking_for_new(classId);  // the choice and its time, before anything is read (#219)
  const start = async () => {
    if (!say.value.trim()) { say.focus(); say.classList.add("need"); return; }
    closeModal();
    const r = await api().quickcheck(classId, paths, say.value);
    if (!r.ok) return;
    S.classes = await api().list_classes();
    S.tab[r.assignment_id] = "assess"; S.assessView = "sheet";
    go({ type: "assignment", id: r.assignment_id });
  };
  say.addEventListener("keydown", e => { if (e.key === "Enter") start(); });
  const draw = () => modal(() => [h("h2", { class: "lt" }, icon("sparkle"), t("qc_title")),
    h("p", { class: "small muted" }, t("qc_files", { n: paths.length })),
    F(t("qc_say"), "h_qc_say", say),
    th ? h("div", { style: "margin-top:var(--sp-4)" }, thinkingCard(th, k => fmtDur(th.secs[k]), t("th_for_one"),
      async () => {
        th = await api().thinking_for_new(classId);
        if (say.isConnected && $("#modalBg").classList.contains("open")) draw();  // started or closed meanwhile: it stays closed
      })) : null,
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), btn(t("qc_start"), { cls: "next", icon: "arrow", on: start }))]);
  draw();
}
// The feedback as it will be printed – the same fields as the Word sheet; "Adjust sheet" turns them into tiles
// that can be switched on/off, moved (drag) and set to full or half width
// building blocks of the sheet that the AI writes per pupil (written again with "Write the new blocks …")
const SHEET_AI_BLOCKS = ["stars_wish", "goal", "practice", "question", "self_check", "best_sentence", "improve", "model_answer", "terms", "rule", "criteria_kids", "target_lang"];
function feedbackSheet(a, sid) {
  let sub, r, ass, fb, crit;
  const take = now => {  // what the blocks below show, as it is now
    a = now; sub = a.submissions[sid]; r = a.results[sid]; ass = sub?.assessment; fb = ass?.feedback || {};
    crit = (a.template.criteria || []).filter(c => r?.criteria?.[c.id]);
  };
  take(a);
  if (!ass) return h("div", {}, deviationCard(a, sid), h("div", { class: "note" }, h("span", { class: "spin" }), t(a.quick ? "qc_waiting" : "fi_ai_pending")));
  const parts = a.template.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  const total = parts.reduce((x, p) => x + (+p.max || 0), 0) || 1;
  const subj = S.ref.subjects.find(x => x.id === a.class.subject);
  const descr = (cid, band) => (a.template.criteria || []).find(c => c.id === cid)?.descriptors?.[band]  // the class's syllabus (#110)
    || subj?.descriptors?.[cid]?.[S.lang]?.[band] || "";
  const td = (x, cls = "") => h("td", { class: cls }, x), th = x => h("th", {}, x);
  const list = (arr, mark) => (arr || []).map(x => h("div", {}, x.startsWith("½ ") ? x : `${mark} ${x}`));  // partly met: its own mark (assess.HALF)
  // adjusted directly in the sheet (#177): points and texts as fields, saved when the field is left
  const live = !a.preview && !S.sheetEdit;
  const sheetPatch = assessSaver(a.id, sid, 500);
  const sheetText = (v, save, rows) => { const ta = h("textarea", { class: "act", rows, oninput: e => save(e.target.value) }, v || "");
    return h("div", { class: "sheetedit" }, ta, bankBar(ta, save)); };
  const sheetPoints = (x, p) => h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap" },
    h("input", { type: "number", class: "num act", min: 0, max: p.max, step: p.levels?.length ? 1 : 0.5, value: x.points ?? "", "aria-label": `${p.id} ${t("cb_points")}`,
      oninput: e => sheetPatch({ parts: { [p.id]: { points: e.target.value === "" ? null : Math.min(p.max, Math.max(0, +e.target.value)) } } }) }),
    h("span", { class: "small muted" }, `/ ${numText(p.max)}`),
    counted(() => { const now = S.a.submissions[sid]?.assessment?.parts?.[p.id] || {};
      return now.ai_points != null && now.ai_points !== now.points ? h("span", { class: "ai" }, icon("sparkle"), t("as_ai", { v: numText(now.ai_points) })) : null; }));
  const F_ = {
    header: () => h("table", {}, h("tr", {}, td(h("b", {}, `${subjOf(a.class)} | ${a.class.year || ""} | ${a.title}`), "hd"), td(`${a.preview ? t("pv_pupil") : dispName(sid)} · ${fmtDate(a.date)}`, "hd"))),
    curriculum: () => (a.curriculum_refs || []).length ? h("div", { class: "small muted" }, t("s_curr") + ": " + a.curriculum_refs.map(x => `${x.title} (${window.I18N[a.sheet_lang || S.lang].s_page.replace("{p}", x.page)})`).join("; ")) : null,
    result: () => [h("h4", {}, t("qc_result")),
      h("table", {}, h("tr", {}, ...parts.map(p => th(`${p.id} (${Math.round((+p.max || 0) / total * 100)} %)`)), th(t("as_final"))),
        h("tr", {}, ...parts.map(p => { const x = r?.parts?.[p.id]; return td(x ? `${numText(x.points)} / ${numText(p.max)} BE = ${x.percent} %${x.text ? " → " + x.text : ""}` : "–"); }),
          td(h("b", {}, shownGrade(sid, { sheet: true }) || "–"))))],
    criteria: () => crit.length ? [h("h4", {}, t("as_profile")), h("table", {}, h("tr", {}, th(t("qc_crit")), th(t("qc_result")), th(t("qc_descr"))),
      crit.map(c => h("tr", {}, td(h("b", {}, `${nm(c.code)} ${nm(c.name)}`)), td(`${r.criteria[c.id].percent} %${r.withheld ? "" : " → " + r.criteria[c.id].text}`), td(r.withheld ? "" : descr(c.id, r.criteria[c.id].band), "small"))))] : null,
    reasoning: () => [h("h4", {}, t("qc_reason")),
      h("table", {}, h("tr", {}, th(t("qc_task")), th(t("qc_assess")), th("BE")),
        parts.map(p => { const x = ass.parts?.[p.id] || {}; return h("tr", {}, td(h("b", {}, p.id)),
          td([list(x.positives, "✓"), list(x.negatives, "✗"), live ? sheetText(x.comment, v => sheetPatch({ parts: { [p.id]: { comment: v } } }), 2)
            : x.comment ? h("div", { class: "muted", style: "margin-top:var(--sp-1)" }, x.comment) : null], "small"),
          td(live ? sheetPoints(x, p) : x.points != null ? `${numText(x.points)} / ${numText(p.max)}` : "–")); }))],
    overall: () => live ? [h("h4", {}, t("as_overall")), fbCheck(fb), sheetText(fb.overall, v => sheetPatch({ feedback: { overall: v } }), 3)]
      : fb.overall ? [h("h4", {}, t("as_overall")), h("p", {}, fb.overall)] : null,
    strengths_dev: () => (fb.strengths?.length || fb.development?.length) ? h("table", {}, h("tr", {}, th(t("as_strengths")), th(t("as_dev"))),
      h("tr", {}, td(list(fb.strengths, "✓"), "small"), td(list(fb.development, "✗"), "small"))) : null,
    language: () => {
      const cats = a.template.language?.mark_errors === false ? [] : (a.template.language?.categories || []);
      const vals = cats.filter(c => fb.language?.[c.id]);
      return vals.length ? [h("h4", {}, t("s_language")), h("table", {}, h("tr", {}, ...vals.map(c => th(nm(c)))), h("tr", {}, ...vals.map(c => td(fb.language[c.id], "small"))))] : null;
    },
    key: () => a.scale.kind === "percent" ? h("div", { class: "keystrip" }, a.scale.steps.map(([lab]) =>
      h("span", { class: r?.mark === lab ? "on" : "" }, lab))) : null,
    // further building blocks – chosen or swapped in under "Adjust sheet"
    stars_wish: () => fb.stars_wish ? [h("h4", {}, t("sf_stars_wish")), h("table", {}, h("tr", {},
      td(list(fb.stars_wish.stars, "★"), "small"), td(`${t("fb_wish")}: ${fb.stars_wish.wish || ""}`, "small")))] : null,
    goal: () => fb.goal ? [h("h4", {}, t("sf_goal")), h("p", {}, fb.goal)] : null,
    practice: () => fb.practice?.length ? [h("h4", {}, t("sf_practice")), list(fb.practice, "→")] : null,
    question: () => fb.question ? [h("h4", {}, t("sf_question")), h("p", {}, fb.question)] : null,
    self_check: () => fb.self_check?.length ? [h("h4", {}, t("sf_self_check")), list(fb.self_check, "☐")] : null,
    traffic: () => { const rows = parts.map(p => [p.id, r?.parts?.[p.id]?.percent]).filter(x => x[1] != null);
      return rows.length ? [h("h4", {}, t("sf_traffic")), h("table", {}, h("tr", {}, ...rows.map(x => th(x[0]))),
        h("tr", {}, ...rows.map(([, pct]) => td(`${pct >= 75 ? "🟢" : pct >= 50 ? "🟡" : "🔴"} ${pct} %`))))] : null; },
    teacher_note: () => [h("h4", {}, t("sf_teacher_note")), h("p", { class: fb.teacher_note ? "" : "muted" }, fb.teacher_note || t("fb_note_empty"))],
    parents: () => [h("h4", {}, t("sf_parents")), h("p", { class: "muted" }, `${t("fb_sign")}: ____________________`)],
    best_sentence: () => fb.best_sentence?.quote ? [h("h4", {}, t("sf_best_sentence")), h("p", {}, h("i", {}, `„${fb.best_sentence.quote}“`), h("br"), fb.best_sentence.why || "")] : null,
    improve: () => fb.improve?.before ? [h("h4", {}, t("sf_improve")), h("table", {}, h("tr", {}, th(t("fb_before")), th(t("fb_after"))),
      h("tr", {}, td(fb.improve.before, "small"), td(fb.improve.after, "small")))] : null,
    model_answer: () => fb.model_answer?.answer ? [h("h4", {}, `${t("sf_model_answer")} (${fb.model_answer.task || ""})`), h("p", {}, fb.model_answer.answer)] : null,
    terms: () => (fb.terms?.used?.length || fb.terms?.missing?.length) ? [h("h4", {}, t("sf_terms")), h("table", {}, h("tr", {}, th(t("fb_used")), th(t("fb_missing"))),
      h("tr", {}, td(list(fb.terms.used, "✓"), "small"), td(list(fb.terms.missing, "✗"), "small")))] : null,
    rule: () => fb.rule?.rule ? [h("h4", {}, t("sf_rule")), h("p", {}, fb.rule.rule, h("br"), h("span", { class: "muted" }, fb.rule.example || ""))] : null,
    criteria_kids: () => fb.criteria_kids?.length ? [h("h4", {}, t("sf_criteria_kids")), list(fb.criteria_kids, "•")] : null,
    target_lang: () => fb.target_lang ? [h("h4", {}, t("sf_target_lang")), h("p", {}, fb.target_lang)] : null,
    next_grade: () => r?.next_grade ? [h("h4", {}, t("sf_next_grade")), h("p", {}, t("fb_next_grade", { p: r.next_grade.points_text, g: r.next_grade.text }))] : null,
    smileys: () => { const sm = pct => (pct >= 75 ? "😊" : pct >= 50 ? "🙂" : "😐");
      const rows = crit.length ? crit.map(c => [nm(c.code) || nm(c.name), r.criteria[c.id].percent]) : parts.map(p => [p.id, r?.parts?.[p.id]?.percent]).filter(x => x[1] != null);
      return rows.length ? [h("h4", {}, t("sf_smileys")), h("table", {}, h("tr", {}, ...rows.map(x => th(x[0]))), h("tr", {}, ...rows.map(x => td(sm(x[1]), "big-emoji"))))] : null; },
    checklist: () => { const mk = { full: "✓", partial: "½", missing: "✗", na: "–" };
      const rows = parts.flatMap(p => (ass.parts?.[p.id]?.checks || []).map(c => `${p.id}  ${mk[c.status] || "✗"} ${c.expectation || ""}`));
      return rows.length ? [h("h4", {}, t("sf_checklist")), ...rows.map(x => h("div", { class: "small" }, x))] : null; },
    self_assess: () => [h("h4", {}, t("sf_self_assess")), h("table", {}, h("tr", {}, th(""), th("😊"), th("🙂"), th("😐")),
      parts.map(p => h("tr", {}, td(h("b", {}, p.id)), td("☐"), td("☐"), td("☐"))))],
    correction: () => { const weak = parts.filter(p => (r?.parts?.[p.id]?.percent ?? 100) < 50).map(p => p.id);
      return [h("h4", {}, t("sf_correction")), h("p", { class: "muted" }, weak.length ? t("fb_correct", { t: weak.join(", ") }) : t("fb_correct_none"))]; },
    link: () => [h("h4", {}, t("sf_link")), editing
      ? h("input", { type: "url", placeholder: "https://…", value: a.template.practice_link || "", onchange: e => { a.template.practice_link = e.target.value.trim(); saveAssignment({ template: a.template }); } })
      : (a.template.practice_link ? h("p", {}, a.template.practice_link, h("span", { class: "small muted" }, "  · " + t("fb_qr"))) : h("p", { class: "muted" }, t("fb_link_empty")))],
  };
  const layout = clone(a.sheet_layout || []);
  const editing = !a.preview && !!S.sheetEdit;
  const saveLayout = () => { a.template.sheet = layout; saveAssignment({ template: a.template }); renderAssignment(); };
  let dragFrom = null;
  const anyAssessed = Object.values(a.submissions).some(x => x.assessment);
  const addBlock = (id, at = null) => {  // switch a block on (at the place of another one when swapping)
    const k = layout.findIndex(x => x.id === id);
    const [b] = k >= 0 ? layout.splice(k, 1) : [{ id, w: "full" }];
    b.on = true;
    layout.splice(at == null ? layout.length : at, 0, b);
    saveLayout();
    if (SHEET_AI_BLOCKS.includes(id) && anyAssessed) toast(t("fb_write_later"), 6000);
  };
  const swap = (f, id) => { const at = layout.indexOf(f); f.on = false; layout.splice(at, 1); layout.push(f); addBlock(id, at); };
  const tile = (f, idx) => {
    const body = F_[f.id]?.();
    if (!editing && (!f.on || !body)) return null;
    if (editing && !f.on) return null;  // blocks not in use wait on the shelf below
    const el = h("div", { class: `sfield ${f.w === "half" ? "half" : "full"}${editing ? " edit" : ""}${f.on ? "" : " off"}`, draggable: editing ? "true" : null },
      editing ? h("div", { class: "sfhead" }, h("span", { class: "grip" }, "⠿"), h("b", { class: "small" }, t("sf_" + f.id)),
        h("span", { class: "spacer" }),
        f.id !== "header" ? h("select", { class: "sm", title: t("fb_swap"), "aria-label": t("fb_swap"), onchange: e => e.target.value && swap(f, e.target.value) },
          h("option", { value: "" }, t("fb_swap")), layout.filter(x => !x.on).map(x => h("option", { value: x.id }, t("sf_" + x.id)))) : null,
        h("button", { class: "btn sm ghost", title: t("sf_width"), onclick: () => { f.w = f.w === "half" ? "full" : "half"; saveLayout(); } }, f.w === "half" ? "½" : "1/1"),
        h("button", { class: "btn iconbtn", title: f.on ? t("sf_hide") : t("sf_show"), onclick: () => { f.on = !f.on; saveLayout(); } }, icon(f.on ? "eye" : "plus"))) : null,
      body || (editing ? h("div", { class: "small muted" }, t("sf_empty")) : null));
    if (editing) {
      el.addEventListener("dragstart", () => { dragFrom = idx; el.classList.add("dragging"); });
      el.addEventListener("dragend", () => el.classList.remove("dragging"));
      el.addEventListener("dragover", e => { e.preventDefault(); el.classList.add("dropto"); });
      el.addEventListener("dragleave", () => el.classList.remove("dropto"));
      el.addEventListener("drop", e => { e.preventDefault(); if (dragFrom == null || dragFrom === idx) return; const [m] = layout.splice(dragFrom, 1); layout.splice(idx, 0, m); saveLayout(); });
    }
    return el;
  };
  return h("div", { class: "sheet" + (S.a.class?.color ? " tinted" : ""), style: S.a.class?.color ? `--sheet-c:${S.a.class.color}` : null },  // like the Word sheet: class colour
    a.preview ? null : counted(finalBar),
    a.preview ? null : counted(() => deviationCard(S.a, sid)),
    criteriaChangedNote(a, sid),
    a.preview ? null : h("div", { class: "row between", style: "margin-bottom:var(--sp-3)" },
      counted(() => teacherStep(sid) ? h("span") : h("div", { class: "sheetflag", style: "margin:0;flex:1" }, icon("sparkle"), t("qc_proposal"), h("button", { class: "link", onclick: () => { S.assessView = "edit"; renderAssignment(); } }, t("qc_adjust")))),
      h("div", { class: "row", style: "gap:var(--sp-2);margin-left:var(--sp-3)" },
        btn(editing ? t("sf_done") : t("sf_adjust"), { cls: "sm" + (editing ? " ainew" : ""), icon: editing ? "check" : "edit", on: () => { S.sheetEdit = !editing; renderAssignment(); } }),
        btn("Word", { cls: "sm", icon: "file", on: needPrivate(() => afterSaves().export_sheet(a.id, sid, "docx")) }),
        btn("PDF", { cls: "sm", icon: "download", on: needPrivate(async () => { const r = await afterSaves().export_sheet(a.id, sid, "pdf"); if (r.says) toast(t(r.says, r.p), 10000); }) }))),
    editing ? h("p", { class: "small muted" }, t("sf_lead")) : null,
    h("div", { class: "sheetgrid" }, layout.map((f, i) => live && !["reasoning", "overall"].includes(f.id) ? counted(() => { take(S.a); return tile(f, i); }) : tile(f, i))),
    // the shelf: all building blocks not in use – one click adds a block at the end of the sheet
    editing ? h("div", { class: "blockshelf" }, h("h4", { class: "lt" }, t("fb_shelf"), hint("h_fb_blocks")),
      h("div", { class: "shelf" }, layout.filter(f => !f.on).map(f => h("button", { class: "shelfitem", onclick: () => addBlock(f.id) },
        h("b", {}, "+ " + t("sf_" + f.id)), h("span", { class: "small muted" }, t("fbd_" + f.id))))),
      ) : null);
}

// a result worth keeping: shown as a toast and kept in the status bar as "last job"
function outcome(text, ms = 4000) { toast(text, ms); S.lastOutcome = text; }
// the same for a result the core does not write into the assignment's log: it can be looked up under the bell
function outcomeKept(key, p, ms, aid = null) { outcome(t(key, p), ms); note(key, p, { aid }); }
// ---------------------------------------------------------------- chat with the AI – one conversation per assignment
function chatPanel() {
  let p = $("#chatPanel");
  if (!p) { p = h("aside", { id: "chatPanel", class: "chatpanel", "aria-label": t("chat_title") }); document.body.append(p); }
  return p;
}
// The conversation belongs to the submission that is open, else to the assignment (ADR 0017). chatWhole: the teacher
// chose the assignment's conversation although a submission is open.
function openSubmission() {
  const sid = S.a && S.sel[S.a.id];
  return sid && tabOf() === "assess" && (S.assessMode || "pupil") === "pupil" && S.a.submissions[sid]?.transcript ? sid : "";
}
const chatSid = () => S.chatWhole ? "" : openSubmission();
const chatKey = () => `${S.a.id}|${chatSid()}`;
async function loadChat() {
  const key = chatKey(), [aid, sid] = key.split("|");
  const [chat, events] = await Promise.all([api().chat_history(aid, sid), sid ? api().session_events(aid, sid) : []]);
  if (S.a && key === chatKey()) { S.chat = chat; S.chatEvents = events; S.chatFor = key; }
}
async function openChat(focus = true) {
  if (!S.a) return;
  closeTrace();
  const p = chatPanel();
  if (S.chatFor !== chatKey()) await loadChat();
  p.classList.add("open");
  document.body.classList.add("chatopen");  // the page makes room – the step bar's button stays visible
  renderChat();
  if (focus) $("#chatIn")?.focus();
}
function closeChat() { $("#chatPanel")?.classList.remove("open"); if (!$("#tracePanel")?.classList.contains("open")) document.body.classList.remove("chatopen"); }
// what the assistant changed – each listed under its answer; points and comments can be taken back
const CHANGE_TOOLS = ["change_points", "change_comment", "assess_again", "remember_rule",
  "read_page_again", "read_class_again", "give_page", "correct_text", "assess_class", "check_consistency"];
const STEP_CARDS = {  // the steps of an assignment as proposals (#232): what applying does
  read: (c, p) => t("chp_read", { p, n: c.page }), read_class: () => t("chp_read_class"),
  give: (c, p) => t(c.from ? "chp_give" : "chp_give_open", { p, n: c.page, from: c.from ? dispName(c.from) : "" }),
  text: (c, p) => t("chp_text", { p }), assess_class: c => t(c.again ? "chp_assess_all" : "chp_assess_open", { n: c.n }),
  consistency: () => t("chp_cons"),
};
function chatChange(c) {
  const who = sid => dispName(sid);  // name or pseudonym, as everywhere in the assessment
  if (!c.id) {  // before #53 changes were applied at once – listed as they were
    const text = c.kind === "points" ? t("ch_points", { p: who(c.sid), t: c.task, a: c.before ?? "–", b: c.after })
      : c.kind === "comment" ? t("ch_comment", { p: who(c.sid), t: c.task })
      : c.kind === "assess" ? t("ch_assess", { p: who(c.sid) }) : t("ch_rule", { r: c.text });
    return h("div", { class: "ctool small change" }, icon(c.kind === "rule" ? "brain" : "edit"), " ", text);
  }
  // a proposal: takes effect only with the teacher's click; every outcome is said (#53)
  const run = async (fn, ...more) => {
    const r = await afterSaves()[fn](S.a.id, c.id, ...more);
    S.a = r.a;
    if (!r.ok) tell(r.key, {}, 6000, { aid: S.a.id });
    renderAssignment(); await loadChat(); renderChat();
  };
  const step = c.kind in STEP_CARDS;
  const what = step ? STEP_CARDS[c.kind](c, c.sid ? who(c.sid) : "") : c.kind === "points" ? t("chp_points", { p: who(c.sid), t: c.task, a: c.before ?? "–", b: c.after })
    : c.kind === "comment" ? t("chp_comment", { p: who(c.sid), t: c.task })
    : t("chp_assess", { p: who(c.sid) }) + (c.tasks?.length ? ` (${c.tasks.join(", ")})` : "");
  // named tasks are assessed anew – also where the teacher changed something: said before the click (#190)
  const replaced = c.kind === "assess" ? (c.tasks || []).filter(p => S.a?.edited?.[c.sid]?.parts?.[p]) : [];
  const confirmed = [c.sid, c.from].some(sid => S.a?.submissions?.[sid]?.confirmed);  // as it is now, not as it was when the card was made (#243)
  const checked = c.kind === "read" && S.a?.submissions?.[c.sid]?.transcript_status === "checked";
  const state = { applied: t("chp_applied"), discarded: t("chp_discarded"), undone: t("chp_undone") }[c.status];
  return h("div", { id: "chp_" + c.id, class: "ctool small change chprop" + (c.status === "applied" ? " done" : c.status !== "open" ? " gone" : "") },
    h("div", {}, icon("edit"), " ", h("b", {}, t("chp_title") + ": "), h("span", { class: "what" }, what), state ? h("b", {}, ` · ${state}`) : ""),
    c.kind === "comment" ? h("div", { class: "quote" }, c.after) : null,
    c.kind === "text" ? h("div", { class: "quote" }, h("s", {}, c.before), " → ", c.after || t("chp_nothing")) : null,
    c.reason ? h("div", { class: "muted" }, `${t("chp_reason")}: ${c.reason}`) : null,
    c.status === "open" && replaced.length ? h("div", {}, icon("alert"), " ", t("chp_edits", { t: replaced.join(", ") })) : null,
    c.status === "open" && confirmed ? h("div", {}, icon("alert"), " ", t(step ? "chp_confirmed_step" : "chp_confirmed")) : null,
    c.status === "open" && checked ? h("div", {}, icon("alert"), " ", t("chp_checked")) : null,
    c.status === "open" ? h("div", { class: "row", style: "gap:var(--sp-2);margin-top:var(--sp-1)" },
      btn(t("chp_apply"), { cls: "sm primary", on: async () => {
        if (c.kind === "assess_class" && !await askMaximum()) return;
        await run("chat_apply", { confirmed, checked, edits: replaced }); } }), btn(t("chp_discard"), { cls: "sm", on: () => run("chat_discard") }))
      : c.status === "applied" && (!step || ["text", "give"].includes(c.kind)) ? h("button", { class: "link small", onclick: () => run("chat_undo") }, t("un_title")) : null);
}
// the open cards say what "Apply" does to the work as it is now – confirmed or edited meanwhile (#243)
function refreshCards() {
  for (const c of (S.chat || []).flatMap(m => m.changes || [])) if (c.id && c.status === "open") $("#chp_" + c.id)?.replaceWith(chatChange(c));
}
const TOOL_LABEL = { search_curriculum: "chat_t_curr", read_task_material: "chat_t_mat", pupil_work: "chat_t_pupil", overview: "chat_t_overview", app_help: "chat_t_help", look_at_photo: "chat_t_look" };
const EVENT_WHAT = { points: "ses_points", ticks: "ses_ticks", comment: "ses_comment", lists: "ses_lists", feedback: "ses_feedback", language: "ses_language", deduction: "ses_deduction", errors: "ses_errors" };
async function refreshLog() {  // what just happened to the open submission is listed at once
  const [aid, sid] = (S.chatFor || "|").split("|");
  if (!sid || !$("#chatPanel")?.classList.contains("open")) return;
  const events = await api().session_events(aid, sid);
  if (S.chatFor !== `${aid}|${sid}`) return;
  S.chatEvents = events;
  const now = events.length ? sessionLog(events) : null, old = $("#chatPanel .seslog");
  if (now) old ? old.replaceWith(now) : $("#chatMsgs").before(now);
}
function sessionLog(events) {
  const val = v => v === null || v === undefined ? "–" : typeof v === "number" ? numText(v) : String(v.label ?? v);
  const line = e => [t("ses_" + e.k), e.task, (e.what || []).filter(w => w !== "points" || !("to" in e)).map(w => t(EVENT_WHAT[w])).join(", "),
    "to" in e ? `${val(e.from)} → ${val(e.to)}` : "", e.model, e.points ? Object.entries(e.points).map(([k, v]) => `${k} ${val(v)}`).join(", ") : ""].filter(Boolean).join(" · ");
  return h("details", { class: "small seslog", open: S.sesOpen ? "" : null, ontoggle: e => { S.sesOpen = e.target.open; } },
    h("summary", {}, t("ses_title", { n: events.length })),
    h("ul", {}, events.map(e => h("li", {}, h("span", { class: "muted" }, new Date(e.at * 1000).toLocaleString(S.lang || undefined, { dateStyle: "short", timeStyle: "short" }) + " "), line(e)))));
}
function renderChat() {
  const p = chatPanel(), [aid, sid] = (S.chatFor || "|").split("|"), key = S.chatFor;
  const msgs = h("div", { class: "chatmsgs", id: "chatMsgs" },
    (S.chat || []).length ? null : h("div", { class: "chatempty small muted" }, t("chat_empty")),
    (S.chat || []).map(m => h("div", { class: "cmsg " + m.role },
      (m.tools || []).filter(tl => !CHANGE_TOOLS.includes(tl.name)).map(tl => h("div", { class: "ctool small" }, icon("book"), " ", t(TOOL_LABEL[tl.name] || "chat_t_other", { q: tl.args?.query || tl.args?.pupil || tl.args?.which || "" }))),
      (m.changes || []).map(c => chatChange(c)),
      m.content || m.pending ? h("div", { class: "cbody" }, m.content ? richText(m.content) : h("span", { class: "spin" })) : null,
      m.error ? h("div", { class: "cbody" }, icon("alert"), " ", `${t("act_error")} ${t(m.error.key)}`, m.error.detail ? h("div", { class: "small muted" }, m.error.detail) : null) : null,
      m.trimmed ? h("div", { class: "ctool small muted" }, icon("info"), " ", t("chat_trimmed")) : null,
      m.limited ? h("div", { class: "ctool small muted" }, icon("info"), " ", t("chat_limited")) : null,
      m.content && !m.pending && S.a ? h("button", { class: "link small ctake", title: t("gd_take_tip"), onclick: () => takeIntoGuidance(m.content) }, "→ " + t("gd_take")) : null)));
  const input = h("textarea", { id: "chatIn", rows: 2, placeholder: t("chat_ph"), oninput: () => { S.chatText[key] = input.value; },
    onkeydown: e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } } }, S.chatText[key] || "");
  const send = () => { const q = input.value; if (!q.trim()) return; input.value = S.chatText[key] = ""; sendChat(q); };
  p.replaceChildren(
    h("div", { class: "chathead" }, icon("sparkle"), h("div", { style: "flex:1;min-width:0" }, h("b", {}, t("chat_title")), h("div", { class: "small ell" }, sid ? t("chat_about", { p: dispName(sid) }) : S.a?.title || "")),
      h("button", { class: "btn iconbtn", title: t("chat_clear"), onclick: async () => { if (await ask(t(sid ? "chat_clear_sub_q" : "chat_clear_q", { p: sid ? dispName(sid) : "" }), true)) { await api().chat_clear(aid, sid); await loadChat(); renderChat(); } } }, icon("trash")),
      h("button", { class: "btn iconbtn", title: t("close"), onclick: closeChat }, icon("x"))),
    openSubmission() ? h("div", { class: "seg chatseg" }, [[false, "chat_this"], [true, "chat_whole"]].map(([whole, k]) =>
      h("button", { class: !!S.chatWhole === whole ? "on" : "", onclick: () => { S.chatWhole = whole; openChat(false); } }, t(k)))) : null,
    h("div", { class: "chatnote small ex" }, t("chat_note")),
    sid && S.chatEvents?.length ? sessionLog(S.chatEvents) : null,
    msgs,
    h("div", { class: "chatfoot" }, input, btn(t("chat_send"), { cls: "sm next", icon: "arrow", on: send })));
  msgs.scrollTop = msgs.scrollHeight;
}
// The model writes a little Markdown (**bold**, "- " lists, "### " headings) – shown as such, built from
// text nodes only (no HTML from the model ever reaches the page).
function richText(src) {
  const inline = line => line.split(/(\*\*[^*]+\*\*)/g).filter(Boolean).map(seg =>
    seg.startsWith("**") && seg.endsWith("**") && seg.length > 4 ? h("b", {}, seg.slice(2, -2)) : document.createTextNode(seg.replace(/(^|\s)\*(\S[^*]*)\*/g, "$1$2")));
  const out = [];
  let list = null;
  for (const raw of src.split("\n")) {
    const m = raw.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);  // a number stays: "3. Oktober 1990" is no list of its own
    if (m) {
      const kind = m[1] ? "ol" : "ul";
      if (list?.tagName.toLowerCase() !== kind) out.push(list = h(kind, {}));
      list.append(h("li", m[1] ? { value: m[1] } : {}, inline(m[2])));
      continue;
    }
    list = null;
    const hd = raw.match(/^#{1,4}\s+(.*)$/);
    if (hd) out.push(h("div", { class: "chd" }, inline(hd[1])));
    else if (raw.trim()) out.push(h("div", {}, inline(raw)));
    else out.push(h("div", { class: "cgap" }));
  }
  return out;
}
async function sendChat(text) {
  await openChat(false);
  const key = chatKey(), [aid, sid] = key.split("|");
  S.chat.push({ role: "user", content: text.trim() }, { role: "assistant", content: "", pending: true, tools: [] });
  renderChat();
  const ok = await afterSaves().chat_send(aid, text, tabOf(), sid);
  if (!ok) { S.chat.splice(-2, 2); S.chatText[key] ||= text; toast(t("chat_busy"), 3000); renderChat(); }
}
// From the conversation into the guidance for the test – the teacher then shortens or changes it there.
async function takeIntoGuidance(text) {
  await flushSaves();
  const tpl = S.a.template, base = clone(tpl), old = (tpl.teacher_focus || "").trim();
  tpl.teacher_focus = old ? old + "\n" + text.trim() : text.trim();
  S.a = await api().update_assignment(S.a.id, { template: tpl, template_base: base });
  outcome(t("gd_taken"), 3000);
  if (S.view.type === "assignment") renderAssignment();
}
// One chat event applied to the conversation – the last assistant bubble it changed, or null when it is not for it
function chatApply(chat, ev) {
  let last = chat.at(-1);
  if (!last || last.role !== "assistant") {
    // the conversation was fetched again while the answer was arriving (names shown/hidden switched): the answer is
    // stored only at its end – it goes on in a new bubble, and the stored whole is fetched when it is done (#60)
    if (ev.state === "start") return null;
    chat.push(last = { role: "assistant", content: "", tools: [], pending: true, resumed: true });
  }
  if (ev.state === "delta") { last.content += ev.text; last.pending = false; }
  else if (ev.state === "tool") last.tools.push({ name: ev.name, args: ev.args });
  else if (ev.state === "done") { last.pending = false; last.changes = ev.changes || []; last.trimmed = ev.trimmed || null; last.limited = !!ev.limited; }
  else if (ev.state === "error") { last.pending = false; last.changes = ev.changes || []; last.error = { key: ev.key, detail: ev.detail }; }
  return last;
}
// show what the assistant changed – what the teacher is typing meanwhile stays
async function showChanged(aid) {
  const a = await freshAssignment(aid);
  if (S.a?.id === aid) { S.a = a; renderAssignment(); }
}
function chatEvent(ev) {
  if (!S.chat || `${ev.aid}|${ev.sid || ""}` !== S.chatFor) return;
  const last = chatApply(S.chat, ev);
  if (!last) return;
  if (ev.state === "delta") {
    const body = $("#chatMsgs .cmsg.assistant:last-child .cbody");
    if (body) {  // only the last bubble changes – the panel and what the teacher is typing stay
      const box = $("#chatMsgs"), near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
      body.replaceChildren(...richText(last.content));
      if (near) box.scrollTop = box.scrollHeight;
      return;
    }
  }
  else if (ev.state === "done") {
    if (last.changes.length) showChanged(ev.aid);
    if (last.resumed) loadChat().then(renderChat);
  }
  renderChat();
}
// Criteria changed after this pupil was assessed: unconfirmed proposals follow by themselves (background);
// confirmed ones and parts the teacher edited are only flagged – the teacher decides
function criteriaChangedNote(a, sid) {
  const cc = a.criteria_changed?.[sid];
  if (!cc) return null;
  const edited = Object.keys(a.edited?.[sid]?.parts || {}).filter(pid => cc.parts.includes(pid));
  if (cc.confirmed) return h("div", { class: "note accent", style: "margin-bottom:var(--sp-3);align-items:center" }, icon("alert"),
    h("span", { style: "flex:1" }, t("cc_confirmed")), btn(t("cc_redo"), { cls: "sm", icon: "sparkle", on: () => runAssess([sid]) }));
  if (edited.length) return h("div", { class: "note accent", style: "margin-bottom:var(--sp-3);align-items:center" }, icon("alert"),
    h("span", { style: "flex:1" }, t("cc_edited", { list: edited.join(", ") })), btn(t("cc_fresh"), { cls: "sm", icon: "sparkle", on: () => afterSaves().reassess_parts(a.id, sid, edited) }));
  return h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, h("span", { class: "spin" }), t("cc_updating"));
}
// ---------------------------------------------------------------- what the AI finished – made visible
function seenMap() { try { return JSON.parse(localStorage.getItem("penpal-ai-seen") || "{}"); } catch { return {}; } }
function markSeen(a, tab) {
  const m = seenMap(), k = `${a.id}|${tab}`, last = Math.max(0, ...(a.ai_log || []).filter(e => e.tab === tab).map(e => e.at));
  if (last && (m[k] || 0) < last) { m[k] = last; try { localStorage.setItem("penpal-ai-seen", JSON.stringify(m)); } catch {} }
}
function aiNews(a, tab = null) {
  const m = seenMap();
  return (a.ai_log || []).filter(e => (!tab || e.tab === tab) && e.at > (m[`${a.id}|${e.tab}`] || 0));
}
function aiNewsChip(a, tab) {
  const news = aiNews(a).filter(e => e.tab !== tab);
  const log = (a.ai_log || []).slice(-12).reverse();
  if (!log.length) return null;
  const time = e => new Date(e.at * 1000).toLocaleTimeString(S.lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
  return h("button", { class: "btn sm" + (news.length ? " ainew" : " ghost"), title: t("ai_log_title"), onclick: () => modal(() => [
    h("h2", { class: "lt" }, icon("sparkle"), t("ai_log_title")), h("p", { class: "small muted ex" }, t("ai_log_lead")),
    h("div", { class: "ailog" }, log.map(e => h("button", { class: "ailogrow" + (e.at > (seenMap()[`${a.id}|${e.tab}`] || 0) ? " new" : ""),
      onclick: () => { closeModal(); setTab(e.tab); } },
      h("span", { class: "small muted" }, time(e)), h("span", { style: "flex:1" }, logText(e)), h("span", { class: "badge" }, t("tab_" + e.tab)))))]) },
    icon("sparkle"), news.length ? t("ai_new_n", { n: news.length }) : t("ai_log_short"));
}
// One button for "what now?" – always bottom right, in the accent colour, naming the next action.
// It pulses once when a step becomes complete (no permanent motion; off with "reduce motion").
function stepAction(a, tab, p, withText) {
  const parts = a.template.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  const subs = Object.entries(a.submissions);
  const go = k => ({ label: t("sb_go", { step: t("tab_" + k) }), icon: "arrow", on: () => setTab(k), ready: true });
  const pick = (cond, tabK) => () => { const f = Object.entries(S.a.submissions).find(([, s]) => cond(s)); if (f) { S.sel[a.id] = f[0]; } setTab(tabK); };
  if (tab === "setup") {
    if (!hasExpectations(a)) return { msg: t("sb_setup_need"), label: t("next_setup"), icon: "upload", on: pickMaterial };
    const open = parts.filter(x => !partReady(x)).map(x => x.id)
      .concat(a.template.blocks.filter(b => b.grid && !(b.task || "").trim()).map(b => `${nm(b.name)}: ${t("s_task")}`));  // a grid needs its task (#44)
    return { ...go("subs"), msg: open.length ? t("sb_setup_partial", { list: open.join(", ") }) : t("sb_setup_ok") , ready: !open.length };
  }
  if (tab === "subs") {
    if (!p.photos) return { msg: t("sb_subs_need"), label: t("next_photos"), icon: "image", on: pickPhotos };
    return { ...go("texts"), msg: p.unsorted ? t("sb_subs_unsorted", { n: p.unsorted }) : t("sb_subs_ok", { n: withText }), ready: !p.unsorted };
  }
  if (tab === "texts") {
    const left = subs.filter(([, s]) => s.transcript && s.transcript_status !== "checked").length;
    if (!withText) return { msg: t("sb_texts_none"), ...go("subs"), label: t("sb_back", { step: t("tab_subs") }), ready: false };
    const cur = a.submissions[S.sel[a.id]];
    if (left && S.markCurrent && cur?.transcript && cur.transcript_status !== "checked")
      return { msg: t("sb_texts_left", { n: left }), label: t("sb_mark_next"), icon: "check", on: S.markCurrent, skip: go("assess") };
    if (left) return { msg: t("sb_texts_left", { n: left }), label: t("sb_texts_next"), icon: "arrow", on: pick(s => s.transcript && s.transcript_status !== "checked", "texts"),
      skip: go("assess") };
    return { ...go("assess"), msg: t("sb_texts_ok") };
  }
  if (tab === "assess") {
    const todoIds = subs.filter(([, s]) => s.transcript && !s.assessment).map(([sid]) => sid), todo = todoIds.length;
    const open = subs.filter(([, s]) => s.assessment && !s.confirmed).length;
    if (!hasGuidance(a)) return { msg: t("sb_gd_need"), label: t("gd_write"), icon: "edit", on: () => $("#guidanceIn")?.focus() };
    const sel = a.submissions[S.sel[a.id]];
    const first = needsFirst(a, sel) ? { msg: t("sb_first_need"), label: t("fi_save"), icon: "check", on: () => S.saveFirst?.() } : null;
    const shown = a.submissions[S.sel[a.id]];  // an open Bewertungsvorschlag on screen: confirm it, also while the AI runs (#138)
    if (todo && S.runKind === "assess" && !first && shown?.assessment && !shown.confirmed) return { msg: t("sb_assess_running"),
      label: t(S.assessView === "edit" || !a.template.teacher_focus && S.assessView !== "sheet" ? "as_confirm" : "qc_take"), icon: "check", on: confirmCurrent };
    if (todo && S.runKind === "assess") return first || { msg: t("sb_assess_running"), label: t("fi_next"), icon: "arrow", ready: false,
      on: pick(s => s.transcript && !s.teacher_first && !s.confirmed, "assess") };
    // the pupil on screen has an open Bewertungsvorschlag: confirming it is the main step, starting the AI for the
    // others the second one – the note under the grade says "the button bottom right" (#138)
    const here = a.submissions[S.sel[a.id]];
    if (todo && !first && here?.assessment && !here.confirmed) return { msg: t("sb_assess_todo", { n: todo }) + assessEstimate(a, todoIds),
      label: t(S.assessView === "edit" || !a.template.teacher_focus && S.assessView !== "sheet" ? "as_confirm" : "qc_take"), icon: "check",
      on: confirmCurrent, skip: { label: t(todo === 1 ? "as_run_one" : "as_run", { n: todo }), on: () => runAssess() } };
    if (todo) return { msg: t(first ? "sb_assess_todo_first" : "sb_assess_todo", { n: todo }) + assessEstimate(a, todoIds), label: t(todo === 1 ? "as_run_one" : "as_run", { n: todo }), icon: "sparkle", on: () => runAssess(), skip: first ? { label: t("fi_save"), on: first.on } : null };
    if (first) return first;
    const cur = a.submissions[S.sel[a.id]];
    if (open && cur?.assessment && !cur.confirmed) return { msg: t("sb_assess_open", { n: open }), label: t(S.assessView === "edit" || !a.template.teacher_focus && S.assessView !== "sheet" ? "as_confirm" : "qc_take"), icon: "check", on: confirmCurrent };
    if (open) return { msg: t("sb_assess_open", { n: open }), label: t("sb_assess_next"), icon: "arrow", on: pick(s => s.assessment && !s.confirmed, "assess") };
    return { ...go("export"), msg: t("sb_assess_ok") };
  }
  const open = subs.filter(([, s]) => s.assessment && !s.confirmed).length;
  const todo = subs.filter(([, s]) => s.transcript && !s.assessment).length;  // never "all confirmed" when nothing is
  const msg = todo ? t("sb_assess_todo", { n: todo }) : open ? t("sb_export_open", { n: open }) : withText ? t("sb_export_ok") : t("sb_texts_none");
  return { msg, label: t("ex_run"), icon: isPublic() ? "lock" : "download", ready: !open && !todo && withText > 0,
    on: needPrivate(() => afterSaves().export(S.a.id, Object.keys(S.exportWhat || {}).filter(k => S.exportWhat[k]))) };
}
function stepBar(tab) {  // the question being written stays; what is next is drawn anew
  const ask = h("input", { type: "text", class: "askin", placeholder: t("chat_ask_ph"),
    onfocus: () => openChat(false), onkeydown: e => { if (e.key === "Enter" && ask.value.trim()) { sendChat(ask.value); ask.value = ""; } } });
  return h("div", { class: "stepbar" }, h("div", { class: "askwrap" }, icon("sparkle"), ask), counted(() => stepNow(tab)));
}
function stepNow(tab) {
  const a = S.a, p = a.progress, withText = Object.values(a.submissions).filter(s => s.transcript).length;
  const act = stepAction(a, tab, p, withText);
  const k = `${a.id}|${tab}`;
  S.stepReady = S.stepReady || {};
  const pulse = act.ready && S.stepReady[k] === false;  // only at the moment the step becomes complete
  S.stepReady[k] = !!act.ready;
  const main = h("button", { class: "btn next" + (pulse ? " pulse" : ""), id: "stepNext", onclick: act.on, title: `${act.label} (${modKey()}+Enter)` },
    h("span", {}, act.label), icon(act.icon));
  return h("div", { class: "stepnow" },
    h("div", { class: "sbmsg", title: typeof act.msg === "string" ? act.msg : "" }, h("span", { class: "sbdot" + (act.ready ? " ok" : "") }), h("span", { class: "sbtext" }, act.msg)),
    act.skip ? h("button", { class: "link small", onclick: act.skip.on }, act.skip.label) : null,
    main);
}
async function pickPhotos() { const p = await api().pick_files(true); if (p.length) uploadDialog(p); }
async function pickFolder() { const p = await api().pick_folder(); if (p.length) uploadDialog(p); }
// Several files at once: before they are taken over, each can be given to its pupil right here – instead of sorting
// every page afterwards. What the file name already says is filled in; whatever stays open PenPal sorts as before
// (name on the sheet, handwriting). One file (or a single scan of the whole class) is taken over without asking.
async function uploadDialog(paths) {
  const a = S.a, files = await api().upload_preview(a.id, paths);
  const start = async assign => { await api().add_photos(a.id, paths, null, assign || null); setTab("subs"); };
  if (files.length < 2) return start(null);
  const studs = a.class.students, nameOf = id => studs.find(x => x.id === id)?.name || "";
  const pick = files.map(f => f.guess || "");  // the teacher's choice per file ("" = open)
  let fill = false;  // files without a choice belong to the file above (several photos of one pupil's work)
  const eff = i => { if (pick[i] || !fill) return pick[i]; for (let k = i - 1; k >= 0; k--) if (pick[k]) return pick[k]; return ""; };
  const sels = [], foot = h("div", { class: "small muted", style: "flex:1" });
  const refresh = () => {
    files.forEach((f, i) => {
      const e = eff(i), first = sels[i].options[0];
      first.textContent = !pick[i] && e ? t("up_as_above", { n: nameOf(e) }) : t("up_auto");
      sels[i].closest(".uprow").classList.toggle("set", !!e);
    });
    const done = files.filter((f, i) => eff(i)).length;
    const got = new Set(files.map((f, i) => eff(i)).filter(Boolean));
    const without = studs.filter(x => !got.has(x.id) && !(a.submissions[x.id]?.pages || []).length).map(x => x.name);
    foot.replaceChildren(h("b", {}, t("up_count", { k: done, n: files.length })), done < files.length ? " " + t("up_rest") : "",
      without.length && done ? h("div", {}, t("up_without", { n: without.length, list: without.slice(0, 8).join(", ") + (without.length > 8 ? " …" : "") })) : null);
  };
  const seen = new IntersectionObserver(es => es.forEach(async e => {  // previews only for the rows that are looked at
    if (!e.isIntersecting) return;
    seen.unobserve(e.target);
    const src = await api().file_thumb(e.target.dataset.path);
    if (src) e.target.replaceChildren(h("img", { src, alt: "" }));
  }));
  const rows = files.map((f, i) => {
    const sel = h("select", { "aria-label": t("up_pupil_for", { f: f.name }), onchange: e => { pick[i] = e.target.value; refresh(); } },
      h("option", { value: "" }, t("up_auto")), studs.map(x => h("option", { value: x.id, selected: x.id === pick[i] }, x.name)));
    sels.push(sel);
    const pic = h("div", { class: "upthumb", "data-path": f.path }, icon(f.kind === "photo" ? "image" : "file"));
    if (f.kind === "photo") seen.observe(pic);
    return h("div", { class: "uprow" }, pic,
      h("div", { class: "upname" }, h("div", { class: "ell", title: f.name }, f.name),
        f.guess ? h("div", { class: "small muted" }, t("up_from_name")) : null), sel);
  });
  modal(() => [h("h2", { class: "lt" }, icon("image"), t("up_title", { n: files.length })),
    h("p", { class: "small muted ex" }, t("up_lead")),
    h("div", { class: "row between", style: "margin-bottom:var(--sp-2);gap:var(--sp-3)" },
      toggle(t("up_fill"), "h_up_fill", false, on => { fill = on; refresh(); }),
      h("button", { class: "link small", onclick: () => { pick.fill(""); sels.forEach(x => (x.value = "")); refresh(); } }, t("up_clear"))),
    h("div", { class: "uplist" }, rows),
    h("div", { class: "row", style: "margin-top:var(--sp-3);gap:var(--sp-3);align-items:flex-start" }, foot,
      btn(t("cancel"), { on: closeModal }),
      btn(t("up_go"), { cls: "primary", icon: "arrow", on: async () => {
        const assign = {}; files.forEach((f, i) => { const e = eff(i); if (e) assign[f.path] = e; });
        closeModal(); await start(assign); } }))], "wide");
  refresh();
}
// every file dialog takes several files at once (Ctrl/Shift-click)
async function pickTaskSheet() { const p = await api().pick_documents(); if (p.length) await afterSaves().add_task_sheet(S.a.id, p); }
// The test itself (task sheet) → tasks and points; shown in step 1, apart from the marking scheme
function taskSheetNote() {
  const mats = S.a.materials || [];
  const idx = mats.map(m => m.kind).lastIndexOf("tasks");
  if (idx < 0) return h("p", { class: "small muted ex", style: "margin:var(--sp-1) 0 var(--sp-2)" }, t("s_tasks_lead"));
  const m = mats[idx], fname = m.name || m.file;
  if (m.state === "reading") return h("div", { class: "note accent", style: "margin:var(--sp-2) 0" }, h("span", { class: "spin" }), h("div", {}, t("s_tasks_reading", { file: fname })));
  const key = m.state === "stopped" ? "s_tasks_stopped" : m.state === "empty" || !m.parts ? "s_tasks_empty" : "s_tasks_done";
  return h("div", { class: "note" + (key === "s_tasks_done" ? " accent" : ""), style: "margin:var(--sp-2) 0;align-items:center" },
    icon(key === "s_tasks_done" ? "check" : "info"),
    h("div", { style: "flex:1" }, t(key, { file: fname, n: m.parts || 0 }),
      m.material_taken ? h("div", { class: "small", style: "margin-top:var(--sp-1)" }, icon("book"), " ", t("s_mat_taken", { what: m.material_taken })) : null),
    btn(t("s_mat_show"), { cls: "sm", icon: "file", on: () => materialText(idx, fname) }),
    m.state === "stopped" ? btn(t("s_tasks_again"), { cls: "sm ghost", icon: "refresh", on: async () => afterSaves().reread_material(S.a.id, idx, await api().material_text(S.a.id, idx)) }) : null);
}
async function pickMaterial() { const p = await api().pick_documents(); if (p.length) await afterSaves().add_material(S.a.id, p); }
async function pickContent() { const p = await api().pick_documents(); if (p.length) { await afterSaves().add_content(S.a.id, p); if (p.length > 1) toast(t("multi_queued", { n: p.length }), 4000); } }
// Saving belongs to the assignment that was edited (not to whatever is open when the wait is over), and it sends
// the template as it was before the edit too – the server then applies only the teacher's changes (see merge3).
// The fields on screen may belong to an older template than S.a (a job filled something in while the teacher types):
// so each template object keeps its own base – as it came, then as last sent.
const SAVERS = {}, TPL = new WeakMap();
function saveAssignment(fields) {
  const aid = S.a.id, tpl = fields.template;
  if (tpl) rememberStep("tpl");  // one undo step per burst of edits
  Object.assign(S.a, fields);  // a redraw before the answer shows what the teacher just did
  if (!tpl) return (SAVERS[aid] ||= debouncePatch((f, answered) => sendAssignment(aid, f, answered), 500, f => { if (S.a?.id === aid) Object.assign(S.a, f); }))(fields);
  const own = TPL.get(tpl);
  own.save ||= debouncePatch(async (f, answered) => {
    const sent = f.template, same = await sendAssignment(aid, { ...f, template_base: own.saved.template }, answered);
    own.saved = { template: sent };
    if (!same && S.a?.id === aid) renderAssignment(true);  // the answer also holds what a job filled in meanwhile
  }, 500, f => { if (S.a?.id === aid) Object.assign(S.a, f, { template: tpl }); });  // the one being typed in, with its own base
  own.save({ ...fields, template: structuredClone(tpl) });
}
async function sendAssignment(aid, f, answered) {  // → is the template now as it was sent?
  const sent = JSON.stringify(f.template), res = await api().update_assignment(aid, f);
  answered();
  const step = UNDO.back.findLast(e => e.aid === aid && e.kind === "tpl");
  if (step && f.template) step.after = clone(res.template);  // the state this step led to (see undoStep)
  const same = !f.template || JSON.stringify(res.template) === sent;
  if (S.a?.id === aid) S.a = res;
  toast(t("s_saved"), 900);
  return same;
}

// ---------------------------------------------------------------- tab 1: task & criteria
// Points, results and merging are keyed by the part id, so ids must be unique across all blocks.
const allParts = tpl => tpl.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
function freePartId(tpl) {  // the lowest free "A<n>" – b.parts.length + 1 repeats an id after a part was removed
  const used = new Set(allParts(tpl).map(p => p.id));
  let n = 1;
  while (used.has(`A${n}`)) n++;
  return `A${n}`;
}
function setPartId(tpl, part, input) {  // an empty or taken id is marked and not saved; the last valid one stays
  const v = input.value.trim();
  const bad = !v || allParts(tpl).some(p => p !== part && p.id === v);
  input.classList.toggle("bad", bad);
  input.setAttribute("aria-invalid", bad);
  input.title = bad ? t("s_part_id_taken") : "";
  if (!bad) part.id = v;
  return !bad;
}
// The official grids of the class's syllabus (#135): choose one, change it, go back to the official wording
const GRIDS = new Map();  // class → what official_grids answered
const gridShape = parts => JSON.stringify(parts.map(p => [p.title, +p.max, p.levels]));
function gridPicker(b, tpl, save) {
  const a = S.a, subj = S.ref.subjects.find(x => x.id === a.class.subject);
  if (!subj?.language_subject || a.class.system !== "es" || b !== tpl.blocks.find(x => x.kind === "parts")) return null;
  const box = h("div", { class: "stack", id: "gridPick", style: "margin:var(--sp-2) 0" });
  const fill = ({ grids, unread }) => {
    const cur = b.grid ? b.official || "builtin" : "", at = grids.find(g => g.key === cur);
    const use = async key => {
      const g = grids.find(x => x.key === key);
      const own = b.grid ? at && gridShape(b.parts) !== gridShape(at.parts) : b.parts.some(p => (p.task || p.expectations || p.title || "").trim());
      const judged = Object.values(a.submissions || {}).some(s => s.assessment);
      if ((own || judged) && !await ask([own ? t("s_grid_ask_own") : "", judged ? t("s_grid_ask_judged") : ""].filter(Boolean).join(" "), true, t("s_grid_use"))) return fill({ grids, unread });
      if (S.a?.id !== a.id) return;
      b.parts = structuredClone(g.parts); b.grid = true; b.official = key; b.name = { en: g.title, de: g.title }; b.task ??= "";
      save(); renderAssignment();
    };
    const sum = b.parts.reduce((x, p) => x + (+p.max || 0), 0);
    box.replaceChildren(...[
      grids.length > (b.grid ? 1 : 0) ? h("div", { class: "row small" }, h("span", { class: "muted lt" }, t("s_grid_pick"), hint("h_grid_pick")),
        h("select", { class: "sm", style: "max-width:100%", "aria-label": t("s_grid_pick"), onchange: e => e.target.value && use(e.target.value) },
          at ? null : h("option", { value: "", selected: true }, t("s_grid_none")),
          grids.map(g => h("option", { value: g.key, selected: g.key === cur }, `${g.title} (${g.total})` + (g.page ? ` · ${t("s_page", { p: g.page })}` : ""))))) : null,
      at && gridShape(b.parts) !== gridShape(at.parts) ? h("div", { class: "note small", id: "gridChanged" }, icon("info"),
        h("span", { style: "flex:1" }, sum === at.total ? t("s_grid_changed") : t("s_grid_points", { n: sum, m: at.total })),
        btn(t("s_grid_reset"), { cls: "sm", icon: "undo", on: () => use(cur) })) : null,
      unread.length ? h("div", { class: "note small" }, icon("alert"), h("span", {}, t("s_grid_unread", { title: unread.join(", ") }))) : null].filter(Boolean));
  };
  const known = GRIDS.get(a.class.id);
  if (known) fill(known);
  api().official_grids(a.class.id).then(r => {  // asked every time: a syllabus may have come in meanwhile
    if (JSON.stringify(r) !== JSON.stringify(known)) { GRIDS.set(a.class.id, r); if (S.a?.id === a.id) fill(r); } });
  box.redo = () => GRIDS.has(a.class.id) && fill(GRIDS.get(a.class.id));
  return box;
}
function setupTab() {
  const a = S.a, tpl = a.template;
  const save = () => saveAssignment({ template: tpl });
  const blocks = tpl.blocks.map(b => {
    if (b.kind === "parts" && b.grid) {  // an official grid (#44): one task for the whole text, the criteria with their levels
      const pick = gridPicker(b, tpl, save), saveGrid = () => { save(); pick?.redo(); };  // the note 'differs from the official grid' follows
      return h("div", { class: "card stepcard", "data-drop": "tasks" },
        h("div", { class: "row between" }, h("h3", { class: "lt" }, h("span", { class: "stepno" }, "1"), t("s_step_tasks") + ` · ${nm(b.name)}`, hint("h_step_tasks")),
          btn(t("s_tasks_file"), { cls: "sm", icon: "upload", id: "tasksFileBtn", on: pickTaskSheet })),
        dropHint(), taskSheetNote(),
        h("div", { class: "note small", style: "margin:var(--sp-2) 0" }, icon("info"), h("span", {}, t("s_grid_note"))), pick,
        F(t("s_task"), "h_task", h("textarea", { rows: 3, oninput: e => { b.task = e.target.value; save(); } }, b.task || "")),
        b.parts.map(p => h("div", { style: "border-top:1px solid var(--line);padding:var(--sp-3) 0" },
          h("div", { class: "row" }, h("input", { type: "text", value: p.title, "aria-label": t("s_title"), style: "flex:1;font-weight:600", oninput: e => { p.title = e.target.value; saveGrid(); } }),
            h("label", { class: "row small muted" }, t("s_max"), h("input", { type: "number", class: "num", min: 0, step: 1, value: p.max, oninput: e => { p.max = +e.target.value || 0; saveGrid(); } }), p.unit || "BE")),
          p.aspects ? h("div", { class: "small muted" }, p.aspects) : null,
          gridLevels(p, saveGrid))),
        h("div", { class: "row small muted", style: "margin-top:var(--sp-1)" }, t("s_sum_points", { n: b.parts.reduce((x, p) => x + (+p.max || 0), 0) })));
    }
    if (b.kind === "parts") {
      return h("div", { class: "card stepcard", "data-drop": b === tpl.blocks.find(x => x.kind === "parts") ? "tasks" : null },
        h("div", { class: "row between" }, h("h3", { class: "lt" }, h("span", { class: "stepno" }, "1"), t("s_step_tasks") + (tpl.blocks.length > 1 ? ` · ${nm(b.name)} (${b.weight} %)` : ""), hint("h_step_tasks")),
          h("div", { class: "row", style: "gap:var(--sp-2)" },
            b === tpl.blocks.find(x => x.kind === "parts") ? btn(t("s_tasks_file"), { cls: "sm", icon: "upload", id: "tasksFileBtn", on: pickTaskSheet }) : null,
            btn(t("s_add_part"), { cls: "sm", icon: "plus", on: () => { b.parts.push({ id: freePartId(tpl), key: crypto.randomUUID().slice(0, 8), title: "", max: 10, unit: "BE", task: "", expectations: "" }); save(); renderAssignment(); } }))),
        b === tpl.blocks.find(x => x.kind === "parts") ? [dropHint(), taskSheetNote(), gridPicker(b, tpl, save)] : null,
        b.parts.map((p, i) => h("div", { style: "border-top:1px solid var(--line);padding:var(--sp-3) 0" },
          h("div", { class: "row" },
            h("input", { type: "text", value: p.id, style: "width:70px", oninput: e => { if (setPartId(tpl, p, e.target)) save(); } }), i ? null : hint("h_part_id"),  // the explanations once, at the first task (#138)
            h("input", { type: "text", value: p.title, placeholder: t("s_title"), style: "flex:1;min-width:180px", oninput: e => { p.title = e.target.value; save(); } }), i ? null : hint("h_part_title"),
            h("label", { class: "row small muted" }, t("s_max"), i ? null : hint("h_part_max"), h("input", { type: "number", class: "num", min: 0, step: 1, value: p.max, oninput: e => { p.max = +e.target.value || 0; save(); updateDraftGate(); } }), p.unit || "BE"),
            h("button", { class: "btn iconbtn", title: t("s_remove_part"), onclick: () => { b.parts.splice(i, 1); save(); renderAssignment(); } }, icon("trash"))),
          h("div", { style: "margin-top:var(--sp-3)" },
            F(t("s_task"), "h_task", h("textarea", { rows: 2, oninput: e => { p.task = e.target.value; save(); updateDraftGate(); } }, p.task || "")),
            // 'gründlich': the AI thinks thoroughly about this task even with a checklist (#163) – slower
            // only with expectations: without a checklist the choice 'thinking' decides (#217)
            (p.expectations || "").trim() || p.thorough ? h("label", { class: "check small", style: "margin-top:var(--sp-2)" }, h("input", { type: "checkbox", checked: !!p.thorough,
              onchange: e => { if (e.target.checked) p.thorough = true; else delete p.thorough; save(); } }), t("s_thorough"), hint("h_thorough")) : null),
          tpl.criteria?.length ? criteriaPicker(tpl, p, save) : null)),
        h("div", { class: "row small muted", style: "margin-top:var(--sp-1)" }, t("s_sum_points", { n: b.parts.reduce((x, p) => x + (+p.max || 0), 0) })));
    }
    return h("div", { class: "card" }, h("h3", {}, `${nm(b.name)} (${b.weight} %)`),
      h("p", { class: "muted small" }, b.parts.map(p => `${p.title} – ${p.hint || ""}`).join(" · ")));
  });
  const weights = tpl.blocks.length > 1 ? h("div", { class: "row" }, h("span", { class: "small muted lt" }, t("s_weights"), hint("h_weights")),
    tpl.blocks.map(b => h("label", { class: "row small" }, nm(b.name), h("input", { type: "number", class: "num", value: b.weight, min: 0, max: 100,
      oninput: e => { b.weight = +e.target.value || 0; save(); } }), "%")),
    // every block at 0 %: there is nothing to average – no grade (not the worst one), and the teacher is told why
    tpl.blocks.every(b => !+b.weight) ? h("div", { class: "note warn small" }, icon("alert"), h("span", {}, t("s_weights_zero"))) : null) : null;
  const subj = S.ref.subjects.find(s => s.id === a.class.subject);
  const fbl = h("select", { onchange: e => { tpl.feedback_lang = e.target.value; save(); } },
    ["de", "en"].map(l => h("option", { value: l, selected: (tpl.feedback_lang || classTextLang(a.class)) === l }, window.I18N[l]._name)));
  const addr = h("select", { onchange: e => { tpl.address = e.target.value; save(); } },
    [["du", "du"], ["Sie", "Sie"], ["you", "you"]].map(([v, l]) => h("option", { value: v, selected: tpl.address === v }, l)));
  // photos while assessing: where needed (default) · for every part · never – with which parts that means
  const photoSetting = (() => { const cur = tpl.image_analysis === false ? "off" : tpl.image_analysis === "all" ? "all" : "auto";
          const ids = a.photo_parts || [];
          return h("div", {}, h("div", { class: "lt small", style: "font-weight:600;margin-bottom:var(--sp-1)" }, t("s_image_analysis"), hint("h_image_analysis")),
            h("div", { class: "seg" }, [["auto", true], ["all", "all"], ["off", false]].map(([k, v]) =>
              h("button", { class: cur === k ? "on" : "", onclick: () => { tpl.image_analysis = v; save(); renderAssignment(); } }, t("s_img_" + k)))),
            h("div", { class: "small muted", style: "margin-top:var(--sp-1)" },
              cur === "off" ? t("s_img_off_sub") : cur === "all" ? t("s_img_all_sub") : ids.length ? t("s_img_auto_sub", { list: ids.join(", ") }) : t("s_img_auto_none"))); })();
  return h("div", { class: "setgrid" },
    h("div", {}, roleCompare(), h("div", { id: "partsEditor" }, blocks), schemeSection(), contentCard()),
    h("div", {},
      guidanceCard(),
      h("div", { class: "card stack" },
        h("h3", { class: "lt" }, t("s_language"), hint("h_influence")),
        // only handwriting: the AI does not assess language, the choice is greyed out (#296)
        h("fieldset", { class: "stack plain", disabled: onlyHandwriting(a) },
        toggle(t("s_mark_errors"), "h_mark_errors", (tpl.language || {}).mark_errors !== false && !onlyHandwriting(a), on => {
          tpl.language = tpl.language || {}; tpl.language.mark_errors = on;
          if (!on) tpl.context_fix_mode = "auto";  // language does not count → spelling repaired automatically
          save(); renderAssignment(); }),
        ...(tpl.language || {}).mark_errors === false ? [h("p", { class: "small muted ex", style: "margin:0" }, t("s_mark_errors_off"))] : [languageInfluence(tpl, save)]),
        languageCounts(tpl) ? spellingNote() : null),
      // how the assessment is made and handed back – its own card, not under 'Language'
      h("div", { class: "card stack" },
        h("h3", { class: "lt" }, t("s_assess_fb")),
        photoSetting,
        weights,
        h("div", { class: "grid2" }, F(t("s_fb_lang"), "h_fb_lang", fbl), F(t("s_address"), "h_address", addr)),
        h("label", { class: "check" }, h("input", { type: "checkbox", checked: a.grade_suggestion !== false, onchange: e => saveAssignment({ grade_suggestion: e.target.checked }) }), t("s_grade_suggest"), hint("h_grade_suggest")),
        a.pass_mark ? h("div", { class: "row small", style: "gap:var(--sp-2)" }, t("s_pass_at"),
          h("input", { type: "number", class: "num", id: "passAt", min: 1, max: 99, step: 1, value: tpl.pass_at || 50, "aria-label": t("s_pass_at"), onchange: e => {
            const v = Math.min(99, Math.max(1, Math.round(+e.target.value) || 50));
            e.target.value = v; if (v === 50) delete tpl.pass_at; else tpl.pass_at = v; save(); } }), t("s_pass_of"), hint("h_pass_at")) : null,
        a.pass_mark && a.progress?.confirmed ? h("p", { class: "small muted", style: "margin:0" }, t("s_pass_confirmed", { n: a.progress.confirmed })) : null),
      curriculumCard()));
}
// Which assessment criteria (European Schools AO1–AO4) a task assesses – several allowed
function criteriaPicker(tpl, p, save) {
  const names = h("span", { class: "small muted" });
  const showNames = () => names.textContent = tpl.criteria.filter(c => (p.criteria || []).includes(c.id)).map(c => nm(c.name)).join(" · ") || t("s_criteria_none");
  showNames();
  return h("div", { class: "row small", style: "margin-top:var(--sp-3);gap:var(--sp-2)" },
    h("span", { class: "muted lt" }, t("s_criteria"), hint("h_criteria")),
    h("div", { class: "seg" }, tpl.criteria.map(c => h("button", { class: (p.criteria || []).includes(c.id) ? "on" : "", title: `${nm(c.name)} – ${nm(c.covers)}`,
      onclick: e => {
        const set = new Set(p.criteria || []);
        set.has(c.id) ? set.delete(c.id) : set.add(c.id);
        p.criteria = [...set].sort();
        p.criteria_by_teacher = true;
        e.currentTarget.classList.toggle("on", set.has(c.id));
        showNames(); save();
      } }, nm(c.code)))),
    names);
}
// Profile per assessment criterion: points of the tagged tasks → band A–FX with the syllabus descriptor (the band
// is not sent while the grade is withheld)
function criteriaProfile(a, r, compact = false) {
  const defs = a.template.criteria || [];
  const prof = r?.criteria || {};
  const rows = defs.filter(c => prof[c.id]);
  if (!rows.length) return null;
  const subj = S.ref.subjects.find(x => x.id === a.class.subject);
  const descr = (c, band) => c.descriptors?.[band]  // read from the class's syllabus (#110)
    || subj?.descriptors?.[c.id]?.[S.lang]?.[band] || subj?.descriptors?.[c.id]?.en?.[band] || "";
  if (compact) return h("div", { class: "row small", style: "gap:var(--sp-3)" }, rows.map(c => h("span", { title: `${nm(c.name)}: ${prof[c.id].percent} %` + (r.withheld ? "" : ` – ${descr(c, prof[c.id].band)}`) },
    h("span", { class: "muted" }, nm(c.code) + " "), h("b", {}, r.withheld ? `${prof[c.id].percent} %` : prof[c.id].text))), hint("h_profile"));
  return h("div", { class: "card", id: "critprof", style: "margin:var(--sp-3) 0" }, h("h3", { class: "lt" }, t("as_profile"), hint("h_profile")),
    rows.map(c => h("div", { style: "padding:var(--sp-2) 0;border-top:1px solid var(--line)" },
      h("div", { class: "row between" }, h("b", {}, `${nm(c.code)} ${nm(c.name)}`),
        h("span", {}, h("span", { class: "small muted" }, `${prof[c.id].parts.join(", ")} · ${prof[c.id].percent} %` + (r.withheld ? "" : " → ")), h("b", {}, r.withheld ? "" : prof[c.id].text))),
      r.withheld ? null : h("div", { class: "small muted", style: "margin-top:var(--sp-1)" }, descr(c, prof[c.id].band)))));
}
// A switch (on/off) – clearer than a checkbox for settings that change what PenPal does
function toggle(label, hintKey, on, change) {
  const input = h("input", { type: "checkbox", role: "switch", checked: on, onchange: e => change(e.target.checked) });
  return h("label", { class: "switch" }, input, h("span", { class: "knob", "aria-hidden": "true" }), h("span", { class: "lt" }, label, hintKey ? hint(hintKey) : null));
}
// The AI still corrects pupils' spelling while reading handwriting: said wherever language counts (#296). Typed pages are exact.
const handwritten = (a, sids) => a.pages.some(p => !p.typed && !p.deleted && (!sids || sids.includes(p.student_id)));
const onlyHandwriting = a => handwritten(a) && !a.pages.some(p => p.typed && !p.deleted);
// a scored language area or an official grid counts language even with the error marking off
const languageCounts = tpl => tpl.language?.mark_errors !== false || tpl.blocks.some(b => b.kind === "grades" || b.grid);
const spellingNote = old => h("div", { class: "note warn small full spellnote" }, icon("alert"), h("span", {}, t("spelling_note"), old ? " " + t("spelling_old") : ""));
// proposals on language from before: they stay as they are until the work is assessed again, or the teacher changes them
const oldLanguage = sub => !!sub.errors?.length || sub.assessment?.deduction_ai > 0 || Object.values(sub.assessment?.language_scores || {}).some(r => r.ai_grade != null);
const byTeacher = r => r.by_teacher ? h("div", { class: "small" }, icon("edit"), " ", t("as_by_teacher")) : null;
// How language errors count: only commented / scored area / deduction (depends on the syllabus)
function languageInfluence(tpl, save) {
  const lang = tpl.language = tpl.language || {};
  const hasScored = tpl.blocks.some(b => b.kind === "grades");
  const cur = lang.influence || (hasScored ? "scored" : "comment");
  const opts = [["comment", "s_inf_comment"], ["deduction", "s_inf_deduction"], ...(hasScored ? [["scored", "s_inf_scored"]] : [])];
  const units = S.a.scale.suffix === "NP" || S.a.scale.kind === "numeric";
  // European Schools, a subject that is not a language: the rule as ⓘ next to the choice, a warning only with
  // "deduction" (#95)
  const esRule = S.a.scale.group === "eu" && !S.ref.subjects.find(x => x.id === S.a.class.subject)?.language_subject;
  const box = h("div", { class: "stack" },
    h("div", { class: "row", style: "gap:var(--sp-2);align-items:center" },
      h("div", { class: "seg" }, opts.map(([k, lab]) => h("button", { class: cur === k ? "on" : "", onclick: () => { lang.influence = k; save(); renderAssignment(); } }, t(lab)))),
      esRule ? hint("s_inf_es_rule") : null),
    h("p", { class: "small muted ex", style: "margin:0" }, t(cur === "scored" ? "s_inf_scored_sub" : cur === "deduction" ? "s_inf_deduction_sub" : "s_inf_comment_sub",
      { w: (tpl.blocks.find(b => b.kind === "grades") || {}).weight })),
    cur === "deduction" ? (units
      ? h("label", { class: "row small" }, t("s_max_deduction"), h("input", { type: "number", class: "num", min: 0, max: 5, step: 0.5, value: lang.max_deduction ?? 2,
          oninput: e => { lang.max_deduction = +e.target.value || 0; save(); } }), S.a.scale.suffix || "", hint("h_max_deduction"))
      : h("div", { class: "note" }, icon("info"), t("s_deduction_units"))) : null,
    // European Schools: in a subject that is not a language, language weaknesses must not lower the mark (#41)
    cur === "deduction" && esRule
      ? h("div", { class: "note warn small" }, icon("alert"), h("span", {}, t("s_inf_es_rule"))) : null);
  return box;
}

function expectationsCard() {
  const a = S.a, tpl = a.template;
  const save = () => saveAssignment({ template: tpl });
  const parts = tpl.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  return h("div", { class: "card", style: "margin-top:var(--sp-4)" }, parts.map((p, i) => h("div", { style: i ? "border-top:1px solid var(--line);padding-top:var(--sp-3);margin-top:var(--sp-3)" : "" },
    h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" },
      h("div", { style: "max-width:100%" }, h("b", {}, p.levels?.length ? p.title : `${p.id} ${p.title || ""}`), h("span", { class: "small muted" }, ` · ${p.max || "?"} ${p.unit || "BE"}`),
        p.task ? h("div", { class: "small muted ell", style: "max-width:560px", title: p.task }, p.task) : null),
      p.scheme_source === "ai" ? h("span", { class: "badge aib" }, icon("sparkle"), t("s_ai_badge")) : null),
    p.levels?.length ? gridLevels(p)  // an official grid criterion: its levels decide (#44)
      : F(t("s_expect"), "h_expect", h("textarea", { rows: 6, oninput: e => { p.expectations = e.target.value; if (p.scheme_source === "ai") p.scheme_source = "ai-edited"; save(); } }, p.expectations || "")))));
}
// tasks + points complete? (the AI draft builds on them)
function draftGate() {
  const parts = S.a.template.blocks.filter(b => b.kind === "parts" && !b.grid).flatMap(b => b.parts);
  const missing = [];
  for (const p of parts) {
    if (!(p.task || "").trim()) missing.push(t("s_gate_task", { id: p.id }));
    if (!(+p.max > 0)) missing.push(t("s_gate_points", { id: p.id }));
  }
  return missing;
}
function updateDraftGate() {
  const el = $("#aiChoice");
  if (!el) return;
  const m = draftGate();
  el.classList.toggle("locked", m.length > 0);
  el.querySelector(".gate").textContent = m.length ? t("s_gate_missing", { list: m.slice(0, 3).join(", ") + (m.length > 3 ? " …" : "") }) : "";
}

// Explanations that can be folded away into a small "ⓘ" chip – and brought back with one click
function tipHidden(id) { return (S.state.settings.hidden_tips || []).includes(id); }
async function setTipHidden(id, hide) {
  const list = new Set(S.state.settings.hidden_tips || []);
  hide ? list.add(id) : list.delete(id);
  S.state.settings = await api().set_setting("hidden_tips", [...list]);
}
function explain(id, content, label = "tip_show") {
  const slot = h("div", { class: "tipslot ex" });
  const render = () => {
    if (tipHidden(id)) {
      slot.replaceChildren(h("button", { class: "tipchip", title: t("tip_show_title"), onclick: async () => { await setTipHidden(id, false); render(); slot.firstChild?.classList.add("tipin"); } },
        icon("info"), t(label)));
      return;
    }
    const box = h("div", { class: "tipbox" }, content(),
      h("button", { class: "btn iconbtn tipx", title: t("tip_hide_title"), onclick: async () => {
        box.classList.add("tipout");
        setTimeout(async () => { await setTipHidden(id, true); render(); }, 220);
      } }, icon("x")));
    slot.replaceChildren(box);
  };
  render();
  return slot;
}

// Marking scheme vs. task material – two different things, shown differently
function docKindDialog(path) {  // one path or several (all dropped at once: same kind for all)
  const name = [].concat(path).map(p => p.split(/[\\/]/).pop()).join(" · ");
  modal(() => [h("h2", {}, t("dk_title")), h("p", { class: "muted small" }, name),
    h("div", { class: "rolecmp", style: "grid-template-columns:repeat(auto-fit, minmax(180px, 1fr))" },
      h("button", { class: "role scheme choice", onclick: () => { closeModal(); afterSaves().add_task_sheet(S.a.id, path); } }, icon("file"), h("div", {}, h("b", {}, t("dk_tasks")), h("div", { class: "small" }, t("dk_tasks_sub")))),
      h("button", { class: "role scheme choice", onclick: () => { closeModal(); afterSaves().add_material(S.a.id, path); } }, icon("clipboard"), h("div", {}, h("b", {}, t("rc_scheme")), h("div", { class: "small" }, t("rc_scheme_sub")))),
      h("button", { class: "role content choice", onclick: () => { closeModal(); afterSaves().add_content(S.a.id, path); } }, icon("book"), h("div", {}, h("b", {}, t("rc_content")), h("div", { class: "small" }, t("rc_content_sub")))))]);
}
function roleCompare() {
  return explain("cmp_scheme_material", () => h("div", { class: "rolecmp" },
    h("div", { class: "role scheme" }, icon("clipboard"), h("div", {}, h("b", {}, t("rc_scheme")), h("div", { class: "small" }, t("rc_scheme_sub")), h("span", { class: "rtag scheme" }, "→ " + t("rc_points")))),
    h("div", { class: "role content" }, icon("book"), h("div", {}, h("b", {}, t("rc_content")), h("div", { class: "small" }, t("rc_content_sub")), h("span", { class: "rtag content" }, "→ " + t("rc_no_points"))))), "tip_cmp");
}
function schemeSection() {
  return h("div", { class: "rolesec scheme", "data-drop": "scheme", style: "margin-top:var(--sp-4)" }, h("div", { class: "row", style: "gap:var(--sp-2);margin-bottom:var(--sp-2)" }, h("span", { class: "stepno" }, "2"), icon("clipboard"), h("h3", { style: "margin:0" }, t("rc_scheme")), h("span", { class: "rtag scheme" }, "→ " + t("rc_points")), hint("h_scheme")),
    dropHint(), eitherOr(), expectationsCard());
}
function contentCard() {
  const a = S.a, docs = a.content_docs || [];
  return h("div", { class: "rolesec content", "data-drop": "content", style: "margin-top:var(--sp-4)" },
    h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" },
      h("div", { class: "row", style: "gap:var(--sp-2)" }, h("span", { class: "stepno" }, "3"), icon("book"), h("h3", { style: "margin:0" }, t("rc_content")), h("span", { class: "rtag content" }, "→ " + t("rc_no_points")), h("span", { class: "small muted" }, t("s_optional")), hint("h_content")),
      btn(t("ct_upload"), { cls: "sm", icon: "upload", on: pickContent })),
    h("p", { class: "small muted ex", style: "margin:0 0 var(--sp-3)" }, t("ct_lead")),
    dropHint(),
    docs.length ? docs.map((d, i) => h("div", { class: "row between", style: "padding:var(--sp-2) 0;border-top:1px solid var(--line)" },
      h("div", { class: "row" }, icon("file"), h("div", {}, h("b", {}, d.name), h("div", { class: "small muted" }, t("ct_meta", { c: d.chars, p: d.pages || 1 }),
        d.from_scheme ? " · " + t("ct_from_scheme") + (d.note ? ` (${d.note})` : "") : ""))),
      h("div", { class: "row", style: "gap:var(--sp-1)" },
        btn(t("ct_show"), { cls: "sm", icon: "eye", on: () => contentText(i, d.name) }),
        h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { if (!await ask(t("confirm_delete_content"), true)) return; S.a = await afterSaves().remove_content(a.id, i); renderAssignment(); } }, icon("trash")))))
      : h("div", { class: "note" }, icon("info"), t("ct_none")));
}
async function contentText(i, name) {
  const ta = h("textarea", { rows: 20, style: "font-size:13px" }, await api().content_text(S.a.id, i));
  modal(() => [h("h2", {}, name), h("p", { class: "small muted ex" }, t("ct_text_lead")), ta,
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("close"), { on: closeModal }),
      btn(t("save"), { cls: "primary", on: async () => { await api().save_content_text(S.a.id, i, ta.value); closeModal(); toast(t("s_saved")); } }))], "wide");
}

// Marking scheme: EITHER read it from a file (then nothing needs typing) OR type it in.
function eitherOr() {
  const a = S.a;
  const mats = a.materials || [];
  const idx = mats.findLastIndex(m => m.kind !== "tasks");  // the task sheet has its own note in step 1
  const last = idx >= 0 ? mats[idx] : null;
  const fname = last ? (last.name || last.file) : "";
  if (last && last.state === "reading") {
    return h("div", { class: "note accent", style: "margin-bottom:var(--sp-3)" }, h("span", { class: "spin" }),
      h("div", {}, t("s_mat_reading", { file: fname })));
  }
  if (last && (last.state === "done" || last.state === "empty" || last.state === "stopped" || last.parts != null)) {
    return h("div", { class: "note accent", style: "margin-bottom:var(--sp-3);align-items:center" }, icon(last.state === "done" ? "check" : "info"),
      h("div", { style: "flex:1" }, last.state === "stopped" ? t("s_mat_stopped", { file: fname }) : last.state === "empty" ? t("s_mat_empty", { file: fname }) : t("s_mat_done", { file: fname }),
        last.material_taken ? h("div", { class: "small", style: "margin-top:var(--sp-1)" }, icon("book"), " ", t("s_mat_taken", { what: last.material_taken })) : null),
      btn(t("s_mat_show"), { cls: "sm", icon: "file", on: () => materialText(idx, fname) }),
      btn(t("s_mat_other"), { cls: "sm ghost", icon: "upload", on: pickMaterial }),
      (a.content_docs || []).length ? null : btn(t("ct_upload"), { cls: "sm ghost", icon: "book", on: pickContent }));
  }
  const choice = (ic, title, sub, on) => h("button", { class: "card choice", onclick: on }, icon(ic, "ico big"),
    h("div", {}, h("b", {}, title), h("div", { class: "small muted ex" }, sub)));
  return h("div", { style: "margin-bottom:var(--sp-3)" },
    a.scheme_draft ? schemeDraftNote() : null,
    h("div", { class: "row between small muted", style: "margin-bottom:var(--sp-2)" }, h("span", { class: "ex" }, t("s_eo_lead")),
      h("button", { class: "link", onclick: pickContent }, icon("book"), " ", t("s_eo_content"))),
    h("div", { class: "eo three" },
      choice("upload", t("s_eo_file"), t("s_eo_file_sub"), pickMaterial),
      h("div", { class: "eo-or" }, t("s_eo_or")),
      choice("edit", t("s_eo_type"), t("s_eo_type_sub"), () => { const f = $(".rolesec.scheme textarea"); if (f) { f.scrollIntoView({ block: "center" }); f.focus(); } }),
      h("div", { class: "eo-or" }, t("s_eo_or")),
      (() => { const m = draftGate(); const c = choice("sparkle", t("s_eo_ai"), t("s_eo_ai_sub"), () => { if (draftGate().length) { toast(t("s_ai_need_task"), 5000); $("#partsEditor")?.scrollIntoView({ behavior: "smooth" }); return; } startDraft(); });
        c.id = "aiChoice"; c.classList.toggle("locked", m.length > 0);
        c.querySelector("div").append(h("div", { class: "gate small" }, m.length ? t("s_gate_missing", { list: m.slice(0, 3).join(", ") + (m.length > 3 ? " …" : "") }) : ""));
        return c; })()));
}
async function startDraft() {
  const a = S.a;
  const parts = a.template.blocks.filter(b => b.kind === "parts" && !b.grid).flatMap(b => b.parts);
  if (!parts.length) return toast(t("s_grid_no_draft"), 6000);  // an official grid only (#44)
  if (draftGate().length) return toast(t("s_ai_need_task"), 5000);
  const filled = parts.some(p => (p.expectations || "").trim());
  const hasCurr = (a.class.curricula || []).length > 0;
  if (!filled && hasCurr) return afterSaves().draft_scheme(a.id, false);
  modal(() => [h("h2", { class: "lt" }, icon("sparkle"), t("s_eo_ai")),
    !hasCurr ? h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("info"), t("s_ai_no_curr")) : null,
    filled ? h("p", {}, t("s_ai_overwrite_q")) : null,
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }),
      filled ? btn(t("s_ai_only_empty"), { on: () => { closeModal(); afterSaves().draft_scheme(a.id, false); } }) : null,
      btn(filled ? t("s_ai_overwrite") : t("s_eo_ai"), { cls: "primary", icon: "sparkle", on: () => { closeModal(); afterSaves().draft_scheme(a.id, filled); } }))]);
}
function schemeDraftNote() {
  const d = S.a.scheme_draft;
  return h("div", { class: "note accent", style: "margin-bottom:var(--sp-3);align-items:center" }, icon("sparkle"),
    h("div", { style: "flex:1" }, h("b", {}, t("s_ai_draft_title", { at: d.at })),
      h("div", { class: "small" }, d.refs?.length ? t("s_ai_based_on", { refs: d.refs.join(" · ") }) : t("s_ai_based_task"), d.material ? " " + t("s_ai_plus_material") : "")),
    btn(t("s_ai_redo"), { cls: "sm", icon: "refresh", on: startDraft }),
    h("button", { class: "btn iconbtn", title: t("close"), onclick: async () => { S.a = await afterSaves().update_assignment(S.a.id, { scheme_draft: null }); renderAssignment(); } }, icon("x")));
}
async function materialText(idx, fname) {
  const text = await api().material_text(S.a.id, idx);
  const ta = h("textarea", { rows: 18, style: "font-size:13px" }, text);
  modal(() => [h("h2", {}, t("s_mat_text_title", { file: fname })), h("p", { class: "muted small ex" }, t("s_mat_text_lead")), ta,
    h("div", { class: "note", style: "margin-top:var(--sp-3)" }, icon("alert"), t((S.a.materials[idx] || {}).kind === "tasks" ? "s_tasks_redo_warn" : "s_mat_redo_warn")),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("close"), { on: closeModal }),
      btn(t("s_mat_redo"), { cls: "primary", icon: "refresh", on: async () => { closeModal(); await afterSaves().reread_material(S.a.id, idx, ta.value); } }))], "wide");
}
function curriculumCard() {
  const a = S.a, c = a.class;
  const items = c.curricula.flatMap(cu => cu.items.map(it => ({ ...it, doc: cu.title })));
  const refs = a.curriculum_refs || [];
  const key = it => `${it.doc}|${it.page}|${it.quote}`;
  const chosen = new Set(refs.map(key));
  const save = (next, dismissed) => {
    a.curriculum_refs = next;
    const f = { curriculum_refs: next };
    if (dismissed) f.refs_dismissed = a.refs_dismissed = [...new Set([...(a.refs_dismissed || []), dismissed])];
    saveAssignment(f);
    renderAssignment();
  };
  const add = it => save([...refs, { ...it, kind: it.kind === "skill" ? "skill" : "topic", source: "teacher" }]);
  const remove = r => save(refs.filter(x => key(x) !== key(r)), r.source === "ai" ? key(r) : null);
  if (!items.length) return h("div", { class: "card" }, h("h3", {}, t("s_curr")),
    h("div", { class: "note" }, icon("info"), h("div", {}, t("s_curr_none"), " ", h("button", { class: "link", onclick: () => go({ type: "class", id: c.id }) }, t("s_curr_upload_link")))));
  // the references by year group (the class's year first), inside each topics, then skills – each by page
  const yearOf = it => it.year ?? items.find(x => key(x) === key(it))?.year ?? "";
  const myYear = (c.year || "").replace(/\s/g, "").toUpperCase();
  const yearRank = y => (y && y.toUpperCase() === myYear ? 0 : y ? 1 : 2);
  const years = [...new Set(refs.map(yearOf))].sort((x, y) => yearRank(x) - yearRank(y) || x.localeCompare(y, undefined, { numeric: true }));
  const group = (kind, y) => refs.filter(r => (r.kind || "topic") === kind && yearOf(r) === y).sort((x, z) => (x.page || 0) - (z.page || 0));
  // the ordered entry behind a reference (also one merged into its table topic) – shown with its cleaned title
  const entry = r => items.find(x => (r.uid && x.uid === r.uid) || (x.doc === r.doc && ((x.page === r.page && x.quote === r.quote)
    || (x.also || []).some(o => o.page === r.page && o.quote === r.quote)))) || r;
  const row = r => { const e = entry(r), kids = curKids(items, e), top = curParent(items, e); return h("div", { class: "refrow" },
    h("div", { style: "flex:1;min-width:0" },
      h("div", {}, h("b", {}, `${r.code ? r.code + " " : ""}${e.title || r.title}`), r.source === "ai" ? h("span", { class: "ai", title: t("s_ai_badge") }, " ", icon("sparkle")) : null,
        e.weeks ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, e.weeks) : null,
        e.strand ? h("span", { class: "badge", style: "margin-left:var(--sp-1)" }, e.strand) : null,
        r.parts?.length ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, r.parts.join(" · ")) : null),
      top ? h("div", { class: "small muted", style: "margin-top:2px" }, t("cu_in_topic", { t: top.title })) : null,
      kids.length ? h("div", { class: "small", style: "margin-top:2px" }, h("span", { class: "muted" }, t("cu_contents") + ": "), kids.map(k => k.title).join(" · ")) : null,
      r.why ? h("div", { class: "small", style: "margin-top:2px" }, r.why) : null,
      h("div", { class: "small muted", style: "margin-top:2px" }, `„${r.quote}“ – ${r.doc}, ${t("s_page", { p: r.page })}`)),
    h("button", { class: "btn iconbtn", title: t("s_curr_remove"), onclick: () => remove(r) }, icon("x"))); };
  const groups = years.map(y => h("div", { class: "refyear" },
    h("div", { class: "refyhead" }, h("b", {}, y || t("s_curr_all_years")), yearRank(y) === 0 ? h("span", { class: "badge" }, t("s_curr_this_class")) : null),
    [["topic", "s_curr_topics"], ["skill", "s_curr_skills"]].map(([k, lab]) => {
      const g = group(k, y);
      return g.length ? h("div", {}, h("h4", { class: "lt", style: "margin:var(--sp-2) 0 2px" }, t(lab), h("span", { class: "muted small" }, ` ${g.length}`)), g.map(row)) : null;
    })));
  // everything else from the curriculum: folded away, as an outline (year → strand → topic → contents and skills),
  // the class's year open, searchable
  const search = h("input", { type: "search", placeholder: t("s_search") });
  const list = h("div", { class: "checklist" });
  const ordered = items.some(it => it.kind);
  const fill = () => {
    const q = search.value.toLowerCase();
    if (ordered && !q) return list.replaceChildren(curOutline(items, { myYear, chosen: it => chosen.has(key(it)), pick: add }));
    const rows = items.filter(it => !chosen.has(key(it)) && (!q || `${it.code} ${it.title} ${it.quote} ${it.strand || ""}`.toLowerCase().includes(q)))
      .sort((x, y) => yearRank(yearOf(x)) - yearRank(yearOf(y)) || (yearOf(x) || "").localeCompare(yearOf(y) || "", undefined, { numeric: true }) || (x.page - y.page));
    list.replaceChildren(...rows.slice(0, 300).map(it => h("label", {},
      h("input", { type: "checkbox", onchange: () => add(it) }),
      h("div", {}, h("b", {}, `${it.code ? it.code + " " : ""}${it.title}`), " ", h("span", { class: "badge" }, yearOf(it) || t("s_curr_all_years")),
        h("div", { class: "small muted" }, `„${it.quote}“ · ${it.doc}, ${t("s_page", { p: it.page })}`)))));
  };
  search.oninput = fill;
  const more = h("details", { class: "more", style: "margin-top:var(--sp-3)" }, h("summary", { class: "small" }, t("s_curr_more", { n: items.length - refs.length })), h("div", { class: "stack", style: "margin-top:var(--sp-2)" }, search, list));
  more.addEventListener("toggle", () => { if (more.open && !list.childElementCount) fill(); });
  return h("div", { class: "card stack" },
    h("div", { class: "row between" }, h("h3", { class: "lt" }, t("s_curr"), hint("h_curr")),
      btn(refs.some(r => r.source === "ai") ? t("s_curr_resuggest") : t("s_curr_suggest"), { cls: "sm", icon: "sparkle", on: () => afterSaves().suggest_refs(a.id) })),
    refs.length ? h("p", { class: "small muted ex", style: "margin:0" }, t("s_curr_check")) : h("div", { class: "note" }, icon("info"), t("s_curr_empty")),
    ...groups,
    refs.length ? h("div", { class: "row between", style: "margin-top:var(--sp-2);border-top:1px solid var(--line);padding-top:var(--sp-3)" },
      h("span", { class: "small muted ex", style: "flex:1;min-width:200px" }, t("cu_draft_sub")),
      btn(t("cu_draft"), { cls: "sm", icon: "sparkle", on: () => { if (draftGate().length) { toast(t("s_ai_need_task"), 5000); $("#partsEditor")?.scrollIntoView({ behavior: "smooth" }); return; } startDraft(); } })) : null,
    more);
}

// ---------------------------------------------------------------- curriculum in order (penpal/curriculum.py)
const curKids = (items, e) => e?.uid ? items.filter(x => x.parent === e.uid && x.doc === e.doc) : [];
const curParent = (items, e) => e?.parent ? items.find(x => x.uid === e.parent && x.doc === e.doc) : null;
// Outline of ordered entries: year (the class's first and open) → strand → topic (time) → contents and skills as chips;
// below, folded: assessment criteria, EU key competences, notes. pick(it) adds an entry, chosen(it) marks it.
function curOutline(items, { myYear = "", chosen = () => false, pick = null, edit = null } = {}) {
  const yr = it => it.year || "";
  const rank = y => (y && y.toUpperCase() === myYear ? 0 : y ? 1 : 2);
  const years = [...new Set(items.filter(it => ["topic", "content", "skill"].includes(it.kind)).map(yr))]
    .sort((a, b) => rank(a) - rank(b) || a.localeCompare(b, undefined, { numeric: true }));
  const chip = it => h("button", { class: "cchip" + (it.kind === "skill" ? " skill" : "") + (chosen(it) ? " on" : ""), title: `„${it.quote}“ · ${t("s_page", { p: it.page })}`,
    onclick: e => { e.preventDefault(); if (edit) edit(it); else if (pick && !chosen(it)) pick(it); } }, it.title);
  const topicRow = tp => {
    const kids = curKids(items, tp);
    const cont = kids.filter(k => k.kind === "content"), sk = kids.filter(k => k.kind === "skill");
    return h("div", { class: "ctopic" },
      h("div", { class: "row", style: "gap:var(--sp-2);flex-wrap:nowrap;align-items:flex-start" },
        pick ? h("input", { type: "checkbox", checked: chosen(tp), disabled: chosen(tp), onchange: () => pick(tp) }) : null,
        h("div", { style: "flex:1;min-width:0" },
          h("b", { title: `„${tp.quote}“ · ${t("s_page", { p: tp.page })}`, onclick: edit ? () => edit(tp) : null, class: edit ? "click" : "" }, `${tp.code ? tp.code + " " : ""}${tp.title}`),
          tp.weeks ? h("span", { class: "muted small" }, ` · ${tp.weeks}`) : null,
          cont.length ? h("div", { class: "cchips" }, cont.map(chip)) : null,
          sk.length ? h("div", { class: "cchips" }, h("span", { class: "small muted" }, t("cu_skills") + ":"), sk.map(chip)) : null)));
  };
  const block = y => {
    const inY = items.filter(it => yr(it) === y);
    const topics = inY.filter(it => it.kind === "topic");
    const strands = [...new Set(topics.map(x => x.strand || ""))].sort((a, b) => (a ? 0 : 1) - (b ? 0 : 1) || a.localeCompare(b));
    const loose = inY.filter(it => ["content", "skill"].includes(it.kind) && !curParent(items, it));
    const body = h("div", {},
      strands.map(st => h("div", { class: "cstrand" }, strands.length > 1 || st ? h("div", { class: "cstrand-h" }, st || t("cu_no_strand")) : null,
        topics.filter(x => (x.strand || "") === st).map(topicRow))),
      loose.length ? h("div", { class: "ctopic" }, h("div", { class: "small muted" }, t("cu_loose")), h("div", { class: "cchips" }, loose.map(chip))) : null);
    return h("details", { class: "cyear", open: rank(y) === 0 || years.length === 1 },
      h("summary", {}, h("b", {}, y || t("s_curr_all_years")), rank(y) === 0 ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, t("s_curr_this_class")) : null,
        h("span", { class: "muted small" }, ` · ${t("cu_n_topics", { n: topics.length })}`)), body);
  };
  const extra = (kind, label) => {
    const xs = items.filter(it => it.kind === kind);
    return xs.length ? h("details", { class: "cyear" }, h("summary", {}, h("b", {}, t(label)), h("span", { class: "muted small" }, ` · ${xs.length}`)),
      h("div", { class: "cchips", style: "padding:var(--sp-2) var(--sp-3)" }, xs.map(chip))) : null;
  };
  return h("div", { class: "coutline" }, years.map(block), extra("assessment", "cu_assessment"), extra("key", "cu_key"), extra("other", "cu_other"));
}

// ---------------------------------------------------------------- tab 2: submissions
function statusOf(sub) {
  if (!sub || !sub.transcript) return ["none", t("s_none")];
  if (sub.flag === "loop" && sub.transcript_status !== "checked") return ["warn", t("s_loop")];
  return sub.transcript_status === "checked" ? ["ok", t("s_checked")] : ["accent", t("s_auto")];
}
// the teacher's step, as the core decides it (ADR 0015): confirmed, or the teacher's own grade – never a proposal (#105)
const teacherStep = sid => !!S.a.results[sid]?.steps?.teacher;
function assessStatus(sub, sid) {
  if (!sub?.assessment) return ["none", t("s_none")];
  return teacherStep(sid) ? ["ok", t("s_confirmed")] : ["accent", t("s_proposed")];
}
// The shown grade comes written from the core (ADR 0015) – the window only shows it. Withheld (grade suggestion off,
// not confirmed yet): the points and the reason; in narrow pupil lists "ohne Note" (#94).
function shownGrade(sid, { long = false, compact = false, sheet = false } = {}) {
  const r = S.a.results[sid], g = r?.shown;
  if (!g) return null;
  if (r.withheld && compact) return t("ls_no_grade");
  if (compact && g.compact && g.compact !== g.short) return h("span", { title: g.short }, g.compact);  // "8,5 · B *" (#106)
  if (g.state === "no_grade" && compact) return h("span", { title: g.short }, t("ls_weight_zero"));  // the reason on hover (#64)
  const s = sheet ? r.sheet_result : long ? g.long : g.short;
  return r.withheld ? `${s} · ${t("gr_after_confirm")}` : s;
}
const withheld = sid => !!S.a.results[sid]?.withheld;
function thumbImg(pid, cls = "") {
  const img = h("img", { alt: "", class: cls, onclick: () => lightbox(S.a.id, pid) });
  const cached = S.thumbs.get(pid);
  if (cached) img.src = cached;
  else api().page_image(S.a.id, pid, 360).then(src => coverNames(src, pid)).then(src => { S.thumbs.set(pid, src); img.src = src; });
  return img;
}
function subsTab() {
  const a = S.a, studs = a.class.students;
  const unsorted = a.pages.filter(p => !p.student_id);
  const studentOpts = sel => [h("option", { value: "" }, t("p_nobody")), ...studs.map(s => h("option", { value: s.id, selected: s.id === sel }, s.name))];
  const assign = async (pid, sid) => { S.a = await afterSaves().assign_page(a.id, pid, sid); renderAssignment(); };
  const drop = h("div", { class: "drop" + (a.pages.length ? " compact" : ""), "data-drop": "work" },
    icon("image", "ico big"),
    h("div", { style: a.pages.length ? "flex:1" : "" }, h("h3", {}, t("drop_title2")), h("div", { class: "small muted ex" }, t("drop_sub2")),
      // always visible: the order of the photos is the strongest hint for sorting (the name is usually only on page 1)
      h("div", { class: "small lt", style: "margin-top:var(--sp-1)" }, icon("info"), t("drop_order"))),
    h("div", { class: "row", style: a.pages.length ? "" : "justify-content:center;margin-top:var(--sp-3)" },
      btn(t("btn_files_work"), { cls: a.pages.length ? "" : "primary", icon: "image", on: pickPhotos }), btn(t("btn_folder"), { icon: "folder", on: pickFolder })));
  const pageCard = p => draggablePage(h("div", { class: "thumb" + (p.typed ? " doc" : "") },
    p.typed ? h("div", { class: "docimg" }, docThumb(a, p, docPages(a, p).map(x => x.id)), docPages(a, p).length > 1 ? h("span", { class: "pcount" }, docPages(a, p).length) : null) : thumbImg(p.id),
    p.typed ? h("div", { class: "dname", title: p.original }, icon("file"), h("span", {}, p.original)) : null,
    h("div", { class: "tb" },
      h("div", { class: "row", style: "gap:var(--sp-2);flex-wrap:nowrap" }, h("select", { title: studs.find(s => s.id === p.student_id)?.name || "", onchange: e => assign(p.id, e.target.value) }, studentOpts(p.student_id)), hint("h_assign_page")),
      h("div", { class: "row between" },
        h("span", { class: "muted", title: p.original }, p.sorted_by === "teacher" ? t("p_teacher") : p.sorted_by === "name" ? t("p_byname") : p.sorted_by === "file" ? t("p_byfile") : p.sorted_by === "assumed" ? t("p_assumed") : p.text ? "" : "…"),
        h("span", { class: "row", style: "gap:0" },
          p.typed ? null : h("button", { class: "btn iconbtn", title: t("p_reread"), onclick: async () => {
            if (a.submissions[p.student_id]?.transcript_status === "checked" && !await ask(t("t_reread_q"))) return;
            await afterSaves().reread_page(a.id, p.id); toast(t("t_rereading"), 4000); } }, icon("refresh")),
          h("button", { class: "btn iconbtn", title: t("p_delete"), onclick: async () => { S.a = await afterSaves().delete_page(a.id, p.id); renderAssignment(); } }, icon("trash")))))), p);
  return h("div", { class: "stack" },
    drop,
    unsorted.length ? h("div", { class: "card", id: "unsortedCard" }, h("h3", {}, t("p_unsorted", { n: unsorted.length })), h("div", { class: "thumbs" }, unsorted.filter((p, i) => !p.typed || unsorted.findIndex(x => docKey(x) === docKey(p)) === i).map(pageCard))) : null,
    h("div", { class: "card" },
      dropHint("dz_hint_pupils"),
      h("table", { class: "t" },
        h("thead", {}, h("tr", {}, h("th", {}, t("col_pupil")), h("th", {}, t("col_photos")), h("th", {}, t("col_text")), h("th", {}, t("col_assess")), h("th", { class: "n" }, t("col_grade")), h("th", { class: "n" }, t("col_edit")))),
        h("tbody", {}, studs.map(s => {
          const sub = a.submissions[s.id];
          const [d1, l1] = statusOf(sub), [d2, l2] = assessStatus(sub, s.id);
          const pages = (sub?.pages || []);
          return h("tr", { class: "click" + (S.dropFails.has(s.id) ? " dropfail" : ""), "data-drop": "pupil", "data-sid": s.id, "data-name": s.name, onclick: e => { if (e.target.tagName !== "IMG") { S.sel[a.id] = s.id; setTab(sub?.transcript ? "texts" : "subs"); } } },
            h("td", {}, ptag(s.name)),
            h("td", {}, pages.length || S.busyPupils[s.id] ? h("div", { class: "pagechips" }, pageChips(a, pages, s.id)) : h("span", { class: "muted" }, "–")),
            h("td", {}, h("span", { class: "status" }, h("span", { class: "dot " + d1 }), l1)),
            h("td", {}, h("span", { class: "status" }, h("span", { class: "dot " + d2 }), l2)),
            h("td", { class: "n" }, h("span", { class: "grade" + (teacherStep(s.id) ? "" : " prop") + (withheld(s.id) ? " muted" : "") }, shownGrade(s.id) || "–"),
              sub?.pages_changed ? h("div", { class: "small warn-t", title: t("pc_tip") }, icon("alert"), t("pc_short")) : null,
              !sub?.pages_changed && (a.text_changed || []).includes(s.id) ? h("div", { class: "small warn-t", title: t("tc_tip") }, icon("alert"), t("tc_short")) : null),
            h("td", { class: "n" }, h("button", { class: "btn iconbtn", title: t("pe_title", { n: s.name }), "aria-label": t("pe_title", { n: s.name }),
              onclick: e => { e.stopPropagation(); pagesEditor(s.id); } }, icon("edit"))));
        })))),
    trashCard(a),
    a.pages.length ? h("details", { class: "card" }, h("summary", { style: "cursor:pointer" }, h("b", {}, `${t("col_photos")} (${a.pages.length})`)),
      h("div", { class: "thumbs", style: "margin-top:var(--sp-3)" }, a.pages.slice().sort((x, y) => x.order - y.order).map(pageCard))) : null);
}

// One pupil's pages, edited right where the pupil is listed: order, hand a page to someone else, let it go,
// take one of the unsorted pages. If the pages of assessed work change, a note asks to assess it again.
function pagesEditor(sid) {
  const draw = () => {
    const a = S.a, st = a.class.students.find(s => s.id === sid), sub = a.submissions[sid] || {};
    const mine = (sub.pages || []).map(pid => a.pages.find(p => p.id === pid)).filter(Boolean);
    const free = a.pages.filter(p => !p.student_id);
    const act = async fn => { S.a = await fn(); renderAssignment(); draw(); };
    const others = a.class.students.filter(s => s.id !== sid);
    modal(() => [
      h("h2", { class: "lt" }, icon("edit"), t("pe_title", { n: st.name })),
      sub.pages_changed ? h("div", { class: "note warn", style: "margin-bottom:var(--sp-3)" }, icon("alert"),
        h("div", { class: "grow" }, t("pc_tip")),
        btn(t("pc_redo"), { cls: "sm primary", icon: "refresh", on: async () => { await runAssess([sid]); closeModal(); } })) : null,
      mine.length ? h("div", { class: "thumbs" }, mine.map((p, i) => h("div", { class: "thumb" }, thumbImg(p.id),
        h("div", { class: "tb" },
          h("div", { class: "row between" }, h("b", { class: "small" }, t("t_page", { i: i + 1 })),
            h("span", { class: "row", style: "gap:0" },
              h("button", { class: "btn iconbtn", title: t("pg_earlier"), disabled: i === 0, onclick: () => act(() => afterSaves().move_page(a.id, p.id, -1)) }, icon("left")),
              h("button", { class: "btn iconbtn", title: t("pg_later"), disabled: i === mine.length - 1, onclick: () => act(() => afterSaves().move_page(a.id, p.id, 1)) }, icon("right")),
              h("button", { class: "btn iconbtn", title: t("pe_release"), onclick: () => act(() => afterSaves().assign_page(a.id, p.id, null)) }, icon("x")))),
          h("select", { "aria-label": t("pe_give"), onchange: e => e.target.value && act(() => afterSaves().assign_page(a.id, p.id, e.target.value)) },
            h("option", { value: "" }, t("pe_give")), others.map(o => h("option", { value: o.id }, o.name)))))))
        : h("p", { class: "muted" }, t("pe_none")),
      free.length ? [h("h3", { style: "margin-top:var(--sp-4)" }, t("pe_free", { n: free.length })),
        h("div", { class: "thumbs" }, free.map(p => h("div", { class: "thumb" }, thumbImg(p.id),
          h("div", { class: "tb" }, btn(t("pe_take"), { cls: "sm", icon: "plus", on: () => act(() => afterSaves().assign_page(a.id, p.id, sid)) })))))] : null,
      h("div", { class: "row end", style: "margin-top:var(--sp-4)" }, btn(t("close"), { cls: "primary", on: closeModal }))], "wide");
  };
  draw();
}

// ---------------------------------------------------------------- tab 3: check texts
// the second opinion judges something differently and the teacher has not decided yet (#168)
const secondMark = sid => Object.keys(S.a.opinion?.[sid]?.open || {}).length
  ? h("span", { class: "warn-t small", role: "img", title: t("so_mark"), "aria-label": t("so_mark") }, " ", icon("alert")) : null;
function studentList(tab) {
  const a = S.a;
  const studs = tab === "assess" ? assessStudents() : a.class.students.filter(s => a.submissions[s.id]?.transcript || a.submissions[s.id]?.pages?.length);
  return studs.map(s => {
    const sub = a.submissions[s.id];
    const pick = () => { S.sel[a.id] = s.id; renderAssignment(); };
    const cls = "item" + (S.sel[a.id] === s.id ? " on" : "");
    if (tab === "assess") {  // the steps of an assessment (#94), from the core: "KI ✓ LK –", then the grade or "ohne Note"
      const r = a.results[s.id], st = r?.steps || {};
      const step = (on, key) => { const say = t(key + (on ? "_done" : "_open"));  // read aloud as words, not "check mark"
        return h("span", { class: "lstep" + (on ? " on" : ""), title: say, "aria-label": say }, t(key, { m: on ? "✓" : "–" })); };
      return h("div", { class: cls, onclick: pick },
        h("span", { class: "grow" }, ptag(dispName(s.id)), secondMark(s.id)),
        step(st.ai, "ls_step_ai"), step(st.teacher, "ls_step_teacher"),
        h("span", { class: "small grade" + (st.teacher ? "" : " prop") }, shownGrade(s.id, { compact: true }) || ""));  // no grade: empty
    }
    const [d] = statusOf(sub);
    return h("div", { class: cls, onclick: pick },
      h("span", { class: "dot " + d }), h("span", { class: "grow" }, ptag(s.name)));
  });
}
function selectFirst(pred) {
  const a = S.a;
  const studs = a.class.students.filter(s => a.submissions[s.id]?.transcript || a.submissions[s.id]?.pages?.length);
  if (!studs.find(s => s.id === S.sel[a.id])) S.sel[a.id] = (studs.find(s => pred(a.submissions[s.id])) || studs[0])?.id;
  return studs;
}
function textsTab() {
  const a = S.a;
  const studs = selectFirst(sub => sub.transcript_status !== "checked");
  if (!studs.length) return h("div", { class: "empty" }, icon("file"), h("p", { class: "muted" }, t("p_nobody")));
  const auto = a.template.context_fix_mode !== "manual";
  return h("div", { class: "stack" },
    explain("texts_hint", () => h("div", { class: "note accent" }, icon("info"), h("div", {}, t("t_hint"), h("div", { class: "small muted", style: "margin-top:var(--sp-1)" }, t("t_keys"))))),
    h("div", { class: "row", style: "gap:var(--sp-4)" },
      toggle(t("cf_auto"), "h_cf_auto", auto, async on => { S.a = await afterSaves().context_fix_mode(a.id, on ? "auto" : "manual"); CV.imgs.clear(); renderAssignment(); }),
      h("span", { class: "small muted ex ex" }, auto ? t("cf_auto_on") : t("cf_auto_off")),
      h("div", { class: "spacer" }),
      btn(t("rr_menu"), { cls: "sm act", icon: "refresh", title: a.reread?.open || a.reread?.checked ? null : t("rr_none"), disabled: !(a.reread?.open || a.reread?.checked), on: rereadAllDialog })),
    h("div", { class: "split" },
      counted(() => h("div", { class: "list", id: "splitList" }, studentList("texts"))),
      h("div", { class: "pane", id: "checkPane" }, checkView(false))));
}

// ===== side-by-side check view: page photo (with pen) | line crops + editable lines =====
const CV = { page: {}, tool: null, active: null, imgs: new Map() };
// Lines and pen strokes of a page: saved after a pause, for the page they were made on; the answer keeps S.a up to date
function pageSaver(aid, pid, ms, send) {
  return debouncePatch(async (p, answered) => { const a = await send(p); answered(); if (a?.id && S.a?.id === aid) S.a = a; }, ms, p => {
    const page = S.a?.id === aid && S.a.pages.find(x => x.id === pid);
    if (page) Object.assign(page, p);
  });
}
function checkStudents() {
  const a = S.a;
  return a.class.students.filter(s => a.submissions[s.id]?.transcript || a.submissions[s.id]?.pages?.length);
}
// public mode: cover lines that contain a pupil's name on every photo shown
function nameBoxes(pid) {
  if (!isPublic()) return [];
  const p = S.a.pages.find(x => x.id === pid);
  return (p?.lines || []).filter(l => l.has_name && l.box).map(l => l.box);
}
function coverNames(src, pid) {
  const boxes = nameBoxes(pid);
  if (!boxes.length) return Promise.resolve(src);
  return new Promise(res => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement("canvas"); c.width = im.naturalWidth; c.height = im.naturalHeight;
      const g = c.getContext("2d"); g.drawImage(im, 0, 0);
      g.fillStyle = "#C9C9C9";
      for (const [x1, y1, x2, y2] of boxes) {
        const pad = (y2 - y1) * .3;
        g.fillRect((x1 - .01) * c.width, (y1 - pad) * c.height, (x2 - x1 + .02) * c.width, (y2 - y1 + 2 * pad) * c.height);
      }
      res(c.toDataURL("image/jpeg", .85));
    };
    im.src = src;
  });
}
// Words the AI corrected from the context (automatic) or proposes (manual) – each can be switched
function contextFixes(page, redraw) {
  const fx = page.context_fixes || [];
  if (!fx.length) return null;
  const set = async (i, apply) => { remember(page); S.a = await afterSaves().context_fix(S.a.id, page.id, i, apply); redraw(); };
  return h("div", { class: "cfixes" }, h("span", { class: "small muted lt" }, icon("sparkle"), " ", t("cf_title", { n: fx.filter(f => f.applied).length, m: fx.length }), hint("h_cf")),
    fx.map((f, i) => h("span", { class: "cfix" + (f.applied ? " on" : ""), title: fixWhy(f) },
      f.applied ? [h("s", {}, f.wrong), " → ", h("b", {}, f.right)] : [h("b", {}, f.wrong), " → ", f.right, "?"],
      h("button", { class: "link small", onclick: () => set(i, !f.applied) }, f.applied ? t("cf_undo") : t("cf_apply")))));
}
function rotateSeg(turn) {
  return h("div", { class: "seg tools" },
    h("button", { title: t("t_rot_left"), onclick: () => turn(270) }, icon("rotl")),
    h("button", { title: t("t_rot_right"), onclick: () => turn(90) }, icon("rotr")));
}
// Turn and improve the photo right where the text is checked – marks and line frames turn along
function photoTools(page, redraw) {
  if (page.typed) return null;  // typed work: the picture only shows the text – nothing to turn, improve or read again
  const ref = { kind: "page", aid: S.a.id, pid: page.id };
  const refresh = async () => { CV.imgs.delete(page.id); S.thumbs.delete(page.id); S.a = await freshAssignment(S.a.id); redraw(); };
  const turn = async deg => {
    const r = await afterSaves().doc_rotate(ref, deg);
    await refresh();
    if (r.had_text) toast(t("t_rotated_reread"), 6000);
  };
  return h("div", { class: "row", style: "gap:var(--sp-2)" },
    rotateSeg(turn),
    page.enhanced
      ? h("div", { class: "seg" },
          h("button", { class: page.use_enhanced === false ? "on" : "", onclick: async () => { await afterSaves().doc_use_enhanced(ref, false); refresh(); } }, t("ph_orig")),
          h("button", { class: page.use_enhanced === false ? "" : "on", onclick: async () => { await afterSaves().doc_use_enhanced(ref, true); refresh(); } }, icon("wand"), t("ph_improved")))
      : h("button", { class: "btn iconbtn", title: t("t_enhance"), onclick: async () => {
          const r = await afterSaves().doc_enhance(ref, true, true);
          toast(r.kept_geometry ? t("ph_enhanced_marks") : r.straightened ? t("ph_enhanced_angle", { a: r.angle }) : t("ph_enhanced"));
          refresh(); } }, icon("wand")),
    h("button", { class: "btn iconbtn", title: t("t_reread"), onclick: async () => {
      if (S.a.submissions[S.sel[S.a.id]]?.transcript_status === "checked" && !await ask(t("t_reread_q"))) return;
      await afterSaves().reread_page(S.a.id, page.id); toast(t("t_rereading"), 4000); } }, icon("refresh")),
    hint("h_photo_tools"));
}
function loadBig(pid) {
  if (CV.imgs.has(pid)) return CV.imgs.get(pid);
  const pr = api().page_image(S.a.id, pid, 1800).then(src => coverNames(src, pid)).then(src => new Promise(res => { const im = new Image(); im.onload = () => res(im); im.src = src; }));
  CV.imgs.set(pid, pr);
  return pr;
}
function checkView(full) {
  const a = S.a, sid = S.sel[a.id], sub = a.submissions[sid], st = a.class.students.find(s => s.id === sid);
  const studs = checkStudents();
  const pos = studs.findIndex(s => s.id === sid);
  const pages = (sub?.pages || []).map(pid => a.pages.find(p => p.id === pid)).filter(Boolean);
  if (!pages.length) return h("p", { class: "muted" }, t("as_no_text"));
  const pid = pages.find(p => p.id === CV.page[sid])?.id || pages[0].id;
  CV.page[sid] = pid;
  const page = a.pages.find(p => p.id === pid);
  const unchecked = studs.filter(s => a.submissions[s.id]?.transcript_status !== "checked").length;
  const useLines = !sub.free_text && page.lines && page.lines.length;

  const go = d => { const n = studs[pos + d]; if (n) { S.sel[a.id] = n.id; CV.active = null; rerenderCheck(full); } };
  const markChecked = async () => {
    if (!onScreen()) return;
    await flushSaves();  // the correction first: saved later it would take the check back
    remember(page);
    S.a = await api().set_checked(a.id, sid, true);
    if (S.a.id !== a.id) return;  // another assignment has been opened meanwhile
    const nxt = studs.find(s => s.id !== sid && S.a.submissions[s.id]?.transcript_status !== "checked");
    if (nxt && S.sel[a.id] === sid) S.sel[a.id] = nxt.id;
    CV.active = null;
    full ? rerenderCheck(true) : renderAssignment();
  };
  const tools = h("div", { class: "seg tools" }, [["none", "pointer", "tool_none"], ["pen", "edit", "tool_pen"], ["marker", "marker", "tool_marker"], ["eraser", "eraser", "tool_eraser"]]
    .map(([k, ic, lab]) => h("button", { class: (CV.tool || "none") === k ? "on" : "", title: t(lab), onclick: () => { CV.tool = k === "none" ? null : k; rerenderCheck(full); } }, icon(ic))));
  const bar = h("div", { class: "cbar-top" },
    full ? h("div", { class: "row", style: "gap:var(--sp-2)" },
      h("button", { class: "btn iconbtn", disabled: pos <= 0, title: "Ctrl+←", onclick: () => go(-1) }, icon("left")),
      ptag(st.name, { big: true }), h("span", { class: "muted small" }, `${pos + 1}/${studs.length}`),
      h("button", { class: "btn iconbtn", disabled: pos >= studs.length - 1, title: "Ctrl+→", onclick: () => go(1) }, icon("right")))
      : ptag(st.name, { big: true }),
    pages.length > 1 ? h("div", { class: "row", style: "gap:var(--sp-1)" },
      h("div", { class: "seg" }, pages.map((p, i) => h("button", { class: p.id === pid ? "on" : "", onclick: () => { CV.page[sid] = p.id; CV.active = null; rerenderCheck(full); } }, t("t_page", { i: i + 1 })))),
      // wrong order? move the shown page – from then on PenPal keeps the teacher's order
      ...[[-1, "left", "pg_earlier"], [1, "right", "pg_later"]].map(([d, ico, tip]) => {
        const k = pages.findIndex(p => p.id === pid);
        return h("button", { class: "btn iconbtn", title: t(tip), "aria-label": t(tip), disabled: k + d < 0 || k + d >= pages.length,
          onclick: async () => { S.a = await afterSaves().move_page(a.id, pid, d); rerenderCheck(full); } }, icon(ico));
      }),
      pages.some(p => p.pos_by && p.pos_by !== "upload") ? h("span", { class: "small muted" }, t("pg_by_" + (pages[0].pos_by || "upload"))) : null) : null,
    h("div", { class: "row", style: "gap:var(--sp-2)" }, tools, hint("h_pen"),
      histButtons(full)),
    photoTools(page, () => rerenderCheck(full)),
    contextFixes(page, () => rerenderCheck(full)),
    h("div", { class: "spacer" }),
    // a second reader (party on the graphics card) points to places that may have slipped through
    page.typed ? null : missedButton(a, sid, pages.filter(p => !p.typed)),
    h("span", { class: "small muted" }, unchecked ? t("t_unchecked", { n: unchecked }) : t("t_all_checked")),
    full ? btn(t("t_exit_full"), { cls: "ghost", icon: "shrink", on: closeFocus }) : btn(t("t_full"), { cls: "ghost", icon: "expand", on: () => openFocus() }),
    sub.transcript_status === "checked"
      ? btn(t("s_checked"), { icon: "check", on: async () => { remember(page); S.a = await afterSaves().set_checked(a.id, sid, false); rerenderCheck(full); } })
      : full ? btn(t("t_mark_checked"), { cls: "primary", icon: "check", id: "focusNext", on: markChecked }) : null);  // in the page: the step bar's button
  if (!full) S.markCurrent = sub.transcript_status === "checked" ? null : markChecked;

  // left: the whole page with pen layer and highlight of the active line
  const img = h("img", { alt: "", draggable: "false" });
  const canvas = h("canvas", { class: "ink" + (CV.tool ? " drawing" : "") });
  const hl = h("div", { class: "hl hidden" });
  const pv = h("div", { class: "pv" }, h("div", { class: "pv-inner" }, img, hl, canvas));
  loadBig(pid).then(im => { img.src = im.src; requestAnimationFrame(() => { setupInk(canvas, page); showHl(); }); });
  const showHl = () => {
    const l = useLines && CV.active != null ? page.lines[CV.active] : null;
    if (!l || !l.box) return hl.classList.add("hidden");
    const [x1, y1, x2, y2] = l.box;
    Object.assign(hl.style, { left: `${x1 * 100}%`, top: `${y1 * 100}%`, width: `${(x2 - x1) * 100}%`, height: `${(y2 - y1) * 100}%` });
    hl.classList.remove("hidden");
  };
  canvas.addEventListener("click", e => {  // without a pen: click on the photo jumps to that line
    if (CV.tool || !useLines) return;
    const r = canvas.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const i = page.lines.findIndex(l => l.box && x >= l.box[0] - .01 && x <= l.box[2] + .01 && y >= l.box[1] - .01 && y <= l.box[3] + .01);
    if (i >= 0) { const inp = $$(".ln input", wrap)[i]; inp?.focus(); inp?.scrollIntoView({ block: "center", behavior: "smooth" }); }
  });

  // right: one row per line – crop of the handwriting + editable text
  let right;
  const linesLater = pageSaver(a.id, pid, 500, p => api().save_lines(a.id, pid, p.lines)), saveLines = () => linesLater({ lines: page.lines });
  const textView = CV.view === "text";
  const viewSeg = h("div", { class: "seg", style: "margin-bottom:var(--sp-3)" }, [["lines", "ft_lines"], ["text", "ft_whole"]].map(([k, lab]) =>
    h("button", { class: (textView ? "text" : "lines") === k ? "on" : "", onclick: () => { CV.view = k; rerenderCheck(full); } }, t(lab))));
  if (page.typed && !sub.free_text && !textView) {  // typed: taken over exactly – nothing misread, nothing to fix
    right = h("div", { class: "lines" },
      h("div", { class: "note", style: "margin-bottom:var(--sp-2)" }, icon("file"), h("span", {}, t("t_typed_page", { f: page.original || "" }))),
      h("div", { class: "typedtext" }, page.text || ""));
  } else if (textView) {
    right = fullTextView(a, sid, pages, full);
  } else if (useLines) {
    right = h("div", { class: "lines" }, page.lines.map((l, i) => lineRow(page, l, i, saveLines, showHl, full)),
      h("button", { class: "btn sm ghost", icon: null, onclick: () => { page.lines.push({ text: "", box: null, ai: "" }); saveLines(); rerenderCheck(full); } }, icon("plus"), t("t_add_line")),
      h("div", { class: "row", style: "margin-top:var(--sp-3)" }, h("button", { class: "link small", onclick: needPrivate(() => switchFree(sid, true, full)) }, t("t_free"))));
  } else {
    const ta = h("textarea", { class: "freetext", spellcheck: "false" }, sub.transcript || "");
    const here = () => S.a?.id === a.id ? S.a.submissions[sid] : null;
    const saveFree = debouncePatch(async (p, answered) => {
      const r = await api().save_transcript(a.id, sid, p.transcript, (here() || sub).transcript_status === "checked");
      answered();
      if (S.a?.id === a.id) S.a = r;
    }, 600, p => { if (here()) Object.assign(here(), p); });
    ta.addEventListener("input", () => saveFree({ transcript: ta.value }));  // (Ctrl+Enter: the whole view's key below)
    right = h("div", { class: "lines" },
      h("div", { class: "note", style: "margin-bottom:var(--sp-2)" }, icon("info"), sub.free_text ? t("t_free_warn") : t("t_no_lines")), ta,
      sub.free_text && page.lines?.length ? h("button", { class: "link small", style: "margin-top:var(--sp-2)", onclick: () => switchFree(sid, false, full) }, t("t_lines_mode")) : null);
  }
  CV.full = full;
  loadHist(a.id);
  const wrap = h("div", { class: "checkview" + (full ? " full" : "") }, bar, h("div", { class: "checkgrid" }, pv, h("div", { class: "rightcol" }, viewSeg, right)));
  wrap.addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && e.target.matches("input, textarea")) { e.preventDefault(); markChecked(); }  // elsewhere: the main button (init)
    if ((e.ctrlKey || e.metaKey) && e.key === "ArrowRight") { e.preventDefault(); go(1); }
    if ((e.ctrlKey || e.metaKey) && e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
  });
  return wrap;
}
// ---------------------------------------------------------------- the whole text at once (read through, copy)
async function copyPlain(text) {
  try { await navigator.clipboard.writeText(text); } catch (e) { const ta = h("textarea", {}, text); document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
  toast(t("ft_copied"), 1500);
}
// One page's text; the spots PenPal filled in from the context are marked: applied = the word PenPal put in,
// not applied = the word as read (PenPal would put in another one). Hover shows the other version.
function markedText(p, flash) {
  const text = p.text || (p.lines || []).map(l => l.text).join("\n");
  const spans = [];
  for (const f of p.context_fixes || []) {
    const s = f.applied ? f.right : f.wrong;
    let pos = f.at != null && text.substr(f.at, s.length) === s ? f.at : text.indexOf(s);
    if (pos >= 0 && !spans.some(x => pos < x.pos + x.len && x.pos < pos + s.length)) spans.push({ pos, len: s.length, f });
  }
  spans.sort((x, y) => x.pos - y.pos);
  const out = [];
  let i = 0;
  for (const { pos, len, f } of spans) {
    out.push(text.slice(i, pos));
    out.push(h("mark", { class: "cfm " + (f.applied ? "on" : "off") + (flash ? " flash" : ""),
      title: f.applied ? t("ft_was", { w: f.wrong }) + (fixWhy(f) ? ` – ${fixWhy(f)}` : "") : t("ft_could", { w: f.right }) }, text.slice(pos, pos + len)));
    i = pos + len;
  }
  out.push(text.slice(i));
  return h("div", { class: "fttext" }, out);
}
function fullTextView(a, sid, pages, full) {
  const sub = a.submissions[sid];
  const fixes = pages.flatMap(p => p.context_fixes || []);
  const on = fixes.some(f => f.applied);
  const locked = sub.transcript_status === "checked" || sub.free_text;
  const words = (sub.transcript || "").split(/\s+/).filter(Boolean).length;
  const flip = async () => {
    for (const p of pages) if ((p.context_fixes || []).length) S.a = await afterSaves().context_fix_page(a.id, p.id, !on);
    CV.flash = sid;
    rerenderCheck(full);
  };
  const flash = CV.flash === sid;
  CV.flash = null;
  const state = !fixes.length ? h("span", { class: "small muted" }, t(pages.every(p => p.context_checked) ? "ft_none" : "ft_not_yet"))
    : h("span", { class: "small muted" }, t("ft_count", { n: fixes.filter(f => f.applied).length, m: fixes.length }));
  return h("div", { class: "lines ftview" },
    h("div", { class: "row", style: "gap:var(--sp-3);flex-wrap:wrap;margin-bottom:var(--sp-2)" },
      fixes.length ? (() => { const sw = toggle(t("ft_infer"), "h_ft_infer", on, flip);
        if (locked) { sw.querySelector("input").disabled = true; sw.title = t("ft_locked"); } return sw; })() : null,
      state, h("div", { class: "spacer" }),
      h("span", { class: "small muted" }, t("act_words", { n: words })),
      btn(t("ft_copy"), { cls: "sm", icon: "copy", on: () => copyPlain(sub.transcript || pages.map(p => p.text || "").join("\n\n")) })),
    sub.free_text ? h("div", { class: "fttext" }, sub.transcript || "")
      : pages.map((p, i) => [pages.length > 1 ? h("div", { class: "small muted ftpage" }, t("t_page", { i: i + 1 })) : null, markedText(p, flash)]),
    fixes.length ? h("div", { class: "small muted ex", style: "margin-top:var(--sp-2)" }, t("ft_legend")) : null);
}
// Quickcheck: every page's text as soon as it is read – an intermediate step to look at and copy
function readTextsCard(a) {
  const pages = a.pages.slice().sort((x, y) => ((x.pos ?? x.order ?? 0) - (y.pos ?? y.order ?? 0)) || ((x.order ?? 0) - (y.order ?? 0)));  // reading order per pupil
  if (!pages.length) return null;
  const running = S.runKind === "quickcheck";
  const done = pages.filter(p => p.text);
  const all = done.map((p, i) => `--- ${t("t_page", { i: i + 1 })} (${p.original || ""}) ---\n${p.text}`).join("\n\n");
  return h("details", { class: "crit", open: running || !Object.values(a.submissions).some(s => s.assessment), id: "readTexts" },
    h("summary", { class: "ch" }, icon("file"), h("b", { class: "grow" }, t("ft_read_title", { n: done.length, m: pages.length })),
      done.length ? btn(t("ft_copy_all"), { cls: "sm", icon: "copy", on: e => { e.preventDefault(); copyPlain(all); } }) : null),
    h("div", { class: "cb" }, h("div", { class: "full stack", style: "gap:var(--sp-3)" },
      pages.map((p, i) => {
        const live = !p.text && running && liveText.page === p.id;
        return h("div", { class: "ftitem" },
          h("div", { class: "row", style: "gap:var(--sp-2)" }, h("b", { class: "small" }, t("t_page", { i: i + 1 })), h("span", { class: "small muted ell grow" }, p.original || ""),
            p.text ? h("button", { class: "link small", onclick: () => copyPlain(p.text) }, t("ft_copy")) : h("span", { class: "small muted" }, live ? "" : t("ft_waiting"))),
          p.text ? h("div", { class: "fttext" }, p.text)
            : live ? h("div", { class: "fttext live", id: "qcLive" }, liveText.full || "") : null);
      }))));
}

const rereadLineBtn = (page, i) => h("button", { class: "btn sm reread", title: t("t_reread_line_tip"),
  onclick: async () => { await afterSaves().reread_line(S.a.id, page.id, i); toast(t("t_rereading_line"), 4000); } }, icon("refresh"), t("t_reread_line"));
function lineRow(page, l, i, saveLines, showHl, full) {
  const crop = h("canvas", { class: "crop" });
  const inp = h("input", { type: "text", value: l.text, spellcheck: "false", readonly: l.has_name && isPublic() ? "readonly" : null, title: l.has_name && isPublic() ? t("pv_line_locked") : null });
  const row = h("div", { class: "ln" + (l.ai != null && l.text !== l.ai ? " changed" : "") },
    l.box ? crop : null,
    h("div", { class: "ln-edit" }, h("span", { class: "ln-n" }, i + 1), inp,
      h("span", { class: "ln-ch", title: t("t_changed") + (l.ai ? `: „${l.ai}“` : "") }, "●"),
      l.box_edited ? rereadLineBtn(page, i) : null,
      h("button", { class: "btn iconbtn", title: t("t_del_line"), onclick: () => { remember(page); page.lines.splice(i, 1); saveLines(); rerenderCheck(full); } }, icon("x"))));
  let armed = true;  // one undo step per editing of a line, not per keystroke
  inp.addEventListener("input", () => { if (armed) { remember(page); armed = false; } l.text = inp.value; row.classList.toggle("changed", l.ai != null && l.text !== l.ai); saveLines(); });
  inp.addEventListener("focus", () => { armed = true; CV.active = i; $$(".ln.on").forEach(x => x.classList.remove("on")); row.classList.add("on"); showHl(); });
  inp.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); const nx = row.nextElementSibling?.querySelector("input"); nx?.focus(); }
    if (e.key === "ArrowDown" && e.altKey) { row.nextElementSibling?.querySelector("input")?.focus(); }
    if (e.key === "ArrowUp" && e.altKey) { row.previousElementSibling?.querySelector("input")?.focus(); }
  });
  if (l.box) loadBig(page.id).then(im => requestAnimationFrame(() => { drawCrop(crop, im, l.box, page); frameEditor(crop, im, page, l, i, saveLines, showHl, inp, row, full); }));
  return row;
}
// ---------------------------------------------------------------- undo / redo while checking
// Everything is saved at once; before each change the page's state is remembered, so any step can be taken back.
const HIST = { undo: [], redo: [], aid: null };
// the steps are kept with the assignment (history.json) – after a restart they can still be undone
// the assignment and its steps are taken when the save is asked for – a save still waiting when names are switched
// goes to the right assignment (Python gives masked steps their names back, #60)
const HIST_SAVERS = {};
const saveHist = () => {
  const aid = HIST.aid;
  if (aid) (HIST_SAVERS[aid] ||= debouncePatch(hist => api().save_history(aid, hist), 800))({ undo: HIST.undo, redo: HIST.redo });
};
// Names shown or hidden changed: what the window holds was fetched in the other state – the conversation and the
// steps of the text check are fetched again (names hidden then really hidden, #60); nothing is written back from here.
function forgetNamesShown() {
  S.chatFor = null;
  HIST.aid = null;
}
async function loadHist(aid) {
  if (HIST.aid === aid) return;
  const h_ = await api().get_history(aid);
  Object.assign(HIST, { undo: h_.undo || [], redo: h_.redo || [], aid });
  updateHist();
}
const clone = x => x == null ? x : JSON.parse(JSON.stringify(x));
function snapPage(page) {
  const sub = S.a.submissions[page.student_id];
  return { aid: S.a.id, pid: page.id, lines: clone(page.lines), text: page.text, ink: clone(page.ink || []),
           context_fixes: clone(page.context_fixes || []), checked: sub?.transcript_status === "checked" };
}
function remember(page) {
  if (HIST.aid !== S.a.id) Object.assign(HIST, { undo: [], redo: [], aid: S.a.id });
  HIST.undo.push(snapPage(page));
  if (HIST.undo.length > 80) HIST.undo.shift();
  HIST.redo.length = 0;
  updateHist();
  saveHist();
}
async function histStep(back) {
  await flushSaves();  // a correction still waiting would come back after the undo
  const from = back ? HIST.undo : HIST.redo, to = back ? HIST.redo : HIST.undo;
  const s = from.pop();
  if (!s || s.aid !== S.a?.id) { if (s) from.length = 0; return; }
  const page = S.a.pages.find(p => p.id === s.pid);
  if (!page) return histStep(back);  // that page was removed meanwhile – skip the step
  to.push(snapPage(page));
  saveHist();
  try { S.a = await api().restore_page(s.aid, s.pid, s); }
  catch (e) {  // as in undoStep
    to.pop();
    if (errorKey(e) === "err_mask_unmatched") e.says = "err_step_unmatched"; else from.push(s);
    updateHist(); saveHist();
    throw e;
  }
  CV.imgs.delete(s.pid);
  toast(t(back ? "undo_done" : "redo_done"), 1500);
  rerenderCheck(CV.full);
}
function histButtons() {
  return h("span", { class: "row", style: "gap:2px" },
    h("button", { class: "btn iconbtn", id: "undoBtn", title: t("undo_tip"), disabled: !HIST.undo.length, onclick: () => histStep(true) }, icon("undo")),
    h("button", { class: "btn iconbtn", id: "redoBtn", title: t("redo_tip"), disabled: !HIST.redo.length, onclick: () => histStep(false) }, icon("redo")));
}
function updateHist() {
  const u = $("#undoBtn"), r = $("#redoBtn");
  if (u) u.disabled = !HIST.undo.length;
  if (r) r.disabled = !HIST.redo.length;
}
// Move the frame of a line (drag inside) or change its size (drag an edge); the big picture on the left follows
function frameEditor(crop, im, page, l, i, saveLines, showHl, inp, row, full) {
  const EDGE = 9;
  const zoneAt = e => {
    const r = crop.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    return y > r.height - EDGE ? "b" : y < EDGE ? "t" : x > r.width - EDGE ? "r" : x < EDGE ? "l" : "m";
  };
  const CURSOR = { b: "ns-resize", t: "ns-resize", l: "ew-resize", r: "ew-resize", m: "move" };
  let drag = null;
  crop.onpointerdown = e => {
    remember(page);
    const r = crop.getBoundingClientRect();
    drag = { zone: zoneAt(e), x: e.clientX, y: e.clientY, box: [...l.box], w: r.width, h: r.height };
    try { crop.setPointerCapture(e.pointerId); } catch {}
    CV.active = i; inp.focus({ preventScroll: true });
  };
  crop.onpointermove = e => {
    if (!drag) { crop.style.cursor = CURSOR[zoneAt(e)]; return; }
    const [x1, y1, x2, y2] = drag.box;
    const fx = (e.clientX - drag.x) / drag.w * (x2 - x1 + .012), fy = (e.clientY - drag.y) / drag.h * (y2 - y1) * 1.7;
    const b = [...drag.box];
    if (drag.zone === "m") { b[0] += fx; b[2] += fx; b[1] += fy; b[3] += fy; }
    if (drag.zone === "t") b[1] += fy;
    if (drag.zone === "b") b[3] += fy;
    if (drag.zone === "l") b[0] += fx;
    if (drag.zone === "r") b[2] += fx;
    const c = v => Math.min(1, Math.max(0, v));
    l.box = [c(Math.min(b[0], b[2] - .01)), c(Math.min(b[1], b[3] - .004)), c(Math.max(b[2], b[0] + .01)), c(Math.max(b[3], b[1] + .004))];
    drawCrop(crop, im, l.box, page);
    showHl();
  };
  crop.onpointerup = () => {
    if (!drag) return;
    const moved = drag.box.some((v, k) => Math.abs(v - l.box[k]) > 1e-4);
    drag = null;
    if (moved) {
      l.box_edited = true; saveLines();
      if (!row.querySelector(".reread")) row.querySelector(".ln-ch")?.after(rereadLineBtn(page, i));  // nothing else moves
    }
  };
}
function drawCrop(cv, im, box, page) {
  // same scale for every line of a page – the handwriting keeps its real proportions
  const padX = .006;
  const widest = Math.max(...page.lines.filter(l => l.box).map(l => l.box[2] - l.box[0] + 2 * padX));
  const [x1, y1, x2, y2] = box;
  const padY = (y2 - y1) * .35;
  const sx = Math.max(0, (x1 - padX) * im.naturalWidth), sy = Math.max(0, (y1 - padY) * im.naturalHeight);
  const sw = Math.min(im.naturalWidth - sx, (x2 - x1 + 2 * padX) * im.naturalWidth), sh = Math.min(im.naturalHeight - sy, (y2 - y1 + 2 * padY) * im.naturalHeight);
  const avail = (cv.closest(".lines")?.clientWidth || 600) - 30;
  const scale = Math.min(avail / (widest * im.naturalWidth), 1.6);
  const dpr = window.devicePixelRatio || 1;
  cv.width = Math.round(sw * scale * dpr); cv.height = Math.round(sh * scale * dpr);
  cv.style.width = `${Math.round(sw * scale)}px`; cv.style.height = `${Math.round(sh * scale)}px`;
  cv.getContext("2d").drawImage(im, sx, sy, sw, sh, 0, 0, cv.width, cv.height);
}
async function switchFree(sid, on, full) {
  await flushSaves();
  const a = S.a, sub = a.submissions[sid];
  if (on) S.a = await api().save_transcript(a.id, sid, sub.transcript, sub.transcript_status === "checked");
  else {  // back to lines: rebuild from the pages' lines
    const plain = x => (x || "").replace(/\s+/g, " ").trim(), read = sub.pages.map(pid => a.pages.find(x => x.id === pid)?.text || "").join(" ");
    if (plain(read) !== plain(sub.transcript) && !await ask(t("t_lines_mode_q"), true, t("t_lines_mode"))) return;
    for (const pid of sub.pages) { const p = a.pages.find(x => x.id === pid); if (p?.lines) await api().save_lines(a.id, pid, p.lines); }
    S.a = await freshAssignment(a.id);
  }
  rerenderCheck(full);
}
function rerenderCheck(full) {
  if (full) {  // full-screen check: the line list and the photo stay where they were
    const f = $("#focus");
    if (!f) return;
    const place = placeOf(f);
    f.replaceChildren(checkView(true));
    nowShown();
    restorePlace(f, place, true);
    requestAnimationFrame(() => restorePlace(f, place, true));  // again once the line pictures have their height
    return;
  }
  renderAssignment();
}
function openFocus() {
  let f = $("#focus");
  if (!f) { f = h("div", { id: "focus", class: "focus" }); document.body.append(f); }
  f.replaceChildren(checkView(true));
  api().toggle_fullscreen?.();
  S.focus = true;
  nowShown();
}
function closeFocus() {
  $("#focus")?.remove();
  if (S.focus) api().toggle_fullscreen?.();
  S.focus = false;
  renderAssignment();
}

// ---- pen layer: strokes stored as vectors in 0..1 page coordinates
const INK = { pen: { color: "#D63B3B", w: 2.2, alpha: 1 }, marker: { color: "#FFD60A", w: 16, alpha: .38 } };
function setupInk(cv, page) {
  const r = cv.parentElement.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
  page.ink = page.ink || [];
  const ctx = cv.getContext("2d");
  const draw = () => {
    ctx.clearRect(0, 0, cv.width, cv.height);
    for (const s of page.ink) {
      const st = INK[s.tool] || INK.pen;
      ctx.globalAlpha = st.alpha; ctx.strokeStyle = st.color; ctx.lineCap = "round"; ctx.lineJoin = "round";
      for (let i = 1; i < s.pts.length; i++) {
        const [x0, y0] = s.pts[i - 1], [x, y, p] = s.pts[i];
        ctx.lineWidth = st.w * dpr * (s.tool === "pen" ? (0.5 + (p ?? .5)) : 1) * (cv.width / 900);
        ctx.beginPath(); ctx.moveTo(x0 * cv.width, y0 * cv.height); ctx.lineTo(x * cv.width, y * cv.height); ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
  };
  draw();
  cv._redraw = draw;
  const aid = S.a.id, later = pageSaver(aid, page.id, 600, p => api().save_ink(aid, page.id, p.ink)), save = () => later({ ink: page.ink });
  let cur = null;
  const pt = e => { const b = cv.getBoundingClientRect(); return [(e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height, e.pressure || .5]; };
  cv.onpointerdown = e => {
    if (!CV.tool) return;
    cv.setPointerCapture(e.pointerId);
    remember(page);
    if (CV.tool === "eraser") { erase(pt(e)); return; }
    cur = { tool: CV.tool, pts: [pt(e)] };
    page.ink.push(cur);
  };
  cv.onpointermove = e => {
    if (!CV.tool || !(e.buttons & 1)) return;
    if (CV.tool === "eraser") return erase(pt(e));
    if (cur) { cur.pts.push(pt(e)); draw(); }
  };
  cv.onpointerup = () => { if (cur) { cur.pts = cur.pts.map(([x, y, p]) => [+x.toFixed(4), +y.toFixed(4), +p.toFixed(2)]); save(); } cur = null; };
  const erase = ([x, y]) => {
    const before = page.ink.length;
    page.ink = page.ink.filter(s => !s.pts.some(([a, b]) => Math.hypot(a - x, (b - y) * cv.height / cv.width) < .015));
    if (page.ink.length !== before) { draw(); save(); }
  };
  CV.undo = CV.undo || {};
  CV.undo[page.id] = () => { page.ink.pop(); draw(); save(); };
}
function inkUndo(pid) { CV.undo?.[pid]?.(); }

// The original test paper with the pen – reused in "Assess" (same strokes as in "Check texts")
function inkPanel(sub) {
  const a = S.a;
  const pages = (sub?.pages || []).map(pid => a.pages.find(p => p.id === pid)).filter(Boolean);
  if (!pages.length) return null;
  const key = "assess:" + S.sel[a.id];
  const pid = pages.find(p => p.id === CV.page[key])?.id || pages[0].id;
  CV.page[key] = pid;
  const page = a.pages.find(p => p.id === pid);
  const open = S.inkOpen !== false || !!S.origSide;  // beside the assessment it is always open
  const img = h("img", { alt: "", draggable: "false" });
  const canvas = h("canvas", { class: "ink" + (CV.tool ? " drawing" : "") });
  const body = h("div", { class: "pv", style: S.origSide ? "max-height:calc(100vh - 230px)" : "max-height:62vh" }, h("div", { class: "pv-inner" }, img, canvas));
  if (open) loadBig(pid).then(im => { img.src = im.src; requestAnimationFrame(() => setupInk(canvas, page)); });
  const rer = () => { const pane = $("#assessPane"); const old = $("#inkPanel"); if (old) old.replaceWith(inkPanel(sub)); };
  const tools = h("div", { class: "seg tools" }, [["none", "pointer", "tool_none"], ["pen", "edit", "tool_pen"], ["marker", "marker", "tool_marker"], ["eraser", "eraser", "tool_eraser"]]
    .map(([k, ic, lab]) => h("button", { class: (CV.tool || "none") === k ? "on" : "", title: t(lab), onclick: () => { CV.tool = k === "none" ? null : k; rer(); } }, icon(ic))));
  return h("div", { class: "crit", id: "inkPanel" },
    h("div", { class: "ch" },
      h("button", { class: "link", onclick: () => { S.inkOpen = !open; rer(); } }, h("b", {}, (open ? "▾ " : "▸ ") + t("as_original"))),
      pages.length > 1 ? h("div", { class: "seg" }, pages.map((p, i) => h("button", { class: p.id === pid ? "on" : "", onclick: () => { CV.page[key] = p.id; rer(); } }, t("t_page", { i: i + 1 })))) : null,
      h("div", { class: "spacer" }),
      open ? h("div", { class: "row", style: "gap:var(--sp-2)" }, tools, hint("h_pen"), h("button", { class: "btn iconbtn", title: t("tool_undo"), onclick: () => inkUndo(pid) }, icon("undo"))) : null),
    open ? h("div", { style: "padding:var(--sp-3)" }, body) : null);
}

// ---------------------------------------------------------------- marking starts from the teacher
// (a) the teacher's own guidance for the test – required before PenPal assesses anyone;
// (b) the teacher's first impression of each pupil – required before PenPal's proposal is shown.
// Quickcheck is the exception: its one sentence is the guidance, quick and fairly general feedback is fine there.
function hasGuidance(a) { return !!(a.template.teacher_focus || "").trim(); }
function needsFirst(a, sub) { return !a.quick && !!sub?.transcript && !sub.teacher_first; }
function guidanceCard() {
  const a = S.a, tpl = a.template;
  const save = () => saveAssignment({ template: tpl });
  const badge = h("span", { class: "badge" + (hasGuidance(a) ? "" : " solid") }, t(hasGuidance(a) ? "gd_given" : "gd_required"));
  const ta = h("textarea", { id: "guidanceIn", rows: 4, placeholder: t("gd_ph"), oninput: e => {
    const had = hasGuidance(a);
    tpl.teacher_focus = e.target.value; save();
    if (had !== hasGuidance(a)) { badge.className = "badge" + (hasGuidance(a) ? "" : " solid"); badge.textContent = t(hasGuidance(a) ? "gd_given" : "gd_required"); showCounted(); }
  } }, tpl.teacher_focus || "");
  const seg = (key, vals, dflt) => h("div", { class: "seg" }, vals.map(v => h("button", { class: (tpl[key] || dflt) === v ? "on" : "",
    onclick: () => { tpl[key] = v; save(); renderAssignment(); } }, t(`gd_${key}_${v}`))));
  return h("div", { class: "card stack", id: "guidanceCard" },
    h("div", { class: "row between" }, h("h3", { class: "lt", style: "margin:0" }, icon("edit"), t("gd_title"), hint("h_guidance")), badge),
    h("p", { class: "small muted", style: "margin:0" }, t(a.quick ? "gd_sub_quick" : "gd_sub")),
    ta,
    h("div", { class: "row", style: "gap:var(--sp-3);flex-wrap:wrap" },  // label and its buttons stay together when wrapping
      h("div", { class: "row", style: "gap:var(--sp-2)" }, h("span", { class: "small muted" }, t("gd_strictness")), seg("strictness", ["mild", "normal", "strict"], "normal")),
      h("div", { class: "row", style: "gap:var(--sp-2)" }, h("span", { class: "small muted" }, t("gd_tone")), seg("tone", ["encouraging", "neutral", "direct"], "neutral"))),
    h("div", { class: "row", style: "gap:var(--sp-2)" },
      btn(t("gd_scan"), { cls: "sm", icon: "scan", on: async () => { const p = await api().pick_documents(); if (p.length) afterSaves().add_guidance(a.id, p); } }),
      btn(t("gd_chat"), { cls: "sm", icon: "sparkle", on: () => openChat(true) }), hint("h_guidance_ways")));
}
// in the assess tab: the guidance in one line once it is there
function guidanceLine(a) {
  const g = (a.template.teacher_focus || "").trim().replace(/\s+/g, " ");
  return h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("edit"),
    h("span", { style: "flex:1" }, h("b", {}, t("gd_short") + " "), g.length > 160 ? g.slice(0, 160) + " …" : g),
    h("button", { class: "link small", onclick: () => setTab("setup") }, t("gd_change")));
}
// the grades of a scale that lists them, best first: key steps or verbal levels
function scaleLabels(scale) { return scale.kind === "percent" ? scale.steps.map(s => s[0]) : scale.kind === "levels" ? (scale.levels || []).map(l => nm(l.label)) : []; }
// a stored grade for a number field, which takes no '%'
function gradeNumber(g) { return String(g ?? "").replace(/\s*%$/, ""); }
// The teacher's own first judgement: a grade and/or a few words – one of the two is enough.
function firstCard(a, sid) {
  const sub = a.submissions[sid], cur = sub.teacher_first || {};
  S.firstDraft = S.firstDraft || {};
  const key = `${a.id}|${sid}`;  // the same pupil has a first impression in every test
  const d = S.firstDraft[key] = S.firstDraft[key] || { grade: cur.grade || "", note: cur.note || "" };
  const scale = a.scale, labels = scaleLabels(scale);
  const save = async () => {
    if (!String(d.grade).trim() && !d.note.trim()) { toast(t("fi_need")); $("#firstNote")?.focus(); return; }
    S.a = await afterSaves().set_first_impression(a.id, sid, String(d.grade).trim() || null, d.note);
    if (S.a.submissions[sid]?.assessment) S.comparing.add(sid);
    delete S.firstDraft[key]; S.editFirst = null;
    renderAssignment();
  };
  S.saveFirst = save;
  let grade;
  if (labels.length && labels.length <= 12) {
    const rer = () => grade.replaceWith(grade = gradeSeg());
    const gradeSeg = () => h("div", { class: "seg" }, labels.map(l => h("button", { class: d.grade === l ? "on" : "", onclick: () => { d.grade = d.grade === l ? "" : l; rer(); } }, l)));
    grade = gradeSeg();
  } else if (labels.length) {
    grade = h("select", { style: "width:auto", onchange: e => { d.grade = e.target.value; } }, h("option", { value: "" }, "–"), labels.map(l => h("option", { value: l, selected: d.grade === l }, l)));
  } else {
    grade = h("input", { type: "number", class: "num", min: scale.min ?? 0, max: scale.max ?? 100, step: scale.step || 0.5, value: gradeNumber(d.grade), oninput: e => { d.grade = e.target.value; } });
  }
  const note = h("input", { type: "text", id: "firstNote", value: d.note, placeholder: t("fi_note_ph"), style: "flex:1;min-width:220px",
    oninput: e => { d.note = e.target.value; }, onkeydown: e => { if (e.key === "Enter") save(); } });
  return h("div", { class: "crit", id: "firstCard" },
    h("div", { class: "ch" }, icon("edit"), h("b", { class: "grow" }, t("fi_title")), hint("h_first")),
    h("div", { class: "cb" },
      h("div", { class: "full row", style: "gap:var(--sp-3);flex-wrap:wrap" }, h("span", { class: "small muted" }, t("fi_grade")), grade),
      h("div", { class: "full row", style: "gap:var(--sp-3)" }, h("span", { class: "small muted" }, t("fi_note")), note),
      h("div", { class: "full row between" }, h("span", { class: "small muted" }, t("fi_one_enough")),
        h("div", { class: "row", style: "gap:var(--sp-2)" }, sub.teacher_first ? btn(t("cancel"), { cls: "sm", on: () => { delete S.firstDraft[key]; S.editFirst = null; renderAssignment(); } }) : null,
          btn(t(sub.teacher_first ? "fi_save_again" : "fi_save"), { cls: "sm next", icon: "check", on: save })))));
}
// Before the teacher's first impression: only the pupil's work, no proposal from PenPal.
function firstPane(a, sid) {
  const sub = a.submissions[sid];
  return h("div", {},
    h("div", { class: "row between", style: "margin-bottom:var(--sp-3)" }, ptag(dispName(sid), { big: true })),
    h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("shield"), t(sub.assessment ? "fi_hidden" : "fi_first")),
    firstCard(a, sid), inkPanel(sub),
    h("details", { class: "crit folded", open: !sub.pages?.length },
      h("summary", { class: "small muted" }, t("fi_text")),
      h("div", { class: "cb" }, h("div", { class: "full", style: "white-space:pre-wrap" }, maskNames(sub.transcript || "", sid)))));
}
// After it: the teacher's view first, then where PenPal's checklist differs – PenPal gives reasons, not a grade.
function deviationCard(a, sid) {
  const sub = a.submissions[sid], f = sub?.teacher_first;
  if (!f || a.quick) return null;
  if (S.editFirst === `${a.id}|${sid}`) return firstCard(a, sid);
  const ass = sub.assessment, r = a.results[sid], dev = ass?.deviation;
  const aiLabel = r?.checklist?.label;
  // the comparison belongs to this impression AND to PenPal's current result (points may have been changed since)
  const fresh = dev && JSON.stringify(dev.for) === JSON.stringify([f.grade, f.note]) && (dev.ai_label ?? null) === (aiLabel ?? null);
  const working = S.comparing.has(sid);
  const differs = f.grade && aiLabel && f.grade !== aiLabel;
  const setFinal = async v => { rememberStep("assess", sid); S.a = await afterSaves().update_assessment(a.id, sid, { final_override: v }); renderAssignment(); };
  const mine = h("div", { class: "full row", style: "gap:var(--sp-2);align-items:baseline" },
    h("span", { class: "small muted" }, t("fi_yours")),
    f.grade ? h("b", {}, f.grade) : null, f.note ? h("span", {}, `„${f.note}“`) : null,
    h("button", { class: "link small act", onclick: () => { S.editFirst = `${a.id}|${sid}`; renderAssignment(); } }, t("gd_change")));
  let body;
  if (!ass) body = h("div", { class: "full small muted" }, t("fi_ai_pending"));
  else body = h("div", { class: "full stack", style: "gap:var(--sp-2)" },
    h("div", { class: "row", style: "gap:var(--sp-2);align-items:baseline" }, h("span", { class: "small muted" }, t("fi_checklist")), h("b", {}, r?.checklist?.text || "–"),
      dev && fresh && dev.gap != null ? h("span", { class: "badge" + (dev.gap ? " solid" : "") }, dev.gap === 0 ? t("fi_same") : t(dev.gap > 0 ? "fi_lower" : "fi_higher", { n: Math.abs(dev.gap) })) : null),
    fresh ? [dev.summary ? h("div", {}, dev.summary) : null, (dev.points || []).length ? h("ul", { style: "margin:0;padding-left:var(--sp-4)" }, dev.points.map(x => h("li", {}, maskNames(x, sid)))) : null]
      : working ? h("div", { class: "small muted row" }, h("span", { class: "spin" }), t("fi_comparing"))
        : h("div", { class: "row small", style: "gap:var(--sp-2)" }, h("span", { class: "muted" }, t("fi_outdated")),
          h("button", { class: "link small act", onclick: () => { S.comparing.add(sid); afterSaves().explain_deviation(a.id, sid); renderAssignment(); } }, t("fi_compare_now"))),
    differs ? h("div", { class: "row", style: "gap:var(--sp-2);margin-top:var(--sp-1)" }, h("span", { class: "small muted" }, t("fi_final")),
      h("div", { class: "seg" },
        h("button", { class: sub.final_override === f.grade ? "on" : "", onclick: () => setFinal(f.grade) }, t("fi_keep_mine", { g: f.grade })),
        h("button", { class: !sub.final_override ? "on" : "", onclick: () => setFinal(null) }, t("fi_take_ai", { g: r.checklist.text })))) : null);
  return h("div", { class: "crit", id: "devCard" },
    h("div", { class: "ch" }, icon("scale"), h("b", { class: "grow" }, t("fi_compare")), hint("h_deviation")),
    h("div", { class: "cb" }, mine, body));
}

// ---------------------------------------------------------------- tab 4: assess
// Tasks without maximum points get none proposed, whatever the AI finds (#269): said before it works for minutes, and
// they can be entered right there. true = go on.
async function askMaximum() {
  const a = S.a, open = a.template.blocks.filter(b => b.kind === "parts" && !b.grid).flatMap(b => b.parts).filter(p => !(+p.max > 0));
  const key = [a.id, ...open.map(p => p.key || p.id)].join("|");
  if (!open.length || S.withoutPoints === key) return true;
  const given = new Map();
  const go = await ask([t("mx_text"), h("div", { class: "stack", id: "mxTasks", style: "margin-top:var(--sp-3);gap:var(--sp-2)" }, open.map(p =>
    h("label", { class: "row", style: "gap:var(--sp-2)" }, h("b", { style: "min-width:50px" }, p.id), h("span", { class: "ell", style: "width:320px" }, p.title || p.task || ""),
      h("input", { type: "number", class: "num", min: 0, step: 1, "aria-label": `${p.id} ${t("s_max")}`, oninput: e => given.set(p.key || p.id, +e.target.value || 0) }), p.unit || "BE")))],
    false, t("mx_save"), t("mx_without"));
  if (!go || S.a?.id !== a.id) return false;
  if (go === "other") { S.withoutPoints = key; return true; }  // asked once for these tasks
  for (const p of S.a.template.blocks.flatMap(b => b.kind === "parts" ? b.parts : [])) if (given.get(p.key || p.id) > 0) p.max = given.get(p.key || p.id);
  saveAssignment({ template: S.a.template });
  await flushSaves();
  renderAssignment();
  return askMaximum();  // one left empty is asked for again
}
async function runAssess(ids = null) {
  if (!hasGuidance(S.a)) { toast(t("gd_need_first"), 4000); setTab("setup"); setTimeout(() => $("#guidanceIn")?.focus(), 50); return; }
  await flushSaves();  // a change still being saved counts too
  if (!await askMaximum()) return;
  // a confirmed assessment or the teacher's own changes are replaced only on purpose (undo keeps the old one)
  const own = (ids || []).filter(id => S.a.edited?.[id]), conf = ids?.some(id => S.a.submissions[id]?.confirmed);
  let keep = true;
  const dur = how => fmtDur(assessSecs(S.a, ids || [], how));
  if (own.length) {
    const go = await ask((own.length > 1 ? t("as_own_many", { n: own.length }) : t("as_own_one", { what: editedWhat(S.a.edited[own[0]]) }))
      + (conf ? " " + t("as_own_conf") : "") + "\n\n" + t("as_dur_both", { a: dur("keep"), b: dur("new") }) + " " + t("as_own_undo"), false, t("as_own_keep"), t("as_own_new"));
    if (!go) return;
    keep = go !== "other";
  } else if (conf && !await ask(t("as_again_confirm") + "\n\n" + t("sb_assess_est", { t: dur("keep") }))) return;
  for (const id of ids || []) if (S.a.submissions[id]?.assessment) rememberStep("assess", id);  // Undo brings it back
  await api().assess(S.a.id, ids, keep);
}
// what the teacher changed in one assessment, in words (the core says what: a.edited)
function editedWhat(e) {
  const keys = new Set([...Object.values(e.parts || {}).flat(), ...["language", "deduction", "feedback", "errors"].filter(k => e[k])]);
  return [...keys].map(k => t("ed_" + k)).join(", ");
}
// Display name: real name, or "Paper 07" when marking anonymously
function dispName(sid) {
  const a = S.a;
  // anonymous marking: numbers shuffled anew for every assignment (the class-wide S-07 would be learnt by heart)
  const k = a.anon_numbers?.[sid];
  if (a.anonymous && k) return `#${String(k).padStart(2, "0")}`;
  const n = a.class.pseudonyms?.[sid];
  if (a.anonymous && n) return `S-${String(n).padStart(2, "0")}`;
  return a.class.students.find(s => s.id === sid)?.name || "?";
}
function maskNames(text, sid) {  // hide the pupil's own name inside shown texts in anonymous mode
  const a = S.a;
  if (!a.anonymous) return text;
  let out = text;
  for (const st of a.class.students) for (const part of st.name.split(/\s+/).filter(x => x.length >= 2))  // also Li, Bo
    out = out.replace(new RegExp(`(?<![\\p{L}\\p{N}])${part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}])`, "giu"), "▇▇▇");
  return out;
}
function assessStudents() {
  const a = S.a;
  const list = a.class.students.filter(s => a.submissions[s.id]?.transcript || a.submissions[s.id]?.pages?.length);
  const num = a.anonymous && a.anon_numbers ? a.anon_numbers : a.class.pseudonyms || {};
  return a.anonymous || isPublic() ? list.slice().sort((x, y) => (num[x.id] || 0) - (num[y.id] || 0)) : list;
}
function assessTab() {
  const a = S.a;
  selectFirst(sub => sub.assessment && !sub.confirmed);
  const studs = assessStudents();
  const mode = S.assessMode || "pupil";
  const sheet = (S.assessView || (a.template.teacher_focus ? "sheet" : "edit")) === "sheet";
  // one switch for the view (sheet · edit · by task), everything else in "More" – the page itself stays calm
  const view = sheet ? "sheet" : mode === "part" ? "part" : "edit";
  const top = h("div", { class: "row", style: "margin-bottom:var(--sp-3);gap:var(--sp-3)" },
    h("div", { class: "seg" }, [["sheet", "qc_view_sheet"], ["edit", "qc_view_edit"], ["part", "as_by_part"]].map(([k, lab]) =>
      h("button", { class: view === k ? "on" : "", onclick: () => { S.assessView = k === "sheet" ? "sheet" : "edit"; S.assessMode = k === "part" ? "part" : "pupil"; renderAssignment(); } }, t(lab)))),
    hint("h_by_part"),
    a.anonymous ? h("span", { class: "badge" }, icon("mask"), " ", t("as_anonymous")) : null,
    h("div", { class: "spacer" }),
    h("div", { style: "flex:1;min-width:280px" }, explain("assess_decides", () => h("div", { class: "note" }, icon("shield"), t("as_teacher_decides")), "tip_decides")),
    menu(t("more"), [
      { label: t("as_anonymous"), checked: !!a.anonymous, on: async () => { S.a = await afterSaves().set_anonymous(a.id, !a.anonymous); S.chatFor = null; renderAssignment(); } },
    ]));
  const guide = hasGuidance(a) ? guidanceLine(a) : guidanceCard();
  const read = a.quick ? readTextsCard(a) : null;
  if (!studs.length) return h("div", {}, top, guide, read);
  const sid = S.sel[a.id];
  const pane = needsFirst(a, a.submissions[sid]) ? firstPane(a, sid) : sheet ? feedbackSheet(a, sid) : assessPane();
  // several pupils' texts were corrected after assessing: one note for all of them (one pupil: the note in the pane)
  const tc = (a.text_changed || []).length > 1 ? textChangedNote(a, a.text_changed, true) : null;
  return h("div", {}, top, guide, read, tc, thinkingChoice(a), consistencyCard(),
    mode === "part" && !sheet ? partView(studs) : h("div", { class: "split assess" },
      counted(() => h("div", { class: "list", id: "splitList" }, studentList("assess"))),
      h("div", { class: "pane", id: "assessPane" }, pane)));
}
// The whole class again – with the guidance and criteria as they are now, nothing has to be changed first. The
// teacher's own changes stay if wanted; confirmed assessments only if asked for. Everything can be taken back.
function reassessAllDialog() {
  const a = S.a;
  if (!hasGuidance(a)) { toast(t("gd_need_first"), 4000); setTab("setup"); return; }
  const subs = Object.entries(a.submissions).filter(([, x]) => x.transcript);
  const conf = subs.filter(([, x]) => x.confirmed).length;
  const edited = subs.filter(([sid]) => a.edited?.[sid]).length;
  const keep = h("input", { type: "checkbox", checked: true }), all = h("input", { type: "checkbox" });
  const lab = h("span", {}, "");
  const go = btn(lab, { cls: "primary", icon: "sparkle", on: async () => {
    const ids = subs.filter(([, x]) => all.checked || !x.confirmed).map(([sid]) => sid);
    for (const id of ids) if (a.submissions[id]?.assessment) rememberStep("assess", id);  // Undo brings each one back
    closeModal();
    if (!await askMaximum()) return;
    const r = await afterSaves().reassess_all(a.id, all.checked, keep.checked);
    if (!r.ok) toast(t("ra_none"), 4000);
  } });
  const dur = h("p", { class: "small" });
  const count = () => {
    const ids = subs.filter(([, x]) => all.checked || !x.confirmed).map(([sid]) => sid);
    lab.textContent = t("ra_go", { n: ids.length }); go.disabled = !ids.length;
    dur.textContent = ids.length ? t("sb_assess_est", { t: fmtDur(assessSecs(a, ids, keep.checked ? "keep" : "new")) }) : "";
  };
  all.onchange = keep.onchange = count;
  modal(() => [h("h2", { class: "lt" }, icon("sparkle"), t("ra_title")),
    h("p", {}, t("ra_lead")),
    h("label", { class: "check" }, keep, h("span", {}, t("ra_keep", { n: edited }))),
    conf ? h("label", { class: "check" }, all, h("span", {}, t("ra_confirmed", { n: conf }))) : null,
    dur,
    h("div", { class: "note", style: "margin-top:var(--sp-3)" }, icon("undo"), h("span", {}, t("ra_safe"))),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), go)]);
  count();
}
// All handwriting once more, e.g. with another AI model (#214) – checked texts only if the teacher wants it
function rereadAllDialog() {
  const { open, checked } = S.a.reread;
  const all = h("input", { type: "checkbox" }), lab = h("span", {}, "");
  const go = btn(lab, { cls: "primary", icon: "refresh", on: async () => {
    closeModal();
    const r = await afterSaves().reread_all(S.a.id, all.checked);
    toast(t(r.ok ? "rr_started" : "rr_none", { n: r.n }), 4000);
  } });
  const count = () => { const n = open + (all.checked ? checked : 0); lab.textContent = t("rr_go", { n }); go.disabled = !n; };
  all.onchange = count;
  modal(() => [h("h2", { class: "lt" }, icon("refresh"), t("rr_title")),
    h("p", {}, t("rr_lead")),
    checked ? h("label", { class: "check" }, all, h("span", {}, t("rr_checked", { n: checked }))) : null,
    h("div", { class: "note warn", style: "margin-top:var(--sp-3)" }, icon("alert"), h("span", {}, t("rr_lost"))),
    h("div", { class: "note", style: "margin-top:var(--sp-3)" }, icon("undo"), h("span", {}, t("rr_safe"))),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("cancel"), { on: closeModal }), go)]);
  count();
}
// The text was corrected after it was assessed: the assessment rests on the older text. One click assesses again
// (the teacher's own changes to the assessment stay, Undo brings the old one back) – or keeps it as it is.
function textChangedNote(a, ids, all = false) {
  ids = ids.filter(id => (a.text_changed || []).includes(id));
  if (!ids.length) return null;
  return h("div", { class: "note warn", style: "margin-bottom:var(--sp-3);align-items:center" }, icon("alert"),
    h("div", { class: "grow" }, all ? t("tc_all", { n: ids.length }) : t("tc_tip")),
    btn(all ? t("tc_redo_all", { n: ids.length }) : t("pc_redo"), { cls: "sm primary", icon: "refresh", on: () => runAssess(ids) }),
    btn(t("tc_keep"), { cls: "sm ghost", title: t("tc_keep_tip"), on: async () => { S.a = await afterSaves().keep_assessment(a.id, ids); renderAssignment(); } }));
}
function consistencyCard() {
  const c = S.a.consistency;
  if (!c) return null;
  const stopped = c.stopped ? h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("alert"), t("as_cons_stopped", { done: c.stopped[0], of: c.stopped[1] })) : null;
  if (!c.flags.length) return stopped || h("div", { class: "note accent", style: "margin-bottom:var(--sp-3)" }, icon("check"), t("as_cons_ok", { n: c.checked }));
  const open = c.flags.filter(f => !f.resolved && !f.closed).length;
  return h("div", { class: "card", style: "margin-bottom:var(--sp-4)" },
    h("div", { class: "row between" }, h("h3", { style: "margin:0" }, t("as_cons_title", { n: open })),
      h("button", { class: "btn iconbtn", title: t("close"), onclick: async () => { S.a = await afterSaves().update_assignment(S.a.id, { consistency: null }); renderAssignment(); } }, icon("x"))),
    stopped, h("p", { class: "small muted ex" }, t("as_cons_lead")),
    c.flags.map((f, i) => consCase(f, i)));
}
// One flagged pair: both answers side by side, the decision in the teacher's words, its effect shown beforehand
function consCase(f, i) {
  const part = S.a.template.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts).find(p => p.id === f.part && f.closed !== "gone");
  const name = sid => dispName(sid);
  const jump = sid => { S.sel[S.a.id] = sid; S.assessMode = "pupil"; S.assessView = "edit"; renderAssignment(); };
  const byPoints = f.kind === "points";  // a task without a checklist: the points are compared, not a tick (#230)
  const pts = (sid, status) => {  // [now, after] for this pupil if this expectation gets `status` – the core's preview (#186)
    const r = S.a.submissions[sid]?.assessment?.parts?.[f.part];
    if (byPoints) return r ? [r.points, status] : null;
    if (!r?.checks || !part) return null;
    return [r.points, f.preview?.[sid]?.[status] ?? null];
  };
  const fmtP = v => v == null ? "–" : String(v).replace(".", S.lang === "de" ? "," : ".");
  const side = x => h("div", { class: "conside" },
    h("div", { class: "row between" }, h("button", { class: "link", title: t("cons_open"), onclick: () => jump(x.sid) }, ptag(name(x.sid))),
      h("span", { class: "small" }, x.status ? [h("b", {}, t("chk_" + x.status)), " · "] : null, `${fmtP(x.status ? pts(x.sid, x.status)?.[0] : x.points)}/${part?.max ?? "?"}`)),
    x.status ? h("div", { class: "quote" }, x.quote ? `„${maskNames(x.quote, x.sid)}“` : h("span", { class: "muted" }, t("cons_no_quote"))) : null,
    x.note ? h("div", { class: "small" }, h("span", { class: "muted" }, t("cons_note") + " "), maskNames(x.note, x.sid)) : null);
  const head = h("div", {},
    h("div", { class: "small muted" }, [f.part, f.kind === "reason" ? t("cons_kind_reason") : byPoints ? t("cons_kind_points") : null, f.expectation].filter(Boolean).join(" · ")),
    f.reason ? h("div", { class: "small", style: "margin-top:var(--sp-1)" }, icon("sparkle"), " ", f.reason) : null,
    f.outdated ? h("div", { class: "small" }, icon("alert"), " ", t("cons_outdated")) : null,
    h("div", { class: "conspair" }, side(f.a), f.b ? side(f.b) : null));
  if (f.resolved) return h("div", { class: "conscase done" }, head,
    h("div", { class: "small" }, icon("check"), " ", t("cons_done", { way: t("cons_w_" + f.resolved, { a: name(f.a.sid), b: f.b ? name(f.b.sid) : "" }) })));
  if (f.closed) return h("div", { class: "conscase done" }, head, h("div", { class: "small" }, icon("check"), " ", t("cons_closed_" + f.closed)));
  if (!f.b) return h("div", { class: "conscase" }, head,  // one judgement against its own reason: changed in the work itself
    h("div", { class: "row end", style: "margin-top:var(--sp-2);gap:var(--sp-2)" },
      btn(t("cons_leave"), { cls: "sm", on: async () => { rememberCons(i); S.a = (await afterSaves().resolve_consistency(S.a.id, i, "keep", false)).a; renderAssignment(); } }),
      btn(t("cons_open"), { cls: "sm primary", icon: "edit", on: () => jump(f.a.sid) })));
  // the ways – "middle" only where it is more than a disguised "like B" (✓ against ✗)
  const ways = ["b", "a", "keep"].concat([f.a.status, f.b.status].sort().join() === "full,missing" ? ["middle"] : []);
  const target = byPoints ? { a: f.a.points, b: f.b.points, keep: null } : { a: f.a.status, b: f.b.status, middle: "partial", keep: null };
  const rec = ({ favor: rank(f.a.status) >= rank(f.b.status) ? "a" : "b", against: rank(f.a.status) < rank(f.b.status) ? "a" : "b", middle: "middle" })[f.recommend];
  const why = { a: f.options?.[rank(f.a.status) >= rank(f.b.status) ? "favor" : "against"], b: f.options?.[rank(f.b.status) >= rank(f.a.status) ? "favor" : "against"], middle: f.options?.middle };
  const effect = way => target[way] == null ? t("cons_no_change") : [f.a.sid, f.b.sid].map(sid => {
    const p = pts(sid, target[way]); return p && p[0] !== p[1] ? `${name(sid)} ${fmtP(p[0])} → ${fmtP(p[1])}` : null; }).filter(Boolean).join(" · ") || t("cons_no_change");
  S.consPick = S.consPick || {};
  const key = [S.a.id, f.part, f.expectation, f.a.sid, f.b.sid].join("|");  // this case of this test, not its place in the list
  const pick = S.consPick[key] ?? rec ?? null;
  const remember = h("input", { type: "checkbox" });
  const apply = async () => {
    const way = S.consPick[key] ?? rec;
    if (!way) return toast(t("cons_pick"));
    rememberCons(i);
    const r = await afterSaves().resolve_consistency(S.a.id, i, way, remember.checked);
    S.a = r.a; delete S.consPick[key];
    if (r.reopened) note("cons_reopened", { n: r.reopened }, { aid: S.a.id, tab: "assess" });
    toast(t("cons_applied", { way: t("cons_w_" + way, { a: name(f.a.sid), b: name(f.b.sid) }) }) + (r.reopened ? " " + t("cons_reopened", { n: r.reopened }) : ""), 5000);
    renderAssignment();
  };
  return h("div", { class: "conscase" }, head,
    h("div", { class: "consways", role: "radiogroup" }, ways.map(way => h("label", { class: "consway" + (pick === way ? " on" : "") },
      h("input", { type: "radio", name: `cons${i}`, checked: pick === way, onchange: () => { S.consPick[key] = way; renderAssignment(); } }),
      h("div", { style: "flex:1" },
        h("div", {}, h("b", {}, t("cons_w_" + way, { a: name(f.a.sid), b: name(f.b.sid) })),
          target[way] != null ? h("span", { class: "muted" }, " · " + t("cons_both", { s: byPoints ? `${fmtP(target[way])}/${part?.max ?? "?"}` : t("chk_" + target[way]) })) : null,
          rec === way ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, icon("sparkle"), t("cons_rec")) : null),
        rec === way && why[way] ? h("div", { class: "small" }, why[way]) : null,
        h("div", { class: "small muted" }, effect(way)))))),
    h("div", { class: "row between", style: "margin-top:var(--sp-2)" },
      h("label", { class: "check small" }, remember, t("cons_remember"), hint("h_cons_remember")),
      h("div", { class: "row", style: "gap:var(--sp-2)" },
        h("button", { class: "link small", onclick: () => { S.chatWhole = true; sendChat(t("cons_chat_q", { part: f.part, exp: f.expectation || t("cons_kind_points"), a: name(f.a.sid), b: name(f.b.sid), reason: f.reason })); } }, t("cons_chat")),
        btn(t("cons_apply"), { cls: "sm primary", icon: "check", on: apply }))));
}
const rank = s => ({ missing: 0, partial: 1, full: 2 })[s] ?? 0;
// one part, all pupils underneath each other: consistent marking, "in the topic"
function partView(studs) {
  const a = S.a, tpl = a.template;
  const parts = tpl.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  const pid = parts.find(p => p.id === S.partSel)?.id || parts[0]?.id;
  S.partSel = pid;
  const p = parts.find(x => x.id === pid);
  return h("div", {},
    h("div", { class: "row", style: "margin-bottom:var(--sp-3)" }, h("div", { class: "seg" }, parts.map(x => h("button", { class: x.id === pid ? "on" : "", onclick: () => { S.partSel = x.id; renderAssignment(); } }, x.levels?.length ? x.title : `${x.id} ${x.title || ""}`))),
      h("span", { class: "small muted" }, p?.task || ""), p ? gridLevels(p) : null),
    studs.map(st => {
      const sub = a.submissions[st.id];
      if (!sub?.assessment) return h("div", { class: "crit", style: "padding:var(--sp-3) var(--sp-3)" }, ptag(dispName(st.id)), " ", h("span", { class: "muted small" }, t("as_not_assessed")));
      if (needsFirst(a, sub)) return h("div", { class: "crit row", style: "padding:var(--sp-3) var(--sp-3)" }, ptag(dispName(st.id)), h("span", { class: "muted small grow" }, t("fi_hidden")),
        h("button", { class: "link small", onclick: () => { S.sel[a.id] = st.id; S.assessMode = "pupil"; renderAssignment(); } }, t("gd_write_first")));
      const card = partCard(st.id, p, assessSaver(a.id, st.id, 400));
      const ex = excerptFor(sub.transcript || "", p, parts);
      return h("div", { class: "pcard" },
        h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" }, ptag(dispName(st.id)),
          counted(() => h("span", { class: "small muted grade" + (teacherStep(st.id) ? "" : " prop") }, shownGrade(st.id, { compact: true }) || ""))),
        h("details", { class: "excerpt", open: true }, h("summary", { class: "small muted" }, t("as_excerpt")), h("div", { class: "exc" }, maskNames(ex, st.id))),
        card);
    }));
}
function excerptFor(text, part, parts) {
  // find "Aufgabe 1" / "A1" / "Assignment 1" / "1)" headings to cut out this part's answer
  const num = (x) => (x.id.match(/\d+/) || [""])[0];
  const head = n => new RegExp(`^\\s*(aufgabe|task|assignment|teilaufgabe|a)\\s*${n}\\b|^\\s*${n}\\s*[).:]`, "i");
  const lines = text.split("\n");
  const i = lines.findIndex(l => head(num(part)).test(l));
  if (i < 0) return text;
  const later = parts.filter(x => x !== part).map(num);
  let j = lines.findIndex((l, k) => k > i && later.some(n => n && head(n).test(l)));
  return lines.slice(i, j < 0 ? undefined : j).join("\n").trim();
}
// the teacher's own feedback text was kept while the work was assessed again: does it still fit? (#190)
const fbCheck = fb => fb.check ? h("div", { class: "note warn full", style: "align-items:center" }, icon("alert"), h("span", {}, t("fb_check"))) : null;
function assessPane() {
  const a = S.a, sid = S.sel[a.id], sub = a.submissions[sid];
  const tpl = a.template;
  if (!sub?.transcript) return h("p", { class: "muted" }, t("as_no_text"));
  const ass = sub.assessment;
  const header = h("div", { class: "row between", style: "margin-bottom:var(--sp-3)" }, ptag(dispName(sid), { big: true }),
    h("div", { class: "row", style: "gap:var(--sp-2)" },
      // the pupil's work at a glance: beside the assessment, staying in view while scrolling
      sub.pages?.length ? toggle(t("as_orig_side"), null, !!S.origSide, on => { S.origSide = on; try { localStorage.setItem("pp_origSide", on ? "1" : ""); } catch {} renderAssignment(); }) : null,
      ass ? null : btn(t("as_one"), { cls: "primary", icon: "sparkle", on: () => runAssess([sid]) })));  // assessed: "again" is in the change bar
  if (!ass) return h("div", {}, header, h("p", { class: "muted" }, t("as_not_assessed")));
  const changed = sub.pages_changed ? h("div", { class: "note warn", style: "margin-bottom:var(--sp-3)" }, icon("alert"),
    h("div", { class: "grow" }, t("pc_tip"))) : textChangedNote(a, [sid]);
  const patch = assessSaver(a.id, sid, 400);
  const lines = arr => (arr || []).join("\n");
  const unlines = s => s.split("\n").map(x => x.trim()).filter(Boolean);
  const parts = tpl.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts).map(p => partCard(sid, p, patch));
  const scored = tpl.blocks.find(b => b.kind === "grades");
  const langScored = scored && ass.language_scores ? h("div", { class: "crit" },
    h("div", { class: "ch" }, h("b", { class: "grow" }, `${nm(scored.name)} (${scored.weight} %)`)),
    h("div", { class: "cb" }, scored.parts.map(p => {
      const r = ass.language_scores[p.id] || {};
      return h("div", { class: "full row", style: "align-items:flex-start" },
        h("div", { style: "width:140px" }, h("b", {}, p.title), h("div", { class: "small muted" }, p.hint || ""), byTeacher(r)),
        S.a.language_labels  // the class's own grades (Noten 1–6, A–FX), written by the core (#44)
          ? h("select", { style: "width:auto", "aria-label": p.title, onchange: e => patch({ language_scores: { [p.id]: { grade: e.target.value || null } } }) },
              h("option", { value: "" }, "–"),
              // a stored grade that is none of these (older 0–15, another scale) stays visible as it is
              r.grade != null && (r.scale || !S.a.language_labels.includes(r.grade)) ? h("option", { value: "", selected: true }, numText(r.grade)) : null,
              S.a.language_labels.map(l => h("option", { value: l, selected: !r.scale && r.grade === l }, numText(l))))
          // one of the scale the class had before does not count: it stands grey in the empty field (#236)
          : h("input", { type: "number", class: "num", ...S.a.language_range, "aria-label": p.title, value: r.scale ? "" : r.grade ?? "", placeholder: r.scale ? numText(r.grade) : "",
              oninput: e => patch({ language_scores: { [p.id]: { grade: e.target.value === "" ? null : +e.target.value } } }),
              // the core brings it onto the class's scale: the field shows what is stored (#236)
              onchange: async e => { patchNow({ language_scores: { [p.id]: { grade: e.target.value === "" ? null : +e.target.value } } }); await flushSaves(); e.target.value = S.a.submissions[sid]?.assessment?.language_scores?.[p.id]?.grade ?? ""; } }), hint("h_lang_score"),
        r.ai_grade != null ? h("span", { class: "ai" + (r.ai_grade === r.grade ? " same" : "") }, icon("sparkle"), t("as_ai", { v: r.ai_grade })) : null,
        h("textarea", { rows: 2, style: "flex:1", oninput: e => patch({ language_scores: { [p.id]: { comment: e.target.value } } }) }, r.comment || ""));
    }))) : null;
  const fb = ass.feedback || {};
  const langCats = tpl.language?.categories || [];
  const feedback = h("div", { class: "crit" },
    h("div", { class: "ch" }, h("b", { class: "grow" }, t("as_overall"))),
    h("div", { class: "cb" }, fbCheck(fb),
      (() => { const ov = h("textarea", { class: "act", rows: 4, oninput: e => patch({ feedback: { overall: e.target.value } }) }, fb.overall || "");
        return F(t("as_overall"), "h_overall", h("div", {}, ov, bankBar(ov, v => patch({ feedback: { overall: v } }))), "full"); })(),
      F(`✓ ${t("as_strengths")} · ${t("as_lines")}`, "h_strengths", h("textarea", { rows: 4, oninput: e => patch({ feedback: { strengths: unlines(e.target.value) } }) }, lines(fb.strengths))),
      F(`✗ ${t("as_dev")} · ${t("as_lines")}`, "h_dev", h("textarea", { rows: 4, oninput: e => patch({ feedback: { development: unlines(e.target.value) } }) }, lines(fb.development))),
      langCats.length ? h("div", { class: "full grid3" }, langCats.map(c => F(nm(c), "h_lang_cat",
        h("textarea", { rows: 3, oninput: e => patch({ feedback: { language: { [c.id]: e.target.value } } }) }, (fb.language || {})[c.id] || "")))) : null));
  const errs = sub.errors || [];
  const stats = ass.error_stats;
  const inf = tpl.language?.influence;
  const dedIn = inf === "deduction" ? h("label", { class: "row small" }, t("as_deduction"),
    h("input", { type: "number", class: "num", min: 0, max: tpl.language.max_deduction ?? 2, step: 0.5, value: ass.deduction ?? 0,
      oninput: e => patch({ deduction: e.target.value === "" ? 0 : Math.min(tpl.language.max_deduction ?? 2, Math.max(0, +e.target.value)) }) }),
    a.scale.suffix || "", ass.deduction_ai != null ? h("span", { class: "ai" + (ass.deduction_ai === ass.deduction ? " same" : "") }, icon("sparkle"), t("as_ai", { v: ass.deduction_ai })) : null,
    hint("h_deduction")) : null;
  // language errors only take centre stage where they count for the mark; otherwise folded away at the end
  const errorsCount = inf === "deduction" || inf === "scored";
  const errors = (errs.length || stats) ? h(errorsCount ? "div" : "details", { class: "crit" + (errorsCount ? "" : " folded") },
    errorsCount ? null : h("summary", { class: "small muted" }, t("as_errors_folded", { n: errs.length })),
    h("div", { class: "ch" }, h("div", { class: "grow" }, h("b", {}, t("as_errors", { n: errs.length })),
      stats ? h("div", { class: "small muted" }, t("as_stats", { w: stats.words, p: String(stats.per100).replace(".", S.lang === "de" ? "," : ".") }),
        " · ", Object.entries(stats.by_mark || {}).map(([m, n]) => `${m} ${n}`).join(" · ")) : null), dedIn),
    h("div", { class: "cb" }, h("div", { class: "errs full" }, errs.map((e, i) => h("span", { class: "err", title: e.note || "" }, h("b", {}, e.mark), `${maskNames(e.quote, sid)} → ${e.correction}`,
      h("button", { class: "errx", title: t("ln_not_error"), onclick: async () => { rememberStep("assess", sid); const r = await afterSaves().remove_error(a.id, sid, i); S.a = r; renderAssignment();
        const d = r.deduction_changed;
        if (d) { const p = { a: numText(d[0]), b: numText(d[1]) }; toast(t("ln_deduction_changed", p), 8000); note("ln_deduction_changed", p, { aid: a.id, tab: "assess" }); } } }, "×")))),
      h("div", { class: "full small muted ex" }, t("ln_not_error_hint")))) : null;
  const qc = ass.quote_checks || [];
  const quotes = qc.length ? h("div", { class: "crit" },
    h("div", { class: "ch" }, icon("book"), h("b", { class: "grow" }, t("quote_check_title", { ok: qc.filter(q => q.found).length, n: qc.length })), hint("h_quotes")),
    h("div", { class: "cb" }, h("div", { class: "full" }, qc.map(q => h("div", { class: "qcrow" }, h("span", { class: "qb " + (q.found ? "ok" : "warn") }, q.found ? "✓ " + t("qc_found") : "⚠ " + t("qc_missing")), h("span", { class: "quote", style: "margin:0" }, `„${maskNames(q.quote, sid)}“`)))))) : null;
  const profile = a.template.criteria?.length ? counted(() => criteriaProfile(S.a, S.a.results[sid])) : null;
  if (S.origSide) return h("div", {}, header, h("div", { class: "assess2" },
    h("div", { class: "a2main" }, counted(finalBar), changed, counted(() => deviationCard(S.a, sid)), criteriaChangedNote(a, sid), parts, profile, quotes, langScored, errorsCount ? errors : null, feedback, errorsCount ? null : errors),
    h("aside", { class: "a2orig" }, inkPanel(sub))));
  return h("div", {}, header, counted(finalBar), changed, counted(() => deviationCard(S.a, sid)), criteriaChangedNote(a, sid), inkPanel(sub), parts, profile, quotes, langScored, errorsCount ? errors : null, feedback, errorsCount ? null : errors);
}
const partPercent = (sid, p) => { const res = S.a.results[sid]?.parts?.[p.id];
  return h("div", { class: "small muted" }, res ? `${res.percent} %${res.text ? " → " + res.text : ""}` : ""); };
const aiPoints = (sid, p) => { const r = S.a.submissions[sid].assessment?.parts?.[p.id] || {};
  return r.ai_points != null ? h("span", { class: "ai" + (r.ai_points === r.points ? " same" : "") }, icon("sparkle"), t("as_ai", { v: r.ai_points })) : null; };
// Expectations ticked off one by one: one click per line, points follow automatically.
// one part of one pupil (used in "by pupil" and "by part" view)
function partCard(sid, p, patch) {
  const a = S.a, ass = a.submissions[sid].assessment;
  const lines = arr => (arr || []).join("\n");
  const unlines = s => s.split("\n").map(x => x.trim()).filter(Boolean);
  const r = ass.parts?.[p.id] || {};
  const ptsIn = h("input", { type: "number", class: "num act", min: 0, max: p.max, step: p.levels?.length ? 1 : 0.5, value: r.points ?? "",
    oninput: e => patch({ parts: { [p.id]: { points: e.target.value === "" ? null : Math.min(p.max, Math.max(0, +e.target.value)) } } }) });
  if (r.mode === "checklist" && r.checks?.length) return checklistCard(p, r, ptsIn, patch, sid);
  const com = h("textarea", { class: "act", rows: 2, oninput: e => patch({ parts: { [p.id]: { comment: e.target.value } } }) }, r.comment || "");
  return h("div", { class: "crit" },
    h("div", { class: "ch" }, h("div", { class: "grow" }, h("b", {}, p.levels?.length ? p.title : `${p.id} ${p.title || ""}`), critBadge(p), gridLevels(p),
      counted(() => partPercent(sid, p)),
      r.judged_by === "curriculum" ? h("div", { class: "small" }, icon("info"), " ", t("as_by_curriculum")) : null, byTeacher(r), pointsReason(r, sid)),
      counted(() => aiPoints(sid, p)),
      ptsIn, h("span", { class: "muted small" }, `/ ${numText(p.max)} ${p.unit || "BE"}`), hint("h_points")),
    h("div", { class: "cb" },
      F(`✓ ${t("as_pos")} · ${t("as_lines")}`, "h_pos", h("textarea", { rows: 4, oninput: e => patch({ parts: { [p.id]: { positives: unlines(e.target.value) } } }) }, lines(r.positives))),
      F(`✗ ${t("as_neg")} · ${t("as_lines")}`, "h_neg", h("textarea", { rows: 4, oninput: e => patch({ parts: { [p.id]: { negatives: unlines(e.target.value) } } }) }, lines(r.negatives))),
      F(t("as_comment"), "h_comment", h("div", {}, com, bankBar(com, v => patch({ parts: { [p.id]: { comment: v } } }))), "full"),
      (r.evidence || []).length ? h("div", { class: "full" }, h("h4", {}, t("as_evidence")), r.evidence.map(q => h("div", { class: "quote" }, `„${maskNames(q, sid)}“`))) : null));
}
// the AI's one-sentence reason for its points (#173): for the teacher only, never in the pupils' output
const pointsReason = (r, sid) => r.points_reason ? h("div", { class: "small" }, icon("sparkle"), " ", t("as_points_reason", { v: maskNames(r.points_reason, sid) })) : null;
function checklistCard(p, r, ptsIn, patch, sid) {
  // a status click: the core sets it and derives points and ✓/✗ lists – the window only shows the result (#186)
  const setStatus = async (i, status) => {
    const aid = S.a.id;
    await flushSaves();  // points or a comment still being saved come first
    if (S.a?.id !== aid) return;  // the teacher has opened another assignment meanwhile
    UNDO.key = "";  // a step of its own: undo brings back points typed just before the click
    rememberStep("assess", sid);
    const out = await api().set_check_status(aid, sid, p.id, i, status);
    if (S.a?.id !== aid) return;
    S.a = out.a;
    while (PENDING.size) await flushSaves();  // typed while the click was being saved – the redraw shows it
    if (S.a?.id !== aid) return;
    const now = S.a.submissions[sid]?.assessment?.parts?.[p.id];
    const told = [  // one message: a second toast would cover the first
      out.replaced ? t("chk_typed_replaced", { a: numText(out.replaced[0]), b: numText(out.replaced[1]) }) : null,
      now && now.points == null ? t("chk_all_na") : null].filter(Boolean);  // nothing applies to this variant: the teacher enters the points
    if (told.length) toast(told.join(" "), out.replaced ? 8000 : 4000);
    if (out.replaced) note("chk_typed_replaced", { a: numText(out.replaced[0]), b: numText(out.replaced[1]) }, { aid, tab: "assess" });
    renderAssignment();  // always redrawn, also while a field has the focus: the click must be seen
  };
  const other = S.a.opinion?.[sid] || {};  // the second opinion: only where it differs, the teacher decides (#168)
  const keepFirst = async i => {
    const aid = S.a.id;
    await flushSaves();
    const a = await api().keep_first_opinion(aid, sid, p.id, i);
    if (S.a?.id !== aid) return;
    S.a = a;
    while (PENDING.size) await flushSaves();
    if (S.a?.id === aid) renderAssignment();
  };
  const differs = i => (other.open?.[p.id] || []).filter(o => o.i === i).map(o => h("div", { class: "q second" }, icon("alert"), " ",
    h("b", {}, t("so_says", { s: t("chk_" + o.status) })), o.note ? ` ${maskNames(o.note, sid)}` : "", " ",
    h("button", { class: "link small", onclick: () => setStatus(i, o.status) }, t("so_take")), " · ",
    h("button", { class: "link small", onclick: () => keepFirst(i) }, t("so_keep"))));
  const row = (c, i) => h("div", { class: "chk" },
    h("div", { class: "seg" }, [["full", "✓"], ["partial", "½"], ["missing", "✗"], ["na", "–"]].map(([k, sym]) =>
      h("button", { class: (c.status === k ? "on " : "") + k, title: t("chk_" + k), onclick: () => setStatus(i, k) }, sym))),
    h("div", { class: c.status === "na" ? "muted" : "" }, h("div", {}, c.status === "na" ? h("s", {}, c.expectation) : c.expectation),
      c.quote || c.note ? h("div", { class: "q" }, c.quote ? h("i", {}, `„${c.quote}“`) : null, c.quote && c.note ? " · " : "", c.note || "") : null,
      // the AI's own weighing of a partial line (#173), as stored – it counts while the status is still the AI's
      c.status === "partial" && c.ai_status === "partial" && c.share > 0 && c.share < 1
        ? h("div", { class: "q" }, icon("sparkle"), " ", t("chk_ai_share", { v: Math.round(c.share * 100) })) : null, differs(i)));
  const card = h("div", { class: "crit" },
    h("div", { class: "ch" }, h("div", { class: "grow" }, h("b", {}, `${p.id} ${p.title || ""}`), critBadge(p),
      counted(() => partPercent(sid, p)), pointsReason(r, sid)),
      counted(() => aiPoints(sid, p)),
      ptsIn, h("span", { class: "muted small" }, `/ ${numText(p.max)} ${p.unit || "BE"}`), hint("h_points")),
    h("div", { class: "cb" },
      h("div", { class: "full" }, h("h4", { class: "lt" }, t("s_expect"), hint("h_checks")), r.checks.map(row), r.extra ? h("div", { class: "chk" }, h("span", { class: "muted" }, "+"), h("div", {}, r.extra)) : null,
        ["photo", "failed"].includes(other.none?.[p.id]) ? h("div", { class: "small muted" }, t("so_none_" + other.none[p.id])) : null),
      (() => { const com = h("textarea", { class: "act", rows: 2, oninput: e => patch({ parts: { [p.id]: { comment: e.target.value } } }) }, r.comment || "");
        return F(t("as_comment"), "h_comment", h("div", {}, com, bankBar(com, v => patch({ parts: { [p.id]: { comment: v } } }))), "full"); })()));
  return card;
}
// ================================================================ PHOTOS: quick scan, all photos, document view
const QUAL = { lowres: "ph_q_lowres", dark: "ph_q_dark", bright: "ph_q_bright", blurry: "ph_q_blurry" };
function qualBadge(q, dup) {
  if (dup) return h("span", { class: "qb warn", title: t("ph_dup_tip") }, "⧉ " + t("ph_dup"));
  if (!q) return null;
  return q.ok ? h("span", { class: "qb ok" }, "✓ " + t("ph_q_ok"))
    : h("span", { class: "qb warn", title: q.issues.map(i => t(QUAL[i])).join(", ") }, "⚠ " + q.issues.map(i => t(QUAL[i])).join(" · "));
}
function photoThumb(ref) {
  const img = h("img", { alt: "", loading: "lazy" });
  const key = JSON.stringify(ref);
  if (S.thumbs.has(key)) img.src = S.thumbs.get(key);
  else api().photo_thumb(ref, 360).then(src => { S.thumbs.set(key, src); img.src = src; });
  return img;
}
async function quickAddPaths(paths) {
  const r = await api().quick_add(paths);
  [...S.thumbs.keys()].forEach(k => { if (k.includes('"inbox"')) S.thumbs.delete(k); });
  if (r.failed?.length) tell("ph_add_failed", { files: r.failed.join(", ") }, 12000);
  if (r.issues) note("ph_added_issues", { n: r.issues });
  if (r.duplicates) note("ph_added_dups", { n: r.duplicates });
  if (!r.failed?.length) toast(t("ph_added", { n: r.added }) + (r.issues ? " " + t("ph_added_issues", { n: r.issues }) : "") + (r.duplicates ? " " + t("ph_added_dups", { n: r.duplicates }) : ""), 5000);
  if (S.view.type !== "inbox") go({ type: "inbox" }); else renderView();
  renderSidebar();
}
async function quickAdd() { const p = await api().pick_files(); if (p.length) quickAddPaths(p); }
async function quickFolder() { const p = await api().pick_folder(); if (p.length) quickAddPaths(p); }

async function inboxView() {
  const items = await api().inbox_list();
  S.inboxCount = items.length;
  S.inSel = new Set([...(S.inSel || [])].filter(id => items.some(i => i.id === id)));
  const sel = S.inSel;
  const refs = items.map(i => ({ kind: "inbox", id: i.id }));
  const ids = () => sel.size ? [...sel] : items.map(i => i.id);
  const n = () => sel.size || items.length;
  // nothing selected: all photos except those whose text the teacher typed or corrected – the core leaves them alone (#234)
  const toRead = sel.size || items.filter(i => i.read_by !== "teacher").length;
  const bar = items.length ? h("div", { class: "row toolbar" },
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: sel.size && sel.size === items.length, onchange: e => { e.target.checked ? items.forEach(i => sel.add(i.id)) : sel.clear(); renderView(); } }), t("ph_select_all")),
    h("span", { class: "small muted" }, sel.size ? t("ph_selected", { n: sel.size }) : t("ph_none_selected")),
    h("div", { class: "spacer" }),
    btn(t("ph_read", { n: toRead }), { cls: "sm", icon: "sparkle", disabled: !toRead, title: toRead < n() ? t("ph_read_tip") : null,
      on: () => api().read_inbox(sel.size ? ids() : null) }),
    btn(t("ph_enhance_n", { n: n() }), { cls: "sm", icon: "wand", title: t("ph_enhance_all_tip"), on: async () => { for (const id of ids()) await afterSaves().doc_enhance({ kind: "inbox", id }, true, true); S.thumbs.clear(); toast(t("ph_enhanced_n", { n: ids().length })); renderView(); } }),
    btn(t("ph_attach", { n: n() }), { cls: "sm", icon: "folder", on: () => attachDialog(ids()) }),
    btn(t("ph_print", { n: n() }), { cls: "sm", icon: "printer", on: needPrivate(() => afterSaves().print_photos(ids().map(id => ({ kind: "inbox", id })), "both")) }),
    h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { if (await ask(t("ph_delete_confirm", { n: n() }), true)) { await api().delete_inbox(ids()); sel.clear(); renderView(); renderSidebar(); } } }, icon("trash"))) : null;
  const card = (it, i) => h("div", { class: "phcard" + (sel.has(it.id) ? " sel" : "") },
    h("label", { class: "phsel", onclick: e => e.stopPropagation() }, h("input", { type: "checkbox", checked: sel.has(it.id), onchange: e => { e.target.checked ? sel.add(it.id) : sel.delete(it.id); renderView(); } })),
    h("div", { class: "phimg", onclick: () => openDoc(refs, i) }, photoThumb(refs[i]), it.use_enhanced !== false && it.enhanced ? h("span", { class: "phflag" }, icon("wand")) : null),
    h("div", { class: "phmeta" },
      h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:nowrap" }, it.who ? ptag(it.who.name) : h("span", { class: "muted small" }, it.text ? t("ph_no_name") : t("ph_unread")),
        it.who ? h("span", { class: "small muted ctag", title: classLabel({ name: it.who.class, subject: it.who.subject }) }, cdot({ color: it.who.color, id: it.who.class_id })) : null),
      h("div", { class: "row", style: "gap:var(--sp-2)" }, qualBadge(it.quality, it.duplicate),
        it.text ? h("span", { class: "qb" }, "≡ " + t("ph_read_done")) : null,
        (it.ink?.length || it.text_ink?.length || it.note) ? h("span", { class: "qb" }, "✎") : null),
      h("div", { class: "small muted ell", title: it.original }, `${fmtDate(it.added)} · ${it.original}`)));
  return h("div", { class: "page wide", style: "max-width:1400px" },
    h("div", { class: "head" }, h("div", {}, h("div", { class: "crumb" }, t("nav_photos")), h("h1", { class: "lt" }, t("ph_quick"), hint("h_quick"))),
      h("div", { class: "row" }, btn(t("btn_files"), { cls: "primary", icon: "image", on: quickAdd }), btn(t("btn_folder"), { icon: "folder", on: quickFolder }))),
    h("div", { class: "drop" + (items.length ? " compact" : ""), "data-drop": "photos", style: "margin-bottom:var(--sp-4)" }, icon("scan", "ico big"),
      h("div", { style: items.length ? "flex:1" : "" }, h("h3", {}, t("ph_drop")), h("div", { class: "small muted ex" }, t("ph_drop_sub")))),
    bar, items.length ? h("div", { class: "phgrid" }, items.map(card)) : null);
}

async function photosView() {
  const rows = await api().all_photos();
  const f = S.phFilter = S.phFilter || { q: "", cls: "", year: "", subject: "", status: "" };
  const opts = (key, label) => [...new Set(rows.map(r => key(r)).filter(Boolean))].sort().map(v => h("option", { value: v, selected: f[label] === v }, v));
  const subjName = id => nm(S.ref.subjects.find(x => x.id === id)?.name) || id;
  const shown = rows.filter(r => (!f.cls || r.class === f.cls) && (!f.year || r.year === f.year) && (!f.subject || r.subject === f.subject)
    && (!f.status || (f.status === "inbox" ? r.where === "inbox" : f.status === "unread" ? !r.read : f.status === "read" ? r.read && !r.checked : f.status === "checked" ? r.checked : f.status === "annotated" ? r.annotated : f.status === "issues" ? (r.quality && !r.quality.ok) || r.duplicate : true))
    && (!f.q || [r.original, r.class, r.assignment, r.year, r.who?.name].join(" ").toLowerCase().includes(f.q.toLowerCase())));
  const refs = shown.map(r => r.ref);
  const sel = S.phSel = S.phSel || new Set();
  const key = r => JSON.stringify(r.ref);
  const set = (k, v) => { f[k] = v; renderView(); };
  const sel_ = h("select", { onchange: e => set("cls", e.target.value) }, h("option", { value: "" }, t("ph_f_class")), opts(r => r.class, "cls"));
  const year = h("select", { onchange: e => set("year", e.target.value) }, h("option", { value: "" }, t("ph_f_year")), opts(r => r.year, "year"));
  const subj = h("select", { onchange: e => set("subject", e.target.value) }, h("option", { value: "" }, t("ph_f_subject")),
    [...new Set(rows.map(r => r.subject).filter(Boolean))].map(v => h("option", { value: v, selected: f.subject === v }, subjName(v))));
  const status = h("select", { onchange: e => set("status", e.target.value) }, ["", "inbox", "unread", "read", "checked", "annotated", "issues"].map(v => h("option", { value: v, selected: f.status === v }, t("ph_s_" + (v || "all")))));
  const q = h("input", { type: "search", placeholder: t("s_search"), value: f.q, style: "max-width:240px" });
  q.addEventListener("change", () => set("q", q.value));
  const selRefs = () => shown.filter(r => sel.has(key(r))).map(r => r.ref);
  return h("div", { class: "page wide", style: "max-width:1400px" },
    h("div", { class: "head" }, h("div", {}, h("div", { class: "crumb" }, t("nav_photos")), h("h1", { class: "lt" }, t("ph_all"), hint("h_all_photos"))),
      h("div", { class: "row" }, h("span", { class: "small muted" }, t("ph_count", { n: shown.length, m: rows.length })))),
    h("div", { class: "row toolbar" }, q, sel_, year, subj, status, h("div", { class: "spacer" }),
      sel.size ? btn(t("ph_print", { n: sel.size }), { cls: "sm", icon: "printer", on: needPrivate(() => afterSaves().print_photos(selRefs(), "both")) }) : null),
    shown.length ? h("div", { class: "tablewrap" }, h("table", { class: "t phtable" },
      h("thead", {}, h("tr", {}, h("th", {}, h("input", { type: "checkbox", checked: shown.length && shown.every(r => sel.has(key(r))), onchange: e => { shown.forEach(r => e.target.checked ? sel.add(key(r)) : sel.delete(key(r))); renderView(); } })),
        h("th", {}, ""), h("th", {}, t("col_pupil")), h("th", {}, t("ph_c_class")), h("th", {}, t("f_year")), h("th", {}, t("f_subject")), h("th", {}, t("ph_c_assignment")), h("th", {}, t("a_date")), h("th", {}, t("ph_c_status")), h("th", {}, t("ph_c_quality")))),
      h("tbody", {}, shown.map((r, i) => h("tr", { class: "click", onclick: e => { if (e.target.type !== "checkbox") openDoc(refs, i); } },
        h("td", {}, h("input", { type: "checkbox", checked: sel.has(key(r)), onchange: e => { e.target.checked ? sel.add(key(r)) : sel.delete(key(r)); } })),
        h("td", { class: "phmini" }, photoThumb(r.ref)),
        h("td", {}, r.who ? ptag(r.who.name) : h("span", { class: "muted small" }, "–")),
        h("td", {}, r.class ? h("span", { class: "ctag small" }, cdot({ color: r.color, id: r.class_id }), classLabel({ name: r.class, subject: r.subject })) : h("span", { class: "qb" }, t("ph_s_inbox"))),
        h("td", { class: "small" }, r.year || (r.who?.year ?? "")), h("td", { class: "small" }, subjName(r.subject || r.who?.subject || "")),
        h("td", { class: "small" }, r.assignment || "–"), h("td", { class: "small muted" }, fmtDate(r.assignment_date || r.added || "")),
        h("td", {}, h("div", { class: "row", style: "gap:var(--sp-1)" }, r.read ? h("span", { class: "qb", title: t("ph_read_done") }, "≡") : h("span", { class: "qb muted" }, "○"),
          r.checked ? h("span", { class: "qb ok", title: t("s_checked") }, "✓") : null, r.annotated ? h("span", { class: "qb", title: t("ph_annotated") }, "✎") : null)),
        h("td", {}, qualBadge(r.quality, r.duplicate) || h("span", { class: "muted small" }, "–"))))))) : h("div", { class: "empty" }, icon("image"), h("p", { class: "muted" }, t("ph_empty"))));
}

async function attachDialog(ids) {
  const cls = h("select", {}, S.classes.map(c => h("option", { value: c.id }, classLabel(c))));
  const asg = h("select", {});
  const fill = () => { const c = S.classes.find(x => x.id === cls.value); asg.replaceChildren(...(c?.assignments || []).map(a => h("option", { value: a.id }, a.title))); };
  // preselect the class most photos were guessed for
  const items = (await api().inbox_list()).filter(i => ids.includes(i.id));
  const guess = items.map(i => i.who?.class_id).filter(Boolean);
  if (guess.length) cls.value = guess.sort((a, b) => guess.filter(x => x === b).length - guess.filter(x => x === a).length)[0];
  cls.onchange = fill; fill();
  modal(() => [h("h2", {}, t("ph_attach_title", { n: ids.length })), h("p", { class: "small muted ex" }, t("ph_attach_lead")),
    h("div", { class: "grid2" }, F(t("cp_class"), null, cls), F(t("ph_c_assignment"), null, asg)),
    h("div", { class: "row end", style: "margin-top:var(--sp-4)" }, btn(t("cancel"), { on: closeModal }),
      btn(t("ph_attach_do"), { cls: "primary", icon: "folder", on: async () => {
        if (!asg.value) return toast(t("ph_attach_noasg"));
        const n = await api().attach_photos(ids, asg.value); closeModal(); S.inSel?.clear(); S.classes = await api().list_classes();
        toast(t("ph_attached", { n })); S.tab[asg.value] = "subs"; go({ type: "assignment", id: asg.value });
      } }))]);
}

// ---------- document view: original | both | transcript, pen on both levels, zoom, print
function openDoc(refs, i) {
  // draft: the text being edited; drawn: the layer of each stroke made here, for undo
  S.doc = { refs, i, layer: S.docLayer || "both", zoom: "page", edit: false, draft: null, drawn: [], data: null };
  let f = $("#focus");
  if (!f) { f = h("div", { id: "focus", class: "focus" }); document.body.append(f); }
  docLoad();
}
// changed text is saved only with "Speichern": leaving it asks first
async function docLeave() { return S.doc?.draft == null || await ask(t("ph_text_unsaved"), true, t("ph_text_drop")); }
async function closeDoc() {
  if (!await docLeave()) return;
  $("#focus")?.remove(); S.doc = null;
  await triedSaves();
  if (["inbox", "photos"].includes(S.view.type)) renderView();
}
async function docGo(i) {
  const D = S.doc;
  if (i < 0 || i >= D.refs.length || !await docLeave() || S.doc !== D) return;
  Object.assign(D, { i, edit: false, draft: null, drawn: [] });
  docLoad();
}
async function docLoad() {  // the same photo again (turned, improved): text being edited stays
  const D = S.doc, i = D.i, data = await afterSaves().doc_get(D.refs[i]);
  if (S.doc !== D || D.i !== i) return;  // the teacher is at another photo by now
  D.data = data;
  docRender();
}
function inkLayer(cv, arr, onSave, onDraw) {
  const r = cv.parentElement.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
  const ctx = cv.getContext("2d");
  const draw = () => {
    ctx.clearRect(0, 0, cv.width, cv.height);
    for (const s of arr) {
      const st = INK[s.tool] || INK.pen;
      ctx.globalAlpha = st.alpha; ctx.strokeStyle = st.color; ctx.lineCap = "round"; ctx.lineJoin = "round";
      for (let i = 1; i < s.pts.length; i++) {
        const [x0, y0] = s.pts[i - 1], [x, y, p] = s.pts[i];
        ctx.lineWidth = st.w * dpr * (s.tool === "pen" ? (0.5 + (p ?? .5)) : 1) * (cv.width / 900);
        ctx.beginPath(); ctx.moveTo(x0 * cv.width, y0 * cv.height); ctx.lineTo(x * cv.width, y * cv.height); ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
  };
  draw();
  const later = debouncePatch(p => onSave(p.arr), 500), save = () => later({ arr });
  let cur = null;
  const pt = e => { const b = cv.getBoundingClientRect(); return [(e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height, e.pressure || .5]; };
  cv.onpointerdown = e => { if (!CV.tool) return; cv.setPointerCapture(e.pointerId); if (CV.tool === "eraser") return erase(pt(e)); cur = { tool: CV.tool, pts: [pt(e)] }; arr.push(cur); onDraw(); };
  cv.onpointermove = e => { if (!CV.tool || !(e.buttons & 1)) return; if (CV.tool === "eraser") return erase(pt(e)); if (cur) { cur.pts.push(pt(e)); draw(); } };
  cv.onpointerup = () => { if (cur) { cur.pts = cur.pts.map(([x, y, p]) => [+x.toFixed(4), +y.toFixed(4), +p.toFixed(2)]); save(); } cur = null; };
  const erase = ([x, y]) => { const n = arr.length; for (let i = arr.length - 1; i >= 0; i--) if (arr[i].pts.some(([a, b]) => Math.hypot(a - x, (b - y) * cv.height / cv.width) < .015)) arr.splice(i, 1); if (arr.length !== n) { draw(); save(); } };
  return { undo: () => { arr.pop(); draw(); save(); } };
}
function docRender() {
  const D = S.doc, d = D.data;
  if (!d) return;
  const ref = D.refs[D.i];
  const inbox = ref.kind === "inbox";
  const go = k => docGo(D.i + k);
  const layers = [["original", "ph_l_original"], ["both", "ph_l_both"], ["text", "ph_l_text"]];
  // one undo takes back one stroke: the last one drawn here, else the last one on the photo, then on the text
  const undoFns = {}, inkOf = { ink: d.ink, text_ink: d.text_ink };
  const undo = () => {
    const k = [...D.drawn.slice().reverse(), "ink", "text_ink"].find(k => undoFns[k] && inkOf[k].length);
    if (!k) return;
    const at = D.drawn.lastIndexOf(k);
    if (at >= 0) D.drawn.splice(at, 1);
    undoFns[k]();
  };
  const pane = (src, ink, key, aspect) => {
    const img = h("img", { alt: "", draggable: "false", src });
    const cv = h("canvas", { class: "ink" + (CV.tool ? " drawing" : "") });
    const sheet = h("div", { class: "dsheet" }, img, cv);
    const box = h("div", { class: "dpane" }, sheet);
    const fit = () => {
      const W = box.clientWidth - 24, H = box.clientHeight - 24;
      const ar = img.naturalWidth && img.naturalHeight ? img.naturalWidth / img.naturalHeight : aspect;
      let w = D.zoom === "page" ? Math.min(W, H * ar) : D.zoom === "width" ? W : Math.round(Math.min(W, H * ar) * D.zoom);
      sheet.style.width = Math.max(120, Math.round(w)) + "px";
      requestAnimationFrame(() => { undoFns[key] = inkLayer(cv, ink, arr => api().doc_save(ref, { [key]: arr }), () => D.drawn.push(key)).undo; });
    };
    img.onload = fit;
    new ResizeObserver(() => img.complete && fit()).observe(box);
    return box;
  };
  const textPane = () => {
    if (D.edit) {
      const ta = h("textarea", { class: "doctext", spellcheck: "false", oninput: () => { D.draft = ta.value; } }, D.draft ?? d.text ?? "");
      const close = () => { D.edit = false; D.draft = null; };
      return h("div", { class: "dpane edit" }, h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" }, h("b", {}, t("ph_edit_text")),
        h("div", { class: "row" }, btn(t("cancel"), { cls: "sm", on: () => { close(); docRender(); } }),
          btn(t("save"), { cls: "sm primary", icon: "check", on: async () => { const r = await afterSaves().doc_save(ref, { text: ta.value }); r.whole_text_kept ? tell("ph_whole_text_kept", {}, 12000) : toast(t("s_saved")); close(); docLoad(); } }))),
        d.text_ink?.length ? h("div", { class: "note", style: "margin-bottom:var(--sp-2)" }, icon("info"), t("ph_text_ink_warn")) : null, ta);
    }
    if (!d.sheet) return h("div", { class: "dpane empty" }, icon("file"), h("p", { class: "muted" }, t("ph_no_text")),
      inbox ? btn(t("ph_read", { n: 1 }), { cls: "primary", icon: "sparkle", on: () => api().read_inbox([ref.id]) }) : null);
    return pane(d.sheet, d.text_ink, "text_ink", 1240 / 1754);
  };
  const tools = h("div", { class: "seg tools" }, [["none", "pointer", "tool_none"], ["pen", "edit", "tool_pen"], ["marker", "marker", "tool_marker"], ["eraser", "eraser", "tool_eraser"]]
    .map(([k, ic, lab]) => h("button", { class: (CV.tool || "none") === k ? "on" : "", title: t(lab), onclick: () => { CV.tool = k === "none" ? null : k; docRender(); } }, icon(ic))));
  const copyText = async () => {
    try { await navigator.clipboard.writeText(d.text); } catch (e) { const ta = h("textarea", {}, d.text); document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
    toast(t("ph_copied"));
  };
  // Laid out like Word: title bar · command bar with named groups · page in the middle · notes on the right
  const group = (label, ...items) => h("div", { class: "rgroup" }, h("div", { class: "ritems" }, ...items), h("div", { class: "rlabel" }, label));
  const titlebar = h("div", { class: "doctitle" },
    h("button", { class: "btn iconbtn", title: t("close") + " (Esc)", onclick: closeDoc }, icon("left")),
    d.who ? ptag(d.who.name, { big: true }) : h("span", { class: "muted" }, t("ph_no_name")),
    d.who?.class ? h("span", { class: "ctag small" }, cdot({ color: d.who.color, id: d.who.class_id }), classLabel({ name: d.who.class, subject: d.who.subject })) : null,
    qualBadge(d.quality),
    h("div", { class: "spacer" }),
    h("div", { class: "row", style: "gap:var(--sp-2)" },
      h("button", { class: "btn iconbtn", disabled: D.i <= 0, title: t("doc_prev") + " (←)", onclick: () => go(-1) }, icon("left")),
      h("span", { class: "small muted" }, `${D.i + 1} / ${D.refs.length}`),
      h("button", { class: "btn iconbtn", disabled: D.i >= D.refs.length - 1, title: t("doc_next") + " (→)", onclick: () => go(1) }, icon("right"))),
    btn(t("ph_print_view"), { cls: "sm primary", icon: "printer", on: needPrivate(() => afterSaves().print_photos([ref], D.layer === "text" ? "text" : D.layer === "original" ? "original" : "both")) }));
  const enhance = d.enhanced
    ? h("div", { class: "seg" }, h("button", { class: d.use_enhanced ? "" : "on", onclick: async () => { await afterSaves().doc_use_enhanced(ref, false); S.thumbs.clear(); docLoad(); } }, t("ph_orig")),
        h("button", { class: d.use_enhanced ? "on" : "", onclick: async () => { await afterSaves().doc_use_enhanced(ref, true); S.thumbs.clear(); docLoad(); } }, icon("wand"), t("ph_improved")))
    : h("div", { class: "row", style: "gap:var(--sp-2)" },
        btn(t("ph_enhance"), { cls: "sm", icon: "wand", on: async () => {
          const o = S.enhOpts || {};
          const r = await afterSaves().doc_enhance(ref, o.straighten !== false, o.crop !== false); S.thumbs.clear();
          toast(r.kept_geometry ? t("ph_enhanced_marks") : r.straightened ? t("ph_enhanced_angle", { a: r.angle }) : t("ph_enhanced")); docLoad();
        } }),
        menu(t("ph_enhance_opts"), [
          { label: t("ph_opt_crop"), checked: S.enhOpts?.crop !== false, on: () => { S.enhOpts = { ...(S.enhOpts || {}), crop: S.enhOpts?.crop === false }; docRender(); } },
          { label: t("ph_opt_straight"), checked: S.enhOpts?.straighten !== false, on: () => { S.enhOpts = { ...(S.enhOpts || {}), straighten: S.enhOpts?.straighten === false }; docRender(); } },
        ], { iconOnly: true }));
  const ribbon = h("div", { class: "ribbon" },
    group(t("rb_view"),
      h("div", { class: "seg" }, layers.map(([k, lab]) => h("button", { class: D.layer === k ? "on" : "", title: `${t(lab)} (${layers.findIndex(x => x[0] === k) + 1})`, onclick: () => { D.layer = S.docLayer = k; docRender(); } }, t(lab)))),
      h("div", { class: "seg" }, h("button", { title: t("doc_zoom_out"), onclick: () => { D.zoom = Math.max(.5, (typeof D.zoom === "number" ? D.zoom : 1) - .25); docRender(); } }, "−"),
        h("button", { class: D.zoom === "page" ? "on" : "", onclick: () => { D.zoom = "page"; docRender(); } }, t("ph_z_page")),
        h("button", { class: D.zoom === "width" ? "on" : "", onclick: () => { D.zoom = "width"; docRender(); } }, t("ph_z_width")),
        h("button", { title: t("doc_zoom_in"), onclick: () => { D.zoom = Math.min(4, (typeof D.zoom === "number" ? D.zoom : 1) + .25); docRender(); } }, "+"))),
    group(t("rb_draw"), tools, h("button", { class: "btn iconbtn", title: `${t("tool_undo")} (${modKey()}+Z)`, onclick: () => undo() }, icon("undo")), hint("h_doc")),
    group(t("rb_image"), rotateSeg(async deg => { await afterSaves().doc_rotate(ref, deg); S.thumbs.clear(); docLoad(); }), enhance, hint("h_enhance")),
    group(t("rb_text"),
      d.text ? btn(t("ph_copy"), { cls: "sm", icon: "copy", on: copyText }) : null,
      d.text ? btn(t("ph_word"), { cls: "sm", icon: "file", on: needPrivate(async () => { const f = await afterSaves().doc_word(ref); toast(t("ph_word_done")); api().open_path(f); }) }) : null,
      btn(t("ph_edit_text"), { cls: "sm", icon: "edit", on: needPrivate(() => { D.edit = true; if (D.layer === "original") D.layer = "both"; docRender(); }) })),
    inbox ? group(t("rb_file"), btn(t("ph_attach", { n: 1 }), { cls: "sm", icon: "folder", on: () => attachDialog([ref.id]) })) : null);
  // notes on the right, like the comments pane in Word
  const note = h("textarea", { rows: 6, placeholder: t("ph_note_ph") }, d.note || "");
  const saveNote = debouncePatch(p => api().doc_save(ref, p), 600);
  note.addEventListener("input", () => { d.note = note.value; saveNote({ note: note.value }); });
  const issues = d.quality?.issues || [];
  const side = h("aside", { class: "docside" },
    h("div", { class: "row", style: "gap:var(--sp-2)" }, icon("edit"), h("b", {}, t("doc_notes")), hint("h_note")), note,
    issues.length ? h("div", { class: "stack", style: "gap:var(--sp-2);margin-top:var(--sp-3)" }, h("b", { class: "small" }, t("doc_quality")),
      issues.map(k => h("div", { class: "note small" }, icon("alert"), h("div", {}, h("b", {}, t(QUAL[k])), " – ", t("q_fix_" + k))))) : null);  // problem + way out
  const body = h("div", { class: "docgrid l-" + D.layer },
    D.layer !== "text" ? pane(d.image, d.ink, "ink", 0.75) : null,
    D.layer !== "original" ? textPane() : null);
  const wrap = h("div", { class: "checkview docview" }, titlebar, ribbon, h("div", { class: "docmain" }, body, side));
  wrap.tabIndex = -1;
  wrap.addEventListener("keydown", e => {
    if (["INPUT", "TEXTAREA"].includes(e.target.tagName)) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); return; }
    if (e.key === "ArrowRight") go(1); if (e.key === "ArrowLeft") go(-1);
    if (e.key === "1") { D.layer = "original"; docRender(); } if (e.key === "2") { D.layer = "both"; docRender(); } if (e.key === "3") { D.layer = "text"; docRender(); }
  });
  $("#focus").replaceChildren(wrap);
  wrap.focus();
}

// ===== What PenPal has learned: readable rules the teacher controls =====
const AREA_ORDER = ["reading", "errors", "marking", "feedback"];
async function learnedView() {
  const st = await api().learning_state();
  const subjects = Object.fromEntries(S.ref.subjects.map(x => [x.id, nm(x.name)]));
  const ruleCard = r => {
    const ta = h("textarea", { rows: 2, style: "font-size:14px" }, r.text);
    // when the field is left; a click elsewhere that draws the page again waits for it
    const saveRule = debouncePatch(async p => { await api().save_rule({ id: r.id, ...p }); toast(t("s_saved"), 900); updateLearnBadge(); }, 0);
    ta.addEventListener("change", () => saveRule({ text: ta.value }));
    if (r.new) api().rule_seen(r.id);
    const refines = r.suggested && r.refines && st.rules.find(x => x.id === r.refines);  // new wording for a rule in use
    if (r.suggested) return h("div", { class: "rule suggested" },
      h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" },
        h("div", { class: "row small muted", style: "gap:var(--sp-2)" }, h("span", { class: "badge solid" }, t("ln_suggested")),
          h("span", { class: "badge" }, r.subject ? subjects[r.subject] || r.subject : t("ln_all_subjects")), t("ln_by_penpal", { d: r.created, n: r.evidence || 0 })),
        h("div", { class: "row", style: "gap:var(--sp-2)" },
          btn(t("ln_accept"), { cls: "sm primary", icon: "check", on: async () => { await api().save_rule({ id: r.id, text: ta.value, active: true, accept: true }); renderView(); } }),
          btn(t("ln_reject"), { cls: "sm ghost", icon: "x", on: async () => { await api().delete_rule(r.id); renderView(); } }))),
      refines ? h("div", { class: "small", style: "margin-bottom:var(--sp-2)" }, h("b", {}, t(refines.active === false ? "ln_refines_paused" : "ln_refines")), " ", refines.text) : null,
      ta,
      (r.examples || []).length ? h("details", { class: "small", style: "margin-top:var(--sp-2)" }, h("summary", { class: "muted" }, t("ln_examples")),
        r.examples.map(x => h("div", { class: "muted", style: "padding:var(--sp-1) 0" }, x.expectation ? `„${x.expectation}“: ` : "", `${t("ln_ai")} ${x.ai ?? "–"} → ${t("ln_teacher")} ${x.teacher ?? "–"}`))) : null);
    // refined by PenPal: marked in its own colour until the teacher has looked – with the earlier wording
    const refined = r.refined ? h("div", { class: "refined-note small" },
      h("details", {}, h("summary", {}, t("ln_before_show")), h("s", { class: "muted" }, r.before || "–")),
      h("div", { class: "row", style: "gap:var(--sp-2)" },
        btn(t("ln_ack"), { cls: "sm", icon: "check", on: async () => { await api().save_rule({ id: r.id, ack_refined: true }); renderView(); } }),
        r.before ? btn(t("ln_revert"), { cls: "sm ghost", icon: "undo", on: async () => { await api().save_rule({ id: r.id, text: r.before }); renderView(); } }) : null)) : null;
    return h("div", { class: "rule" + (r.active === false ? " paused" : "") + (r.refined ? " refined" : "") },
      h("div", { class: "row between", style: "margin-bottom:var(--sp-2)" },
        h("div", { class: "row small muted", style: "gap:var(--sp-2)" },
          r.new ? h("span", { class: "badge solid" }, t("ln_new")) : null,
          r.refined ? h("span", { class: "badge refined" }, t("ln_refined", { d: fmtDate(r.refined) })) : null,
          h("span", { class: "badge" }, r.subject ? subjects[r.subject] || r.subject : t("ln_all_subjects")),
          r.by === "Lehrkraft" ? t("ln_by_you", { d: r.updated || r.created }) : t("ln_by_penpal", { d: r.created, n: r.evidence || 0 })),
        h("div", { class: "row", style: "gap:var(--sp-2)" },
          h("label", { class: "check small" }, h("input", { type: "checkbox", checked: r.active !== false, onchange: async e => { await api().save_rule({ id: r.id, active: e.target.checked }); renderView(); } }), t("ln_active")),
          h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { if (await ask(t("ln_confirm_delete"), true)) { await api().delete_rule(r.id); renderView(); } } }, icon("trash")))),
      ta, refined,
      (r.examples || []).length ? h("details", { class: "small", style: "margin-top:var(--sp-2)" }, h("summary", { class: "muted" }, t("ln_examples")),
        r.examples.map(x => h("div", { class: "muted", style: "padding:var(--sp-1) 0" }, x.expectation ? `„${x.expectation}“: ` : "", `${t("ln_ai")} ${x.ai ?? "–"} → ${t("ln_teacher")} ${x.teacher ?? "–"}`))) : null);
  };
  const d = S.ruleDraft ||= { text: "", area: AREA_ORDER[0], subject: "" };  // the new rule being written stays when the page is drawn again
  const area = h("select", { onchange: e => { d.area = e.target.value; } }, AREA_ORDER.map(a => h("option", { value: a, selected: a === d.area }, t("ln_area_" + a))));
  const subj = h("select", { onchange: e => { d.subject = e.target.value; } }, h("option", { value: "" }, t("ln_all_subjects")),
    S.ref.subjects.map(x => h("option", { value: x.id, selected: x.id === d.subject }, nm(x.name))));
  const text = h("textarea", { rows: 2, placeholder: t("ln_add_ph"), oninput: e => { d.text = e.target.value; } }, d.text);
  const logRows = st.log.map(l => h("tr", {}, h("td", { class: "small muted" }, l.at), h("td", { class: "small" }, t("ln_act_" + l.action)),
    h("td", { class: "small" }, l.before ? h("span", {}, h("s", { class: "muted" }, l.before), " → ", l.text) : l.text || ""), h("td", { class: "small muted" }, l.by === "Lehrkraft" ? t("ln_you") : "PenPal")));
  return h("div", { class: "page" },
    h("div", { class: "head" }, h("div", {}, h("div", { class: "crumb" }, t("ln_crumb")), h("h1", { class: "lt" }, t("ln_title"), hint("h_learn"))),
      h("div", { class: "row" }, btn(t("ln_learn_now", { n: st.pending }), { cls: "primary", icon: "brain", disabled: !st.pending, on: () => api().learn_now() }))),
    explain("learned_lead", () => h("div", { class: "note accent" }, icon("info"), h("div", {}, t("ln_lead")))),
    h("div", { class: "small muted", style: "margin-top:var(--sp-2)" }, t("ln_stats", { o: st.observations, p: st.pending, e: st.every })),
    h("div", { class: "row", style: "margin-top:var(--sp-3)" }, h("label", { class: "check" }, h("input", { type: "checkbox", checked: st.auto,
      onchange: async e => { await api().set_setting("auto_rules", e.target.checked); renderView(); } }), t("ln_auto")), hint("h_auto_rules")),
    st.rules.some(r => r.suggested) ? h("div", { style: "margin-top:var(--sp-5)" }, h("h3", {}, t("ln_suggestions")), st.rules.filter(r => r.suggested).map(ruleCard)) : null,
    st.rules.length ? AREA_ORDER.map(a => {
      const rs = st.rules.filter(r => r.area === a && !r.suggested);
      return rs.length ? h("div", { style: "margin-top:var(--sp-5)" }, h("h3", {}, t("ln_area_" + a)), rs.map(ruleCard)) : null;
    }) : h("div", { class: "empty" }, icon("brain"), h("p", { class: "muted" }, t("ln_none"))),
    h("div", { class: "card", style: "margin-top:var(--sp-4)" }, h("h3", { class: "lt" }, t("ln_add"), hint("h_rule_add")),
      h("div", { class: "grid2" }, F(t("ln_area"), null, area), F(t("f_subject"), null, subj)), h("div", { style: "height:8px" }), text,
      h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("ln_add_do"), { cls: "primary", icon: "plus", on: once(async () => {
        if (!text.value.trim()) return;
        await api().save_rule({ text: text.value, area: area.value, subject: subj.value });
        S.ruleDraft = null; renderView();
      }) }))),
    h("details", { class: "card", style: "margin-top:var(--sp-4)" }, h("summary", { style: "cursor:pointer" }, h("b", {}, t("ln_log", { n: st.log.length }))),
      st.log.length ? h("table", { class: "t", style: "margin-top:var(--sp-3)" }, h("tbody", {}, logRows)) : h("p", { class: "muted" }, "–")),
    h("div", { class: "row", style: "margin-top:var(--sp-4)" }, btn(t("ln_forget"), { cls: "ghost danger", icon: "trash", on: async () => {
      if (await ask(t("ln_forget_confirm"), true)) { await api().forget_observations(); renderView(); }
    } }), hint("h_forget")));
}

// Comment bank ("Textbausteine"): reuse your own wording with one click
function bankBar(ta, onChange) {
  const subject = S.a?.class?.subject || "";
  return h("div", { class: "bank" },
    h("button", { class: "link small", onclick: e => { e.preventDefault(); bankPicker(ta, onChange); } }, "＋ " + t("bank_insert")),
    h("button", { class: "link small", onclick: async e => {
      e.preventDefault();
      const sel = ta.value.substring(ta.selectionStart, ta.selectionEnd).trim() || ta.value.trim();
      if (!sel) return toast(t("bank_empty"));
      await api().add_comment(sel, subject); toast(t("bank_saved"));
    } }, "☆ " + t("bank_save")), hint("h_bank"));
}
async function bankPicker(ta, onChange) {
  let bank = await api().comments();
  const subject = S.a?.class?.subject || "";
  const q = h("input", { type: "search", placeholder: t("s_search") });
  const list = h("div", { class: "checklist", style: "max-height:50vh" });
  const fill = () => {
    const f = q.value.toLowerCase();
    const rows = bank.filter(b => !f || b.text.toLowerCase().includes(f))
      .sort((x, y) => ((y.subject === subject) - (x.subject === subject)) || (y.uses || 0) - (x.uses || 0));
    list.replaceChildren(...(rows.length ? rows.map(b => h("div", { class: "row", style: "padding:var(--sp-2) var(--sp-3);border-bottom:1px solid var(--line);flex-wrap:nowrap;align-items:flex-start" },
      h("button", { class: "bankitem", onclick: () => {
        ta.value = (ta.value.trim() ? ta.value.trim() + " " : "") + b.text; onChange(ta.value); api().use_comment(b.id); closeModal(); ta.focus();
      } }, b.text),
      h("button", { class: "btn iconbtn", title: t("delete"), onclick: async () => { bank = await api().delete_comment(b.id); fill(); } }, icon("trash"))))
      : [h("p", { class: "muted small", style: "padding:var(--sp-3)" }, t("bank_none"))]));
  };
  q.oninput = fill; fill();
  modal(() => [h("h2", {}, t("bank_title")), h("p", { class: "small muted ex" }, t("bank_lead")), q, h("div", { style: "height:8px" }), list]);
}
function finalBar() {
  const a = S.a, sid = S.sel[a.id], sub = a.submissions[sid], r = a.results[sid];
  const scale = a.scale;
  // the final grade can be set by hand on every kind of scale: grade steps and verbal levels as a list,
  // number scales (decimal grades, percent, 0–10) as a number; empty = the calculated grade
  const setOverride = async v => {
    rememberStep("assess", sid);
    S.a = await afterSaves().update_assessment(a.id, sid, { final_override: v === "" || v == null ? null : String(v) });
    renderAssignment(!$("#finalbar")?.contains(document.activeElement));  // typing elsewhere by now: only the numbers
  };
  const labels = scaleLabels(scale), own = sub.final_override ? r?.shown?.label ?? sub.final_override : null;  // as the scale writes it
  const override = labels.length ? h("select", { class: "act", style: "width:auto", onchange: e => setOverride(e.target.value) },
      h("option", { value: "" }, t("as_auto")), labels.map(l => h("option", { value: l, selected: own === l }, numText(l))))
    : scale.kind === "numeric" ? h("input", { type: "number", class: "num wide act", min: scale.min, max: scale.max,
        step: scale.step || 1 / Math.pow(10, scale.decimals || 0), value: gradeNumber(own), placeholder: t("as_final_auto"),  // short: it fits (#138) "aria-label": t("as_override"),
        onchange: e => { const v = e.target.value; if (v === "") return setOverride(null);
          setOverride(v); } })  // the core brings it onto the class's scale (#30, ADR 0015)
    : null;
  // everything that changes the assessment as a whole – visible here, not in "More" (#177, DESIGN.md 8)
  const aiBlocks = (a.sheet_layout || []).some(f => f.on && SHEET_AI_BLOCKS.includes(f.id));
  const actions = h("div", { class: "row cbactions" },
    btn(t("as_again"), { cls: "sm act", icon: "sparkle", on: () => runAssess([sid]) }),
    btn(t("ra_menu"), { cls: "sm act", icon: "refresh", disabled: !Object.values(a.submissions).some(x => x.transcript), on: reassessAllDialog }),
    btn(t("as_consistency"), { cls: "sm act", icon: "scale", on: () => afterSaves().check_consistency(a.id) }),
    S.state?.settings?.opinion_model ? btn(t("so_ask"), { cls: "sm act", icon: "users", on: async () => { if (!await afterSaves().second_opinion(a.id)) toast(t("so_nothing"), 5000); } }) : null,
    // without a block the AI writes, the sheet has nothing to write: the teacher is told where to add one
    btn(t("fb_write_now"), { cls: "sm act", icon: "edit", on: () => aiBlocks ? afterSaves().write_feedback_blocks(a.id) : toast(t("fb_no_ai_blocks"), 7000) }));
  return h("div", { class: "finalbar", id: "finalbar" },
    h("div", { class: "cbhead" }, icon("edit"), h("b", {}, t("cb_title")), hint("h_changebar")),
    h("div", { class: "row cbrow" },
      h("div", {}, h("div", { class: "small muted" }, t("as_final") + " · " + (sub.final_override ? t("cb_by_teacher") : t("as_final_auto"))),
        h("div", { class: "bigrade" + (withheld(sid) ? " muted" : "") }, shownGrade(sid, { long: true }) || "–"),
        h("div", { class: "small" }, shownGrade(sid, { sheet: true }) || ""),  // the overview: points, percent, grade
        r?.deduction ? h("div", { class: "small muted" }, t("as_after_deduction", { b: r.deduction.before, d: r.deduction.points })) : null),
      override ? h("label", { class: "row small" }, t("as_override"), hint("h_override"), override) : null,
      criteriaProfile(a, r, true),
      h("div", { class: "spacer" }),
      sub.confirmed
        ? btn(t("as_unconfirm"), { on: async () => { rememberStep("assess", sid); S.a = await afterSaves().update_assessment(a.id, sid, { confirmed: false }); renderAssignment(); } })
        : h("span", { class: "small muted" }, t("as_confirm_below"))),  // confirming = the step bar's button
    languageCounts(a.template) && handwritten(a, [sid]) ? spellingNote(oldLanguage(sub)) : null,
    actions);
}
// How much the AI thinks before it assesses: the teacher's choice, each with the time it takes (#217) – for the works
// not yet assessed, else for the whole class anew. A model that cannot think has no choice.
function thinkingChoice(a) {
  const th = a.assess_thinking, withText = Object.keys(a.assess_secs || {});
  if (!th || !withText.length) return null;
  const open = withText.filter(id => !a.submissions[id]?.assessment), ids = open.length ? open : withText;
  const time = k => fmtDur(ids.reduce((sum, id) => sum + (th.secs[k][id]?.[open.length ? "keep" : "new"] || 0), 0));
  return thinkingCard(th, time, t(open.length ? "th_for_open" : "th_for_all", { n: ids.length }),
    async () => { S.a = await freshAssignment(a.id); renderAssignment(); });
}
// time(choice) → words; about = which works the times are for; changed() draws the place again
function thinkingCard(th, time, about, changed) {
  return h("div", { class: "card soft", style: "margin-bottom:var(--sp-3)" },
    h("div", { class: "row", style: "gap:var(--sp-3)" },
      h("span", { class: "lt" }, h("b", {}, t("th_title")), hint("h_thinking")),
      h("div", { class: "seg think", role: "radiogroup", "aria-label": t("th_title") }, Object.keys(th.secs).map(k =>
        h("button", { class: th.level === k ? "on" : "", role: "radio", "aria-checked": String(th.level === k), onclick: async () => {
          if (th.level === k) return;
          await flushSaves();
          S.state.settings = await api().set_setting("assess_thinking", k);
          await changed();
        } }, t("th_" + k), h("small", {}, t("th_about", { t: time(k) })))))),
    h("div", { class: "small muted", style: "margin-top:var(--sp-1)" }, t("th_sub_" + th.level), " ", about, " ", t(th.measured ? "th_measured" : "th_rough")));
}
// How long assessing the pupils not yet assessed takes, roughly (#165): seconds per work from the core
function assessEstimate(a, ids) {
  const secs = assessSecs(a, ids);
  return secs >= 60 ? " " + t("sb_assess_est", { t: fmtDur(secs) }) : "";
}
// how long assessing these works takes: the teacher's changes kept ("keep") or everything new ("new") – from the core
const assessSecs = (a, ids, how = "keep") => ids.reduce((sum, id) => sum + (a.assess_secs?.[id]?.[how] || 0), 0);
// "Confirm & next" – used by the step bar while a pupil's assessment is open
async function confirmCurrent() {
  if (!onScreen()) return;
  const aid = S.a.id, sid = S.sel[aid];
  await flushSaves();  // a change still being saved belongs to what is confirmed
  const a = S.a;
  if (a.id !== aid) return;
  const missing = a.results[sid]?.missing || [];  // tasks not assessed yet (none once the teacher set the grade)
  if (missing.length && !await ask(t("gr_confirm_provisional", { parts: missing.join(", ") }))) return;
  rememberStep("assess", sid);
  S.a = await api().update_assessment(a.id, sid, { confirmed: true });
  if (S.a.id !== a.id) return;
  const studs = a.class.students.filter(s => S.a.submissions[s.id]?.transcript);
  const nxt = studs.find(s => s.id !== sid && S.a.submissions[s.id]?.assessment && !S.a.submissions[s.id]?.confirmed);
  if (nxt && S.sel[a.id] === sid) S.sel[a.id] = nxt.id;
  renderAssignment();
}

// ---------------------------------------------------------------- tab 5: export
// Statistics of the class for this assignment: the average large in the middle, then one frame each for the
// grade distribution, the tasks, the assessment criteria, expectations often missed and language.
// Confirmed vs. proposal = filled vs. hatched (not two colours – readable with colour-blindness and in print).
function overviewCard() {
  const aid = S.a.id, known = S.ov?.aid === aid ? S.ov : null;
  const box = h("div", { class: "ovwrap", style: "margin-bottom:var(--sp-4)" },
    known ? overviewParts(known.o) : h("div", { class: "card row" }, h("span", { class: "spin" }), t("ov_loading")));
  api().overview(aid).then(o => {
    const key = JSON.stringify(o);
    if (known?.key === key) return;  // nothing new: the page stays as it is (no flicker, open tables stay open)
    S.ov = { aid, key, o };
    if (box.isConnected) { const place = placeOf(box); box.replaceChildren(...overviewParts(o)); restorePlace(box, place, true); }
  });
  return box;
}
function overviewParts(o) {
  const frame = (titleKey, hintKey, ...body) => h("div", { class: "card ovframe" }, h("h3", { class: "lt" }, t(titleKey), hintKey ? hint(hintKey) : null), ...body);
  // grade suggestion off: withheld grades are not counted, only named (ADR 0015, #73)
  // the steps of an assessment (#93): what the AI has assessed, what the teacher has confirmed – counted by the core.
  // Grades held back (grade suggestion off) are not in the figures: a dot on the teacher's step says so (ADR 0015)
  const wait = o.without_grade ? (o.without_grade === 1 ? t("ov_step_wait_one") : t("ov_step_wait", { n: o.without_grade })) : "";
  const teacherTip = t("ov_step_teacher_tip") + (wait ? "\n" + wait : "");
  const steps = h("span", { class: "ovsteps" },
    h("span", { title: t("ov_step_ai_tip") }, t("ov_step_ai", { n: o.steps.ai })),
    h("span", { class: wait ? "wait" : "", title: teacherTip, "aria-label": t("ov_step_teacher", { n: o.steps.teacher }) + (wait ? ". " + wait : "") },
      t("ov_step_teacher", { n: o.steps.teacher })));
  if (!o.n && !o.steps.ai && !o.steps.teacher) return [frame("ov_title", "h_overview", h("p", { class: "muted", style: "margin:0" }, o.no_grade_text || t("ov_none")))];
  // 1 · the average – the headline
  const avg = o.average_text || "–";  // written by the core (ADR 0015)
  const facts = [
    o.median_text ? t("ov_median", { v: o.median_text }) : null,
    o.best ? t("ov_best", { v: o.best_text }) : null, o.weakest ? t("ov_weakest", { v: o.weakest_text }) : null,
    t("ov_passed", { n: o.passed, m: o.n }),
  ].filter(Boolean);
  // one line (#90): the average, the figures, then the steps – the content below gets the height
  const hero = h("div", { class: "card ovline" },
    h("span", { class: "small muted" }, t("ov_avg")), h("b", { class: "ovavg" }, avg),
    o.average_note ? h("span", { class: "small muted" }, `(${o.average_note})`) : null,  // proposals in the average (#32)
    o.percent_avg != null ? h("span", { class: "small muted" }, t("ov_pct", { p: o.percent_avg })) : null,
    h("span", { class: "ovfacts" }, facts.map(f => h("span", {}, f))), steps,
    o.figures_note ? h("span", { class: "small muted", style: "flex-basis:100%" }, o.figures_note) : null);  // (#125)
  // 2 · grade distribution (column per grade; pass line between passed and failed grades)
  const max = Math.max(1, ...o.distribution.map(([, d]) => d.confirmed + d.proposed));
  const passIdx = S.a.scale.kind === "percent" && S.a.scale.pass ? o.distribution.findIndex(([l]) => l === S.a.scale.pass) : -1;
  const dist = frame("ov_dist", "h_overview",
    h("div", { class: "dist", role: "img", "aria-label": o.distribution.map(([, d]) => `${d.text}: ${d.confirmed + d.proposed}`).join(", ") },
      o.distribution.map(([l, d], i) => h("div", { class: "dcol" + (passIdx >= 0 && i === passIdx ? " passline" : ""), title: t("ov_tip_grade", { l: d.text, c: d.confirmed, p: d.proposed }) },
        h("div", { class: "dnum" }, d.confirmed + d.proposed || ""),
        h("div", { class: "dbar" }, h("i", { class: "c", style: `height:${d.confirmed / max * 100}%` }), h("i", { class: "p", style: `height:${d.proposed / max * 100}%` })),  // confirmed on the baseline
        h("div", { class: "dlab" }, d.text)))),
    h("div", { class: "row small muted", style: "gap:var(--sp-4)" },
      h("span", {}, h("i", { class: "lg c" }), t("ov_confirmed")), h("span", {}, h("i", { class: "lg p" }), t("ov_proposed")),
      passIdx >= 0 ? h("span", {}, h("i", { class: "lg line" }), t("ov_passline")) : null,
      o.not_assessed ? h("span", {}, o.not_assessed_text) : null),  // nobody silently missing (#32)
    h("details", { class: "small" }, h("summary", { class: "muted", style: "cursor:pointer" }, t("ov_as_table")),
      h("table", { class: "t" }, h("tr", {}, h("th", {}, t("as_final")), h("th", {}, t("ov_confirmed")), h("th", {}, t("ov_proposed"))),
        o.distribution.map(([, d]) => h("tr", {}, h("td", {}, d.text), h("td", {}, d.confirmed), h("td", {}, d.proposed))))));
  // horizontal bars: one row per item, value written beside the bar
  const bars = rows => h("div", { class: "hbars" }, rows.map(r => h("div", { class: "hrow", title: r.tip || "" },
    h("span", { class: "hlab" }, r.label), h("span", { class: "htrack" }, h("i", { style: `width:${Math.max(0, Math.min(100, r.pct))}%` })), h("span", { class: "hval" }, r.value))));
  const pointsAll = o.without_grade ? h("div", { class: "small muted" }, t("ov_points_all", { n: o.points_n })) : null;  // more works than grades
  const parts = (o.part_stats || []).length ? frame("ov_parts_t", null, pointsAll, bars(o.part_stats.map(p => ({
    label: h("span", {}, h("b", {}, p.id), " ", p.title || ""), pct: p.percent, value: `${numText(p.avg_points)} / ${numText(p.max)} · ${p.percent} %`,
    tip: t("ov_tip_part", { id: p.id, a: numText(p.avg_points), m: numText(p.max), n: p.n }) })))) : null;
  const crits = (S.a.template.criteria || []).filter(c => o.criteria?.[c.id]);
  const criteria = crits.length ? frame("ov_crit_t", null, bars(crits.map(c => ({
    label: h("span", {}, h("b", {}, nm(c.code)), " ", nm(c.name)), pct: o.criteria[c.id].percent,
    value: `${o.criteria[c.id].percent} % · ${o.criteria[c.id].text}` })))) : null;
  const missed = o.weak.filter(w => w.rate > 0);  // only what was actually missed
  const weak = missed.length ? frame("ov_weak", null, bars(missed.slice(0, 8).map(w => ({
    label: h("span", {}, h("b", {}, w.part), " ", w.expectation), pct: w.rate,
    value: t("ov_weak_v", { m: w.missing, p: w.partial, n: w.n }), tip: t("ov_rate", { r: w.rate }) })))) : null;
  const L = o.language;
  const lmax = L ? Math.max(1, ...L.marks.map(([, n]) => n)) : 1;
  const lang = L ? frame("ov_lang", null,
    h("div", { class: "row", style: "gap:var(--sp-2);align-items:baseline" }, h("span", { class: "ovnum" }, numText(L.per100)), h("span", { class: "muted" }, t("ov_per100", { n: L.n }))),
    handwritten(S.a) ? spellingNote() : null,
    L.marks.length ? bars(L.marks.map(([m, n]) => ({ label: h("b", {}, m), pct: n / lmax * 100, value: String(n) }))) : null) : null;
  // grade suggestion off, nothing confirmed yet: no grade figures – the task points still count every work (#73)
  const head = o.n ? [hero, o.no_grade_text ? h("p", { class: "small muted" }, o.no_grade_text) : null].filter(Boolean) : [frame("ov_title", "h_overview", h("p", { class: "muted", style: "margin:0" }, o.no_grade_text || t("ov_none")), steps)];
  return [...head, h("div", { class: "ovgrid" }, o.n ? dist : null, parts, criteria, lang, weak)];
}
function exportTab() {
  const what = S.exportWhat = S.exportWhat || { classpdf: true, feedback: true, marked: true, overview: true };
  const opt = (k, ic) => h("label", { class: "card row", style: "cursor:pointer;align-items:flex-start;gap:var(--sp-3)" },
    h("input", { type: "checkbox", checked: what[k], onchange: e => (what[k] = e.target.checked), style: "margin-top:var(--sp-1);accent-color:var(--text)" }),
    icon(ic), h("div", {}, h("b", {}, t("ex_" + k)), h("div", { class: "small muted" }, t("ex_" + k + "_sub"))));
  return h("div", {}, overviewCard(), h("div", { style: "max-width:640px" }, h("div", { class: "stack" },
    h("h3", { class: "lt" }, t("tab_export"), hint("h_export")),
    opt("classpdf", "printer"), opt("feedback", "file"), opt("pdf", "download"), opt("marked", "edit"), opt("overview", "memory"),
    h("div", { class: "note" }, icon("info"), t("ex_note")),
    // grade suggestion off and not yet confirmed: these sheets carry the points only (ADR 0015)
    ((n) => n ? h("div", { class: "note" }, icon("info"), t(n === 1 ? "ex_withheld_one" : "ex_withheld", { n })) : null)(
      Object.values(S.a.results || {}).filter(r => r?.withheld).length),
    isPublic() ? h("div", { class: "note" }, icon("lock"), t("pv_export_locked")) : null,
    // the one "Output" button is the main button of the action bar below (no second one here)
    S.lastExport ? h("div", { class: "row" }, btn(t("ex_open"), { icon: "folder", on: () => api().open_path(S.lastExport) })) : null)));
}

// ================================================================ about / privacy / settings
async function showAbout() {
  const model = S.state.model_info, about = await api().about_parts();  // the parts and their licences: penpal/licences.py
  const row = (a, b, more) => h("tr", {}, h("td", {}, a, more ? h("div", { class: "small muted" }, more) : null), h("td", {}, b));
  const part = p => row(p.name, p.licence, [p.use[S.lang] || p.use.en, p.by ? " · " + p.by : null, p.url ? " · " : null,
    p.url ? h("a", { href: "#", onclick: e => { e.preventDefault(); api().open_url(p.url); } }, p.url.replace("https://", "")) : null]);
  const table = rows => h("table", { class: "lic" }, h("tbody", {}, rows));
  modal(() => [
    h("h2", {}, t("about_title")),
    h("p", { html: t("a_built", { author: S.state.author }) }),
    h("p", { class: "muted" }, t("a_why")),
    h("h3", {}, t("a_oss_t")), h("p", { html: t("a_oss") }),
    h("h3", {}, t("a_parts")),
    table([row(t("a_c_penpal"), "EUPL-1.2"), row(t("a_c_engine", { engine: ENGINE_NAMES[S.state.settings.engine] || "Ollama" }), S.state.settings.engine === "magnitude" ? "Apache-2.0" : "MIT"),
      model ? row(t("a_c_model", { name: model.name }), model.license) : null,
      ...[...new Set(["read", "read_fix"].map(j => S.state.jobs?.[j]).filter(m => m && m.key && m.key !== model?.key))].map(m => row(t("a_c_read_model", { name: m.name }), m.license)),
      S.state.os === "mac" ? row(t("a_c_vision"), "Apple") : null, S.state.os === "windows" ? row(t("a_c_winocr"), "Microsoft") : null,
      S.state.print_ocr === "tesseract" ? row(t("a_c_tesseract"), "Apache-2.0") : null,
      ...about.parts.filter(p => !p.turbo).map(part)]),
    h("h3", {}, t("a_parts_turbo")), table(about.parts.filter(p => p.turbo).map(part)),
    h("p", { class: "small muted" }, t(about.texts.penpal ? "a_texts" : "a_texts_none")),
    h("div", { class: "row" }, ["penpal", "turbo"].filter(k => about.texts[k]).map(k => btn(t("a_texts_" + k), { icon: "file", on: () => api().open_path(about.texts[k]) }))),
    h("div", { class: "row" }, btn(t("a_privacy_btn"), { icon: "shield", on: showPrivacy }), btn(t("a_offline_btn"), { icon: "wifioff", on: offlineCheck })),
    h("p", { class: "small muted", id: "offlineRes", style: "margin-top:var(--sp-3)" }),
    h("p", { class: "small muted" }, t("a_version", { v: S.state.version })),
  ]);
}
async function offlineCheck() {
  const r = await api().internet_check();
  $("#offlineRes").textContent = !r.engine_local ? t("off_engine_down") : r.online ? t("off_online") : t("off_offline");
}
function showPrivacy() {
  modal(() => [
    h("h2", {}, t("pv_title")),
    h("h3", {}, t("pv_what_t")), h("p", { html: t("pv_what") }),
    h("h3", {}, t("pv_net_t")), h("p", {}, t("pv_net")),
    h("h3", {}, t("pv_gdpr_t")), h("p", {}, t("pv_gdpr")),
    h("h3", {}, t("pv_ai_t")), h("p", {}, t("pv_ai")),
    h("h3", {}, t("pv_school_t")), h("ul", {}, ["pv_s1", "pv_s2", "pv_s3", "pv_s4"].map(k => h("li", {}, t(k)))),
    h("p", { class: "small muted" }, t("pv_legal")),
  ]);
}
// Handschrift-Turbo – the optional add-on (Kraken): reads handwriting on the processor and gets more accurate with
// every checked piece of work. One card for the settings and the setup; off unless its folder is chosen.
// How PenPal reads – the same choices in the setup and in the settings (everything can be switched)
function readingCard(st, rerender) {
  const set = (k, v) => async () => { S.state.settings = await api().set_setting(k, v); rerender(); };
  const on = (k, dflt = true) => (st.settings[k] ?? dflt) !== false;
  const sw = (k, lab, hk, dflt = true, indent = 0) => h("label", { class: "check", style: indent ? `margin-left:calc(${indent} * var(--sp-5))` : null },
    h("input", { type: "checkbox", checked: on(k, dflt), onchange: e => set(k, e.target.checked)() }), t(lab), hint(hk));
  const apple = st.apple_reader;
  return h("div", { class: "card soft" },
    h("div", { class: "row cardhead", style: "gap:var(--sp-2)" }, icon("scan"), h("b", {}, t("rd_title")), hint("h_rd")),
    h("div", { class: "stack", style: "margin-top:var(--sp-2);gap:var(--sp-2)" },
      apple ? [sw("apple_reader", "set_apple", "h_apple"),
        on("apple_reader") ? sw("ai_recheck", "set_recheck", "h_recheck", true, 1) : null,
        on("apple_reader") && on("ai_recheck") ? h("label", { class: "check", style: "margin-left:calc(2 * var(--sp-5))" },
          h("input", { type: "checkbox", checked: (st.settings.recheck_scope || "uncertain") === "uncertain",
            onchange: e => set("recheck_scope", e.target.checked ? "uncertain" : "all")() }), t("set_recheck_scope"), hint("h_recheck_scope")) : null] : null,
      sw("name_strip", "set_name_strip", "h_name_strip"),
      // printed text (worksheets, schemes, curricula, class lists): the computer's own recognition – which one it has
      st.print_ocr ? sw("print_ocr", "set_print_ocr", "h_print_ocr") : null,
      h("div", { class: "small muted", style: "margin-left:calc(var(--sp-5))" },
        st.print_ocr ? t("po_engine", { e: t("po_" + st.print_ocr) }) : t("po_none")),
      sw("queue_small_first", "jq_small_first", "h_jq_small_first")));
}

async function turboCard(rerender) {
  const tb = await api().turbo_state();
  const pick = async () => {
    const d = await api().pick_dir();
    if (!d) return;
    const r = await api().turbo_install(d);
    if (r.ok) toast(t("tb_ready"), 3000); else tell(r.key);
    rerender();
  };
  const head = h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:wrap" },
    h("div", { class: "row cardhead", style: "gap:var(--sp-2)" }, icon("bolt"), h("b", {}, t("tb_name")), h("span", { class: "badge" }, t("tb_badge")), hint("h_turbo")),
    tb.installed ? toggle(t("tb_use"), null, tb.use !== false, async on => { S.state.settings = await api().set_setting("turbo_use", on); rerender(); }) : null);
  const status = !tb.installed ? t("tb_missing")
    : tb.training ? t("tb_training")
    : tb.accuracy ? t("tb_trained", { n: tb.trained_lines, acc: Math.round(tb.accuracy * 100) })
    : t("tb_untrained", { every: tb.every, n: tb.lines });
  return h("div", { class: "card soft turbo" }, head,
    h("p", { class: "small", style: "margin:var(--sp-2) 0" }, t("tb_sub")),
    h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:wrap" }, h("span", { class: "small muted" }, status),
      tb.installed ? btn(t("tb_train"), { cls: "sm", icon: "refresh", disabled: tb.training || tb.lines < 50, on: async () => { await api().turbo_train_now(); rerender(); } })
        : btn(t("tb_pick"), { cls: "sm", icon: "folder", on: pick })),
    tb.installed && tb.apple ? h("p", { class: "small muted", style: "margin-top:var(--sp-2)" }, t("tb_mac")) : null,
    readerScores(tb),
    tb.installed ? engineChoice(tb, rerender) : null,
    tb.installed ? gpuPack(tb, rerender) : null);
}
// Which reader reads better – measured on the pages the teacher confirmed. The better one checks the weaker one;
// the readers learn only from confirmed lines.
function readerScores(tb) {
  const sc = tb.scores || {}, names = { ai: t("rs_ai"), turbo: t("tb_name"), apple: t("rs_apple"), party: t("rs_party") };
  const rows = Object.entries(sc).sort((a, b) => b[1].accuracy - a[1].accuracy);
  if (!rows.length) return h("p", { class: "small muted", style: "margin-top:var(--sp-2)" }, t("rs_none", { n: tb.min_pages }));
  const ready = ([, v]) => v.pages >= tb.min_pages;
  const fast = rows.find(([k, v]) => (k === "turbo" || k === "apple") && ready([k, v]));
  const ai = sc.ai && sc.ai.pages >= tb.min_pages ? sc.ai : null;
  const verdict = !fast || !ai ? t("rs_wait", { n: tb.min_pages })
    : fast[1].accuracy > ai.accuracy + 0.005 ? t("rs_fast_checks", { r: names[fast[0]] })
    : t("rs_ai_checks", { r: names[fast[0]] });
  return h("div", { class: "small", style: "margin-top:var(--sp-2)" },
    h("div", { style: "font-weight:600" }, t("rs_title")),
    h("ul", { class: "muted", style: "margin:var(--sp-1) 0" }, rows.map(([k, v]) => h("li", {},
      t("rs_row", { r: names[k] || k, acc: Math.round(v.accuracy * 1000) / 10, n: v.pages }) + (ready([k, v]) ? "" : " " + t("rs_few"))))),
    h("div", { class: "muted" }, verdict));
}
// Grafikkarten-Lernpaket: party reads along ('Maybe overlooked?') and learns on the graphics card – or, without it,
// one line on what it would bring and where it comes from
function gpuPack(tb, rerender) {
  if (!tb.gpu) return h("p", { class: "small muted", style: "margin-top:var(--sp-3)" }, icon("info"), " ", t("gp_missing"), hint("h_gpupack"));
  if (!tb.can_learn) return h("div", { style: "margin-top:var(--sp-3)" },
    h("div", { class: "lt small", style: "font-weight:600" }, t("gp_name", { g: tb.gpu.name }), hint("h_gpupack")),
    h("div", { class: "small muted" }, icon("info"), " ", t("gp_small", { g: tb.gpu.vram_gb })));
  const status = tb.party_learning ? t("gp_learning")
    : tb.party_accuracy ? t("gp_learned", { n: tb.party_trained_lines, acc: Math.round(tb.party_accuracy * 100) })
    : t("gp_unlearned", { every: tb.party_every, n: tb.lines });
  return h("div", { style: "margin-top:var(--sp-3)" },
    h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:wrap" },
      h("div", { class: "lt small", style: "font-weight:600" }, t("gp_name", { g: tb.gpu.name }), hint("h_gpupack")),
      toggle(t("gp_learn"), null, tb.party_learn !== false, async on => { S.state.settings = await api().set_setting("party_learn", on); rerender(); })),
    !tb.party ? h("div", { class: "small muted" }, icon("info"), " ", t("tb_e_party_missing")) : null,
    h("div", { class: "row between", style: "gap:var(--sp-2);flex-wrap:wrap;margin-top:var(--sp-1)" }, h("span", { class: "small muted" }, status),
      btn(t("gp_learn_now"), { cls: "sm", icon: "refresh", disabled: !tb.second || tb.party_learning || tb.lines < 50,
        on: async () => { await api().party_learn_now(); rerender(); } })));
}
// how the Turbo reads – two ways, each with what it is good and not good at (party only if its model is installed)
function engineChoice(tb, rerender) {
  const cur = tb.party && tb.engine === "party" ? "party" : "fast";
  const opt = (k, off) => h("label", { class: "engine" + (cur === k ? " on" : "") + (off ? " off" : "") },
    h("input", { type: "radio", name: "tbEngine", checked: cur === k, disabled: off,
      onchange: async () => { S.state.settings = await api().set_setting("turbo_engine", k); rerender(); } }),
    h("div", {}, h("b", {}, t("tb_e_" + k)), h("div", { class: "small muted" }, t("tb_e_" + k + "_sub")),
      off ? h("div", { class: "small muted", style: "margin-top:var(--sp-1)" }, icon("info"), " ", t("tb_e_party_missing")) : null));
  return h("div", { style: "margin-top:var(--sp-3)" },
    h("div", { class: "lt small", style: "font-weight:600;margin-bottom:var(--sp-1)" }, t("tb_engine"), hint("h_tb_engine")),
    h("div", { class: "stack", style: "gap:var(--sp-2)" }, opt("fast", false), opt("party", !tb.party)));
}

// the settings file was damaged, gone or not readable (#240): said once, and kept under the bell
function settingsNote(st) {
  if (!st.settings_problem) return;
  tell(st.settings_problem.key, { file: st.settings_problem.file }, 20000);
  api().settings_problem_shown();
}
async function showSettings() {
  const st = await api().get_state();
  S.state = st;
  settingsNote(st);
  const seg = h("div", { class: "seg" }, THEMES.map(th => h("button", { class: (st.settings.theme || "system") === th ? "on" : "", onclick: async () => { await setTheme(th); showSettings(); } }, t("th_" + th))));
  const groups = {};
  for (const s of S.ref.scales) (groups[s.group] = groups[s.group] || []).push(s);
  const turbo = await turboCard(showSettings);  // Handschrift-Turbo (optional add-on)
  modal(() => [
    h("h2", {}, t("set_title")),
    h("div", { class: "stack" },
      h("div", { class: "row between" }, h("div", {}, h("h3", {}, t("set_model")),
          h("div", { class: "muted small" }, t("set_model_assess", { m: st.model_info ? `${st.model_info.name} · ${st.model_info.license}` : st.settings.model || "–" })),
          ...["read", "read_fix"].map(j => h("div", { class: "muted small" }, t("set_model_" + j, { m: st.jobs?.[j] && st.jobs[j].name !== st.jobs?.assess?.name ? st.jobs[j].name : t("mo_read_same_short") })))),
        btn(t("set_change_model"), { on: () => { closeModal(); modelDialog(); } })),
      st.settings.engine === "strata" ? strataAccelerator(showSettings) : null,
      h("hr", { class: "hr" }),
      h("div", { class: "row between" }, h("h3", {}, t("set_theme")), seg),
      h("div", { class: "row between" }, h("h3", { class: "lt" }, t("set_zoom"), hint("h_zoom")),
        h("div", { class: "seg" }, ZOOMS.map(z => h("button", { class: +(st.settings.ui_zoom || 100) === z ? "on" : "", onclick: async () => { await setZoom(z); showSettings(); } }, `${z} %`)))),
      h("div", { class: "row between" }, h("h3", { class: "lt" }, t("set_idle"), hint("h_idle")),
        h("div", { class: "seg" }, [5, 10, 20, 30, 60, 0].map(m => h("button", { class: +(st.settings.ai_idle_unload ?? 10) === m ? "on" : "",
          onclick: async () => { S.state.settings = await api().set_setting("ai_idle_unload", m); showSettings(); } }, m ? t("set_idle_min", { m }) : t("set_idle_never"))))),
      h("div", { class: "row between" }, h("h3", { class: "lt" }, t("set_variant"), hint("h_variant")),
        h("div", { class: "seg" }, [["auto", "va_auto"], ["penpal", "va_penpal"], ["windows", "va_windows"], ["mac", "va_mac"]].map(([k, lab]) =>
          h("button", { class: (st.settings.variant || "auto") === k ? "on" : "",
            onclick: async () => { S.state.settings = await api().set_setting("variant", k); applyTheme(); showSettings(); } }, t(lab))))),
      h("div", { class: "row between" }, h("h3", { class: "lt" }, t("set_style"), hint("h_style")),
        h("div", { class: "seg" }, [["mono", "st_mono"], ["accent", "st_accent"]].map(([k, lab]) => h("button", { class: (st.settings.style || "mono") === k ? "on" : "",
          onclick: async () => { S.state.settings = await api().set_setting("style", k); applyTheme(); showSettings(); } }, t(lab))))),
      (st.settings.style || "mono") === "accent" ? h("div", { class: "row between" }, h("span", { class: "small muted" }, t("set_accent")),
        h("div", { class: "swatches" }, ACCENTS.map(([k, col]) => h("button", { class: "swatch sq" + ((st.settings.accent || "") === col ? " on" : ""), title: t("ac_" + k),
          style: `background:${col}`, onclick: async () => { S.state.settings = await api().set_setting("accent", col); applyTheme(); showSettings(); } })))) : null,
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: st.settings.keep_mistakes !== false, onchange: e => api().set_setting("keep_mistakes", e.target.checked) }), t("set_keep"), hint("h_keep")),
      readingCard(st, showSettings),  // how PenPal reads: Apple first (Mac), AI check, names first, small jobs first
      turbo,
      h("div", { class: "row between" }, h("span", { class: "small muted" }, t("tip_count", { n: (st.settings.hidden_tips || []).length })),
        btn(t("tip_reset"), { cls: "sm", icon: "info", disabled: !(st.settings.hidden_tips || []).length, on: async () => { S.state.settings = await api().set_setting("hidden_tips", []); toast(t("tip_reset_done")); closeModal(); renderView(); } })),
      h("hr", { class: "hr" }),
      h("div", { class: "row between" }, h("div", {}, h("h3", { class: "lt" }, t("pin_title"), hint("h_pin")), h("div", { class: "small muted" }, S.priv.has_pin ? t("pin_is_set") : t("pv_no_pin"))),
        h("div", { class: "row" },
          S.priv.has_pin ? h("label", { class: "row small" }, t("pin_lock_after"), h("select", { style: "width:auto", onchange: async e => { await api().set_setting("lock_minutes", +e.target.value); refreshPrivacy(false); } },
            [5, 10, 15, 30, 60].map(m => h("option", { value: m, selected: (S.priv.minutes || 15) === m }, `${m} min`)))) : null,
          btn(S.priv.has_pin ? t("pin_change") : t("pin_set_title"), { icon: "lock", on: needPrivate(() => pinSetup(S.priv.has_pin)) }))),
      h("hr", { class: "hr" }),
      h("div", { class: "row between" }, h("div", {}, h("h3", {}, t("set_library")), h("div", { class: "small muted ex" }, t("set_library_sub")), h("code", { class: "small" }, st.library)),
        h("div", { class: "row" }, btn(t("set_open_library"), { icon: "folder", on: () => api().open_library() }),
          btn(t("set_places"), { icon: "folder", on: () => { closeModal(); placesDialog(); } }),
          btn(t("dp_restore"), { icon: "upload", on: needPrivate(restoreBackup) }))),
      h("hr", { class: "hr" }),
      encryptionBlock(),
      h("hr", { class: "hr" }),
      h("h3", {}, t("set_scales")),
      Object.entries(groups).map(([g, list]) => h("details", {}, h("summary", { style: "cursor:pointer;padding:var(--sp-2) 0" }, h("b", {}, nm(S.ref.scale_groups[g])), h("span", { class: "muted small" }, ` · ${list.length}`)),
        list.map(s => h("div", { style: "padding:var(--sp-2) 0 var(--sp-2) var(--sp-3);border-left:1px solid var(--line)" }, h("div", {}, nm(s.name)),
          h("div", { class: "small muted" }, s.kind === "percent" ? s.steps.map(([l, p]) => `${l} ${t("sc_threshold", { p })}`).join(" · ")
            : s.kind === "numeric" ? `${s.min}–${s.max}${s.step ? ` (${s.step})` : ""}${s.bands ? " · " + s.bands.map(b => `${b[0]} ≥ ${b[1]}`).join(" · ") : ""}`
            : (s.levels || []).map(l => nm(l.label)).join(" · ")),
          s.note ? h("div", { class: "small muted" }, `${t("sc_note")}: ${nm(s.note)}`) : null)))),
      h("hr", { class: "hr" }),
      h("div", { class: "row between" }, h("div", {}, h("h3", {}, t("set_redo_setup")), h("div", { class: "small muted" }, t("set_redo_sub"))),
        btn(t("set_redo_btn"), { cls: "ghost", icon: "undo", on: () => { closeModal(); startWizard("welcome", "redo"); } })),
    ),
  ], "wide");
}

// ================================================================ change model (Settings)
// The models with what we know about them and how well each fits THIS computer. The teacher chooses first and then
// takes the choice over with one button (missing models are downloaded in the background; the current ones stay in
// use until the new ones are ready).
async function modelDialog() {
  S.moSel = null;  // a choice not taken over last time is not carried along
  const box = S.modelsBox = h("div", { class: "stack" }, h("div", { class: "row" }, h("span", { class: "spin" }), t("c_scanning")));
  modal(() => [h("h2", { class: "lt" }, icon("sparkle"), t("mo_title")), box], "wide");
  const r = await api().models_overview();
  S.modelsOv = r;
  renderModelList(box);
}
function hwSummary(hw) {
  const gpu = hw.accel === "apple" ? t("hw_gpu_apple", { gb: hw.ram_gb }) : hw.accel === "gpu" ? `${hw.best_gpu?.name || ""} · ${t("mo_vram", { gb: hw.vram_gb })}` : t("mo_cpu");
  return [gpu, t("mo_ram", { gb: hw.ram_gb }), t("mo_disk", { gb: Math.round(hw.disk_free_gb || 0) })].join(" · ");
}
// ---------------------------------------------------------------- who does what: one model or several
// The same editor in Settings and in the setup: our suggestion for THIS computer is filled in, every job can be
// changed right there (a list per job), each with its reason – or, for an own choice, our test values. Memory and
// downloads are worked out as you choose.
const JOBS = ["assess", "read", "read_fix"];
function planReasons(reasons) {
  return h("ul", { class: "reasons small" }, (reasons || []).map(r => {
    const v = { ...(r.vars || {}) };
    if (v.mem != null) v.memw = memWord(r.key.endsWith("_apple") ? "apple" : r.key.endsWith("_ram") ? "cpu" : "gpu", v.mem);
    return h("li", {}, t(r.key.replace(/_(apple|ram)$/, ""), v));
  }));
}
// What our own test says about a model; the small ones for 8 GB were measured differently (#315)
const testText = m => m?.small ? t("mo_small", { r: m.small.read }) + (m.tight ? " · " + t("pl_small_tight") : "")
  : m?.our_test ? t("mo_test", { c: m.our_test.content, k: m.our_test.keep, s: m.our_test.sec }) : t("mo_untested");
function jobsEditor({ models, plan, sel, capGb, mem, accel, onChange, busy }) {
  const byKey = k => models.find(m => m.key === k);
  const usable = m => m.fit !== "no" && (m.disk_ok || m.installed);
  const reads = m => usable(m) && !m.text_only && (m.our_test?.content ?? 100) >= 50;
  const multi = sel.mode === "multi";
  const planOf = j => (j === "assess" ? plan?.assess : plan?.[j]) || null;
  const valOf = j => (j === "assess" ? sel.assess : sel[j]) || null;
  const change = (j, v) => onChange({ ...sel, [j]: v || null, ...(j === "assess" && v === sel.opinion ? { opinion: null } : {}) });
  const row = j => {
    const v = valOf(j), pv = planOf(j), isPlan = v === pv;
    // a pure reader cannot assess; a text-only model (gpt-oss) cannot see photos – it is offered for the assistant only
    const opts = models.filter(j === "assess" ? (m => usable(m) && !m.read_only && !m.text_only) : j === "chat" ? (m => usable(m) && !m.read_only)
      : j === "opinion" ? (m => usable(m) && !m.read_only && m.key !== sel.assess) : reads);
    const select = h("select", { disabled: busy, onchange: e => change(j, e.target.value) },
      j !== "assess" ? h("option", { value: "", selected: !v }, j === "opinion" ? t("so_off") : t("jb_same", { m: byKey(sel.assess)?.name || "–" })) : null,
      opts.map(m => h("option", { value: m.key, selected: m.key === v },
        `${m.name}${j === "chat" ? ` (${m.family})` : " · " + t("jb_spp", { s: m.sec_per_page })}${m.installed ? "" : " · " + t("jb_dl", { gb: m.download_gb })}${m.key === pv ? " ★" : ""}`)));
    return h("div", { class: "job" },
      h("div", { class: "job-head" }, h("b", {}, t("jb_" + j)), h("span", { class: "small muted" }, t("jb_" + j + "_when"))),
      h("div", { class: "row", style: "gap:var(--sp-2)" }, select,
        j === "opinion" ? null : isPlan ? h("span", { class: "badge" }, icon("sparkle"), " ", t("jb_suggested"))
          : h("button", { class: "link small", disabled: busy, onclick: () => change(j, pv) }, t("jb_back", { m: byKey(pv)?.name || t("pl_same_lbl") }))),
      // memory is summed up once below, for the models actually chosen
      j === "opinion" ? h("p", { class: "small muted", style: "margin:var(--sp-1) 0 0" }, t(opts.length ? "so_set" : "so_set_none"))
        : j === "chat" ? h("p", { class: "small muted", style: "margin:var(--sp-1) 0 0" }, t(v ? "jb_chat_own" : "jb_chat_same"))
        : isPlan ? planReasons((plan?.reasons?.[j] || []).filter(r => !/^pl_(together|swap)/.test(r.key))) : h("p", { class: "small muted", style: "margin:var(--sp-1) 0 0" }, v ? testText(byKey(v)) : t("jb_same_note")));
  };
  // memory: does every reader fit next to the assessing model? downloads: what is not on this computer yet
  const chosen = [...new Set([...(multi ? JOBS : ["assess"]), "chat", "opinion"].map(valOf).filter(Boolean))].map(byKey).filter(Boolean);
  const as = byKey(sel.assess);
  const swaps = multi && as && chosen.some(m => m !== as && m.key !== sel.opinion && m.need_gb + as.need_gb > capGb);
  const dlGb = chosen.filter(m => !m.installed).reduce((n, m) => n + m.download_gb, 0);
  return h("div", { class: "card soft jobs" },
    h("div", { class: "seg" }, [["single", "jb_single"], ["multi", "jb_multi"]].map(([k, lab]) =>
      h("button", { class: sel.mode === k ? "on" : "", disabled: busy, onclick: () => onChange(switchMode(sel, k, plan)) }, t(lab)))),
    h("p", { class: "small muted", style: "margin:var(--sp-2) 0 var(--sp-3)" }, t(multi ? "jb_multi_sub" : "jb_single_sub"),
      plan && plan.mode !== sel.mode ? " " + t("jb_mode_plan", { m: t("jb_" + plan.mode) }) : ""),
    (multi ? JOBS : ["assess"]).map(row),
    row("opinion"),  // the second opinion: off until the teacher chooses a model (#167)
    row("chat"),  // the assistant: in both modes, by default the assessing model
    multi ? h("div", { class: "note small" }, icon("memory"), h("span", {}, swaps ? t("jb_mem_swap", { mem: memWord(accel, mem), m: as?.name || "" })
      : t("jb_mem_ok", { mem: memWord(accel, mem) }))) : null,
    dlGb ? h("div", { class: "note small" }, icon("download"), h("span", {}, t("jb_dl_total", { gb: Math.round(dlGb * 10) / 10 }))) : null);
}
// 'Several models': the reading jobs get the suggestion for this computer where none is chosen yet – otherwise the
// switch only changed the word and the assessing model kept doing everything
function switchMode(sel, mode, plan) {
  if (mode !== "multi") return { ...sel, mode };
  const pick = j => sel[j] || (plan?.[j] && plan[j] !== sel.assess ? plan[j] : null);
  return { ...sel, mode, read: pick("read"), read_fix: pick("read_fix"), chat: sel.chat || null };
}
const selEq = (a, b) => a.mode === b.mode && a.assess === b.assess && (a.chat || null) === (b.chat || null) && (a.opinion || null) === (b.opinion || null) && (a.mode === "single" || ((a.read || null) === (b.read || null) && (a.read_fix || null) === (b.read_fix || null)));
const planSel = pl => ({ mode: pl?.mode || "single", assess: pl?.assess || null, read: pl?.read || null, read_fix: pl?.read_fix || null, chat: null });

function renderModelList(box) {
  const ov = S.modelsOv;
  const { hw, models, plan, now } = ov;
  const dl = S.modelDl;
  const cur = { mode: now.mode, assess: now.assess, read: now.read, read_fix: now.read_fix, chat: now.chat || null, opinion: now.opinion || null };
  const sel = S.moSel || cur;
  // choosing only changes the draft – nothing is saved or downloaded before 'Take over'
  const choose = next => { S.moSel = next; renderModelList(box); };
  const apply = async () => {
    const next = S.moSel;
    if (!next?.assess) return;
    const res = await api().set_models(next.mode, next.assess, next.read, next.read_fix, next.chat || null, next.opinion || null);
    if (res.switched) { S.state = await api().get_state(); S.modelsOv = await api().models_overview(); S.moSel = null; toast(t("jb_applied"), 3000); renderModelList(box); }
    else if (res.ok) { S.modelDl = { key: "jobs", pct: 0 }; renderModelList(box); }
  };
  const pending = S.moSel && !selEq(S.moSel, cur);
  const jobBadge = m => (m.jobs || []).map(j => h("span", { class: "badge" }, t("jb_" + j + "_short")));
  const card = m => {
    const n = m.notes?.[S.lang] || m.notes?.en;
    const fitTxt = !m.disk_ok && !m.installed ? t("fit_disk") : t("fit_" + m.fit);
    const fitCls = m.fit === "fast" || m.fit === "ok" ? "ok" : m.fit === "no" || (!m.disk_ok && !m.installed) ? "bad" : "warn";
    return h("div", { class: "mo" + ((m.jobs || []).length ? " cur" : "") },
      h("div", { class: "row", style: "gap:var(--sp-2)" }, h("b", {}, m.name), ...jobBadge(m), m.installed ? h("span", { class: "badge" }, t("mo_installed")) : null,
        h("span", { class: "small muted" }, `${m.family} · ${m.license}`)),
      h("div", { class: "small", style: "margin-top:var(--sp-1)" }, h("span", { class: "dot " + fitCls }), " ", h("b", {}, fitTxt),
        m.fit !== "no" ? ` · ${t("mo_here", { s: m.sec_per_page })}` : "", ` · ${t("mo_size", { gb: m.download_gb })}`),
      n ? h("div", { class: "mo-notes small" }, h("div", {}, "✓ ", n.plus), h("div", {}, "✗ ", n.minus)) : null,
      h("div", { class: "small muted" }, testText(m)));
  };
  const differs = plan?.assess && !selEq(sel, { ...planSel(plan), opinion: sel.opinion });
  box.replaceChildren(
    h("div", { class: "note" }, icon("monitor"), h("span", {}, h("b", {}, t("mo_this_pc") + " "), hwSummary(hw))),
    jobsEditor({ models, plan, sel, capGb: ov.cap_gb, mem: now.mem, accel: now.accel, onChange: choose, busy: !!dl }),
    pending && !dl ? h("div", { class: "note accent", style: "align-items:center" }, icon("info"),
      h("span", { style: "flex:1" }, t("jb_pending")),
      btn(t("jb_discard"), { cls: "sm ghost", on: () => choose(null) }),
      btn(t("jb_apply"), { cls: "sm primary", icon: "check", on: apply })) : null,
    dl ? h("div", { class: "mo-dl" }, h("div", { class: "bar" }, h("i", { style: `width:${dl.pct || 0}%` })),
      h("span", { class: "small muted" }, (dl.which ? dl.which + " · " : "") + (dl.text || t("mo_loading")) + " – " + t("jb_until")),
      btn(t("i_cancel"), { cls: "sm ghost", icon: "x", on: () => api().cancel_setup() })) : null,
    differs ? h("div", { class: "row between" }, h("span", { class: "small muted" }, t("jb_differs")),
      btn(t("jb_use_plan"), { cls: "sm", icon: "sparkle", disabled: !!dl, on: () => choose({ ...planSel(plan), opinion: sel.opinion || null }) })) : null,
    h("details", {}, h("summary", { class: "small", style: "cursor:pointer" }, t("jb_all", { n: models.length })),
      h("p", { class: "small muted" }, t("mo_how")),
      h("div", { class: "stack", style: "margin-top:var(--sp-2)" }, models.slice().sort((a, b) => (b.our_test?.content ?? -1) - (a.our_test?.content ?? -1)).map(card))));
}
// download progress while the dialog is open (the setup events of the background download)
function modelDlEvent(ev) {
  const D = S.modelDl;
  if (!D) return false;
  if (ev.progress && ev.total) { D.pct = Math.round(ev.done / ev.total * 100); D.text = `${(ev.done / 1e9).toFixed(1)} / ${(ev.total / 1e9).toFixed(1)} GB`; D.which = ev.which || D.which; }
  if (ev.step === 3 && ev.state === "active") D.text = t("mo_testing");
  if (ev.finished || ev.error || ev.cancelled) {
    S.modelDl = null;
    api().get_state().then(async s => { S.state = s; if (ev.cancelled) toast(t("i_cancelled"), 8000); else tell(ev.finished ? "wz_bg_done" : "wz_bg_error", { m: ev.model || "" }, ev.finished ? 6000 : 8000);
      const box = S.modelsBox; if (box && S.modelsOv) { S.modelsOv = await api().models_overview(); S.moSel = null; renderModelList(box); } });
    return true;
  }
  if (S.modelsBox && S.modelsOv) renderModelList(S.modelsBox);  // its own box: another dialog may be open by now
  return true;
}

// ================================================================ setup wizard
// mode "first": the very first setup. "change" (another model) and "redo" (setup again, from Settings) never
// reset anything: the current model stays active until the new one is ready, and every step can go back to PenPal.
function startWizard(step = "welcome", mode = "first") {
  S.wizard = { step, mode, hw: null, models: null, sel: null, setup: { steps: {}, info: null, prog: null, done: false, error: null }, card: 0, open: false };
  $("#sidebar").classList.add("hidden");
  renderWizard();
}
function renderWizard() {
  const W = S.wizard;
  const wrap = h("div", { class: "wizard" });
  const steps = n => h("div", { class: "progress-steps" }, [1, 2, 3, 4].map(i => h("i", { class: i <= n ? "on" : "" })));
  if (W.step === "welcome") {
    const prom = (ic, k) => h("button", { class: "promise", onclick: showPrivacy }, icon(ic), h("b", {}, t(`p_${k}_t`)), h("span", {}, t(`p_${k}_s`)));
    wrap.append(
      h("div", { class: "hero" }, h("img", { class: "herologo", src: "icons/penpal.svg", alt: "" }), h("h1", {}, t("w_title")), h("p", { class: "lead" }, t("w_lead"))),
      h("div", { class: "promises" }, prom("shield", "local"), prom("wifioff", "offline"), prom("code", "oss"), prom("key", "noacc")),
      h("div", { class: "row" }, btn(t("w_start"), { cls: "primary big", icon: "arrow", on: () => { W.step = "check"; renderWizard(); } }),
        h("span", { class: "muted small", style: "max-width:44ch" }, t("w_time"))),
      h("details", { class: "log" }, h("summary", {}, t("w_what")), h("ol", { class: "muted" }, ["w_what_1", "w_what_2", "w_what_3"].map(k => h("li", {}, t(k))))),
      h("p", { class: "small muted", style: "margin-top:48px" }, t("credit", { author: S.state.author })));
  } else if (W.step === "check") {
    wrap.append(steps(1), stepHead("monitor", 1, "c_title"), h("p", { class: "lead" }, t("c_lead")));
    if (!W.hw) {
      wrap.append(h("div", { class: "row", style: "margin-top:var(--sp-5)" }, h("span", { class: "spin" }), t("c_scanning")));
      api().detect_hardware().then(r => { takeOffer(W, r); renderWizard(); });
    } else wrap.append(hardwareCards(), h("div", { class: "row between", style: "margin-top:var(--sp-5)" },
      btn(t("back"), { cls: "ghost", on: () => { W.step = "welcome"; renderWizard(); } }),
      btn(t("next"), { cls: "primary", icon: "arrow", on: () => { W.step = "model"; renderWizard(); } })));
  } else if (W.step === "model") {
    wrap.append(steps(2), stepHead("brain", 2, "m_title"), h("p", { class: "lead" }, t("m_lead")));
    if (!W.models) {  // opened from Settings → straight to the choice
      wrap.append(h("div", { class: "row", style: "margin-top:var(--sp-5)" }, h("span", { class: "spin" }), t("c_scanning")));
      api().detect_hardware().then(r => { takeOffer(W, r); renderWizard(); });
    } else wrap.append(modelPicker());
  } else if (W.step === "places") {
    wrap.append(steps(3), stepHead("folder", 3, "pl_step_title"), h("p", { class: "lead" }, t("pl_step_lead")), placesStep());
  } else if (W.step === "install") {
    wrap.append(steps(4), stepHead("download", 4, "i_title"), h("p", { class: "lead" }, t("i_lead")), installView());
  }
  // a way back on every step – unless PenPal has never been set up (then there is nothing to go back to)
  if (W.mode !== "first" && !W.setup.done) wrap.prepend(h("div", { class: "row end", style: "margin-bottom:var(--sp-3)" },
    h("button", { class: "link", onclick: () => {
      const running = W.step === "install" && !W.setup.error;
      if (running) toast(t("wz_bg"), 6000);  // the download goes on; PenPal says when the new model is ready
      openApp();
    } }, "← " + t(W.step === "install" && !W.setup.error ? "wz_back_bg" : "wz_back"))));
  swapView($("#main"), wrap, `wizard|${W.step}`);
}
// step heading: a large symbol for what happens in this step, "Step i of 4", the title
function stepHead(ic, i, key) {
  return h("div", { class: "stephead" }, h("div", { class: "stepsym", "aria-hidden": "true" }, icon(ic, "ico")),
    h("div", {}, h("div", { class: "kicker" }, t("step_of", { i })), h("h1", {}, t(key))));
}
function hardwareCards() {
  const hw = S.wizard.hw, g = hw.best_gpu;
  const gpuText = hw.accel === "apple" ? t("hw_gpu_apple", { gb: hw.ram_gb }) : hw.accel === "gpu" ? t("hw_gpu_ded", { gb: hw.vram_gb })
    : hw.accel === "gpu-maybe" ? t("hw_gpu_maybe", { gb: hw.vram_gb }) : (hw.gpus || []).length ? t("hw_gpu_int") : t("hw_gpu_none");
  const ram = hw.ram_gb < 12 ? "hw_ram_lo" : hw.ram_gb < 24 ? "hw_ram_mid" : "hw_ram_hi";
  const card = (ic, title, val, text) => h("div", { class: "hw" }, icon(ic), h("div", {}, h("b", {}, title), h("div", { class: "v" }, val), h("p", {}, text)));
  const type = h("select", {}, [["cpu", "ov_no_gpu"], ["gpu", "ov_gpu"], ["apple", "ov_apple"]].map(([v, k]) => h("option", { value: v, selected: hw.accel === v || (v === "gpu" && hw.accel === "gpu-maybe") }, t(k))));
  const vram = h("select", {}, [0, 4, 6, 8, 10, 12, 16, 20, 24, 32, 48].map(v => h("option", { value: v, selected: Math.round(hw.vram_gb) === v }, `${v} GB`)));
  const ramSel = h("select", {}, [4, 8, 16, 24, 32, 36, 48, 64, 96, 128].map(v => h("option", { value: v, selected: Math.round(hw.ram_gb) === v }, `${v} GB`)));
  const ov = h("div", { class: "card soft hidden", style: "margin-top:var(--sp-4)" },
    h("div", { class: "grid3" }, F(t("ov_type"), "h_ov_type", type), F(t("ov_vram"), "h_ov_vram", vram), F(t("ov_ram"), "h_ov_ram", ramSel)),
    h("div", { class: "row end", style: "margin-top:var(--sp-3)" }, btn(t("ov_apply"), { cls: "primary", on: async () => {
      const r = await offerFor(S.wizard, S.wizard.mode === "first" ? null : S.wizard.engine, { accel: type.value, vram_gb: +vram.value, ram_gb: +ramSel.value, apple_silicon: type.value === "apple" });
      takeOffer(S.wizard, r); S.wizard.jobs = null; renderWizard();
    } })));
  return h("div", { style: "margin-top:var(--sp-5)" },
    h("div", { class: "grid2" },
      card("cpu", t("hw_cpu"), hw.cpu, t("hw_cpu_exp")),
      card("memory", t("hw_ram"), `${hw.ram_gb} GB`, t(ram)),
      card("gpu", t("hw_gpu"), g ? `${g.name}` : hw.accel === "apple" ? "Apple" : "–", gpuText),
      card("disk", t("hw_disk"), `${hw.disk_free_gb} GB`, hw.disk_free_gb < 12 ? t("hw_disk_low") : t("hw_disk_exp"))),
    h("button", { class: "link", style: "margin-top:var(--sp-3)", onclick: () => ov.classList.toggle("hidden") }, t("c_wrong")), ov);
}
const ENGINE_NAMES = { ollama: "Ollama", magnitude: "Magnitude", strata: "Strata" };
function takeOffer(W, r) { W.hw = r.hw; W.models = r.models; W.plan = r.plan; W.engine = r.engine; W.engines = r.engines; W.advice = r.advice || {}; W.engineNow = r.engine_now; W.modelsFolder = r.models_folder; }
// what fits is counted in the folder chosen for the models, although it is only used from the installation on (#249)
const offerFor = (W, engine, overrides = {}) => api().recommend_for(overrides, engine, "models" in (W.places || {}) ? W.places.models || "" : null);
async function chooseModelsFolder(W, path) {  // null: the default folder
  W.places = { ...W.places, models: path };
  takeOffer(W, await offerFor(W, W.engine));
}
// at the choice of the models already: with a full system disk none of them would fit, and the folder is asked for only later
function modelsFolderNote() {
  const W = S.wizard, f = W.modelsFolder;
  if (!f?.changeable || !(W.places?.models || W.models.some(m => !m.disk_ok && m.fit !== "no"))) return null;
  return h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("folder"),
    h("span", { style: "flex:1;min-width:0", title: f.path }, t("m_folder", { gb: numText(W.hw.disk_free_gb), path: shortPath(f.path) })),
    btn(t("m_folder_pick"), { cls: "sm", on: async () => {
      const p = await api().pick_dir();
      if (!p) return;
      const r = await api().check_place("models", p, 0);
      if (!r.ok) return toast(t(r.key, { free: r.free_gb, need: 0 }), 6000);
      await chooseModelsFolder(W, p); W.jobs = null; renderWizard();
    } }));
}
// Which program runs the AI – chosen before the model, because each offers its own models
function enginePicker() {
  const W = S.wizard;
  const opt = k => h("label", { class: "engine" + (W.engine === k ? " on" : "") },
    h("input", { type: "radio", name: "aiEngine", checked: W.engine === k, disabled: !!W.engineBusy, onchange: async () => {
      W.engineBusy = true;
      const r = await offerFor(W, k);
      W.engineBusy = false; takeOffer(W, r); W.jobs = null; W.placesOv = null; renderWizard(); } }),
    h("div", {}, h("b", {}, ENGINE_NAMES[k]), k === W.engineNow && W.mode !== "first" ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, t("eng_now")) : null,
      W.advice[k]?.recommended ? h("span", { class: "badge solid", style: "margin-left:var(--sp-2)" }, t("eng_recommended")) : null,
      k === "strata" ? h("span", { class: "badge", style: "margin-left:var(--sp-2)" }, t("eng_experimental")) : null,
      engineHere(k),
      h("div", { class: "small muted" }, "✓ ", t(`eng_${k}_plus`)), h("div", { class: "small muted" }, "✗ ", t(`eng_${k}_minus`))));
  return h("div", { class: "card", style: "margin-bottom:var(--sp-4)" }, h("h3", { style: "margin-top:0" }, t("eng_title")), h("p", { class: "small muted" }, t("eng_lead")),
    h("div", { class: "stack", role: "radiogroup", "aria-label": t("eng_title"), style: "gap:var(--sp-2)" }, (W.engines || ["ollama"]).map(opt)),
    W.engine === "strata" ? strataAccelerator(renderWizard) : null);
}
// What this engine can do on this computer, and why it is proposed: from our tests, estimates named as such (#308)
function engineHere(k) {
  const a = S.wizard.advice[k];
  if (!a) return null;
  const line = s => h("div", { class: "small" }, s);
  if (!a.model) return line(t("eng_here_none"));
  return [line(t("eng_here", { m: a.model, gb: numText(a.download_gb), t: fmtDur(a.sec_per_page), how: t(a.from_measured ? "eng_from_measured" : "eng_estimated") })),
    a.recommended ? line(t(`eng_why_${k}${a.spread ? "_spread" : ""}`)) : null, a.tried_here ? null : line(t("eng_untried", { e: ENGINE_NAMES[k] }))];
}
// for which computers the Handschrift-Turbo is worth it: where the AI is slow, also with a small graphics card
function turboAdvice() {
  const W = S.wizard, m = W.models.find(m => m.key === W.jobs.assess), sec = m?.sec_per_page;
  return sec ? h("p", { class: "small", style: "margin:var(--sp-2) 0 0" }, icon("info"), " ", t(m.fit === "slow" ? "tb_here_worth" : "tb_here_fast", { t: fmtDur(sec) })) : null;
}
// Strata's accelerator (DFlash2): the teacher's choice, off at first – with what it gains and what it costs
function strataAccelerator(rerender) {
  return h("div", { style: "margin-top:var(--sp-3)" },
    h("label", { class: "check" }, h("input", { type: "checkbox", checked: !!S.state.settings.strata_accelerator,
      onchange: async e => { S.state.settings = await api().set_setting("strata_accelerator", e.target.checked); rerender(); } }), h("span", {}, t("eng_fast"))),
    h("div", { class: "small muted" }, t("eng_fast_sub")));
}
function modelPicker() {
  const W = S.wizard;
  if (!W.turboLoading) {  // the add-on card is built once per visit of this step
    W.turboLoading = true;
    turboCard(() => { W.turboLoading = false; renderWizard(); }).then(c => { W.turbo = c; renderWizard(); });
  }
  const ms = W.models;
  if (!W.jobs) W.jobs = planSel(W.plan);
  if (!W.jobs.assess) W.jobs.assess = ms.find(m => m.recommended)?.key || null;
  const cap = (() => { const hw = W.hw; if (hw.accel === "apple") return Math.max(0, hw.ram_gb * (hw.ram_gb <= 36 ? .67 : .75) - 1);
    return hw.accel === "gpu" ? Math.max(0, (hw.vram_gb || 0) - 1.2) : Math.max(0, hw.ram_gb - 5); })();
  const models = ms.map(m => ({ ...m, installed: false }));
  return h("div", { style: "margin-top:var(--sp-5)" },
    enginePicker(), modelsFolderNote(),
    W.hw.accel === "cpu" && !ms.find(m => m.key === W.jobs.assess)?.small ? h("div", { class: "note", style: "margin-bottom:var(--sp-3)" }, icon("info"), t("m_cpu_note")) : null,
    W.plan?.assess ? h("h3", { style: "margin:0 0 var(--sp-2)" }, t("lv_title")) : h("div", { class: "note" }, icon("alert"), h("span", {}, t(W.advice[W.engine]?.model ? "m_none_disk" : "m_none"))),
    W.plan?.assess ? jobsEditor({ models, plan: W.plan, sel: W.jobs, capGb: cap, mem: Math.round(W.hw.accel === "gpu" ? W.hw.vram_gb : W.hw.ram_gb),
      accel: W.hw.accel, onChange: next => { W.jobs = next; renderWizard(); } }) : null,
    S.state ? readingCard(S.state, renderWizard) : null,  // how PenPal reads – everything switchable already here
    W.turbo || null,  // the optional add-on (filled in below once its state is known)
    W.turbo ? turboAdvice() : null,
    h("details", { style: "margin-top:var(--sp-3)" }, h("summary", { class: "small", style: "cursor:pointer" }, t("jb_all", { n: ms.length })),
      h("div", { class: "stack small", style: "margin-top:var(--sp-2)" }, ms.map(m => h("div", { class: "mo" + (m.fit === "no" || !m.disk_ok ? " off" : "") },
        h("div", { class: "row", style: "gap:var(--sp-2)" }, h("b", {}, m.name), h("span", { class: "muted" }, `${m.family} · ${m.license}`)),
        h("div", { class: "muted" }, `${!m.disk_ok ? t("fit_disk") : t("fit_" + m.fit)} · ${t("m_per_page", { t: fmtDur(m.sec_per_page) })} · ${t("m_download", { gb: m.download_gb })}`),
        h("div", { class: "muted" }, testText(m)))))),
    h("div", { class: "row between", style: "margin-top:var(--sp-5)" }, btn(t("back"), { cls: "ghost", on: () => { W.step = "check"; renderWizard(); } }),
      btn(t("m_install"), { cls: "primary", icon: "download", disabled: !W.jobs.assess, on: () => {
        W.step = "places"; W.placesOv = null; renderWizard(); } })));
}
// ---------------------------------------------------------------- where PenPal stores things
// The same rows in the setup (choose before anything is downloaded) and in Settings (change later – data moves along).
const PLACE_KINDS = ["library", "output", "models", "ollama", "app"];
const PLACE_ICONS = { library: "users", output: "printer", models: "brain", ollama: "gear", app: "monitor" };
// long paths shortened in the middle – the end (the folder's own name) is what matters; the full path is the tooltip
function shortPath(p, max = 56) {
  if (!p || p.length <= max) return p;
  const sep = p.includes("\\") ? "\\" : "/";
  const parts = p.split(sep);
  let head = parts.slice(0, parts[0] === "" ? 2 : 1).join(sep), tail = parts[parts.length - 1];
  for (let i = parts.length - 2; i > 1 && (head + sep + "…" + sep + parts[i] + sep + tail).length <= max; i--) tail = parts[i] + sep + tail;
  return head + sep + "…" + sep + tail;
}
function placeRows(ov, chosen, { onPick, onDefault, errors = {}, busy = false }) {
  return PLACE_KINDS.map(k => {
    const r = ov[k];
    if (!r) return null;
    const custom = k in chosen ? !!chosen[k] : r.custom;
    const path = k in chosen ? (chosen[k] || r.default) : r.path;
    const shown = k === "output" && !path ? t("pl_output_default") : path;
    const fixed = !r.changeable;
    const meta = [r.free_gb != null && k !== "app" ? t("pl_free", { gb: r.free_gb }) : null,
      r.need_gb ? t("pl_need", { gb: Math.round(r.need_gb * 10) / 10 }) : null,
      r.used_gb ? t("pl_used", { gb: r.used_gb }) : null].filter(Boolean).join(" · ");
    const short = r.need_gb && r.free_gb != null && r.free_gb < r.need_gb + 1;
    return h("div", { class: "place" + (fixed ? " fixed" : "") },
      icon(PLACE_ICONS[k] || "folder", "ico placeico"),
      h("div", { class: "place-main" },
        h("b", {}, t("pl_k_" + k)), h("span", { class: "small muted" }, t("pl_d_" + k)),
        path ? h("code", { class: "small place-path", title: shown }, shortPath(shown)) : h("span", { class: "small place-path" }, shown),
        meta ? h("span", { class: "small " + (short ? "bad" : "muted") }, meta) : null,
        fixed && r.why_fixed ? h("span", { class: "small muted" }, t("pl_fixed_" + r.why_fixed)) : k === "app" ? h("span", { class: "small muted" }, t("pl_fixed_app")) : null,
        errors[k] ? h("span", { class: "small bad" }, errors[k]) : null),
      fixed ? null : h("div", { class: "row place-btns" },  // "Change" always in the same place, "Default" before it
        custom ? btn(t("pl_default_btn"), { cls: "sm ghost", disabled: busy, on: () => onDefault(k) }) : null,
        btn(t("pl_change"), { cls: "sm", icon: "folder", disabled: busy, on: () => onPick(k) })));
  });
}
function placesStep() {
  const W = S.wizard;
  W.places = W.places || {};
  W.placeErr = W.placeErr || {};
  const j = W.jobs || {};
  const need = [...new Set([j.assess, j.chat, ...(j.mode === "multi" ? [j.read, j.read_fix] : [])].filter(Boolean))]
    .reduce((n, k) => { const m = W.models.find(x => x.key === k); return n + (m?.disk_gb || m?.download_gb || 0); }, 0);
  if (!W.placesOv) {
    api().storage_overview(need, W.engine || null).then(ov => {
      W.placesOv = ov; if (W.places.models) ov.models.free_gb = W.hw.disk_free_gb;  // chosen with the models already
      renderWizard(); });
    return h("div", { class: "row", style: "margin-top:var(--sp-5)" }, h("span", { class: "spin" }), t("c_scanning"));
  }
  const ov = W.placesOv;
  const pick = async k => {
    const p = await api().pick_dir();
    if (!p) return;
    const r = await api().check_place(k, p, k === "models" ? need : 0);
    W.placeErr[k] = r.ok ? null : t(r.key, { free: r.free_gb, need: Math.round(need) });
    if (r.ok) { W.places[k] = p; ov[k].free_gb = r.free_gb; }
    if (r.ok && k === "models") await chooseModelsFolder(W, p);
    renderWizard();
  };
  const reset = async k => { W.places[k] = null; W.placeErr[k] = null; W.placesOv = null; if (k === "models") await chooseModelsFolder(W, null); renderWizard(); };
  return h("div", { style: "margin-top:var(--sp-5)" },
    h("div", { class: "card places" }, placeRows(ov, W.places, { onPick: pick, onDefault: reset, errors: W.placeErr })),
    h("p", { class: "small muted" }, t("pl_later")),
    h("div", { class: "row between", style: "margin-top:var(--sp-5)" }, btn(t("back"), { cls: "ghost", on: () => { W.step = "model"; renderWizard(); } }),
      btn(t("m_install"), { cls: "primary", icon: "download", on: () => {
        W.step = "install"; renderWizard(); const jj = W.jobs; api().setup_models(jj.mode, jj.assess, jj.read, jj.read_fix, W.places, jj.chat || null, W.engine || null); } })));
}
// Settings: change a place later – the data moves along (in the background, shown in the activity bar)
async function placesDialog() {
  const box = h("div", { class: "stack" }, h("div", { class: "row" }, h("span", { class: "spin" }), t("c_scanning")));
  modal(() => [h("h2", { class: "lt" }, icon("folder"), t("set_places")), box], "wide");
  const ov = await api().storage_overview(0);
  const errs = {};
  const change = async (k, path) => {
    const r = ov[k];
    if (path) {
      const c = await api().check_place(k, path, k === "output" ? 0 : (r.used_gb || 0));  // room for what moves along
      if (!c.ok) { errs[k] = t(c.key, { free: c.free_gb, need: Math.round(r.used_gb || 0) }); return draw(); }
    }
    const target = path || r.default || t("pl_output_default");
    const q = k === "output" ? t("pl_q_output", { path: target }) : t("pl_q_move", { what: t("pl_k_" + k), gb: r.used_gb || 0, path: target });
    if (!await ask(q)) return;
    closeModal();
    await api().set_places({ [k]: path || null }, true);
  };
  const draw = () => box.replaceChildren(
    h("p", { class: "small muted", style: "margin:0" }, t("pl_settings_lead")),
    h("div", { class: "card places" }, placeRows(ov, {}, { onPick: async k => { const p = await api().pick_dir(); if (p) change(k, p); },
      onDefault: k => change(k, null), errors: errs })));
  draw();
}
function installView() {
  const W = S.wizard, st = W.setup, engineName = ENGINE_NAMES[W.engine] || "Ollama";
  const j = W.jobs || { mode: "single", assess: W.sel };
  const names = [...new Set((j.mode === "multi" ? [j.assess, j.read, j.read_fix, j.chat] : [j.assess, j.chat]).filter(Boolean))]
    .map(k => W.models.find(x => x.key === k)?.name).filter(Boolean);
  const step = (i, title, sub) => {
    const state = st.steps[i] || "";
    let extra = null;
    if (state === "active" && st.prog && st.prog.n === i) {
      const p = st.prog;
      const pct = p.total ? p.done / p.total * 100 : 0;
      const left = p.speed > 0 && p.total ? (p.total - p.done) / p.speed : null;
      extra = h("div", {}, h("div", { class: "bar big" + (p.total ? "" : " indet") }, h("i", { style: `width:${pct}%` })),
        h("div", { class: "barmeta" }, h("span", {}, p.total ? t("dl_of", { done: fmtBytes(p.done), total: fmtBytes(p.total) }) : t("dl_prepare")),
          h("span", {}, p.speed ? t("dl_speed", { speed: fmtBytes(p.speed) }) : ""), h("span", {}, left ? t("dl_left", { t: fmtDur(left) }) : "")),
        p.status && /verif/i.test(p.status) ? h("div", { class: "small muted" }, t("dl_verify")) : p.status === "creating" ? h("div", { class: "small muted" }, t("dl_create")) : null);
    } else if (state === "active" && i === 3) extra = h("div", { class: "row small muted" }, h("span", { class: "spin" }), t("st3_loading"));
    let doneText = null;
    if (state === "done" && i === 1) doneText = t("st1_done", { v: st.vars1?.v || "", engine: st.vars1?.engine || engineName });
    if (state === "done" && i === 3) {
      const g = st.vars3?.gpu;
      doneText = st.vars3?.other ? t("st3_other", { s: st.vars3?.s }) : g == null || g === 0 ? t("st3_cpu", { s: st.vars3?.s }) : g >= 95 ? t("st3_gpu", { s: st.vars3?.s }) : t("st3_partial", { s: st.vars3?.s, gpu: g });
    }
    return h("div", { class: "st " + state },
      h("div", { class: "stepnum" }, state === "done" ? icon("check") : i),
      h("div", { class: "stico" }, icon(["", "gear", "download", "play"][i] || "check", "ico")),
      h("div", {}, h("b", {}, title), h("div", { class: "sub" }, doneText || sub),
        state === "active" && st.info ? h("div", { class: "small", style: "margin-top:var(--sp-1)" }, t(st.info, st.infoVars || {})) : null, extra));
  };
  const cards = window.I18N[S.lang].cards;
  const c = cards[W.card % cards.length];
  const explain = h("div", { class: "explain" + (W.open ? " open" : "") },
    h("div", { class: "em" }, sym(c.e, "ico sym")), h("div", { class: "et" }, c.t), h("div", { class: "es" }, c.s), h("div", { class: "emore" }, c.m),
    h("div", { class: "enav" },
      h("button", { class: "btn iconbtn", onclick: () => { W.card = (W.card - 1 + cards.length) % cards.length; W.open = false; renderWizard(); } }, icon("left")),
      h("div", { class: "pips" }, cards.map((_, i) => h("i", { class: i === W.card % cards.length ? "on" : "" }))),
      h("button", { class: "link", onclick: () => { W.open = !W.open; renderWizard(); } }, W.open ? t("e_less") : t("e_more")),
      h("button", { class: "btn iconbtn", onclick: () => { W.card = (W.card + 1) % cards.length; W.open = false; renderWizard(); } }, icon("right"))));
  // right side while waiting: what PenPal brings (topics to open) or how it works (the explainer cards)
  const panel = W.panel || "value";
  const vals = window.I18N[S.lang].values;
  const valuePanel = h("div", { class: "card values" },
    h("p", { class: "small muted", style: "margin-top:0" }, t("v_lead")),
    vals.map((v, i) => {
      const open = W.vopen === i;
      return h("div", { class: "vitem" + (open ? " open" : "") },
        h("button", { class: "vhead", "aria-expanded": open ? "true" : "false", onclick: () => { W.vopen = open ? null : i; renderWizard(); } },
          h("span", { class: "ve", "aria-hidden": "true" }, sym(v.e, "ico sym")), h("span", { class: "vt" }, h("b", {}, v.t), h("span", { class: "small muted" }, v.s)),
          icon(open ? "up" : "down")),
        open ? h("p", { class: "vm" }, v.m) : null);
    }));
  const side = h("div", { class: "stack" },
    h("div", { class: "seg" }, [["value", "v_tab_value"], ["how", "v_tab_how"]].map(([k, lab]) =>
      h("button", { class: panel === k ? "on" : "", onclick: () => { W.panel = k; renderWizard(); } }, t(lab)))),
    panel === "value" ? valuePanel : explain);
  const steps = h("div", { class: "card" }, step(1, t("st1", { engine: engineName }), t("st1_sub")), step(2, t("st2", { name: names.join(" + ") }), t("st2_sub")), step(3, t("st3"), t("st3_sub")));
  const again = () => { st.error = null; st.cancelled = false; st.steps = {}; renderWizard(); api().setup_models(j.mode, j.assess, j.read, j.read_fix, W.places || {}, j.chat || null, W.engine || null); };
  const bottom = st.done ? h("div", { class: "row", style: "margin-top:var(--sp-4)" }, h("span", { class: "doneico" }, icon("check", "ico")), h("h2", { style: "margin:0" }, t("i_finished")), btn(t("i_go"), { cls: "primary big", icon: "arrow", on: openApp }))
    : st.cancelled ? h("div", { class: "note", style: "margin-top:var(--sp-4)" }, icon("info"), h("div", {}, h("b", {}, t("i_cancelled")), h("div", { class: "small muted" }, t("i_cancelled_sub")),
        h("div", { class: "row", style: "margin-top:var(--sp-2)" }, btn(t("i_retry"), { cls: "primary sm", on: again }),
          btn(t("i_other_model"), { cls: "sm", on: () => { st.cancelled = false; st.steps = {}; W.step = "model"; renderWizard(); } }))))
    : st.error ? h("div", { class: "note", style: "margin-top:var(--sp-4)" }, icon("alert"), h("div", {}, h("b", {}, t(st.error)), st.error === "err_linux_manual" ? h("code", {}, st.errorDetail || "curl -fsSL https://ollama.com/install.sh | sh") : null,
        h("div", { class: "row", style: "margin-top:var(--sp-2)" }, btn(t("i_retry"), { cls: "primary sm", on: again }),
          btn(t("i_other_model"), { cls: "sm", on: () => { st.error = null; st.steps = {}; W.step = "model"; renderWizard(); } }))))
    // while it runs: a way to stop it (what is downloaded stays; a later download goes on from there)
    : h("div", { class: "row", style: "margin-top:var(--sp-3)" }, btn(t("i_cancel"), { cls: "sm ghost", icon: "x", on: async () => { await api().cancel_setup(); } }),
        h("span", { class: "small muted" }, t("i_cancel_sub")));
  return h("div", { class: "grid2", style: "margin-top:var(--sp-5);align-items:start" },
    h("div", {}, steps, bottom, h("details", { class: "log" }, h("summary", {}, t("details")), h("pre", {}, (st.log || []).join("\n")))),
    side);
}
function wizardEvent(ev) {
  const W = S.wizard;
  if (!W && modelDlEvent(ev)) return;
  if (!W) {  // the teacher went back to PenPal while a model was loading
    if (ev.finished) { api().get_state().then(s => { S.state = s; tell("wz_bg_done", { m: ev.model || "" }, 8000); }); }
    else if (ev.cancelled) toast(t("i_cancelled"), 5000);
    else if (ev.error) tell("wz_bg_error", {}, 8000);
    return;
  }
  const st = W.setup;
  st.log = st.log || [];
  st.log.push(JSON.stringify(ev));
  if (st.log.length > 80) st.log.shift();
  if (ev.step) {
    st.steps[ev.step] = ev.state;
    if (ev.state === "active") { st.info = null; st.prog = null; }
    if (ev.state === "done") st["vars" + ev.step] = ev.vars;
  }
  if (ev.info) { st.info = ev.info; st.infoVars = ev.vars?.role ? { ...ev.vars, role: t("role_" + ev.vars.role) } : ev.vars?.what ? { ...ev.vars, what: t("pl_k_" + ev.vars.what) } : ev.vars; }
  if (ev.progress) st.prog = { n: ev.progress, done: ev.done, total: ev.total, speed: ev.speed, status: ev.status };
  if (ev.finished) { st.done = true; api().get_state().then(s => (S.state = s)); }
  if (ev.cancelled) { st.cancelled = true; st.info = null; st.prog = null; Object.keys(st.steps).forEach(k => { if (st.steps[k] === "active") st.steps[k] = ""; }); }
  if (ev.error) { st.error = ev.error; st.errorDetail = ev.detail || ""; Object.keys(st.steps).forEach(k => { if (st.steps[k] === "active") st.steps[k] = "fail"; }); }
  if (W.step === "install") renderWizard();
}
// rotate explainer cards slowly while installing (unless the reader opened one)
setInterval(() => { const W = S.wizard; if (W && W.step === "install" && (W.panel || "value") === "how" && !W.open && !W.setup.done) { W.card++; renderWizard(); } }, 30000);

// ================================================================ tutorial
// Tutorial mode: a spotlight on the one place where the next step happens, with a short bubble next to it.
// It follows the real state of the work (no fixed script): the teacher works as usual, everything stays
// clickable, and the bubble moves on by itself once a step is done. Off again in the menu "Explanations".
const TOUR = { key: null, raf: 0 };
// the steps in the order of the work; navigation hints (open a class …) carry no number
const TOUR_STEPS = ["class", "assignment", "tasks", "guidance", "expectations", "photos", "unsorted", "texts", "assess", "check", "export"];
const TOUR_GROUP = { to_photos: "photos", to_texts: "texts", to_assess: "assess", assess_wait: "assess", to_export: "export", guidance_assess: "guidance" };
function tourStep() {
  if (S.wizard || !S.state?.settings?.tutorial_mode || !S.view) return null;
  if ($("#modalBg")?.classList.contains("open") || $("#focus") || $("#chatPanel")?.classList.contains("open") || $("#helpWrap")?.classList.contains("open")) return null;
  const v = S.view;
  if (v.type === "home") {
    if (!S.classes.length) return { sel: "#emptyNewClass", k: "class" };
    if (!S.classes.some(c => c.assignments.length)) return { sel: "#classList .nav", k: "open_class" };
    return { sel: "#homeGo", k: "continue" };
  }
  if (v.type === "class") {
    const c = S.classes.find(x => x.id === v.id);
    if (!c) return null;
    return c.assignments.length ? { sel: "#assignList tr", k: "open_assignment" } : { sel: "#newAssignBtn", k: "assignment" };
  }
  if (v.type !== "assignment" || !S.a || S.a.id !== v.id) return null;
  const a = S.a, p = a.progress, tab = S.tab[a.id] || "setup";
  const subs = Object.values(a.submissions);
  const parts = a.template.blocks.filter(b => b.kind === "parts").flatMap(b => b.parts);
  if (tab === "setup") {
    if (!parts.some(x => (x.task || "").trim())) return { sel: "#tasksFileBtn", k: "tasks" };
    if (!hasGuidance(a)) return { sel: "#guidanceCard", k: "guidance" };
    if (!hasExpectations(a)) return { sel: "#stepNext", k: "expectations" };
    return { sel: "#stepNext", k: "to_photos" };
  }
  if (tab === "subs") {
    if (!p.photos) return { sel: "#stepNext", k: "photos" };
    if (p.unsorted) return { sel: "#unsortedCard", k: "unsorted" };
    return { sel: "#stepNext", k: "to_texts" };
  }
  if (tab === "texts") {
    const left = subs.filter(s => s.transcript && s.transcript_status !== "checked").length;
    return left ? { sel: "#checkPane", k: "texts" } : { sel: "#stepNext", k: "to_assess" };
  }
  if (tab === "assess") {
    if (!hasGuidance(a)) return { sel: "#guidanceCard", k: "guidance_assess" };
    const todo = subs.filter(s => s.transcript && !s.assessment).length;
    const open = subs.filter(s => s.assessment && !s.confirmed).length;
    if (open) return { sel: "#assessPane", k: "check" };
    if (todo) return S.runKind === "assess" ? { sel: "#activity", k: "assess_wait" } : { sel: "#stepNext", k: "assess" };
    return { sel: "#stepNext", k: "to_export" };
  }
  if (tab === "export") return { sel: "#stepNext", k: "export" };
  return null;
}
function tourUpdate() { cancelAnimationFrame(TOUR.raf); TOUR.raf = requestAnimationFrame(tourDraw); }
function tourStart() {
  // redraw after every change of the page (cheap: one frame at most) and when scrolling or resizing
  new MutationObserver(muts => { if (muts.some(m => !m.target.closest?.("#tourBubble"))) tourUpdate(); })
    .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
  addEventListener("scroll", tourUpdate, true);
  addEventListener("resize", tourUpdate);
  tourUpdate();
}
function tourDraw() {
  const st = tourStep();
  const shown = el => el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden" && !el.closest(".hidden");
  const target = st && [...document.querySelectorAll(st.sel)].find(shown);
  let spot = $("#tourSpot"), bub = $("#tourBubble");
  if (!target) { spot?.remove(); bub?.remove(); TOUR.key = null; return; }
  if (!spot) { spot = h("div", { id: "tourSpot", "aria-hidden": "true" }); document.body.append(spot); }
  if (!bub) { bub = h("div", { id: "tourBubble", role: "status", "aria-live": "polite" }); document.body.append(bub); }
  if (TOUR.key !== st.k) {
    TOUR.key = st.k;
    const g = TOUR_GROUP[st.k] || st.k, i = TOUR_STEPS.indexOf(g);
    bub.replaceChildren(
      h("div", { class: "tu-head" }, icon("help"), h("b", { class: "grow" }, t("tu_t_" + st.k)),
        i >= 0 ? h("span", { class: "small muted" }, t("tu_step", { i: i + 1, n: TOUR_STEPS.length })) : null),
      h("p", {}, t("tu_x_" + st.k)),
      h("div", { class: "row end" }, h("button", { class: "link small", onclick: () => setTutorial(false) }, t("tu_end"))));
    const r = target.getBoundingClientRect();
    if (r.top < 60 || r.bottom > innerHeight - 20) target.scrollIntoView({ block: r.height > innerHeight * .6 ? "start" : "center",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }
  // positions: the page itself may be zoomed (Ctrl +/−); the tutorial layer is placed in unzoomed pixels
  const z = parseFloat(document.documentElement.style.zoom) || 1, pad = 6, gap = 12;
  const r = target.getBoundingClientRect(), R = { left: r.left / z, top: r.top / z, right: r.right / z, bottom: r.bottom / z };
  const vw = innerWidth / z, vh = innerHeight / z;
  Object.assign(spot.style, { left: `${R.left - pad}px`, top: `${R.top - pad}px`, width: `${R.right - R.left + 2 * pad}px`, height: `${R.bottom - R.top + 2 * pad}px` });
  const bw = bub.offsetWidth, bh = bub.offsetHeight;
  const fitsX = x => Math.min(Math.max(8, x), vw - bw - 8);
  let x, y;
  if (R.bottom + pad + gap + bh < vh) { x = fitsX(R.left); y = R.bottom + pad + gap; }            // below
  else if (R.top - pad - gap - bh > 56) { x = fitsX(R.left); y = R.top - pad - gap - bh; }       // above
  else if (R.left - pad - gap - bw > 8) { x = R.left - pad - gap - bw; y = Math.max(60, Math.min(R.top, vh - bh - 8)); }  // left
  else { x = fitsX(R.right - bw - 16); y = Math.max(60, R.top + 16); }                           // inside, top right
  Object.assign(bub.style, { left: `${x}px`, top: `${y}px` });
}

// ---------------------------------------------------------------- system load (top bar)
// Processor, memory and – if there is one – the graphics card, every 2 s while the window is visible; one click shows
// the numbers and how much of it the AI holds. Amber from 75 %, red from 90 %: then PenPal slows down or the AI
// may not fit any more (memory), so the teacher sees why before anything goes wrong.
const LOAD = { last: null, open: false };
const loadLevel = p => p == null ? "" : p >= 90 ? "hot" : p >= 75 ? "warm" : "";
function loadMeter() {
  const tick = async () => {
    if (document.visibilityState === "visible") {
      try { LOAD.last = await api().system_load(); drawLoad(); } catch (e) { /* the next tick tries again */ }
    }
    setTimeout(tick, 2000);
  };
  $("#loadPill").onclick = () => { LOAD.open = true; showLoad(); };
  tick();
}
function drawLoad() {
  const L = LOAD.last; if (!L) return;
  const ramP = L.ram_total_gb ? Math.round(100 * L.ram_used_gb / L.ram_total_gb) : null;
  const gpuP = L.gpu ? Math.round(L.gpu.percent) : null;
  const set = (id, p) => { const el = $(id); el.className = "lm " + loadLevel(p) + (p == null && id === "#lmGpu" ? " hidden" : "");
    el.firstChild.style.height = `${Math.max(6, p ?? 0)}%`; };
  set("#lmCpu", L.cpu); set("#lmRam", ramP); set("#lmGpu", gpuP);
  const pill = $("#loadPill");
  pill.classList.remove("hidden");
  $("#loadLab").textContent = t("ld_pill", { cpu: L.cpu ?? "–", ram: ramP ?? "–" });
  pill.title = [t("ld_cpu_l") + ": " + (L.cpu ?? "–") + " %",
                t("ld_ram_l") + ": " + t("ld_gb_of", { used: L.ram_used_gb ?? "–", total: L.ram_total_gb ?? "–" }),
                L.gpu ? t("ld_gpu_l") + ": " + gpuP + " %" : null,
                L.ai.length ? t("ld_ai_short", { gb: L.ai.reduce((a, m) => a + m.gb, 0).toFixed(1) }) : t("ld_ai_none")]
               .filter(Boolean).join("\n");
  if (LOAD.open && $("#modalBg").classList.contains("open") && $("#modal").dataset.view?.startsWith("loadview|")) showLoad();
  else LOAD.open = false;
}
function showLoad() {
  const L = LOAD.last;
  const row = (label, p, detail) => h("div", { class: "ldrow" },
    h("div", { class: "row between" }, h("b", {}, label), h("span", { class: "small muted" }, detail)),
    h("div", { class: "bar ld " + loadLevel(p) }, h("i", { style: `width:${p ?? 0}%` })));
  modal(() => {
    if (!L) return [h("h2", {}, t("ld_title")), h("p", { class: "muted" }, "…")];
    const ramP = L.ram_total_gb ? Math.round(100 * L.ram_used_gb / L.ram_total_gb) : null;
    const hot = (L.cpu ?? 0) >= 90 || (ramP ?? 0) >= 90;
    return [
      h("h2", {}, t("ld_title")),
      row(t("ld_cpu_l"), L.cpu, `${L.cpu ?? "–"} % · ${t("ld_cores", { n: L.cores })}`),
      row(t("ld_ram_l"), ramP, t("ld_gb_of", { used: L.ram_used_gb ?? "–", total: L.ram_total_gb ?? "–" })),
      L.gpu && row(t("ld_gpu_l") + " (" + L.gpu.name + ")", Math.round(L.gpu.percent),
                   `${Math.round(L.gpu.percent)} % · ` + t("ld_gb_of", { used: L.gpu.mem_used_gb, total: L.gpu.mem_total_gb })),
      h("h3", {}, t("ld_ai_t")),
      L.ai.length
        ? h("ul", {}, L.ai.map(m => h("li", {}, t(m.gpu_gb > 0 ? "ld_ai_gpu" : "ld_ai_ram", { name: m.name, gb: m.gb, gpu: m.gpu_gb }))))
        : h("p", { class: "muted" }, t("ld_ai_none")),
      hot && h("p", { class: "small warnline" }, t("ld_hot")),
      h("p", { class: "small muted" }, t("ld_note")),
    ];
  }, "loadview");
}
