import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { loadApp } from "./load.mjs";

const A = loadApp();
A.S.lang = "de";
A.S.ref = { subjects: [
  { id: "history", aliases: ["geschichte", "gesch", "ge", "g", "history", "hist"] },
  { id: "geography", aliases: ["geografie", "geographie", "erdkunde", "ek", "geo", "geography", "geog"] },
  { id: "english_l2", aliases: ["englisch", "english", "eng", "e", "l2"] },
  { id: "human_sciences", aliases: ["humanwissenschaften", "humanwiss", "huwi", "humwi", "hw", "human sciences", "humsci", "hum sci", "human"] },
  { id: "biology", aliases: ["biologie", "biology", "bio", "biol", "bi"] },
  { id: "biology_es", aliases: [] },
  { id: "integrated_science", aliases: ["integrated science", "int sci", "intsci", "science", "naturwissenschaften", "nawi"] }] };

test("dates are shown as TT.MM.JJJJ", () => {
  assert.equal(A.fmtDate("2026-11-06"), "06.11.2026");
  assert.equal(A.fmtDate(""), "");
});

test("class names fill in the form (European Schools first)", () => {
  const g = A.guessClass("S3 HW DE");
  assert.equal(g.subject, "human_sciences"); assert.equal(g.year, "S3"); assert.equal(g.scale_id, "es-s1-3"); assert.equal(g.lang, "de");
  assert.equal(A.guessClass("S6 History EN").lang, "en");
  assert.equal(A.guessClass("S3 HuWi").subject, "human_sciences");
});

test("science classes: German Bio, European Schools Integrated Science (S1–S3) or Biology (S4–S7)", () => {
  assert.equal(A.guessClass("Bio 7a").subject, "biology");
  assert.equal(A.guessClass("S2 Science EN").subject, "integrated_science");
  assert.equal(A.guessClass("S2 Bio").subject, "integrated_science");
  assert.equal(A.guessClass("S5 Bio DE").subject, "biology_es");
  assert.equal(A.guessClass("S6 Biology").subject, "biology_es");
});

test("quick successive edits are combined, not dropped", async () => {
  const sent = [];
  const patch = A.debouncePatch(async p => { sent.push(p); }, 50);
  patch({ parts: { A1: { points: 4 } } });
  patch({ parts: { A2: { points: 7 } } });
  await A.flushSaves();
  // (objects come from another JS context – compare their content)
  assert.equal(JSON.stringify(sent), JSON.stringify([{ parts: { A1: { points: 4 }, A2: { points: 7 } } }]));
});

test("going on waits also for a save already on its way, and saves arrive in the order they were made (#246)", async () => {
  const done = [];
  let first;
  const save = A.debouncePatch(async p => { if (p.n === 1) await new Promise(r => { first = r; }); done.push(p.n); }, 5);
  save({ n: 1 });
  await new Promise(r => setTimeout(r, 30));   // on its way, not answered yet
  save({ n: 2 });
  const gone = A.flushSaves().then(() => done.push("goes on"));
  await new Promise(r => setTimeout(r, 20));
  assert.equal(done.length, 0);
  first(); await gone;
  assert.equal(JSON.stringify(done), JSON.stringify([1, 2, "goes on"]));
});

test("a save that failed does not hold back the next one (#246)", async () => {
  const sent = [];
  const save = A.debouncePatch(async p => { sent.push(p.n); if (p.n === 1) throw new Error("locked"); }, 50);
  save({ n: 1 });
  await assert.rejects(A.flushSaves());
  save({ n: 2 });
  await A.flushSaves();
  assert.equal(JSON.stringify(sent), JSON.stringify([1, 2]));
});

test("a failed save says why where PenPal knows it", () => {
  assert.equal(A.saveProblem(new Error("MaskUnmatched: …")), "err_mask_unmatched");  // #241: show the names first
  assert.equal(A.saveProblem(new Error("OSError: disk")), "err_not_saved");
});

