// Loads web/app.js (and the translations) in Node without a browser: only the pure functions are tested.
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "web");
export function loadApp() {
  const noop = () => {};
  const el = () => ({ addEventListener: noop, append: noop, appendChild: noop, setAttribute: noop, classList: { add: noop, remove: noop, toggle: noop, contains: () => false }, style: {}, dataset: {} });
  const ctx = { console, structuredClone, setTimeout, clearTimeout, setInterval: () => 0, clearInterval: noop, Promise, Date, JSON, Math, Object, Array, Set, Map, RegExp, String, Number };
  ctx.window = ctx;
  ctx.window.I18N = { en: {}, de: {} };
  ctx.document = { addEventListener: noop, createElement: el, createTextNode: s => ({ text: s }), querySelector: () => null, querySelectorAll: () => [], documentElement: el(), body: el() };
  ctx.localStorage = { getItem: () => null, setItem: noop };
  ctx.addEventListener = noop;
  vm.createContext(ctx);
  for (const f of ["i18n.js", "i18n-app.js", "i18n-hints.js"]) vm.runInContext(fs.readFileSync(path.join(web, f), "utf8"), ctx, { filename: f });
  // top-level const/let/function declarations become reachable through this export line
  const src = fs.readFileSync(path.join(web, "app.js"), "utf8") + "\n;globalThis.__app = { S, t, fmtDate, mergeDeep, guessClass, stageOf, nextStep, debouncePatch, flushSaves, saveProblem, h, switchMode, HIST, forgetNamesShown, window, chatApply, sideStart, sidePin, sideAfterNavigation, statusDocked, statusDockClick, goalText, numText, scaleLabels, gradeNumber, histStep, UNDO, undoStep, errorKey, handleEvent, chooseModelsFolder, rememberStep, teacherActive };";
  vm.runInContext(src, ctx, { filename: "app.js" });
  return ctx.__app;
}
