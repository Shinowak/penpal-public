// Scenarios of window_checks.py (#22). Each returns {expected, got}; a difference is the fault.
const P = new URLSearchParams(location.search), I = JSON.parse(P.get("info"));
const [A1, A2] = I.a, anna = I.ids["Anna Berg"], ben = I.ids["Ben Kaya"], cem = I.ids["Cem Demir"];
const wait = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(String(e.message)));
const ce = console.error; console.error = (...a) => { errs.push(a.map(String).join(" ")); ce(...a); };
async function until(f, what, ms = 8000) { for (const e = Date.now() + ms; Date.now() < e; await wait(20)) { const g = await f(); if (g) return g; } throw new Error("waited for " + what); }
const type = (el, v) => { el.focus(); el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); };
const add = (el, s) => type(el, el.value + s);
const key = (k, o = {}, el = document.activeElement || document.body) => el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
const button = (label, root = document) => [...root.querySelectorAll("button")].find(b => b.offsetParent && !b.disabled && b.innerText.trim() === label);
const btnT = (title, root = document) => [...root.querySelectorAll("button")].find(b => b.title === title);
const server = id => api().get_assignment(id);
const main = () => document.querySelector("#main");
async function open(aid, tab, sid = anna, view = "edit") {
  S.tab[aid] = tab; S.sel[aid] = sid; S.assessView = view; S.assessMode = "pupil";
  go({ type: "assignment", id: aid });
  await until(() => S.a?.id === aid && main().dataset.view === `assignment|${aid}`, "assignment");
  await wait(900);   // everything from opening has settled
}
const refreshEvent = () => PenPal.onEvents([{ type: "task", state: "running", id: "bg", kind: "read", step: "xx", refresh: true }]);
const SC = {};
// one call to PenPal answers late (what it answers was fetched at once) – a busy computer
// → is one on its way?
const slow = (name, ms, times = 99) => { let on = 0; const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => n === name ? async (...a) => { const r = await real[n](...a); on++; if (times-- > 0) await wait(ms); on--; return r; } : real[n] }) }; return () => on; };
// as pywebview does it: an exception in Python rejects the promise (the bridge returns {__error})
{ const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => async (...a) => { const r = await real[n](...a); if (r?.__error) throw new Error(r.__error); return r; } }) }; }