test("stage of a pupil's work and the next step in words", () => {
  assert.equal(A.stageOf({ pages: ["p"], transcript: "x", transcript_status: "checked" }), 3);
  assert.equal(A.stageOf({ confirmed: true }), 5);
  assert.match(A.nextStep({ photos: 2, unsorted: 0, texts: 2, checked: 0, assessed: 0, confirmed: 0 }, 2), /2 Text/);
});

test("nested children are flattened at any depth (no [object HTMLDivElement])", () => {
  // h() is the only place children are added – it must flatten at any depth
  assert.deepEqual([[1, [2, [3]]]].flat(Infinity), [1, 2, 3]);
  assert.ok(A.h.toString().includes("flat(Infinity)"));
});

test("switching to several models fills the reading jobs with the suggestion (not the assessing model again)", () => {
  const plan = { mode: "multi", assess: "qwen38-q3", read: "qwen35-9b", read_fix: "gemma4-12b" };
  const now = { mode: "single", assess: "qwen38-q3", read: null, read_fix: null };
  assert.equal(JSON.stringify(A.switchMode(now, "multi", plan)), JSON.stringify({ mode: "multi", assess: "qwen38-q3", read: "qwen35-9b", read_fix: "gemma4-12b", chat: null }));  // the assistant keeps its own choice
  // the teacher's own choice stays
  assert.equal(A.switchMode({ ...now, read: "gemma4-e4b" }, "multi", plan).read, "gemma4-e4b");
  // a computer where the suggestion is one model: nothing to fill in
  assert.equal(A.switchMode(now, "multi", { mode: "single", assess: "qwen38-q3", read: "qwen38-q3" }).read, null);
  assert.equal(A.switchMode({ ...now, mode: "multi" }, "single", plan).mode, "single");
});

test("switching names visible/hidden: chat and line steps are fetched again, nothing is saved back (#60)", () => {
  const calls = [];
  A.S.chat = [{ role: "user", content: "Wie steht Lenas Text?" }]; A.S.chatFor = "a1";
  Object.assign(A.HIST, { undo: [{ lines: [{ text: "▇▇▇" }] }], redo: [], aid: "a1" });
  A.window.pywebview = { api: new Proxy({}, { get: (_, name) => (...args) => { calls.push(name); return Promise.resolve(); } }) };
  A.forgetNamesShown();
  assert.equal(A.S.chatFor, null); assert.equal(A.HIST.aid, null);
  assert.deepEqual(calls, []);   // steps held in the other state are never written back
});

test("an undo that is refused is not offered as redo – and the reason is said (#241)", async () => {
  const refuse = () => Promise.reject(Object.assign(new Error("a masked name could not be matched"), { name: "MaskUnmatched" }));
  A.window.pywebview = { api: new Proxy({}, { get: (_, name) => name.startsWith("restore_") ? refuse : () => Promise.resolve() }) };
  const keep = A.S.a, state = A.S.state;
  A.S.state = { undo_keys: ["confirmed"] };
  A.S.a = { id: "a1", pages: [{ id: "p1", lines: [{ text: "x" }] }], submissions: { s1: {} }, template: { blocks: [] }, progress: {} };
  Object.assign(A.HIST, { undo: [{ aid: "a1", pid: "p1", lines: [{ text: "▇▇▇" }] }], redo: [], aid: "a1" });
  const err = await A.histStep(true).catch(e => e);
  assert.equal(A.errorKey(err), "err_step_unmatched");   // the step is gone – "show the names" would promise too much
  assert.equal(A.HIST.undo.length, 0); assert.equal(A.HIST.redo.length, 0);
  A.S.tab.a1 = "assess";
  A.UNDO.back = [{ aid: "a1", kind: "assess", sid: "s1", state: {} }]; A.UNDO.fwd = [];
  assert.equal(A.errorKey(await A.undoStep(true).catch(e => e)), "err_step_unmatched");
  assert.equal(A.UNDO.back.length, 0); assert.equal(A.UNDO.fwd.length, 0);
  // any other failure (a file in use …): the step can be tried again
  A.window.pywebview = { api: { restore_assessment: () => Promise.reject(new Error("Errno 13")), save_history: () => Promise.resolve() } };
  A.UNDO.back = [{ aid: "a1", kind: "assess", sid: "s1", state: {} }];
  assert.equal(A.errorKey(await A.undoStep(true).catch(e => e)), "err_file_busy");
  assert.equal(A.UNDO.back.length, 1); assert.equal(A.UNDO.fwd.length, 0);
  A.S.a = keep; A.S.state = state; Object.assign(A.HIST, { aid: null });
});

