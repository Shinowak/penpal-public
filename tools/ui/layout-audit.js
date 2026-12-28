// Layout audit: walks through every view and dialog and reports text that does not fit, controls that wrap,
// elements sticking out of their box, sideways scrolling, cut-off fields. Results go to the bridge (report.jsonl).
// Run with tools/ui/audit.sh – see docs/DESIGN.md ("Platz für längere Texte").
const sleep = ms => new Promise(r => setTimeout(r, ms));
let CLS, AID;  // the first class with an assignment in the test library

function path(e) {
  const parts = [];
  for (let n = e, i = 0; n && n !== document.body && i < 4; n = n.parentElement, i++) {
    parts.unshift(n.tagName.toLowerCase() + (n.id ? "#" + n.id : "") + (n.classList.length ? "." + [...n.classList].slice(0, 2).join(".") : ""));
  }
  return parts.join(" > ");
}
const canvas = document.createElement("canvas").getContext("2d");
function textWidth(text, cs) { canvas.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; return canvas.measureText(text).width; }

// inside a box that scrolls or clips on purpose (wide tables, carousels, the photo strip …) – not a layout error
function inScroller(e) {
  for (let n = e.parentElement; n && n !== document.body; n = n.parentElement) {
    const o = getComputedStyle(n).overflowX;
    if (n.id === "main" || n.classList.contains("modal") || n.classList.contains("page")) continue;  // these must never need sideways scrolling
    if (o === "auto" || o === "scroll" || o === "hidden" || o === "clip") return true;
  }
  return false;
}

function audit() {
  const out = [];
  const W = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > W + 1) out.push({ k: "page-hscroll", by: document.documentElement.scrollWidth - W });
  for (const sc of document.querySelectorAll("#main, .modal")) if (sc.offsetParent !== null && sc.scrollWidth > sc.clientWidth + 1)
    out.push({ k: "hscroll", el: sc.id || "modal", by: sc.scrollWidth - sc.clientWidth });
  for (const e of document.querySelectorAll("body *")) {
    if (e.closest("svg") || e.matches("script,style,option")) continue;
    const cs = getComputedStyle(e);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || r.bottom < 0) continue;
    if (e.closest(".hidden") || (e.offsetParent === null && cs.position !== "fixed")) continue;
    const txt = (e.innerText || e.value || e.placeholder || "").trim().replace(/\s+/g, " ").slice(0, 70);
    // 1) text cut off inside its element
    if (["hidden", "clip"].includes(cs.overflowX) && e.scrollWidth > e.clientWidth + 2 && txt && !e.matches("textarea,.bar,.live,.lightbox,img")
        && !e.matches("html:not(.side-open) .sidebar, html:not(.side-open) .sidebar :is(.grow, .meta, h4)"))  // narrow side bar: its labels are hidden on purpose (#91)
      out.push({ k: "clipped", el: path(e), txt, by: e.scrollWidth - e.clientWidth });
    // 2) one-line controls broken into two lines: count the real text lines (not the box height – icons make buttons taller)
    if (e.matches("button, .btn, .badge, .pill, .seg > button, .tab, th, .tag") && txt && !e.matches(".homerow, .promise, .model, .mo, .nav, .hw, .link, .job, .vhead, .think > button")) {  // .think: choice and its time below each other on purpose (#217)
      const tops = new Set();
      const tw = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
      for (let n = tw.nextNode(); n; n = tw.nextNode()) {
        if (!n.textContent.trim() || n.parentElement.closest("svg, .step, .n, .stepnum")) continue;  // round step numbers sit higher on purpose
        const rg = document.createRange(); rg.selectNodeContents(n);
        for (const rc of rg.getClientRects()) if (rc.width > 1) tops.add(Math.round(rc.top / 6));
      }
      if (tops.size > 1) out.push({ k: "wrapped", el: path(e), txt, lines: tops.size, w: Math.round(r.width) });
    }
    // 3) sticking out of the parent (right side) – only where the parent does not scroll
    const p = e.parentElement;
    if (p && p !== document.body && cs.position !== "absolute" && cs.position !== "fixed") {
      const pr = p.getBoundingClientRect(), pcs = getComputedStyle(p);
      if (pcs.overflowX === "visible" && r.right > pr.right + 2 && r.width > 6 && !inScroller(e)) out.push({ k: "sticks-out", el: path(e), txt, by: Math.round(r.right - pr.right) });
    }
    // 4) beyond the window
    if (r.right > W + 1 && cs.position !== "fixed" && !inScroller(e)) out.push({ k: "offscreen", el: path(e), txt, by: Math.round(r.right - W) });
    // 5) selects / inputs too narrow for what they show
    if (e.matches("select") && e.selectedOptions[0]) {
      const need = textWidth(e.selectedOptions[0].text, cs) + 34;
      if (need > r.width + 2) out.push({ k: "select-cut", el: path(e), txt: e.selectedOptions[0].text.slice(0, 70), by: Math.round(need - r.width) });
    }
    if (e.matches("input[type=text], input:not([type])") && (e.value || e.placeholder)) {
      const need = textWidth(e.value || e.placeholder, cs) + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
      if (need > r.width + 2) out.push({ k: "input-cut", el: path(e), txt: (e.value || e.placeholder).slice(0, 70), by: Math.round(need - r.width) });
    }
    // 6) impractically small fields
    if (e.matches("input[type=text], input:not([type]), select, textarea") && r.width < 70) out.push({ k: "tiny-field", el: path(e), w: Math.round(r.width) });
  }
  const seen = new Set();
  return out.filter(o => { const key = o.k + o.el + o.txt; if (seen.has(key)) return false; seen.add(key); return true; });
}

