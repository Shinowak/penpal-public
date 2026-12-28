// Every text the interface uses must exist in English AND German – otherwise the teacher sees a raw key.
// Checks: keys used in app.js / index.html exist in both languages; both languages have the same keys;
// no key is defined twice (a second one silently overwrites the first text, #81).
// Run: node tools/check_i18n.mjs   (exit code 1 on problems – used by the automatic checks on GitHub)
import fs from "node:fs";
import vm from "node:vm";
import { duplicateKeys, I18N_FILES } from "./i18n_keys.mjs";

const web = new URL("../web/", import.meta.url);
const ctx = { window: { I18N: { en: {}, de: {} } } };
vm.createContext(ctx);
const sources = Object.fromEntries(I18N_FILES.map(f => [f, fs.readFileSync(new URL(f, web), "utf8")]));
for (const src of Object.values(sources)) vm.runInContext(src, ctx);
const { en, de } = ctx.window.I18N;
const app = fs.readFileSync(new URL("app.js", web), "utf8") + fs.readFileSync(new URL("index.html", web), "utf8");

// keys: every "word_word" string literal that looks like a translation key (dynamic keys are listed as prefixes)
const DYNAMIC = /^(why_|what_|job_|th_|tab_|sf_|chk_|cons_|ln_area_|ln_act_|ex_|ph_s_|snap_|gl_st_|q_fix_|ac_|st_|va_|key_)/;
// event names from the background ("st === 'qc_done'") and key prefixes ("gl_st_" + …) are no texts
const events = new Set([...app.matchAll(/\bst(?:ep)? === "([a-z0-9_]+)"/g)].map(m => m[1]));
const used = new Set([...app.matchAll(/["'`]([a-z][a-z0-9]{0,6}_[a-z0-9_]+)["'`]/g)].map(m => m[1])
  .filter(k => !k.endsWith("_") && !events.has(k)));
const problems = [];
for (const k of used) {
  if (k in en || k in de || DYNAMIC.test(k)) {
    if (!(k in en)) problems.push(`missing in English: ${k}`);
    if (!(k in de)) problems.push(`missing in German: ${k}`);
  }
}
const known = new Set([...Object.keys(en), ...Object.keys(de)]);
const unknown = [...used].filter(k => !known.has(k) && !DYNAMIC.test(k) && /^(h|t|s|as|qc|gd|fi|ft|tr|nt|ph|pv|cf|sb|act|set|c|f|a|p|ex|dp|bk|gl|nx|un|re|keys|doc|rb|pin|ln|mod|sc)_/.test(k));
for (const k of unknown) problems.push(`used but not translated at all: ${k}`);
for (const k of Object.keys(en)) if (!(k in de)) problems.push(`English only: ${k}`);
for (const k of Object.keys(de)) if (!(k in en)) problems.push(`German only: ${k}`);
for (const d of duplicateKeys(sources)) problems.push(`defined twice – ${d}`);
if (problems.length) { console.error(problems.sort().join("\n")); console.error(`\n${problems.length} problem(s)`); process.exit(1); }
console.log(`i18n ok – ${known.size} keys, ${used.size} used in the interface`);