test("a decision on two pupils undone only halfway: said truthfully, and the step can be tried again (#241)", async () => {
  const keep = A.S.a, state = A.S.state, back = [];
  let blocked = false;   // from the second pupil on no file can be written
  const restore = (aid, sid) => { back.push(sid); blocked ||= sid === "s2"; return blocked ? Promise.reject(new Error("Errno 13")) : Promise.resolve(); };
  const api = { restore_assessment: restore, get_assignment: () => Promise.reject(new Error("Errno 13")),
    save_history: () => Promise.resolve() };   // (the test before still has a save waiting)
  A.window.pywebview = { api };
  A.S.state = { undo_keys: ["confirmed"] };
  A.S.a = { id: "a1", pages: [], submissions: { s1: {}, s2: {} }, template: { blocks: [] }, progress: {}, consistency: { flags: [] } };
  A.S.tab.a1 = "assess";
  const step = { aid: "a1", kind: "assess", cons: true, sids: ["s1", "s2"], state: { subs: { s1: {}, s2: {} }, consistency: null } };
  A.UNDO.back = [step]; A.UNDO.fwd = [];
  assert.equal(A.errorKey(await A.undoStep(true).catch(e => e)), "err_undo_half");
  assert.deepEqual(back, ["s1", "s2", "s1"]);
  assert.equal(A.UNDO.back.length, 1); assert.equal(A.UNDO.fwd.length, 0);
  // the first pupil could be put back: nothing has changed, the reason is said as always
  api.restore_assessment = (aid, sid) => sid === "s2" ? Promise.reject(new Error("Errno 13")) : Promise.resolve();
  assert.equal(A.errorKey(await A.undoStep(true).catch(e => e)), "err_file_busy");
  A.S.a = keep; A.S.state = state; A.UNDO.back = [];
});

test("an answer still arriving after the chat was fetched again is shown, not dropped (#60)", () => {
  A.S.chat = [{ role: "user", content: "Wie steht S-07?" }]; A.S.chatFor = "a1";   // fetched again: the answer is not stored yet
  A.chatApply(A.S.chat, { aid: "a1", state: "delta", text: "S-07 hat " });
  A.chatApply(A.S.chat, { aid: "a1", state: "delta", text: "zwei Gründe." });
  assert.equal(A.S.chat.length, 2);
  assert.equal(A.S.chat[1].role, "assistant"); assert.equal(A.S.chat[1].content, "S-07 hat zwei Gründe.");
});

test("the side bar: pinned it opens beside the content after a restart, otherwise it starts narrow (#91)", () => {
  const store = {};
  A.window.localStorage = { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; } };
  assert.deepEqual({ ...A.sideStart() }, { open: false, pinned: false });   // first start: narrow
  A.sidePin(true);
  assert.deepEqual({ ...A.sideStart() }, { open: true, pinned: true });     // next start: open, beside the content
  A.sidePin(false);
  assert.deepEqual({ ...A.sideStart() }, { open: false, pinned: false });
});

test("going somewhere slides an open side bar back in – unless it is pinned (#91)", () => {
  assert.deepEqual({ ...A.sideAfterNavigation({ open: true, pinned: false }) }, { open: false, pinned: false });
  assert.deepEqual({ ...A.sideAfterNavigation({ open: true, pinned: true }) }, { open: true, pinned: true });
  assert.deepEqual({ ...A.sideAfterNavigation({ open: false, pinned: false }) }, { open: false, pinned: false });
});