async function report(state) {
  await sleep(700);
  const issues = audit();
  await fetch("/api/__report", { method: "POST", body: JSON.stringify([{ lang: S.lang, w: innerWidth, state, issues }]) });
}

(async () => {
  for (let i = 0; !(S.ref && S.classes?.length); i++) {  // everything loaded – else the first dialogs fail
    if (i > 200) return fetch("/api/__report", { method: "POST", body: JSON.stringify([{ lang: S.lang, w: innerWidth, state: "start", error: "PenPal did not load, or the library has no class" }]) });
    await sleep(100);
  }
  await sleep(1200);
  const c0 = (S.classes || []).find(c => (c.assignments || []).length) || (S.classes || [])[0];
  CLS = c0?.id; AID = c0?.assignments?.[0]?.id;
  const states = [
    ["home", async () => go({ type: "home" })],
    ["class", async () => go({ type: "class", id: CLS })],
    ...["setup", "subs", "texts", "assess", "export"].map(tab => ["assignment:" + tab, async () => { S.tab[AID] = tab; go({ type: "assignment", id: AID }); }]),
    ["chat", async () => { await openChat(false); }],
    ...["setup", "subs", "texts", "assess", "export"].map(tab => ["chat+" + tab, async () => { S.tab[AID] = tab; go({ type: "assignment", id: AID }); await openChat(false); }]),
    ["inbox", async () => { closeChat(); go({ type: "inbox" }); }],
    ["photos", async () => go({ type: "photos" })],
    ["learned", async () => go({ type: "learned" })],
    ["dlg:settings", async () => { await showSettings(); }],
    ["dlg:models", async () => { closeModal(); await modelDialog(); await sleep(800); }],
    ["dlg:about", async () => { closeModal(); await showAbout(); }],
    ["dlg:privacy", async () => { closeModal(); showPrivacy(); }],
    ["dlg:keys", async () => { closeModal(); showKeys(); }],
    ["dlg:class-edit", async () => { closeModal(); classForm(S.classes.find(c => c.id === CLS)); }],
    ["dlg:class-new", async () => { closeModal(); classForm(); }],
    ["dlg:assignment-new", async () => { closeModal(); assignmentForm(CLS); }],
    ["dlg:pin", async () => { closeModal(); pinSetup(false); }],
    ["wizard:welcome", async () => { closeModal(); startWizard("welcome", "redo"); }],
    ["wizard:check", async () => { S.wizard.step = "check"; renderWizard(); await sleep(1500); }],
    ["wizard:model", async () => { S.wizard.step = "model"; renderWizard(); await sleep(800); }],
    ["wizard:places", async () => { S.wizard.step = "places"; S.wizard.placesOv = null; renderWizard(); await sleep(1500); }],
    ["wizard:install", async () => { S.wizard.step = "install"; S.wizard.vopen = 0; renderWizard(); await sleep(500); }],
    ["dlg:places", async () => { go({ type: "home" }); await placesDialog(); await sleep(800); }],
    ["dlg:grading", async () => {  // the pages of an assessment document (#67) – in the first class that has one
      closeModal();
      for (const c of S.classes) {
        go({ type: "class", id: c.id }); await sleep(1500);
        const chip = document.querySelector(".gradchip");
        if (chip) { chip.click(); await sleep(3000); return; }
      }
    }],
  ];
  for (const [name, fn] of states) {
    try { await fn(); await report(name); }
    catch (e) { await fetch("/api/__report", { method: "POST", body: JSON.stringify([{ lang: S.lang, w: innerWidth, state: name, error: String(e) }]) }); }
  }
  await fetch("/api/__report", { method: "POST", body: JSON.stringify([{ lang: S.lang, w: innerWidth, state: "DONE" }]) });
})();