// "Aufgabe & Kriterien": the AI fills in expectations while the teacher types the guidance
SC.setup_typing_reverts_ai = async () => {
  await open(A1, "setup");
  add(document.querySelector("#guidanceIn"), " x"); await wait(700);
  const a = await server(A1), base = structuredClone(a.template);   // what the AI's job writes meanwhile
  a.template.blocks[0].parts[0].expectations = "VON DER KI GELESEN";
  await api().update_assignment(A1, { template: a.template, template_base: base });
  refreshEvent(); await wait(1500);
  add(document.querySelector("#guidanceIn"), " y"); await wait(900);
  const now = await server(A1);
  return { expected: "VON DER KI GELESEN", got: now.template.blocks[0].parts[0].expectations, guidance: now.template.teacher_focus };
};
// Ctrl+Enter right after a correction, back to the pupil, next correction
SC.lines_ctrl_enter_then_back = async () => {
  await open(A1, "texts");
  const inputs = () => [...document.querySelectorAll(".ln input")];
  type(inputs()[0], "KORREKTUR EINS"); await wait(150);
  key("Enter", { ctrlKey: true }); await until(() => S.sel[A1] !== anna, "next pupil"); await wait(1200);
  document.querySelectorAll("#splitList .item")[0].click(); await wait(300);
  const seen = inputs()[0].value;
  type(inputs()[1], "KORREKTUR ZWEI"); await wait(900);
  const s = (await server(A1)).submissions[anna];
  return { expected: "KORREKTUR EINS\nKORREKTUR ZWEI", got: s.transcript, seen };
};
// undo right after typing
SC.lines_undo_quick = async () => {
  await open(A1, "texts");
  type(document.querySelectorAll(".ln input")[0], "TIPPFEHLER"); await wait(150);
  document.querySelector("#undoBtn").click(); await wait(1300);
  const shown = document.querySelectorAll(".ln input")[0].value;
  return { expected: shown, got: (await server(A1)).submissions[anna].transcript.split("\n")[0] };
};
// whole text typed as one, then a pen tool / another pupil and back, then going on
SC.freetext_tool_click = async () => {
  await api().save_transcript(A1, anna, "Alter Text.", false);
  await open(A1, "texts");
  type(document.querySelector(".freetext"), "Alter Text. NEUER SATZ."); await wait(1500);   // long saved
  document.querySelectorAll("#splitList .item")[1].click(); await wait(300);
  document.querySelectorAll("#splitList .item")[0].click(); await wait(300);
  const seen = document.querySelector(".freetext").value;
  add(document.querySelector(".freetext"), " Ende."); await wait(1000);
  return { expected: "Alter Text. NEUER SATZ. Ende.", got: (await server(A1)).submissions[anna].transcript, seen };
};
// free text, Ctrl+Enter right after typing
SC.freetext_ctrl_enter = async () => {
  await api().save_transcript(A1, anna, "Alter Text.", false);
  await open(A1, "texts");
  type(document.querySelector(".freetext"), "Alter Text. NEU."); await wait(150);
  key("Enter", { ctrlKey: true }); await wait(1500);
  const s = (await server(A1)).submissions[anna];
  return { expected: "checked", got: s.transcript_status, window: S.a.submissions[anna].transcript_status };
};
// full screen: next pupil, then Ctrl+Enter
SC.fullscreen_marks_other = async () => {
  await open(A1, "texts");
  openFocus(); await wait(400);
  btnT("Ctrl+→", document.querySelector("#focus")).click(); await wait(400);
  const on = S.sel[A1] === ben ? "Ben" : "?";
  const focus = document.activeElement?.tagName;
  key("Enter", { ctrlKey: true }); await wait(1200);
  const s = (await server(A1)).submissions;
  return { expected: "Ben checked, Anna auto", got: `Ben ${s[ben].transcript_status}, Anna ${s[anna].transcript_status}`, on, focus };
};
// language comments: two fields one after the other
SC.language_two_fields = async () => {
  await open(A1, "assess");
  const f = v => [...document.querySelectorAll("#assessPane textarea")].find(x => x.value === v);
  const one = f("alt eins"), two = f("alt zwei");
  type(one, "NEU EINS"); await wait(200); type(two, "NEU ZWEI"); await wait(1000);
  const l = (await server(A1)).submissions[anna].assessment.feedback.language;
  return { expected: "NEU EINS / NEU ZWEI", got: `${l.c1} / ${l.c2}`, shown: one.value };
};
// first impression: a note typed for one test shows in another test
SC.first_draft_other_test = async () => {
  await open(A1, "assess");
  [...document.querySelectorAll("#devCard .link.act")][0].click(); await wait(200);
  type(document.querySelector("#firstNote"), "NUR FUER ARBEIT 1"); await wait(100);
  await open(A2, "assess");
  const shown = document.querySelector("#firstNote")?.value;
  document.querySelector("#firstCard .btn.next")?.click(); await wait(600);
  return { expected: "Erste Notiz Arbeit 2", got: (await server(A2)).submissions[anna].teacher_first.note, shown };
};
// names hidden: "Liste bearbeiten" on the class page
SC.hidden_names_edit_list = async () => {
  await api().set_pin("1234"); await refreshPrivacy(); await wait(1500);
  go({ type: "class", id: I.cls2 }); await wait(600);
  const eb = button(t("c_edit_students")); if (!eb) return { expected: "button", got: main().dataset.view + "|" + main().innerText.slice(-900), modal: document.querySelector("#modal").innerText.slice(0, 200) };
  eb.click(); await wait(300);
  const list = document.querySelector("#modal textarea")?.value;  const pub = isPublic();
  const save = () => document.querySelector("#modal .row.end .btn.primary, #modal .btn.primary");
  if (!list) return { expected: "PIN first", got: "PIN first" };
  save().click(); await wait(500);
  const pin = document.querySelector("#modal input.pin"); pin.value = "1234"; key("Enter", {}, pin); await wait(1200);
  save()?.click(); await wait(1200);
  await api().unlock("1234");
  const c = (await api().list_classes()).find(x => x.id === I.cls2);
  return { expected: "Dora Falk, Emil Gross", got: c.students.map(s => s.name).join(", "), list, pub, modal: document.querySelector("#modal").innerText.slice(0,150), toast: document.querySelector("#toast").textContent };
};
// photo view: text being typed while a page is read in the background
SC.doc_edit_lost = async () => {
  go({ type: "photos" }); await wait(500);
  const pid = (await server(A1)).pages[0].id;
  openDoc([{ kind: "page", aid: A1, pid }], 0); await wait(600);
  button(t("ph_edit_text"), document.querySelector("#focus")).click(); await wait(200);
  type(document.querySelector(".doctext"), "MEINE KORREKTUR"); await wait(100);
  refreshEvent(); await wait(1700);
  return { expected: "MEINE KORREKTUR", got: document.querySelector(".doctext")?.value };
};
// photo view: note, then a pen tool, then more of the note
SC.doc_note_lost = async () => {
  go({ type: "photos" }); await wait(500);
  const pid = (await server(A1)).pages[0].id, ref = { kind: "page", aid: A1, pid };
  openDoc([ref], 0); await wait(600);
  type(document.querySelector(".docside textarea"), "Notiz eins."); await wait(1200);
  btnT(t("tool_pen"), document.querySelector("#focus")).click(); await wait(300);
  const seen = document.querySelector(".docside textarea").value;
  add(document.querySelector(".docside textarea"), " Notiz zwei."); await wait(1200);
  return { expected: "Notiz eins. Notiz zwei.", got: (await api().doc_get(ref)).note, seen };
};
// photo view: one undo
SC.doc_ink_undo = async () => {
  go({ type: "photos" }); await wait(500);
  const pid = (await server(A1)).pages[0].id, ref = { kind: "page", aid: A1, pid };
  const st = n => ({ tool: "pen", pts: [[.1, .1 * n, .5], [.3, .1 * n, .5]] });
  await api().doc_save(ref, { ink: [1, 2, 3, 4, 5].map(st), text_ink: [1, 2, 3].map(st) });
  openDoc([ref], 0); await wait(1000);
  btnT(`${t("tool_undo")} (${modKey()}+Z)`, document.querySelector("#focus")).click(); await wait(900);
  const d = await api().doc_get(ref);
  return { expected: "7 strokes left (one taken back)", got: `${d.ink.length + d.text_ink.length} strokes left (one taken back)`, ink: d.ink.length, text_ink: d.text_ink.length };
};
// 'Gelernt': a rule being written while the AI works
SC.learned_rule_lost = async () => {
  go({ type: "learned" }); await wait(600);
  const ta = document.querySelector(`#main textarea[placeholder="${t("ln_add_ph")}"]`);
  type(ta, "Bitte immer Fachbegriffe verlangen."); await wait(100);
  refreshEvent(); await wait(1700);
  return { expected: "Bitte immer Fachbegriffe verlangen.", got: document.querySelector(`#main textarea[placeholder="${t("ln_add_ph")}"]`).value };
};
// a model is being downloaded while the teacher fills in the form for a new class
SC.model_download_replaces_form = async () => {
  await modelDialog(); await wait(300);
  S.modelDl = { key: "jobs", pct: 0 };   // as after 'Übernehmen' with a model that is not here yet
  closeModal(); classForm(); await wait(200);
  type(document.querySelector("#modal textarea"), "Lea\nMax"); await wait(100);
  PenPal.onEvents([{ type: "setup", progress: 2, done: 1e9, total: 9e9, which: "Modell" }]); await wait(300);
  return { expected: "Lea\nMax", got: document.querySelector("#modal textarea")?.value ?? "form gone: " + document.querySelector("#modal").innerText.slice(0, 80) };
};
// half a question in the chat, then "Übernehmen" / close and open
SC.chat_draft_lost = async () => {
  await open(A1, "assess"); await openChat(true);
  type(document.querySelector("#chatIn"), "Halbe Frage"); closeChat(); await openChat(false); await wait(200);
  return { expected: "Halbe Frage", got: document.querySelector("#chatIn").value };
};
SC.chat_busy_loses_question = async () => {
  await open(A1, "assess"); await openChat(true);
  const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "chat_send" ? async () => false : real[n] }) };   // another test's answer is still being written
  type(document.querySelector("#chatIn"), "Lange Frage"); key("Enter", {}, document.querySelector("#chatIn")); await wait(600);
  return { expected: "Lange Frage", got: document.querySelector("#chatIn").value, toast: document.querySelector("#toast").textContent };
};
// a proposed change is on the card, then the teacher confirms the work: the card says what "Übernehmen" does now (#243)
SC.chat_card_after_confirming = async () => {
  await open(A1, "assess"); await openChat(true);
  S.chat = [{ role: "assistant", content: "Vier Punkte.", changes: [{ id: "c1", kind: "points", sid: anna, task: "A1", before: 5, after: 4, status: "open", confirmed: false }] }]; renderChat();
  const card = () => document.querySelector("#chatMsgs .chprop").innerText.includes(t("chp_confirmed")), before = card();
  S.a = await api().update_assessment(A1, anna, { confirmed: true }); renderAssignment(); await wait(300);
  return { expected: "false true", got: `${before} ${card()}` };
};
// anonymous marking switched on beside an open conversation that names a pupil (#243)
SC.chat_names_after_anonymous = async () => {
  await open(A1, "assess"); await openChat(true);
  S.chat = [{ role: "assistant", content: "Anna Berg hat zwei Gründe." }]; renderChat();
  [...document.querySelectorAll("#main .menuitem")].find(e => e.textContent.includes(t("as_anonymous"))).click(); await wait(1000);
  return { expected: "true false", got: `${!!S.a.anonymous} ${document.querySelector("#chatMsgs").innerText.includes("Anna")}` };
};
// an answer that broke off: what was written stays, the reason is below it, no empty bubble (#243)
SC.chat_answer_broken_off = async () => {
  await open(A1, "assess"); await openChat(true); S.chat = [{ role: "assistant", content: "", tools: [], pending: true }]; renderChat();
  PenPal.onEvents([{ type: "chat", aid: A1, sid: chatSid(), state: "delta", text: "In A1 fehlt" }]);
  PenPal.onEvents([{ type: "chat", aid: A1, sid: chatSid(), state: "error", key: "err_chat_empty", changes: [] }]); await wait(200);
  const texts = [...document.querySelectorAll("#chatMsgs .cbody")].map(e => e.innerText.trim());
  return { expected: "2 In A1 fehlt true", got: `${texts.length} ${texts[0]} ${texts[1]?.includes(t("err_chat_empty"))}` };
};
// the look-ups ran out: said under the answer (#231)
SC.chat_says_limited = async () => {
  await open(A1, "assess"); await openChat(true); S.chat = [{ role: "assistant", content: "x", tools: [], pending: true }];
  PenPal.onEvents([{ type: "chat", aid: A1, sid: chatSid(), state: "done", changes: [], limited: true }]); await wait(200);
  return { expected: true, got: $("#chatMsgs").innerText.includes(t("chat_limited")) };
};
// the assistant's proposals for the steps: what applying does stands on the card (#232); applying itself: tests/test_step_proposals.py
SC.chat_step_cards = async () => {
  await open(A1, "texts", anna); await openChat(true);
  const c = (id, kind, more) => ({ id, kind, sid: "", status: "open", reason: "Foto", ...more });
  S.chat = [{ role: "assistant", content: "x", changes: [c("x1", "text", { sid: anna, before: "grosen", after: "großen" }), c("x2", "give", { sid: ben, from: anna, page: 1 }),
    c("x3", "read", { sid: anna, page: 1 }), c("x4", "read_class"), c("x5", "assess_class", { n: 2 }), c("x6", "consistency", { status: "applied" }), c("x7", "give", { sid: ben, from: null, page: 2, status: "applied" })] }];
  renderChat();
  const text = n => $("#chp_x" + n).innerText, has = (n, ...what) => what.every(x => text(n).includes(x)) ? n : "-";
  const undo = [6, 7].filter(n => text(n).includes(t("un_title"))).join();
  return { expected: "1234567 undo 7", got: [has(1, dispName(anna), "grosen", "großen", "Foto"), has(2, dispName(anna), dispName(ben)), has(3, dispName(anna)),
    has(4, t("chp_read_class")), has(5, "2"), has(6, t("chp_cons"), t("chp_applied")), has(7, dispName(ben))].join("") + " undo " + undo };
};
// the chat proposes a change while the teacher is already elsewhere
SC.chat_done_paints_over = async () => {
  await open(A1, "assess"); await openChat(true); S.chat = [{ role: "assistant", content: "", tools: [], pending: true }]; const sid = chatSid();
  go({ type: "home" }); await wait(500);
  PenPal.onEvents([{ type: "chat", aid: A1, sid, state: "done", changes: [{ kind: "rule", text: "x" }] }]); await wait(800);
  return { expected: "home|", got: main().dataset.view, view: S.view.type };
};
// points changed: the percent of the task beside them; own grade: list and sheet
SC.task_percent_stale = async () => {
  await open(A1, "assess");
  const inp = document.querySelector("#assessPane .crit input.num.act"), card = inp.closest(".crit");
  type(inp, "10"); await wait(1500);
  const r = (await server(A1)).results[anna].parts.A1;
  return { expected: `${r.percent} %`, got: card.querySelector(".ch .small.muted").innerText.split(" →")[0] };
};
// tasks without maximum points: asked before assessing, entered there (#269)
SC.assistant_keeps_numbers = async () => {
  const [list, text] = richText("3. Oktober 1990: Einheit\nDanach");
  return { expected: "OL 3 Danach UL", got: [list.tagName, list.firstChild.getAttribute("value"), text.innerText || text.textContent, richText("- eins")[0].tagName].join(" ") };
};
SC.back_to_lines_asks = async () => {
  await open(A1, "texts", anna);
  const text = S.a.submissions[anna].transcript;
  S.a.submissions[anna].transcript = text + " Zusatz"; await switchFree(anna, true, false);
  switchFree(anna, false, false); await until(() => [...document.querySelectorAll("#modal button")].some(b => b.innerText.includes(t("t_lines_mode"))), "question");
  const kept = (await server(A1)).submissions[anna].transcript.endsWith("Zusatz");
  [...document.querySelectorAll("#modal button")].find(b => b.innerText.includes(t("t_lines_mode"))).click(); await wait(800);
  return { expected: "true false", got: `${kept} ${(await server(A1)).submissions[anna].transcript.endsWith("Zusatz")}` };
};
SC.conversation_per_submission = async () => {
  await open(A1, "assess", anna); S.chatWhole = false;
  const real = window.pywebview.api, asked = [];
  window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "chat_send" ? async (aid, q, tab, sid) => { asked.push(sid); return true; } : real[n] }) };
  await openChat(false);
  const head = () => document.querySelector("#chatPanel .chathead .small").innerText;
  const first = head() === t("chat_about", { p: dispName(anna) }); await sendChat("eins");
  const next = Object.keys(S.a.submissions).find(k => k !== anna && S.a.submissions[k].transcript);
  S.sel[S.a.id] = next; renderAssignment(); await until(() => S.chatFor.endsWith(next), "next pupil");
  const empty = !S.chat.some(m => m.content === "eins"); await sendChat("zwei");
  [...document.querySelectorAll(".chatseg button")][1].click(); await until(() => S.chatFor.endsWith("|"), "whole assignment");
  await sendChat("drei"); const title = head() === S.a.title; S.chatWhole = false;
  return { expected: "true true true true", got: [first, empty, title, asked.join() === [anna, next, ""].join()].join(" ") };
};
SC.session_log_grows = async () => {
  await open(A1, "assess", anna); S.chatWhole = false; await openChat(false);
  const n = S.chatEvents.length, sub = S.a.submissions[anna], pid = Object.keys(sub.assessment.parts)[0];
  S.a = await afterSaves().update_assessment(S.a.id, anna, { parts: { [pid]: { comment: "Neu " + Date.now() } } }); renderAssignment();
  await until(() => S.chatEvents.length > n, "event");
  return { expected: "true", got: String(document.querySelector("#chatPanel .seslog").textContent.includes(t("ses_changed"))) };
};
SC.assess_without_maximum = async () => {
  await open(A1, "assess");
  const real = window.pywebview.api, asked = [], part = () => S.a.template.blocks.find(b => b.kind === "parts").parts[0], was = part().max;
  window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "assess" ? async () => { asked.push(1); return null; } : real[n] }) };
  part().max = 0; saveAssignment({ template: S.a.template }); await flushSaves();
  const go = label => [...document.querySelectorAll("#modal button")].find(b => b.innerText.includes(label)).click();
  runAssess(["x"]); await until(() => document.querySelector("#mxTasks"), "question");
  const before = asked.length;
  go(t("mx_save")); await wait(600);                     // nothing entered: asked again
  const again = !!document.querySelector("#mxTasks") && !asked.length;
  type(document.querySelector("#mxTasks input"), "7"); go(t("mx_save")); await until(() => asked.length, "assessing");
  const saved = (await server(A1)).template.blocks.find(b => b.kind === "parts").parts[0].max;
  part().max = was; saveAssignment({ template: S.a.template }); await flushSaves();
  return { expected: "0 true 7", got: `${before} ${again} ${saved}` };
};
SC.part_view_grade_stale = async () => {
  await open(A1, "assess"); S.assessMode = "part"; renderAssignment(); await wait(300);
  const card = document.querySelector(".pcard"), before = card.querySelector(".grade").innerText;
  type(card.querySelector("input.num.act"), "10"); await wait(1500);
  const got = card.querySelector(".grade")?.innerText; const a = await server(A1), who = S.a; S.a = a; const want = h("div", {}, shownGrade(anna, { compact: true })).innerText; S.a = who;
  return { expected: want, got, before };
};
SC.own_grade_stale = async () => {
  await open(A1, "assess", anna, "sheet");
  const el = document.querySelector("#finalbar label .act, #finalbar input.act, #finalbar select.act");
  el.focus(); el.value = el.tagName === "SELECT" ? el.options[2].value : "9"; el.dispatchEvent(new Event("change", { bubbles: true })); await wait(1500);
  const read = () => [document.querySelector("#splitList .item.on").innerText.replace(/\s+/g, " "), !!document.querySelector(".sheetflag"), document.querySelector(".sheetgrid").innerText.match(/Endnote[\s\S]{0,80}/)?.[0].slice(0, 80)].join(" | ");
  const got = read(); S.a = await server(A1); renderAssignment(); await wait(200);
  return { expected: read(), got };
};
// points typed in the sheet, the cursor stays in the field: the grade and the blocks worked out from them follow
SC.sheet_numbers_follow = async () => {
  await open(A1, "assess", anna, "sheet");
  const f = document.querySelector(".sheetedit").closest("tr").querySelector("input.num.act"); type(f, "10"); await wait(1500);
  const read = () => [document.querySelector("#splitList .item.on .grade").innerText, document.querySelector("#finalbar .bigrade").innerText, ...[...document.querySelectorAll(".sheetgrid > div")].filter(x => !x.querySelector("textarea")).map(x => x.innerText.replace(/\s+/g, " "))].join(" | ");
  const kept = document.activeElement === f && f.isConnected, got = `${kept} ${read()}`; f.blur(); S.a = await server(A1); renderAssignment(); await wait(200);
  return { expected: `true ${read()}`, got };
};
// points typed, on to the field for the own grade while they are being saved: the grade above it follows once it is left
SC.grade_follows_after_field = async () => {
  await open(A1, "assess"); slow("update_assessment", 300);
  type(document.querySelector("#assessPane .crit input.num.act"), "10"); await wait(450);
  document.querySelector("#finalbar label .act").focus(); await wait(700); document.activeElement.blur(); await wait(1200);
  const got = document.querySelector("#finalbar .bigrade").innerText; renderAssignment();
  return { expected: document.querySelector("#finalbar .bigrade").innerText, got };
};
// leaving a test right after typing in the sheet
SC.sheet_save_paints_over = async () => {
  await open(A1, "assess", anna, "sheet");
  type(document.querySelector(".sheetedit textarea"), "Kommentar"); await wait(250);
  document.querySelector(".atitle .crumb .link").click(); await wait(1500);
  return { expected: `class|${I.cls}`, got: main().dataset.view, view: S.view.type };
};
SC.save_after_switch = async () => {
  await open(A1, "assess");
  type(document.querySelector("#assessPane .crit input.num.act"), "10"); await wait(250);
  S.tab[A2] = "assess"; go({ type: "assignment", id: A2 }); await wait(1500);
  return { expected: A2, got: S.a.id, view: S.view.id, title: document.querySelector("h1").innerText };
};
// the keys held down / a double click on "Bestätigen"
SC.held_ctrl_enter = async () => {
  await open(A1, "texts");
  document.activeElement?.blur?.();
  for (let i = 0; i < 25; i++) { key("Enter", { ctrlKey: true, repeat: i > 0 }, document.body); await wait(33); }
  await wait(800);
  const s = Object.values((await server(A1)).submissions).filter(x => x.transcript_status === "checked").length;
  return { expected: 1, got: s };
};
SC.double_click_confirm = async () => {
  await open(A1, "assess");
  const at = document.querySelector("#stepNext").getBoundingClientRect(), hit = () => document.elementFromPoint(at.left + at.width / 2, at.top + at.height / 2)?.closest("button")?.click();
  hit(); await wait(200); hit(); await wait(1200);
  return { expected: 1, got: Object.values((await server(A1)).submissions).filter(x => x.confirmed).length };
};
// a double click on the teacher's first impression does not confirm the proposal that appears under the mouse
SC.double_click_first_impression = async () => {
  await open(A1, "assess"); const a = await server(A1); a.submissions[anna].teacher_first = null; S.a = a; renderAssignment(); await wait(600);
  type(document.querySelector("#firstNote"), "Ordentlich."); document.activeElement.blur();
  document.querySelector("#stepNext").click(); await until(() => S.a.submissions[anna].teacher_first, "the first impression"); await wait(50);
  const shown = document.querySelector("#stepNext").innerText.trim(); document.querySelector("#stepNext").click(); await wait(1000);
  return { expected: 0, got: Object.values((await server(A1)).submissions).filter(x => x.confirmed).length, shown };
};
// the button that confirms has the focus and Enter is held down
SC.held_enter_on_button = async () => {
  await open(A1, "assess"); document.querySelector("#stepNext").focus();
  // as the browser does it: every keydown that nobody takes is a click on the button that has the focus
  for (let i = 0; i < 40; i++) { const b = document.activeElement; if (key("Enter", { repeat: i > 0 }) && b.tagName === "BUTTON") b.click(); await wait(33); }
  await wait(600);
  return { expected: 1, got: Object.values((await server(A1)).submissions).filter(x => x.confirmed).length };
};
// the AI finishes while the teacher types in "Bewerten"
SC.assess_done_while_typing = async () => {
  await open(A1, "assess");
  const f = document.querySelector("#assessPane textarea"); f.focus();
  for (const sid of [anna, ben, cem]) await api().update_assessment(A1, sid, { confirmed: true });
  refreshEvent(); await wait(1700);
  const during = document.querySelector("#stepNext").innerText.trim(); f.blur(); await wait(1500);
  const got = document.querySelector("#stepNext").innerText.trim(); renderAssignment();
  return { expected: document.querySelector("#stepNext").innerText.trim(), got, during };
};
// language switched: what still speaks the old one
SC.language_switch = async () => {
  await wait(800); const start = document.querySelector("#aiSwitchLab").innerText.trim();
  pausedBox([{ kind: "assess", at: 1 }]); queueBox([{ id: "q", state: "waiting", kind: "assess", fn: "assess_students", count: 2 }]);
  await setLang("en"); await wait(800);
  const got = [["home", document.querySelector("#homeNav").innerText.trim(), t("hm_nav")], ["explain", document.querySelector("#explainBtn").innerText.trim(), t("ex_btn")], ["trace", document.querySelector("#actTrace").textContent.trim(), t("tr_open")],
    ["lock", document.querySelector("#privBtn").innerText.trim(), t("pv_private")], ["ai", document.querySelector("#aiSwitchLab").innerText.trim(), t("ai_sw_off")], ["quick", document.querySelector("#quickBtn").title, t("ph_add")],
    ["AI switch at the start", start, "KI aus"], ["paused", document.querySelector("#actPaused .btn").innerText.trim(), t("pz_resume")], ["queue", document.querySelector("#actQueue summary b").innerText, t("jq_title", { n: 1 })]].filter(([, x, y]) => x !== y);
  return { expected: "[]", got: JSON.stringify(got) };
};
// leaving the start page while it is still being put together
SC.view_overtaken = async () => {
  const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "learning_state" ? async () => { await wait(400); return real.learning_state(); } : real[n] }) };   // a busy computer
  go({ type: "home" }); await wait(50); go({ type: "class", id: I.cls }); await wait(1000);
  return { expected: `class|${I.cls}`, got: main().dataset.view };
};
// an action is answered late: another test is on the screen by then, and stays the open one
SC.action_answered_in_other_test = async () => {
  await open(A1, "assess"); slow("update_assessment", 1200, 1);
  document.querySelector("#stepNext").click(); await wait(100);
  S.tab[A2] = "assess"; go({ type: "assignment", id: A2 }); await wait(2500);
  return { expected: `${A2}, assignment|${A2}, true`, got: `${S.a.id}, ${main().dataset.view}, ${(await server(A1)).submissions[anna].confirmed}` };
};
// a page dropped on a pupil's row while the fast reader is there
SC.pupil_spinner_fast = async () => {
  await open(A1, "subs");
  S.pupilJobs.job1 = ben; pupilBusy(ben, "job1");
  PenPal.onEvents([{ type: "task", lane: "fast", id: "job1", kind: "photos", state: "running", step: "import", i: 0, n: 1 }, { type: "task", lane: "fast", id: "job1", kind: "photos", state: "done" }]); await wait(1500);
  return { expected: 0, got: document.querySelectorAll(".pagechip.busy").length };
};
SC.pupil_spinner_removed_job = async () => {
  await open(A1, "subs");
  S.pupilJobs.job1 = ben; pupilBusy(ben, "job1");
  PenPal.onEvents([{ type: "task", id: "job1", kind: "photos", state: "dropped" }]); await wait(1500);
  return { expected: 0, got: document.querySelectorAll(".pagechip.busy").length };
};
// the job is over before the window knows its number; it failed: no spinner, the row says so
SC.pupil_spinner_quick_failure = async () => {
  await open(A1, "subs"); const real = window.pywebview.api;
  window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "add_photos" ? async () => { PenPal.onEvents([{ type: "task", id: "job1", kind: "photos", state: "error", key: "err_unexpected" }]); return "job1"; } : real[n] }) };
  S.dropKind = "pupil"; S.dropSid = ben; pupilBusy(ben, "drop");
  await PenPal.onDropped({ documents: [], photos: ["/x/a.jpg"], pdfs: [], typed: [], left: [], dropped: ["/x/a.jpg"] }); await wait(800);
  const row = () => document.querySelector(`tr[data-sid="${ben}"]`).classList.contains("dropfail"), marked = row(); await wait(1500);
  return { expected: "0, true, false", got: `${document.querySelectorAll(".pagechip.busy").length}, ${marked}, ${row()}` };
};
SC.create_twice = async () => {
  classForm(); await wait(100); type(document.querySelector("#modal input"), "Neu 9c");
  const b = button(t("create"), document.querySelector("#modal")); b.click(); if (b.isConnected) b.click(); await wait(1500);
  return { expected: 1, got: (await api().list_classes()).filter(c => c.name === "Neu 9c").length };
};
SC.ink_then_checked = async () => {
  await open(A1, "texts"); const pid = S.a.submissions[anna].pages[0];
  btnT(t("tool_pen")).click(); await wait(500);
  const draw = async y => { const c = document.querySelector("canvas.ink"), b = c.getBoundingClientRect(); c.setPointerCapture = () => {};
    const ev = (n, x) => c.dispatchEvent(new PointerEvent(n, { clientX: b.left + x, clientY: b.top + y, buttons: 1, pointerId: 1, bubbles: true })); ev("pointerdown", 50); ev("pointermove", 90); ev("pointerup", 90); };
  await draw(60); await wait(250); document.querySelector("#stepNext").click(); await wait(1500);
  document.querySelectorAll("#splitList .item")[0].click(); await wait(600);
  await draw(120); await wait(1100);
  return { expected: 2, got: (await server(A1)).pages.find(p => p.id === pid).ink.length };
};
// a task without a checklist: the points are adjusted; one judgement against its own reason: left or opened (#230)
SC.cons_points_and_reason = async () => {
  await api().update_assessment(A1, ben, { parts: { A1: { points: 1 } } }); await api().update_assessment(A1, anna, { parts: { A1: { points: 5 } } });
  await open(A1, "assess");
  const pts = sid => S.a.submissions[sid].assessment.parts.A1.points, flags = [
    { kind: "points", part: "A1", expectation: "", reason: "gleich", a: { sid: anna, points: pts(anna), note: "✓ klar" }, b: { sid: ben, points: pts(ben), note: "✓ klar" } },
    { kind: "reason", part: "A1", expectation: "", reason: "passt nicht", a: { sid: anna, points: pts(anna), note: "nur Lob" } }];
  const was = [pts(anna), pts(ben)];
  await api().update_assignment(A1, { consistency: { checked: 2, flags } }); await open(A1, "assess");
  const cards = () => [...document.querySelectorAll(".conscase")], shown = cards()[1]?.innerText.includes("nur Lob");
  [...cards()[1].querySelectorAll("button")].find(b => b.innerText.includes(t("cons_leave"))).click(); await until(() => S.a.consistency.flags[1].resolved, "left");
  cards()[0].querySelectorAll(".consway input")[1].click(); await wait(200);
  [...cards()[0].querySelectorAll("button")].find(b => b.innerText.includes(t("cons_apply"))).click(); await until(() => S.a.consistency.flags[0].resolved, "applied");
  const a = await server(A1);
  return { expected: `true true ${was[0]}`, got: `${was[0] !== was[1]} ${shown} ${a.submissions[ben].assessment.parts.A1.points}` };
};
// the pass mark of the assignment is saved and moves the grades (#43)
SC.pass_mark_set = async () => {
  await open(A1, "assess"); const before = (await server(A1)).results[anna].final.value;
  await open(A1, "setup"); const inp = $("#passAt");
  if (!inp) return { expected: "field", got: `none (${S.a.scale.id})` };
  inp.value = "30"; inp.dispatchEvent(new Event("change", { bubbles: true })); await wait(1500);
  const a = await server(A1), after = a.results[anna].final.value;
  return { expected: "30 true", got: `${a.template.pass_at} ${after > before || before === 10}` };
};
// a step that cannot count moves with the time it usually takes; the next step takes the bar over (#11)
SC.bar_with_known_time = async () => {
  await open(A1, "assess");
  const ev = x => PenPal.onEvents([{ type: "task", id: "zz", kind: "assess", state: "running", ...x }]), w = () => $("#actBar").firstChild.style.width;
  ev({ step: "refs", spent: 0 }); const first = [$("#actBar").classList.contains("indet"), $("#actEta").textContent === t("act_time_unknown")];
  ev({ step: "refs", spent: 10, usual: 20 }); const half = [w(), $("#actBar").classList.contains("indet")];
  await wait(1300); const moved = parseInt(w()) > 50;
  ev({ step: "refs", spent: 30, usual: 20 }); const over = [w(), $("#actEta").textContent === t("act_time_over")];
  ev({ step: "import", i: 1, n: 4 }); await wait(1200); const next = [w(), $("#actEta").textContent];
  PenPal.onEvents([{ type: "task", id: "zz", kind: "assess", state: "done", summary: [] }]);
  return { expected: "true,true 50%,false true 95%,true 25%, 100%", got: `${first} ${half} ${moved} ${over} ${next} ${w()}` };
};
// a choice in the consistency check belongs to that case of that test
SC.cons_pick_other_test = async () => {
  const flag = { part: "A1", expectation: "Dampfmaschine", a: { sid: anna, status: "full" }, b: { sid: ben, status: "missing" }, reason: "x", resolved: null, options: {} };
  for (const id of [A1, A2]) await api().update_assignment(id, { consistency: { checked: 1, flags: [flag] } });
  await open(A1, "assess"); document.querySelectorAll(".consway input")[2].click(); await wait(100);
  const here = document.querySelectorAll(".consway.on").length;
  await open(A2, "assess");
  return { expected: "1, 0", got: `${here}, ${document.querySelectorAll(".consway.on").length}` };
};
// "In die Vorgaben übernehmen" while a job has filled in something the window has not fetched yet
SC.guidance_taken_reverts_ai = async () => {
  await open(A1, "setup");
  const a = await server(A1), base = structuredClone(a.template);
  a.template.blocks[0].parts[0].expectations = "VON DER KI GELESEN";
  await api().update_assignment(A1, { template: a.template, template_base: base });
  await takeIntoGuidance("Aus dem Gespräch."); await wait(300);
  const now = (await server(A1)).template;
  return { expected: "VON DER KI GELESEN | Inhalt zählt.\nAus dem Gespräch.", got: `${now.blocks[0].parts[0].expectations} | ${now.teacher_focus}` };
};
// a new task right after something typed was saved: it is there, and what was typed stays
SC.setup_part_after_typing = async () => {
  await open(A1, "setup");
  add(document.querySelector("#guidanceIn"), " x"); await wait(1000);
  button(t("s_add_part")).click(); await wait(900);
  const shown = [...document.querySelectorAll("#partsEditor input")].some(i => i.value === "A3");
  return { expected: "true, A1 A2 A3, Inhalt zählt. x", got: `${shown}, ${(await server(A1)).template.blocks[0].parts.map(p => p.id).join(" ")}, ${document.querySelector("#guidanceIn").value}` };
};
// "Als einen Text bearbeiten" right after a correction starts from the corrected text
SC.lines_to_whole_text = async () => {
  await open(A1, "texts");
  type(document.querySelectorAll(".ln input")[0], "KORREKTUR"); await wait(100);
  button(t("t_free")).click(); await wait(900);
  return { expected: "KORREKTUR\nZeile zwei", got: document.querySelector(".freetext")?.value };
};
// the pen right after a correction: the line still shows it, the next correction does not take it back
SC.lines_tool_click = async () => {
  await open(A1, "texts");
  const line = i => document.querySelectorAll(".ln input")[i];
  type(line(0), "EINS"); await wait(700); type(line(0), "EINS NEU"); await wait(100);
  btnT(t("tool_pen")).click(); await wait(800);
  const seen = line(0).value;
  type(line(1), "ZWEI"); await wait(900);
  return { expected: "EINS NEU\nZWEI", got: (await server(A1)).submissions[anna].transcript, seen };
};
// a comment typed just before the view is changed is in the other view too
SC.comment_then_view = async () => {
  await open(A1, "assess");
  const f = document.querySelector("#assessPane .crit textarea.act"); type(f, "KOMMENTAR"); await wait(100);
  button(t("qc_view_sheet")).click(); await wait(100);
  const seen = [...document.querySelectorAll(".sheetedit textarea")].some(x => x.value === "KOMMENTAR"); await wait(900);
  return { expected: "true, KOMMENTAR", got: `${seen}, ${(await server(A1)).submissions[anna].assessment.parts.A1.comment}` };
};
// photo view: on to the next photo and back while the first is still being fetched
SC.doc_late_answer = async () => {
  const pages = (await server(A1)).pages, refs = pages.slice(0, 2).map(p => ({ kind: "page", aid: A1, pid: p.id }));
  const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "doc_get" ? async r => { if (r.pid === refs[1].pid) await wait(600); return real.doc_get(r); } : real[n] }) };
  go({ type: "photos" }); await wait(300); openDoc(refs, 0); await wait(600); btnT(t("doc_next") + " (→)").click(); await wait(100); btnT(t("doc_prev") + " (←)").disabled || btnT(t("doc_prev") + " (←)").click(); key("ArrowLeft", {}, document.querySelector(".docview")); await wait(1500);
  return { expected: (await real.doc_get(refs[0])).text, got: S.doc.data.text };
};
// photo view: leaving with text not yet saved asks first
SC.doc_edit_leave = async () => {
  go({ type: "photos" }); await wait(500);
  const refs = (await server(A1)).pages.slice(0, 2).map(p => ({ kind: "page", aid: A1, pid: p.id }));
  openDoc(refs, 0); await wait(600);
  button(t("ph_edit_text"), document.querySelector("#focus")).click(); await wait(200);
  type(document.querySelector(".doctext"), "MEINE KORREKTUR"); await wait(100);
  btnT(t("doc_next") + " (→)").click(); await wait(500);
  const asked = document.querySelector("#modalBg").classList.contains("open"); button(t("cancel"), document.querySelector("#modal"))?.click(); await wait(200);
  return { expected: "true, MEINE KORREKTUR", got: `${asked}, ${document.querySelector(".doctext")?.value}` };
};
// "Aufgabe & Kriterien": the chat's answer arrives (it changed a criterion) while the teacher types the guidance
const chatWhileTyping = async (answer, then) => {
  await open(A1, "setup"); await openChat(true); S.chat = [{ role: "assistant", content: "", tools: [], pending: true }];
  const a = await server(A1), base = structuredClone(a.template);
  a.template.blocks[0].parts[0].expectations = "AUS DEM CHAT";
  await api().update_assignment(A1, { template: a.template, template_base: base });
  slow("get_assignment", answer);
  add(document.querySelector("#guidanceIn"), " EINS"); await wait(50);
  PenPal.onEvents([{ type: "chat", aid: A1, state: "done", changes: [{ kind: "rule", text: "x" }] }]);
  await wait(then); add(document.querySelector("#guidanceIn"), " ZWEI"); await wait(1800);
  const now = (await server(A1)).template;
  return { expected: "Inhalt zählt. EINS ZWEI | same | AUS DEM CHAT", got: `${now.teacher_focus} | ${document.querySelector("#guidanceIn").value === now.teacher_focus ? "same" : document.querySelector("#guidanceIn").value} | ${now.blocks[0].parts[0].expectations}` };
};
SC.chat_answer_while_typing = () => chatWhileTyping(0, 250);
SC.typed_while_chat_answer_is_fetched = () => chatWhileTyping(400, 200);
// a save fails (disk full, folder gone): the teacher is told, locking and going elsewhere work all the same
const failing = name => { const real = window.pywebview.api; window.pywebview = { api: new Proxy({}, { get: (_, n) => n === name ? async () => { await wait(300); throw new Error("[Errno 28] No space left on device"); } : real[n] }) }; };
const told = async () => (await api().notices()).sessions.flatMap(x => x.items).filter(n => n.key === "err_not_saved").length;
SC.failed_save_then_lock = async () => {
  await api().set_pin("1234"); await api().unlock("1234"); await refreshPrivacy(); await wait(500);
  await open(A1, "assess"); failing("update_assessment");
  type(document.querySelector("#assessPane .crit input.num.act"), "10"); await wait(100);
  document.querySelector("#privBtn").click(); await wait(1500);
  return { expected: "locked, told 1", got: `${isPublic() ? "locked" : "names visible"}, told ${await told()}` };
};
SC.failed_save_then_elsewhere = async () => {
  await open(A1, "assess"); failing("update_assessment");
  type(document.querySelector("#assessPane .crit input.num.act"), "10"); await wait(100);
  go({ type: "class", id: I.cls }); await wait(1500);
  return { expected: `class|${I.cls}, told 1`, got: `${main().dataset.view}, told ${await told()}` };
};
// the next change is already waiting behind the one that fails
SC.failed_save_told_with_next_waiting = async () => {
  await open(A1, "assess"); failing("update_assessment");
  const f = document.querySelector("#assessPane .crit input.num.act");
  type(f, "10"); await wait(750); type(f, "9"); await wait(1600);
  return { expected: 2, got: await told() };
};
// the assignment is fetched on a busy computer; meanwhile the teacher types and that is being saved, or saved already
const typedWhileFetched = async save => {
  await open(A1, "assess"); const fetching = slow("get_assignment", 1200, 1); slow("update_assessment", save);
  refreshEvent(); await until(fetching, "the fetch");
  type(document.querySelector("#assessPane .crit input.num.act"), "10"); await wait(100); document.activeElement.blur();
  await wait(1350); const during = S.a.submissions[anna].assessment.parts.A1.points; await wait(2500);
  return { expected: "10, 10, 10", got: `${during}, ${S.a.submissions[anna].assessment.parts.A1.points}, ${document.querySelector("#assessPane .crit input.num.act").value}` };
};
SC.saved_while_view_is_fetched = () => typedWhileFetched(0);
SC.being_saved_while_view_is_fetched = () => typedWhileFetched(1500);
SC.create_assignment_twice = async () => {
  assignmentForm(I.cls2); await wait(100); type(document.querySelector("#modal input"), "Neue Arbeit");
  const b = button(t("create"), document.querySelector("#modal")); b.click(); if (b.isConnected) b.click(); await wait(1500);
  return { expected: 1, got: (await api().list_classes()).find(c => c.id === I.cls2).assignments.length };
};