test("the thin progress line says on hover everything the progress card said (#92)", () => {
  const sub = { done: { confirmed: true, assessment: {}, transcript: "x" }, ai: { assessment: {}, transcript: "x" },
                read1: { transcript: "x" }, read2: { transcript: "x" } };
  const a = { class: { students: ["done", "ai", "read1", "read2", "none1", "none2"].map(id => ({ id, name: id })) }, submissions: sub };
  assert.equal(A.goalText(a), "Ziel: 6 Rückmeldebögen · 1 von 6 fertig · 1 bewertet (zu bestätigen) · 2 Texte gelesen · 2 noch nichts");
});

test("numbers and grade labels: comma in German, point in English, other text untouched (#78)", () => {
  A.S.lang = "de";
  assert.equal(A.numText(27.5), "27,5"); assert.equal(A.numText("8.5"), "8,5"); assert.equal(A.numText("B+"), "B+");
  A.S.lang = "en";
  assert.equal(A.numText("1,3"), "1.3"); assert.equal(A.numText(27.5), "27.5"); assert.equal(A.numText(null), "–");
  A.S.lang = "de";
});

test("class names: a European Schools subject only in a European Schools class, the longest name wins (#108)", () => {
  const keep = A.S.ref.subjects;
  A.S.ref.subjects = [...keep,
    { id: "es_physics", group: "es", aliases: ["physics", "physik", "ph"] },
    { id: "es_maths", group: "es", aliases: ["maths", "mathe"] },
    { id: "es_maths_6p", group: "es", aliases: ["maths 6"] },
    { id: "es_art", group: "es", aliases: ["art", "kunst"] },
    { id: "es_art_history", group: "es", aliases: ["art history"] }];
  assert.equal(A.guessClass("10a Physik").subject, undefined);   // a German class stays German
  assert.equal(A.guessClass("10a Physik").system, undefined);
  assert.equal(A.guessClass("S6 Physics FR").subject, "es_physics");
  assert.equal(A.guessClass("S4 Maths 6").subject, "es_maths_6p");
  assert.equal(A.guessClass("S6 Art History").subject, "es_art_history");
  assert.equal(A.guessClass("S6 History EN").subject, "history");
  A.S.ref.subjects = keep;
});

test("a count chooses singular or plural (#138)", () => {
  A.S.lang = "de";
  assert.equal(A.t("sb_assess_todo", { n: 1 }), "1 Schüler:in noch nicht bewertet.");
  assert.equal(A.t("sb_assess_todo", { n: 2 }), "2 Schüler:innen noch nicht bewertet.");
  assert.ok(!A.t("ra_confirmed", { n: 1 }).includes("("));
});

test("the status bar docks small in the side bar – a narrow side bar is pinned for it (#153)", () => {
  const narrow = { open: false, pinned: false }, pinned = { open: true, pinned: true };
  // shown docked only beside a pinned side bar
  assert.equal(A.statusDocked(narrow, true), false);
  assert.equal(A.statusDocked(pinned, true), true);
  assert.equal(A.statusDocked(pinned, false), false);
  // narrow side bar, click 'make small': the side bar is pinned and the bar docks
  let r = A.statusDockClick(narrow, false);
  assert.deepEqual({ ...r.side }, pinned); assert.equal(r.dock, true);
  // the wish was remembered but the side bar got unpinned: the click docks again instead of doing nothing
  r = A.statusDockClick(narrow, true);
  assert.deepEqual({ ...r.side }, pinned); assert.equal(r.dock, true);
  // docked, click 'back to full width': the side bar stays pinned
  r = A.statusDockClick(pinned, true);
  assert.deepEqual({ ...r.side }, pinned); assert.equal(r.dock, false);
});

