// The whole way of a teacher through the app, by the buttons on the screen: class → test → photos → texts → assess → hand
// out. Run by tools/ui/walk.py; every step waits for what it needs (no fixed pauses) and reports to the bridge. A button
// counts only when the teacher could really click it; every error of the window or of the program ends in a failure.
const tell = (state, extra = {}) => fetch("/api/__report", { method: "POST", body: JSON.stringify([{ state, ...extra }]) });
const errors = [];
addEventListener("error", e => errors.push(String(e.message)));
addEventListener("unhandledrejection", e => errors.push(String(e.reason)));
const logged = console.error;
console.error = (...a) => { errors.push(a.map(String).join(" ")); logged(...a); };
const fetched = window.fetch;
window.fetch = async (...a) => {  // an error in the program comes back as {"__error"}
  const r = await fetched(...a);
  if (String(a[0]).startsWith("/api/")) { const got = await r.clone().json().catch(() => null); if (got?.__error) errors.push(`${a[0]}: ${got.__error}`); }
  return r;
};
const { guidance: GUIDANCE, thinking: THINKING } = JSON.parse(new URLSearchParams(location.search).get("walk"));
let step = "start";
async function until(cond, what, ms = 30000) {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise(r => setTimeout(r, 60))) {
    const got = await cond();
    if (got) return got;
  }
  throw new Error(`waited in vain for: ${what} (button bottom right: ${document.querySelector("#stepNext")?.innerText})`);
}
const $1 = q => document.querySelector(q);
const button = (label, root = document) => [...root.querySelectorAll("button")].find(b => b.offsetParent && !b.disabled && b.innerText.trim() === label);
function reachable(b) {  // on the screen and not covered; scrolling down to it is fine, sideways is not
  b.scrollIntoView({ block: "nearest" });
  for (let n = b.parentElement; n; n = n.parentElement) n.scrollLeft = 0;
  const r = b.getBoundingClientRect(), top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return b.contains(top);
}
const click = find => until(() => { const b = find(); return b && !b.disabled && reachable(b) && (b.click(), true); }, String(find));
const press = (label, root) => until(() => { const b = button(label, root?.() || document); return b && reachable(b) && (b.click(), true); }, `button "${label}"`);
const type = (el, text) => { el.focus(); el.value = text; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); };
const dialog = () => $1("#modal");
const subs = () => Object.values(S.a?.submissions || {});
const next = label => until(() => { const b = $1("#stepNext"); return b && b.innerText.trim() === label && reachable(b) && (b.click(), true); }, `next step "${label}"`);
const done = async name => { await tell(name); step = name; };

