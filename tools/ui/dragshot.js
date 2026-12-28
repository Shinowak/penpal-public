// Screenshot helper for dropping files: opens a view and keeps "dragging" a file over one place.
// Used with tools/ui/bridge.py + chromium --screenshot (see tools/ui/audit.sh); ?scene=setup|setup-idle|subs|class|settings
const sleep = ms => new Promise(r => setTimeout(r, ms));
const scene = new URLSearchParams(location.search).get("scene");
const c0 = S.classes.find(c => c.assignments.length) || S.classes[0];
const a0 = c0.assignments[0];
const where = {
  "setup": [() => { go({ type: "assignment", id: a0.id }); }, "setup", ".rolesec.scheme"],
  "setup-idle": [() => { go({ type: "assignment", id: a0.id }); }, "setup", null],
  "setup-page": [() => { go({ type: "assignment", id: a0.id }); }, "setup", ".eo-or"],
  "subs": [() => { go({ type: "assignment", id: a0.id }); }, "subs", ".drop"],
  "class": [() => { go({ type: "class", id: c0.id }); }, null, "[data-drop=curriculum]"],
  "pupils": [() => { go({ type: "assignment", id: a0.id }); }, "subs", null],
  "pupil-file": [() => { go({ type: "assignment", id: a0.id }); }, "subs", "tr[data-drop=pupil]:nth-child(3)"],
  "pupil-page": [() => { go({ type: "assignment", id: a0.id }); }, "subs", "tr[data-drop=pupil]:nth-child(3)"],
  "settings": [() => { go({ type: "settings" }); }, null, "h1"],
}[scene];
where[0]();
await sleep(1200);
if (where[1]) { setTab(where[1]); await sleep(800); }
const el = where[2] && $(where[2]);
if (scene === "pupils") $("#unsortedCard")?.nextElementSibling?.scrollIntoView({ block: "start" });
if (el) {
  el.scrollIntoView({ block: "start" }); $("#main")?.scrollBy?.(0, -80);
  await sleep(200);
  const r = el.getBoundingClientRect();
  const dt = new DataTransfer();
  if (scene === "pupil-page") { dt.setData(PAGE_MIME, "x"); S.dragPageName = "IMG_2041.jpg"; }
  else dt.items.add(new File(["x"], "Bewertungskriterien.docx"));
  const x = r.left + Math.min(r.width / 2, 260), y = Math.max(r.top, 60) + 40;
  const target = document.elementFromPoint(x, y) || el;
  const names = ["Geo Anna.docx", "Geo Lena Schmidt mit einem sehr langen Dateinamen.docx", "Ben Bauer.docx", "Mia Klein.docx", "Tom Weber.pdf"];
  if (scene !== "pupil-page") setInterval(() => { PenPal.onDragNames(names.slice(0, scene === "pupil-file" ? 1 : 9)); }, 60);
  setInterval(() => target.dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: dt })), 60);
}
await sleep(600);
document.title = "READY";
