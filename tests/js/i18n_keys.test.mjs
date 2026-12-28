// A translation key defined twice silently overwrites the first text (#81) – the check must find both kinds.
import { test } from "node:test";
import assert from "node:assert/strict";
import { duplicateKeys, I18N_FILES } from "../../tools/i18n_keys.mjs";

const app = `(function () {
const en = { ov_none: "No grades yet.", a_b: "x: y, z_q: 1" };
const de = { ov_none: "Noch keine Noten.", a_b: "x" };
Object.assign(window.I18N.en, en); Object.assign(window.I18N.de, de); })();`;
const base = `window.I18N = { en: { ov_none: "No separate graphics card", c_d: 'it\\'s' }, de: { ov_none: "Keine", c_d: "d" } };`;

test("a key in two files is found, with both places", () => {
  assert.deepEqual(duplicateKeys({ "i18n.js": base, "i18n-app.js": app }),
    ["en: ov_none in i18n.js and i18n-app.js", "de: ov_none in i18n.js and i18n-app.js"]);
});

test("a key twice in the same file is found; words in texts are no keys", () => {
  const twice = `window.I18N = { en: { a_b: "1", c_d: "z_q: 2", a_b: "3" }, de: { a_b: "1", c_d: "2" } };`;
  assert.deepEqual(duplicateKeys({ "i18n.js": twice }), ["en: a_b twice in i18n.js"]);
});

test("the real translation files have no duplicate", async () => {
  const fs = await import("node:fs");
  const web = new URL("../../web/", import.meta.url);
  const files = Object.fromEntries(I18N_FILES.map(f => [f, fs.readFileSync(new URL(f, web), "utf8")]));
  assert.deepEqual(duplicateKeys(files), []);
});