(async () => {
  try {
    await until(() => window.PenPal && S.state && S.ref, "the app");
    // 1 class
    await click(() => $1("#emptyNewClass") || $1("#newClassBtn"));
    const names = await until(() => dialog().querySelector("textarea"), "class dialog");
    type(dialog().querySelector("input[type=text]"), "Test 8a");
    type(names, "Anna Berg\nBen Kaya");
    await press(t("create"), dialog);
    await until(() => S.view.type === "class" && S.classes.length === 1, "the new class");
    await done("class");
    // 2 test with one task and the teacher's guidance
    await click(() => $1("#newAssignBtn"));
    await until(() => dialog().querySelector("h2")?.innerText === t("new_assignment"), "test dialog");
    type(dialog().querySelector("input[type=text]"), "Industrialisierung");
    await press(t("create"), dialog);
    await until(() => S.a && $1("#guidanceIn"), "the test");
    // one task: the others of the starting template go, the fields of the first are filled in
    const tasks = () => S.a.template.blocks.find(b => b.kind === "parts").parts;
    while (tasks().length > 1) {
      const n = tasks().length;
      await click(() => [...document.querySelectorAll(`[data-drop=tasks] button[title="${t("s_remove_part")}"]`)].at(-1));
      await until(() => tasks().length < n, "a task removed");
    }
    const card = await until(() => $1("[data-drop=tasks]"), "the task's fields");
    type(card.querySelector("input[type=number]"), "10");
    type(card.querySelector("textarea"), "Nenne zwei Gründe für die Industrialisierung.");
    const ewh = await until(() => [...document.querySelectorAll("#main textarea[rows='6']")].find(x => x.offsetParent), "the field for expectations");
    type(ewh, "- Dampfmaschine genannt\n- Kohle und Eisen genannt");
    type($1("#guidanceIn"), GUIDANCE);
    await flushSaves();
    await done("test");
    // 3 photos: read and given to their pupils by the name on the page
    await next(t("sb_go", { step: t("tab_subs") }));
    await next(t("next_photos"));
    await press(t("up_go"), dialog);
    await until(() => S.a.pages.length === 2 && S.a.pages.every(p => p.status === "read" && p.student_id), "both pages read and sorted");
    await done("photos");
    // 4 texts checked
    await next(t("sb_go", { step: t("tab_texts") }));
    for (let left = 2; left > 0; left--) {
      await until(() => subs().filter(s => s.transcript && s.transcript_status !== "checked").length === left, `${left} open texts`);
      const sid = S.sel[S.a.id], lines = S.a.pages.find(p => p.student_id === sid).text.split("\n").filter(Boolean);
      await until(() => {  // the teacher sees what is confirmed
        const col = $1(".rightcol"), seen = col?.offsetParent && [col.innerText, ...[...col.querySelectorAll("input, textarea")].filter(x => x.offsetParent).map(x => x.value)].join("\n");
        return seen && lines.length === 2 && lines.every(x => seen.includes(x));
      }, "the text on the screen");
      await new Promise(r => setTimeout(r, 600));  // nobody has read it sooner: PenPal takes no check before that
      await next(t("sb_mark_next"));
    }
    await until(() => subs().every(s => s.transcript_status === "checked"), "all texts checked");
    await done("texts");
    // 5 assess: the thinking choice, the run, the teacher's first word, confirm
    await next(t("sb_go", { step: t("tab_assess") }));
    await click(() => $1(".seg.think button:last-child"));
    await until(() => S.a.assess_thinking.level === THINKING && $1(".seg.think button:last-child.on"), `thinking: ${THINKING}`);
    await next(t("as_run", { n: 2 }));
    await until(() => subs().length === 2 && subs().every(s => s.assessment) && S.runKind !== "assess", "both assessed");
    if (subs().some(s => s.confirmed)) throw new Error("confirmed without the teacher");
    for (let n = 1; n <= 2; n++) {
      await until(() => {
        if (subs().filter(s => s.confirmed).length >= n) return true;
        const b = $1("#stepNext"), note = $1("#firstNote");
        if (b?.innerText.trim() === t("fi_save") && note) { if (!note.value) type(note, "Solide Arbeit."); b.click(); }
        else if ([t("as_confirm"), t("qc_take")].includes(b?.innerText.trim()) && reachable(b)) b.click();
        return false;
      }, `confirmed: ${n}`);
    }
    if (subs().some(s => s.teacher_first && s.teacher_first.note !== "Solide Arbeit.")) throw new Error("the teacher's first note was changed");
    await done("assess");
    // 6 hand out
    await next(t("sb_go", { step: t("tab_export") }));
    let ready = false;  // PenPal's own word that every file is written
    const onEvents = PenPal.onEvents;
    PenPal.onEvents = evs => { ready ||= JSON.stringify(evs).includes('"exported"'); return onEvents(evs); };
    await next(t("ex_run"));
    await until(() => ready, "the files", 120000);
    await until(() => button(t("ex_open")), "the button that opens the folder");
    await done("export");
    await tell("DONE", { errors });
  } catch (e) { await tell("FAILED", { after: step, error: String(e), errors }); }
})();