test("a verbal level can be chosen as first impression and own grade; a percent grade fits its number field (#236)", () => {
  A.S.lang = "de";
  const levels = { kind: "levels", levels: [{ label: { en: "exceeded", de: "übertroffen" } }, { label: { en: "not yet met", de: "noch nicht erfüllt" } }] };
  assert.equal(A.scaleLabels(levels).join("|"), "übertroffen|noch nicht erfüllt");
  assert.equal(A.scaleLabels({ kind: "numeric", min: 0, max: 10 }).length, 0);
  assert.equal(A.gradeNumber("80%"), "80");
  assert.equal(A.gradeNumber("7.5"), "7.5");
  assert.equal(A.gradeNumber(null), "");
});

test("actions on an assignment are called through afterSaves(), so nothing typed is overtaken (#246)", () => {
  const read = f => fs.readFileSync(new URL(`../../${f}`, import.meta.url), "utf8");
  // only fetch or prepare something, change nothing that is typed
  const reads = "chat_history content_text get_assignment get_history mark_opened material_text overview page_image photo_thumb prepare_assignment session_events upload_preview".split(" ");
  // plain calls that are right, how many: the saves themselves, and places that call flushSaves() first or replace nothing typed
  const right = { add_photos: 2, assess: 1, chat_clear: 1, delete_assignment: 1, doc_save: 2, keep_first_opinion: 1, restore_assessment: 3, restore_page: 1, save_content_text: 1,
    save_history: 1, save_ink: 1, save_lines: 2, save_transcript: 2, set_check_status: 1, set_checked: 1, update_assessment: 2, update_assignment: 4 };
  const actions = [...read("penpal/app.py").matchAll(/^    def ([a-z]\w*)\(self, (?:assignment_id|ref)\b/gm)].map(m => m[1]);
  assert.ok(actions.length > 40);
  const js = read("web/app.js");
  for (const name of actions.filter(n => !reads.includes(n)))
    assert.equal([...js.matchAll(new RegExp(`(?<!\\w)api\\(\\)\\.${name}\\b`, "g"))].length, right[name] || 0,
      `${name}: use afterSaves().${name}(…) – or, if flushSaves() was called before, count it here`);
});

test("the AI could not be switched on: shown with its reason and kept as a notice", () => {
  const kept = [], shown = [], doc = A.window.document, before = doc.querySelector;
  A.window.pywebview = { api: { add_notice: async key => kept.push(key), modules: async () => ({ rows: [] }) } };
  doc.querySelector = s => s === "#toast" ? { classList: { add() {}, remove() {} }, style: {}, set textContent(x) { shown.push(x); }, replaceChildren: (...x) => shown.push(...x) } : null;
  try {
    A.handleEvent({ type: "ai_failed", key: "err_ram", why: "" });
    A.handleEvent({ type: "ai_failed", key: "err_start", why: "the driver is too old" });
  } finally { doc.querySelector = before; clearTimeout(A.window.toast._t); }
  assert.deepEqual(kept, ["err_ram", "ai_failed_why"]);
  assert.match(String(shown[1]), /meldet: the driver is too old/);
  assert.match(String(shown[0]), /Zu wenig freier Arbeitsspeicher/);
});

test("setup: a folder chosen for the models is measured at once, and the default one again after 'Default' (#249)", async () => {
  const asked = [];
  const offer = free => ({ hw: { disk_free_gb: free }, models: [], plan: {}, engine: "ollama", engines: [], engine_now: "ollama", models_folder: {} });
  A.window.pywebview = { api: { recommend_for: async (_o, engine, dir) => { asked.push([engine, dir]); return offer(dir ? 500 : 5); } } };
  const W = { engine: "ollama", places: {}, jobs: { assess: "x" } };
  await A.chooseModelsFolder(W, "/mnt/big");
  assert.equal(W.hw.disk_free_gb, 500); assert.equal(W.places.models, "/mnt/big"); assert.equal(W.jobs.assess, "x");
  await A.chooseModelsFolder(W, null);
  assert.equal(W.hw.disk_free_gb, 5);
  assert.deepEqual(asked, [["ollama", "/mnt/big"], ["ollama", ""]]);
});

test("dropped files reach the import as they were dropped – it names what it leaves out (#235)", () => {
  const seen = [], never = new Promise(() => {});
  const before = A.window.pywebview;  // an earlier test may still save something
  A.window.pywebview = { api: { quick_add: p => { seen.push(p); return never; }, upload_preview: (_, p) => { seen.push(p); return never; } } };
  const items = { photos: ["/w/a.jpg"], pdfs: [], typed: [], documents: [], dropped: ["/w", "/x.odt"] };
  A.S.a = { id: "1" }; A.S.view = { type: "assignment", id: "1" };
  for (const kind of ["photos", "work"]) { A.S.dropKind = kind; A.window.PenPal.onDropped(items); }
  assert.deepEqual(seen, [["/w", "/x.odt"], ["/w", "/x.odt"]]);
  A.S.a = null; A.S.view = null; A.window.pywebview = before;
});

test("dropped files of which none fits are named, wherever they were dropped (#235)", () => {
  const seen = [], told = [], never = new Promise(() => {}), before = A.window.pywebview;
  const { querySelector } = A.window.document, { setTimeout: timer } = A.window;
  A.window.document.querySelector = () => ({ classList: { add() {}, remove() {} } });  // the place of the short message
  A.window.setTimeout = () => 0;
  A.window.pywebview = { api: { quick_add: p => { seen.push(p); return never; }, add_notice: (k, p) => { told.push([k, p.name]); return never; } } };
  const items = { photos: [], pdfs: [], typed: [], documents: [], dropped: ["/x.odt", "/w"], left: ["x.odt", "Unterordner"] };
  A.S.a = { id: "1" }; A.S.view = { type: "assignment", id: "1" }; A.S.dropSid = null;
  for (const kind of ["photos", "work", "pupil"]) { A.S.dropKind = kind; A.window.PenPal.onDropped(items); }
  assert.deepEqual(seen, [["/x.odt", "/w"]]);  // the inbox names them itself
  assert.deepEqual(told, [["act_import_skipped", "x.odt, Unterordner"], ["act_import_skipped", "x.odt, Unterordner"]]);
  A.S.a = null; A.S.view = null; A.window.pywebview = before;
  A.window.document.querySelector = querySelector; A.window.setTimeout = timer;
});

test("undo tells PenPal which task each label stood for, so a renamed task is found under its new label (#237)", async () => {
  const calls = [], keep = A.S.a, view = A.S.view;
  const a = { id: "u1", template: { blocks: [{ kind: "parts", parts: [{ id: "A2", key: "k2" }] }] }, submissions: { s1: { assessment: { parts: { A2: { points: 7 } } } } }, pages: [], progress: {} };
  A.window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...x) => { if (name === "restore_assessment") { calls.push(x); throw new Error("stop"); } } }) };
  A.S.state = { ...(A.S.state || {}), undo_keys: ["assessment"] };
  A.S.a = a; A.S.tab.u1 = "assess";
  A.rememberStep("assess", "s1");
  await A.undoStep(true).catch(() => {});
  assert.equal(calls[0][1], "s1");
  assert.equal(calls[0][2].assessment.parts.A2.points, 7);
  assert.equal(calls[0][3].A2, "k2");
  A.S.a = keep; A.S.view = view;
});

test("the teacher's input is passed on while names are visible, not more often than every 10 seconds (#242)", () => {
  let n = 0;
  const before = A.window.pywebview, priv = A.S.priv;
  A.window.pywebview = { api: { teacher_active: async () => { n++; } } };
  A.S.priv = { has_pin: true, private: true };
  const go = (at, isTrusted = true) => A.teacherActive({ isTrusted }, at);
  go(100000, false); assert.equal(n, 0);          // the window's own doing
  go(100000); go(105000); assert.equal(n, 1);
  go(111000); assert.equal(n, 2);
  A.S.priv = { has_pin: true, private: false };
  go(200000); assert.equal(n, 2);                  // hidden: nothing to extend
  A.S.priv = priv; A.window.pywebview = before;
});