(async () => {
  const name = P.get("sc"); let row;
  try {
    await until(() => window.PenPal && S.state && S.ref && S.classes.length, "the app"); await wait(500);
    const r = await SC[name]();
    row = { name, result: String(r.expected) === String(r.got) ? "ok" : "FAULT", ...r, errs };
  } catch (e) { row = { name, result: "BROKEN", error: String(e.stack || e), errs }; }
  await fetch("/api/__report", { method: "POST", body: JSON.stringify([row]) });
})();
// an official grid of the syllabus is chosen, changed and brought back (#135)
SC.grid_chosen_changed_reset = async () => {
  const c = await api().create_class("5L", "es_l2", "S5", "es-s4-6", "Gil Horn", "#2F6FDE", "es", "s4-5", "europaeisch");
  const id = (await api().create_assignment(c.id, "Essay", "2026-12-22")).id, real = window.pywebview.api;
  const lit = { key: "cu:2", title: "Literature", total: 30, page: 30, source: "L2", parts: [["Content", 20], ["Writing", 10]].map(([title, max], i) =>
    ({ id: `r2_${i}`, title, max, unit: "BE", aspects: "", levels: [[`${max}`, "very good"], ["0", "nothing"]] })) };
  window.pywebview.api = new Proxy({}, { get: (_, k) => k === "official_grids" ? async x => ({ grids: [...(await real.official_grids(x)).grids, lit], unread: [] }) : real[k] });
  await open(id, "setup"); await wait(600);
  const sel = $("#gridPick select"), before = [...sel.options].map(o => o.value).join();
  sel.value = "cu:2"; sel.dispatchEvent(new Event("change", { bubbles: true })); await wait(1500);
  const b = (await server(id)).template.blocks.find(x => x.grid), chosen = `${b.official} ${b.parts.map(p => p.max)}`;
  const max = $("#view input[type=number], main input[type=number]") || document.querySelector(".stepcard input[type=number]");
  max.value = "15"; max.dispatchEvent(new Event("input", { bubbles: true })); await wait(200);
  const note = !!$("#gridChanged"); $("#gridChanged button").click(); await wait(300);
  [...document.querySelectorAll(".modal button, dialog button, #modal button")].find(x => x.textContent === t("s_grid_use")).click(); await wait(1500);
  const after = (await server(id)).template.blocks.find(x => x.grid).parts.map(p => p.max).join();
  return { expected: "builtin,cu:2 | cu:2 20,10 | true | 20,10 | true", got: [before, chosen, note, after, !$("#gridChanged")].join(" | ") };
};
// a table an older PenPal read: the better reading is shown beside the confirmed one and taken over (#292)
SC.curriculum_table_newer = async () => {
  const real = window.pywebview.api, c0 = S.classes[0], table = fx => [{ page: 5, criteria: [{ name: "Competence 1", covers: "", descriptors: { A: "Excellent", FX: fx } }] }];
  const cu = { id: "cuX", title: "History", items: [], pages: 3, descriptors_state: "confirmed", descriptors_kept: [0], descriptor_tables: table("cut"), descriptor_tables_found: table("cut") };
  const calls = [];
  window.pywebview.api = new Proxy({}, { get: (_, k) =>
    k === "list_classes" ? async () => (await real.list_classes()).map(c => c.id === c0.id ? { ...c, curricula: [cu] } : c)
      : k === "check_curriculum_tables" ? async () => { cu.descriptor_tables_newer = table("cut off no more"); return { newer: ["History"] }; }
        : k === "suggested_curriculum_tables" ? async () => [0]
          : k === "confirm_curriculum_tables" ? async (...x) => { calls.push(x.slice(1)); return {}; } : real[k] });
  TABLES_CHECKED.clear(); S.classes = await api().list_classes();
  go({ type: "class", id: c0.id }); await wait(1800);
  const find = key => [...document.querySelectorAll("button")].find(b => b.textContent.includes(t(key)));
  const offered = !!find("dtab_newer"); find("dtab_newer")?.click(); await wait(600);
  const text = document.body.textContent, both = text.includes("cut off no more") && text.includes(t("dtab_before") + " cut");
  find("dtab_keep")?.click(); await wait(500);
  return { expected: 'true | true | [["cuX",[0],true]]', got: [offered, both, JSON.stringify(calls)].join(" | ") };
};
// where the second opinion differs, the teacher decides (#168)
SC.second_opinion_take_and_keep = async () => {
  await open(A1, "assess");
  const line = (e, status) => ({ expectation: e, status, ai_status: status, quote: "", note: "" });
  S.a = await api().update_assessment(A1, anna, { parts: { A1: { mode: "checklist", checks: [line("Grund", "full"), line("Folge", "full")] } } });
  const other = { [anna]: { open: { A1: [{ i: 0, status: "missing", note: "fehlt" }, { i: 1, status: "partial", note: "kurz" }] }, none: {} } };
  S.a.opinion = structuredClone(other); renderAssignment();
  const shown = () => [...document.querySelectorAll(".q.second")].map(x => x.innerText.trim());
  const first = shown().length, says = shown()[0].includes(t("chk_missing")) && shown()[0].includes("fehlt"), mark = document.querySelectorAll(`#splitList [title="${t("so_mark")}"]`).length;
  button(t("so_take")).click(); await until(() => !shown().length, "taken over");
  const now = (await server(A1)).submissions[anna].assessment.parts.A1;
  let kept = ""; const real = window.pywebview.api;
  window.pywebview = { api: new Proxy({}, { get: (_, n) => n === "keep_first_opinion" ? async (...a) => { kept = a.slice(1).join(); return real.get_assignment(A1); } : real[n] }) };
  S.a.opinion = structuredClone(other); renderAssignment();
  [...document.querySelectorAll(".q.second button")].filter(b => b.innerText === t("so_keep"))[1].click(); await until(() => kept, "kept");
  return { expected: `2 true 1 missing 5 ${anna},A1,1`, got: `${first} ${says} ${mark} ${now.checks[0].status} ${now.points} ${kept}` };
};
// spelling in handwriting is still corrected while reading: said wherever language counts, not with typed work (#296)
SC.spelling_notice_where_language_counts = async () => {
  await open(A1, "assess");
  const notes = () => [...document.querySelectorAll(".spellnote")].filter(x => x.innerText.trim().startsWith(t("spelling_note"))).length;
  const show = (typed, on) => { S.a.pages = [{ id: "p1", student_id: anna, typed, status: "read" }]; S.a.template.language = { mark_errors: on, influence: "deduction" };
    Object.assign(S.a.submissions[anna], { errors: [] }); S.a.submissions[anna].assessment.error_stats = { words: 90, per100: 0, by_mark: {} }; };
  S.a = await api().update_assessment(A1, anna, { parts: { A1: { points: 1 } } });
  show(false, true); renderAssignment(); const hand = notes();
  show(true, true); renderAssignment(); const typedWork = notes();
  S.tab[A1] = "setup"; renderAssignment(); await until(notes, "notice in the task tab"); const task = notes();
  show(false, false); S.a.template.blocks = S.a.template.blocks.filter(b => b.kind === "parts"); renderAssignment(); await wait(100); const off = notes();
  S.a.template.blocks.push({ kind: "grades", id: "lang", name: { de: "Sprache", en: "Language" }, weight: 40, parts: [] }); renderAssignment(); await wait(100);
  const scored = notes(), grey = !!document.querySelector("fieldset.plain:disabled input[role=switch]");
  show(true, true); renderAssignment(); await wait(100);
  const live = !!document.querySelector("fieldset.plain:disabled");
  show(false, true); S.a.submissions[anna].assessment.language_scores = { L1: { grade: null, ai_grade: null, comment: "", by_teacher: true } };
  S.a.template.blocks.at(-1).parts = [{ id: "L1", title: "Ausdruck" }]; S.tab[A1] = "assess"; S.assessView = "edit"; renderAssignment(); await wait(200);
  const mine = document.body.textContent.includes(t("as_by_teacher"));
  return { expected: "1 0 1 0 1 true false true", got: [hand, typedWork, task, off, scored, grey, live, mine].join(" ") };
};
// the setup says which AI engine fits this computer and why; after a failure another one can be chosen (#308)
// what the setup says about the disk and the Turbo is true for this computer (#308): no model although the disk is empty enough;
// the Turbo is worth it where the AI is slow – also with a small graphics card
SC.setup_says_true = async () => {
  startWizard("model", "first");
  await until(() => document.querySelector("[name=aiEngine]") && S.wizard.turbo, "engines");
  const W = S.wizard, plan = W.plan, says = (...k) => k.filter(x => document.body.innerText.includes(t(x, { t: "4 Min." }).slice(0, 40))).join() || "-", got = [];
  W.plan = null; W.advice[W.engine].model = null; renderWizard(); got.push(says("m_none", "m_none_disk"));
  W.advice[W.engine].model = "X"; renderWizard(); got.push(says("m_none", "m_none_disk"));
  W.plan = plan; W.hw.accel = "gpu"; const m = W.models.find(x => x.key === W.jobs.assess);
  m.fit = "slow"; renderWizard(); got.push(says("tb_here_worth", "tb_here_fast"));
  m.fit = "fast"; renderWizard(); got.push(says("tb_here_worth", "tb_here_fast"));
  return { expected: "m_none m_none_disk tb_here_worth tb_here_fast", got: got.join(" ") };
};
// a computer with 8 GB: the setup proposes a small model and says what it cannot do (#315)
SC.small_model_says_its_limits = async () => {
  startWizard("model", "first");
  await until(() => document.querySelector("[name=aiEngine]") && S.wizard.turbo, "engines");
  const says = () => document.body.innerText.includes(t("pl_small", { r: 84 })) && !document.body.innerText.includes(t("m_cpu_note")), before = says();
  Object.assign(S.wizard, await api().recommend_for({ accel: "cpu", vram_gb: 0, ram_gb: 8, disk_free_gb: 300 }, "ollama"), { jobs: null }); renderWizard();
  return { expected: "false Qwen 3.5 · 2B true", got: [before, S.wizard.models.find(m => m.key === S.wizard.jobs.assess)?.name, says()].join(" ") };
};
SC.engine_proposed = async () => {
  startWizard("model", "first");
  const engines = () => [...document.querySelectorAll("label.engine")].filter(x => x.querySelector("[name=aiEngine]"));
  await until(() => engines().length === 3, "engines");
  const said = engines().filter(x => x.innerText.includes(t("eng_recommended"))).map(x => x.querySelector("b").innerText + (x.innerText.includes(t("eng_why_magnitude")) ? "+why" : ""));
  const here = engines().filter(x => x.innerText.includes("GB")).length;
  S.wizard.step = "install"; S.wizard.setup.error = "err_install"; renderWizard();
  (await until(() => button(t("i_other_model")), "another engine")).click();
  await until(() => engines().length === 3, "engines again");
  engines()[0].querySelector("input").click(); await until(() => S.wizard.engine === "ollama" && !S.wizard.engineBusy, "Ollama chosen");
  return { expected: "Magnitude+why 3 ollama null", got: [said.join(), here, S.wizard.engine, String(S.wizard.setup.error)].join(" ") };
};
// "About PenPal" names the parts with licence and author, also those of the Handschrift-Turbo (#314)
SC.about_names_the_parts = async () => {
  await showAbout();
  const rows = [...document.querySelectorAll("table.lic tr")].map(r => r.innerText.replace(/\s+/g, " "));
  const has = (...w) => rows.filter(r => w.every(x => r.includes(x))).length;
  return { expected: "1 1 1 true", got: [has("qrcode", "BSD-3-Clause"), has("McCATMuS", "CC-BY-4.0", "Alix Chagué", "doi.org"), has("Swin", "MIT", "Microsoft"), rows.length > 20].join(" ") };
};
