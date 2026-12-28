// Finds translation keys defined more than once – in one file, or in two files (the later file silently wins, #81).
// Used by tools/check_i18n.mjs and tests/js/i18n_keys.test.mjs.

/** The translation files, in the order the window loads them (a later file wins) – listed here only. */
export const I18N_FILES = ["i18n.js", "i18n-app.js", "i18n-hints.js"];

// strings and comments become empty, so a "word:" inside a text is never taken for a key
const blank = src => src.replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`/g,
  m => m.startsWith("/") ? "" : '""');

// the keys of each language object ("en: {" or "const en = {"), in order, only at its own level
function keysByLang(src) {
  const s = blank(src), out = { en: [], de: [] };
  for (const m of s.matchAll(/\b(en|de)\s*[:=]\s*\{/g)) {
    let depth = 0, i = m.index + m[0].length - 1, start = i + 1;
    for (; i < s.length; i++) {
      if (s[i] === "{" || s[i] === "[" || s[i] === "(") depth++;
      else if (s[i] === "}" || s[i] === "]" || s[i] === ")") { if (--depth === 0) break; }
    }
    const body = s.slice(start, i);
    let level = 0, last = 0;
    for (let j = 0; j <= body.length; j++) {  // split the top level at commas
      const c = body[j];
      if (c === "{" || c === "[" || c === "(") level++;
      else if (c === "}" || c === "]" || c === ")") level--;
      else if ((c === "," && level === 0) || j === body.length) {
        const k = body.slice(last, j).match(/^\s*([A-Za-z_$][\w$]*)\s*:/);
        if (k) out[m[1]].push(k[1]);
        last = j + 1;
      }
    }
  }
  return out;
}

/** files: {name: source} in load order → ["en: key twice in f.js", "de: key in a.js and b.js", …] */
export function duplicateKeys(files) {
  const problems = [];
  for (const lang of ["en", "de"]) {
    const where = new Map();  // key → first file
    for (const [name, src] of Object.entries(files)) {
      const seen = new Set();
      for (const k of keysByLang(src)[lang]) {
        if (seen.has(k)) problems.push(`${lang}: ${k} twice in ${name}`);
        else if (where.has(k)) problems.push(`${lang}: ${k} in ${where.get(k)} and ${name}`);
        seen.add(k);
        if (!where.has(k)) where.set(k, name);
      }
    }
  }
  return problems;
}
