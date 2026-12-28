"""Private / public mode.

public  – no real names leave the Python side: pupils appear as pseudonyms
          ("S-07"), names inside texts are masked, name lines on photos are
          flagged so the window can blur them. Anything that would reveal or
          change identities (export, backup, editing the pupil list …) is locked.
private – everything visible; unlocked with the teacher's PIN, locks again
          after a period without activity.

Honest limit: this protects against people looking at the screen. Files on
disk are protected by the operating system's disk encryption, not by the PIN.
"""

import collections
import copy
import functools
import hashlib
import hmac
import itertools
import json
import os
import random
import re
import time
import unicodedata

from . import config

ITER = 200_000


# --------------------------------------------------------------------------- PIN

def has_pin() -> bool:
    return bool(config.load().get("pin_hash"))


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, ITER).hex()


def set_pin(new: str, old: str | None = None) -> bool:
    s = config.load()
    if s.get("pin_hash") and not check(old or ""):
        return False
    if not re.fullmatch(r"\d{4,8}", new or ""):
        raise ValueError("PIN must be 4–8 digits")
    salt = os.urandom(16)
    s.update(pin_hash=_hash(new, salt), pin_salt=salt.hex())
    config.save(s)
    return True


def remove_pin(old: str) -> bool:
    s = config.load()
    if not check(old):
        return False
    s.pop("pin_hash", None)
    s.pop("pin_salt", None)
    config.save(s)
    return True


def check(pin: str) -> bool:
    s = config.load()
    if not s.get("pin_hash"):
        return True
    return hmac.compare_digest(_hash(pin or "", bytes.fromhex(s["pin_salt"])), s["pin_hash"])


class Session:
    """Remembers whether the window is unlocked (only in memory, never on disk)."""

    def __init__(self):
        self.until = 0.0
        self.fails = 0
        self.blocked_until = 0.0

    def minutes(self) -> int:
        return int(config.load().get("lock_minutes", 15))

    def names_visible(self) -> bool:
        if not has_pin():
            return True  # without a PIN there is nothing to lock (the window suggests setting one)
        return time.time() < self.until

    def verify(self, pin: str) -> dict:
        """Check the PIN – every place that asks for it (unlock, change, remove) goes through here, so guessing is
        slowed down everywhere: after 5 wrong tries one minute's wait."""
        now = time.time()
        if now < self.blocked_until:
            return {"ok": False, "wait": int(self.blocked_until - now) + 1}
        if check(pin):
            self.fails = 0
            return {"ok": True}
        self.fails += 1
        if self.fails >= 5:
            self.blocked_until = now + 60
            self.fails = 0
        return {"ok": False}

    def unlock(self, pin: str) -> dict:
        r = self.verify(pin)
        if r["ok"]:
            self.until = time.time() + self.minutes() * 60
        return r

    def lock(self):
        self.until = 0.0

    def touch(self):
        if self.names_visible() and has_pin():
            self.until = time.time() + self.minutes() * 60

    def state(self) -> dict:
        return {"has_pin": has_pin(), "private": self.names_visible(),
                "seconds_left": max(0, int(self.until - time.time())) if has_pin() else None,
                "minutes": self.minutes()}


# --------------------------------------------------------------------------- pseudonyms & masking

def pseudonyms(cls: dict) -> dict:
    """Stable 'S-07' per pupil and class, numbered in random (not alphabetical) order."""
    ids = [s["id"] for s in cls["students"]]
    known = cls.get("pseudonyms") or {}
    if set(ids) - set(known):
        free = [n for n in range(1, len(ids) + len(known) + 2) if n not in known.values()]
        new = [i for i in ids if i not in known]
        random.Random(cls["id"]).shuffle(new)
        for sid, n in zip(new, free):
            known[sid] = n
    cls["pseudonyms"] = known
    return known


def label(n: int) -> str:
    return f"S-{n:02d}"


# --- the one name recogniser (#58, ADR 0014): in doubt a name is found rather than missed

def words_of(name: str) -> list[str]:
    """The words of a name in reading order: 'Weber, Tom' (a class list's 'Last, First') → ['Tom', 'Weber']."""
    name = unicodedata.normalize("NFC", name or "")
    if "," in name:
        last, _, first = name.partition(",")
        name = f"{first} {last}"
    return [w for w in re.split(r"[\s,;]+", name) if w]


def name_fits(asked: str, name: str) -> bool:
    """Every word asked is a part of the name as the recogniser finds it: any spelling (Mueller = Müller), with a
    genitive (Bauers), half of a double name (Lena in Anna-Lena), 'Last, First' read in order. 'Anna' never fits
    'Johanna'; nothing asked fits nothing."""
    words, rx = words_of(asked), _name_re(_parts_of(name))
    own = {w.lower() for w in words_of(name)}
    found = [bool(rx and rx.fullmatch(w)) for w in words]
    return any(found) and all(f or w.lower() in _LITTLE_WORDS & own for f, w in zip(found, words))


# words of surnames that are ordinary words of a text: alone they are no name (#242)
_LITTLE_WORDS = frozenset("""
    von vom van zu zum zur und der die den dem ter ten te auf aus an am im in af av
    de del della delle dello dei degli di da dal dalla do dos das du des la le las lo los les el al bin ibn""".split())


def _little(words: list[str], i: int) -> bool:
    """Is word i only a little word before the surname ('von' in 'Max von der Heide')? Not a first name or a surname
    of its own: 'Van Nguyen', 'An Thi Nguyen', 'Max Le'."""
    first = i == 0 and words[0][0].isupper() and (len(words) == 2 or words[0] in ("An", "Al"))
    return i < len(words) - 1 and not first and words[i].lower() in _LITTLE_WORDS


def _parts_of(name: str) -> list[str]:
    """Each word and each half of a double name ('Anna-Lena' → Anna-Lena, Anna, Lena); short ones like 'Li' too.
    Little words only with the surname they belong to ('von der Heide', 'Heide')."""
    out, words, start = [], words_of(name), None
    for i, w in enumerate(words):
        if _little(words, i):
            start = i if start is None else start
            continue
        if start is not None:
            out.append(" ".join(words[start:i + 1]))
            start = None
        halves = w.split("-")
        out += [w] + ([h for k, h in enumerate(halves) if k == len(halves) - 1 or h.lower() not in _LITTLE_WORDS] if "-" in w else [])
    return [p for p in out if len(p) >= 2]


def _forms(name: str) -> list[str]:
    """The whole name as a class list or a text may write it: 'Tom Weber', 'Weber Tom', 'Weber, Tom'."""
    w = words_of(name)
    if len(w) < 2:
        return []
    at = len(w) - 1
    while at > 1 and _little(w, at - 1):   # 'Max' + 'von der Heide'
        at -= 1
    first, last = " ".join(w[:at]), " ".join(w[at:])
    return [f"{first} {last}", f"{last} {first}", f"{last}, {first}"]


def name_parts(names) -> list[str]:
    """Every part of every name (also short ones like 'Li' or 'Bo'), longest first."""
    return sorted({p for n in names for p in _parts_of(n)}, key=len, reverse=True)


def _name_parts(cls: dict) -> list[str]:
    return name_parts(s["name"] for s in cls["students"])


MASK = "▇▇▇"
_ACCENT = "[\u0300-\u036f]"   # combining marks: a 'ü' stored as u + ◌̈ (decomposed Unicode)
_ACCENTED: dict[str, str] = {}   # 'u' → 'ùúûüũūŭůűų…': every precomposed letter on that base
for _cp in range(0xC0, 0x250):
    _d = unicodedata.normalize("NFD", chr(_cp))
    if len(_d) > 1 and _d[0].isascii() and _d[0].isalpha() and chr(_cp).islower():
        _ACCENTED[_d[0]] = _ACCENTED.get(_d[0], "") + chr(_cp)
_OWN_LETTERS = {"ł": "l", "ø": "o", "œ": "oe", "æ": "ae", "đ": "d", "ð": "d", "ħ": "h", "ı": "i", "ŧ": "t"}   # no accent to take off (#242)
for _c, _plain in _OWN_LETTERS.items():
    _ACCENTED[_plain[0]] = _ACCENTED.get(_plain[0], "") + _c
_OWN = str.maketrans(_OWN_LETTERS | dict.fromkeys("’‘ʼ´`", "'"))


def _letters(word: str) -> list[str]:
    """A name as its plain letters – the one rule for spellings: accents and umlauts off (Müller → muller),
    'ae/oe/ue' = ä/ö/ü (Mueller → muller), 'ss' = 'ß' (both become 'ß'), ł = l, ø = o, every apostrophe = '."""
    w = unicodedata.normalize("NFD", (word or "").lower())
    w = "".join(c for c in w if not unicodedata.combining(c)).translate(_OWN).replace("ß", "ss")
    out, i = [], 0
    while i < len(w):
        if w[i] in "aou" and w[i + 1:i + 2] == "e":
            out.append(w[i])
            i += 2
        elif w[i:i + 2] == "ss":
            out.append("ß")
            i += 2
        else:
            out.append(w[i])
            i += 1
    return out


def _fold(s: str) -> str:
    """One key for all spellings of a name (Müller, Mueller, Muller; Anna-Lena, Annalena): who owns which part."""
    return re.sub(r"[\s'-]", "", "".join(_letters(s)))


def _letter_re(c: str) -> str:
    if c == "ß":
        return "(?:ss|ß)"
    if c in " -":
        return r"[\s\-]*"
    if c == "'":
        return "['’‘ʼ´`]?"
    if c == ",":
        return r",\s*"
    e = f"{c}e|" if c in "aou" else ""   # Mueller for Müller
    return f"(?:{e}{re.escape(c)}{_ACCENT}*|[{_ACCENTED[c]}])" if c in _ACCENTED else re.escape(c) + _ACCENT + "*"


def _spelling(word: str) -> str:
    """A regex for every spelling of one name, in both directions: Müller = Mueller = Muller = M-u-◌̈-ller,
    Weiß = Weiss, José = Jose; a hyphen or space in the name as any or none, and
    a hyphen inside a longer one (Annalena = Anna-Lena)."""
    letters = _letters(word)
    return ("-?" if len(letters) >= 5 else "").join(_letter_re(c) for c in letters)


def _genitive(word: str) -> str:
    """Lenas, Lena's – and Jonas' only for a name ending in s/x/z, so the quote in 'Lena' stays."""
    return r"(?:s|['’]s|['’])?" if _letters(word)[-1:] in (["s"], ["x"], ["z"], ["ß"]) else r"(?:s|['’]s)?"


_LEFT, _RIGHT = r"(?<![^\W_])", r"(?![^\W_])"   # '_' separates words too ('Lena_Schmidt.jpg')


def _whole(word: str, group: str = "") -> str:
    """One name part up to the end of the word, with its genitive (in a group of its own when asked); the start
    of the word is checked once for all names (_word_start) – much faster on long texts."""
    gen = f"(?P<{group}>{_genitive(word)})" if group else _genitive(word)
    return f"{_spelling(word)}{gen}{_RIGHT}"


def _word_start(alts: list[str]) -> str:
    return f"{_LEFT}(?=[^\\W_])(?:{'|'.join(alts)})"


def _name_re(parts, within_words: bool = False):
    return _compiled(tuple(parts or ()), within_words)


@functools.lru_cache(maxsize=64)
def _compiled(parts: tuple, within_words: bool):
    """The class's names as one regex; within_words also finds them inside words – only for what is shown,
    never for text sent to the AI ('Benutzer' stays for 'Ben')."""
    if not parts:
        return None
    parts = sorted(parts, key=len, reverse=True)
    if within_words:
        inside = [_spelling(p) for p in parts if len(p) >= 3]
        alone = [_whole(p) for p in parts if len(p) < 3]
        return re.compile("|".join(inside + ([_word_start(alone)] if alone else [])), re.I)
    return re.compile(_word_start([_whole(p) for p in parts]), re.I)


def mask_text(text: str, parts: list[str], repl: str = MASK) -> str:
    rx = _name_re(parts)
    return rx.sub(repl, text or "") if rx else (text or "")


def mask_filename(name: str, parts: list[str]) -> str:
    """A file name without the pupils' names, the rest kept to recognise the file: names are hidden also when written
    together or with _ - . ("Lena_Schmidt", "SchmidtLena"); short parts (Li, Bo) only as a word of their own."""
    stem, dot, ext = (name or "").rpartition(".")
    if not dot:
        stem, ext = name or "", ""
    return mask_loose(stem, parts) + (dot + ext if dot else "")


def mask_loose(text: str, parts: list[str]) -> str:
    """Names hidden also inside words ("Lena_Schmidt", "SchmidtLena"); short parts (Li, Bo) only on their own.
    Hides a little too much rather than too little – for things only shown, never saved back."""
    rx = _name_re(parts, within_words=True)
    return rx.sub(MASK, text) if rx else text


# fields that hold a code of PenPal's or an id, never a text: the window and the log act on them ('done' for 'Don', #242)
_CODES = frozenset("""type kind id ids aid cid sid pid class_id student_id student page part state status step phase info
    key ev fn lane tab label role model reader thinks""".split())


def _is_code(k: str, x: dict) -> bool:
    if k == "name":   # of an AI model, or of a tool the assistant used
        return x.get("type") == "ai_model" or "args" in x
    return k in _CODES or k == "what" and "type" in x   # ('what' of a message, not of a text's placeholders)


def in_texts(x, change):
    """change(text) for every text anywhere in a structure – nothing can be forgotten; codes and ids stay."""
    if isinstance(x, str):
        return change(x)
    if isinstance(x, list | tuple):
        return [in_texts(v, change) for v in x]
    if isinstance(x, dict):
        return {k: v if _is_code(k, x) and not _has_fields(v) else in_texts(v, change) for k, v in x.items()}
    return x


def _has_fields(v) -> bool:
    return isinstance(v, dict) or isinstance(v, list) and any(isinstance(i, dict) for i in v)


# a word that may be a file name or an id: with _ or a digit, an extension, or written together (SchmidtLena)
_WORD, _FILE_LIKE = re.compile(r"\S+"), re.compile(r"[_\d]|\.[A-Za-z]{2,5}\b|[a-zß-ÿ][A-ZÀ-Þ]")


def mask_shown(text: str, parts: list[str]) -> str:
    """Running text that is only shown (messages, log, report): a name is hidden as a word of its own, as for the AI –
    'Verkehr' stays for 'Erk' (#270) – and in file names also inside, as mask_loose does."""
    return _WORD.sub(lambda m: mask_loose(m.group(0), parts) if _FILE_LIKE.search(m.group(0)) else m.group(0), mask_text(text, parts))


def mask_shown_all(x, parts: list[str]):
    """mask_shown in every text of a structure (events for the window: progress, queue, live view)."""
    return in_texts(x, lambda s: mask_shown(s, parts))


def to_pseudonyms(text: str, cls: dict) -> str:
    """Every name of the class → that pupil's pseudonym (S-07): whole names first, then a first or last name that
    belongs to one pupil only; a part two pupils share becomes ▇▇▇. For text going to the AI (chat, #34)."""
    rx, repl = _pseudo_re(cls)
    if not rx:
        return text or ""

    def sub(m):   # the genitive stays with the pseudonym: 'Schmidts' → 'S-07s', read back as 'Lena Schmidts'
        alt = int(m.lastgroup[1:])
        return repl[alt] + (m.group(f"g{alt}") or "")
    return rx.sub(sub, text or "")


def _pseudo_re(cls: dict):
    ps = pseudonyms(cls)
    return _pseudo_compiled(tuple((s["id"], s["name"], label(ps.get(s["id"], 0))) for s in cls["students"]))


@functools.lru_cache(maxsize=16)
def _pseudo_compiled(pupils: tuple):
    """Built once per class list (a chat turn masks every message with it)."""
    owners: dict[str, set] = {}
    spelled: dict[str, str] = {}     # one spelling per key, the first one seen
    lbl = {sid: lb for sid, _, lb in pupils}
    for sid, name, _ in pupils:
        for f in _forms(name) + _parts_of(name):
            owners.setdefault(_fold(f), set()).add(sid)
            spelled.setdefault(_fold(f), f)
    subs = [(spelled[k], lbl[next(iter(ids))] if len(ids) == 1 else MASK) for k, ids in owners.items()]
    subs.sort(key=lambda x: len(x[0]), reverse=True)
    if not subs:
        return None, []
    pat = _word_start([f"(?P<n{i}>{_whole(f, f'g{i}')})" for i, (f, _) in enumerate(subs)])
    return re.compile(pat, re.I), [r for _, r in subs]


_LABEL = re.compile(r"(?<![\w-])S-(\d{2,3})(?!\d)")


def from_pseudonyms(text: str, cls: dict, numbers: dict | None = None) -> str:
    """The other way, for showing an answer: S-07 → the pupil's name; with numbers (anonymous marking) → #01, as the
    window shows this pupil."""
    if numbers:
        by_n = {n: f"#{numbers[sid]:02d}" for sid, n in pseudonyms(cls).items() if sid in numbers}
    else:
        by_n = {n: s["name"] for s in cls["students"] for sid, n in pseudonyms(cls).items() if sid == s["id"]}
    return _LABEL.sub(lambda m: by_n.get(int(m.group(1)), m.group(0)), text or "")


def anonymous_numbers(a: dict) -> dict | None:
    """{pupil: number} while this assignment is marked anonymously."""
    return a.get("anon_numbers") if a.get("anonymous") else None


def from_numbers(text: str, cls: dict, numbers: dict) -> str:
    """What the teacher writes while marking anonymously: #01 → S-07."""
    ps = pseudonyms(cls)
    by_n = {n: label(ps[sid]) for sid, n in numbers.items() if sid in ps}
    return re.sub(r"(?<![\w&#])#(\d{1,3})(?!\d)", lambda m: by_n.get(int(m.group(1)), m.group(0)), text)


def anonymous_all(x, cls: dict, numbers: dict):
    """Any structure for the window while marking anonymously: names hidden, pseudonyms as #01."""
    def renumber(v):
        if isinstance(v, str):
            return from_pseudonyms(v, cls, numbers) if "S-" in v else v
        if isinstance(v, list):
            return [renumber(y) for y in v]
        return {k: renumber(y) for k, y in v.items()} if isinstance(v, dict) else v
    return renumber(mask_all(x, _name_parts(cls)))


class PseudoStream:
    """from_pseudonyms for an answer that arrives in pieces: a label cut in two ('S-' + '07') is held back until
    it is complete, so the teacher never sees half a pseudonym."""

    def __init__(self, cls: dict, numbers: dict | None = None):
        self.cls, self.numbers, self.buf = cls, numbers, ""

    def feed(self, piece: str) -> str:
        self.buf += piece
        m = re.search(r"S(-\d{0,2})?$", self.buf)   # a label may still be arriving
        cut = m.start() if m else len(self.buf)
        out, self.buf = self.buf[:cut], self.buf[cut:]
        return from_pseudonyms(out, self.cls, self.numbers)

    def flush(self) -> str:
        out, self.buf = self.buf, ""
        return from_pseudonyms(out, self.cls, self.numbers)


def nameless_part(part: dict, names) -> dict:
    """A task (or a block with the task of the whole text) as the AI reads it: no names in the teacher's words (#260)."""
    return part | {k: mask_text(part[k], names) for k in ("title", "task", "expectations") if isinstance(part.get(k), str)}


def teacher_words_for_ai(tpl: dict, first: dict | None, parts: list[str]) -> tuple[dict, dict | None]:
    """The one way the teacher's own words go to the AI when marking (#59): the guidance for the test, the tasks with
    their expectations (#260) and the first impression's note, names masked. Copies – what is stored stays as the teacher wrote it. (The chat masks its whole
    context on its own, as pseudonyms.)"""
    blocks = [nameless_part(b, parts) | ({"parts": [nameless_part(p, parts) for p in b["parts"]]} if b.get("parts") else {})
              for b in tpl.get("blocks") or []]
    tpl = dict(tpl, teacher_focus=mask_text(tpl.get("teacher_focus") or "", parts), **({"blocks": blocks} if blocks else {}))
    if first:
        first = dict(first, note=mask_text(first.get("note") or "", parts))
    return tpl, first


def contains_name(text: str, parts: list[str]) -> bool:
    rx = _name_re(parts)
    return bool(rx and rx.search(text or ""))


def names_in(text: str, parts: list[str]) -> list[str]:
    """Every name in a text, as written there, in reading order."""
    rx = _name_re(parts)
    return [m.group(0) for m in rx.finditer(text or "")] if rx else []


def same_places(before: str, after: str, parts: list[str], masked: str) -> str | None:
    """`after`, a new version of the sentence `masked` (its original: before), with the names of before in place of its
    ▇▇▇ – only where who is meant is certain: as many names, each between the same words as before. Else None."""
    def around(x):
        w = ["", *re.findall(rf"{MASK[0]}+|[^\W_]+", x.lower()), ""]
        return [(w[i - 1], w[i + 1]) for i in range(1, len(w) - 1) if w[i][0] == MASK[0]]
    names = names_in(before, parts)
    if around(after) != around(masked) or len(names) != len(around(masked)):
        return None
    for n in names:
        after = re.sub(f"{MASK[0]}+", lambda _, n=n: n, after, count=1)
    return after


def original_words(text: str, quote: str, parts: list[str]) -> str | None:
    """A quote from the masked text as it stands in the pupil's own: every ▇▇▇ is the name written there. Line breaks
    and punctuation between the words may differ. None: these words are not in the text."""
    rx = _name_re(parts)
    words = re.findall(rf"{MASK[0]}+|[^\W_]+", quote or "")
    if not rx or not words:
        return None
    name = rf"(?:{rx.pattern})"
    found = re.search(r"[\W_]+".join(name if w[0] == MASK[0] else re.escape(w) for w in words) + "[.!?…]*",
                      (text or "").replace("-\n", ""), re.I)
    return " ".join(found.group(0).split()) if found else None


def masker(cls: dict, private: bool):
    """A function that hides the class's pupil names in a text – identity in private mode."""
    if private:
        return lambda s: s
    parts = _name_parts(cls)
    return lambda s: mask_text(s or "", parts)


def public_class(cls: dict) -> dict:
    c = copy.deepcopy(cls)
    ps = pseudonyms(cls)
    for s in c["students"]:
        s["name"] = label(ps.get(s["id"], 0))
    c["masked"] = True
    return c


HEAD_SHARE = 0.22  # the head of a page – where the name usually stands


def cover_names(img, lines: list[dict], parts: list[str], text: str = "", first: bool = False) -> bool:
    """Grey bars over the lines of a photo that contain a pupil's name – one look everywhere. Without line positions
    from the reader (or with a name in the text that no line holds), the head of the page is covered in full: on a
    submission's first page always, on others when the text holds a name (#61, ADR 0014). Returns True when the head
    was covered that way, so the teacher can be told."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    boxed = [l for l in lines or [] if l.get("box")]
    in_lines = any(contains_name(l.get("text", ""), parts) for l in boxed)
    if (not boxed and (first or contains_name(text, parts))) or (boxed and not in_lines and contains_name(text, parts)):
        d.rectangle([0, 0, img.width, img.height * HEAD_SHARE], fill=(201, 201, 201))
        head = True
    else:
        head = False
    for l in boxed:
        if contains_name(l.get("text", ""), parts):
            x1, y1, x2, y2 = l["box"]
            pad = (y2 - y1) * .3
            d.rectangle([(x1 - .01) * img.width, (y1 - pad) * img.height, (x2 + .01) * img.width, (y2 + pad) * img.height],
                        fill=(201, 201, 201))
    return head


def cover_shown(img, rec: dict, parts: list[str]) -> None:
    """A photo shown while names are hidden. Not read yet, or read without positions: nobody knows whether a name stands
    there, so the head is covered on every page (#242) – except on typed files, whose text is exact."""
    cover_names(img, rec.get("lines"), parts, rec.get("text", ""), first=not rec.get("typed"))


def _mask_all(x, rx):
    return in_texts(x, lambda s: rx.sub(MASK, s))


def mask_all(x, parts: list[str]):
    """Any structure (chat entries with their tool calls, undo steps …) with every name in every text hidden."""
    rx = _name_re(parts)
    return _mask_all(x, rx) if rx else x


def public_assignment(a: dict, cls: dict) -> dict:
    """Copy of an assignment for display in public mode: no names anywhere."""
    parts = _name_parts(cls)
    rx = _name_re(parts)
    a = copy.deepcopy(a)
    for p in a.get("pages", []):
        p["detected_name"] = None
        for l in p.get("lines") or []:
            if contains_name(l.get("text", ""), parts) or contains_name(l.get("ai", "") or "", parts):
                l["has_name"] = True  # the window covers this line on the photo
        p["original"] = mask_filename(p.get("original", ""), parts)  # "Geo Anna.docx" → "Geo ▇▇▇.docx"
    for e in a.get("trash", []):  # the bin: file names as above, and only what the list needs
        e["name"] = ", ".join(mask_filename(x, parts) for x in e.get("name", "").split(", "))
        e["pages"] = [{"student_id": q.get("student_id"), "typed": q.get("typed")} for q in e.get("pages", [])]
        e.pop("subs", None)
    a.pop("chat", None)  # conversations from private mode stay private
    if rx:  # the teacher's own settings are sent back when edited – they stay as they are
        keep = {k: a.pop(k) for k in ("template", "curriculum_refs", "materials", "content_docs") if k in a}
        a = _mask_all(a, rx) | keep
    a["masked"] = True
    return a


# --- an edited masked text back into the original (#241)

class MaskUnmatched(Exception):
    """A ▇▇▇ in an edit or undo step cannot be matched to the name it stood for: nothing is saved, the teacher is told."""


def has_mask(x) -> bool:
    if isinstance(x, str):
        return MASK[0] in x
    return any(has_mask(v) for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()))


def unmask(new, sources: list[list[tuple]], parts: list[str]):
    """What the window sends back (a text, a patch, an undo step) with every ▇▇▇ turned into the very name it stood for.
    sources: originals it may come from, as pairs (original, as the window showed it), the better known list first.
    An unchanged value is that original; a changed one is aligned with it, so a ▇▇▇ that was in the original stays, and a
    list is matched by its content, not by position. No match or more than one: MaskUnmatched."""
    if not has_mask(new):
        return new
    if isinstance(new, dict):
        same = _distinct(o for o, shown in sources[0] if shown == new) if sources else []
        if len(same) == 1:
            return copy.deepcopy(same[0])
        return {k: unmask(v, [[(o[k], shown[k]) for o, shown in src if isinstance(o, dict) and k in o] for src in sources], parts)
                for k, v in new.items()}
    rx = _name_re(parts)
    for src in sources:
        found = _distinct(o for o, shown in src if shown == new) \
            or _distinct(x for o, shown in _closest(new, src, rx) if (x := _aligned(new, o, rx if shown != o else None)) is not None)
        if len(found) > 1:
            break
        if found:
            return copy.deepcopy(found[0])
    raise MaskUnmatched("a masked name could not be matched")


def _closest(new, src: list[tuple], rx) -> list[tuple]:
    """Of the originals that hold the same names in the same order only the one most like `new`: a line corrected ten
    times is ten states, and aligning each of them takes long."""
    if len(src) < 2:
        return src
    def pieces(x):
        return collections.Counter(json.dumps(v, sort_keys=True) for v in (x if isinstance(x, list) else str(x).split()))
    want, best = pieces(new), {}
    for o, shown in src:
        names = tuple(rx.findall(json.dumps(o, ensure_ascii=False).replace("\\n", " "))) if rx else ()
        like = (want & pieces(shown)).total()
        if names not in best or like >= best[names][0]:
            best[names] = like, (o, shown)
    return [pair for _, pair in best.values()]


def _distinct(xs) -> list:
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


_TOKEN = re.compile(rf"{MASK}|{MASK[0]}|\w+|[^\w\s]")


def _tokens(x, rx=None) -> list[tuple]:
    """A value as (what the window shows, what is stored) in reading order; rx: the names shown as ▇▇▇."""
    if isinstance(x, str):
        out, at = [], 0
        for m in rx.finditer(x) if rx else ():
            out += [(t, t) for t in _TOKEN.findall(x[at:m.start()])] + [(MASK, m.group(0))]
            at = m.end()
        return out + [(t, t) for t in _TOKEN.findall(x[at:])]
    if isinstance(x, list):
        return [t for v in x for t in [(("item",), None), *_tokens(v, rx)]]
    if isinstance(x, dict):
        return [t for k in sorted(x) for t in [(("key", k), None), *_tokens(x[k], rx)]]
    return [(x, None)]


def _aligned(new, old, rx):
    """`new` with the names of `old` in place of its ▇▇▇ – None when one of them has no or no clear counterpart."""
    a, b = _tokens(old, rx), [t for t, _ in _tokens(new)]
    # the same beginning and end need no search; the margin keeps repeated words next to the change in it
    n, top, end = min(len(a), len(b)), 0, 0
    while top < n and a[top][0] == b[top]:
        top += 1
    while end < n - top and a[-1 - end][0] == b[-1 - end]:
        end += 1
    top, end = max(0, top - 60), max(0, end - 60)
    names = [stored for _, stored in a[:top]] + _match(a[top:len(a) - end], b[top:len(b) - end]) + [stored for _, stored in a[len(a) - end:]]
    found = [n for t, n in zip(b, names) if isinstance(t, str) and MASK[0] in t]
    return None if None in found else _fill(new, iter(found))


# words that stand beside any name: alone they do not say whose ▇▇▇ it is
_COMMON = frozenset("""
    der die das den dem des ein eine einen einem einer und oder aber auch als wie so ist sind war waren wird hat haben kann
    er sie es ihr sein seine ihre mit von zu zum zur in im an am auf für bei nach aus dass weil nicht noch nur sehr
    the a an and or but also as is are was were has have can he she it his her their with of to in on at for from by that not very
    le la les un une et ou mais aussi est sont a ont il elle son sa ses avec de du des à au en pour que ne pas très""".split())
_FULL, _LITTLE = 100, 4       # what a match counts: a name or telling word – a common or repeated word (staying together: 1)
_CLEAR = 75                   # so much better than with any other name: about one telling word


def _match(a: list[tuple], b: list) -> list:
    """For each ▇▇▇ in b the name it stands for in the best alignment with a (most in common, neighbours that stay together
    count a little extra, its own sentence twice), else None – also when another name would fit nearly as well."""
    la, lb = len(a), len(b)
    low = float("-inf")
    words = collections.Counter(t.lower() for t, stored in a if isinstance(t, str) and stored == t and t[0].isalnum())
    telling = {w for w, n in words.items() if n == 1 and w not in _COMMON}
    several = len({stored for t, stored in a if t == MASK}) > 1
    if several and telling and telling.isdisjoint(t.lower() for t in b if isinstance(t, str)):
        return [None] * lb    # nothing of the text is left that could say who is who

    def worth(t, stored) -> int:
        if isinstance(t, tuple):
            return 0          # structure
        if not isinstance(t, str) or MASK[0] in t or t.lower() in telling:
            return _FULL
        return _LITTLE if t[0].isalnum() else 0
    value = [worth(*t) for t in a]

    def around(tokens, at) -> tuple:
        """The telling words left and right of a ▇▇▇, up to the next one – and its whole sentence, if that says something."""
        def side(step) -> list:
            out, k = [], at + step
            while 0 <= k < len(tokens) and isinstance(t := tokens[k], str) and t not in ".!?":
                out.append(t.lower())
                k += step
            return out
        left, right = side(-1), side(1)
        near = [telling.intersection(itertools.takewhile(lambda t: MASK[0] not in t, x)) for x in (left, right)]
        says = any(t in words and t not in _COMMON for t in left + right)
        return *near, (left, right) if says else None
    shown = [t for t, _ in a]
    sentences = {i: around(shown, i) for i, t in enumerate(shown) if isinstance(t, str) and MASK[0] in t}

    def table(eq, value):
        """best[i][j]: of the first i and j tokens; ends[i][j]: of those ending with the pair i, j."""
        best, ends = [[0] * (lb + 1)], [[low] * (lb + 1)]
        for i in range(la):
            up, row, end, v = best[-1], [0], [low], value[i]
            for j in range(lb):
                e = max(up[j], ends[-1][j] + 1) + v if eq(i, j) else low
                end.append(e)
                row.append(max(e, up[j + 1], row[j]))
            best.append(row)
            ends.append(end)
        return best, ends
    best, ends = table(lambda i, j: a[i][0] == b[j], value)
    back, starts = table(lambda i, j: a[la - 1 - i][0] == b[lb - 1 - j], value[::-1])
    total, out = best[la][lb], []
    for j, t in enumerate(b):
        if not (isinstance(t, str) and MASK[0] in t):
            out.append(None)
            continue
        fits: dict[str, tuple] = {}      # name → (how good the best alignment is in which it stands here, that plus its own sentence)
        beside_it: dict[str, int] = {}   # name → how many telling words of its own sentence stand here
        before, after, sentence = around(b, j)
        for i, (left, right, whole) in sentences.items():
            if shown[i] == t:
                fit = ends[i + 1][j + 1] + starts[la - i][lb - j] - value[i]
                name, own = a[i][1], len(left & before) + len(right & after) + (whole is not None and whole == sentence)
                fits[name] = max(fits.get(name, (low, low)), (fit, fit + _FULL * own))
                beside_it[name] = max(beside_it.get(name, 0), own)
        left_out = any(best[i][j] + back[la - i][lb - j - 1] == total for i in range(la + 1))
        name = max(fits, key=lambda n: fits[n][1], default=None)
        clear = name is not None and not left_out and fits[name][0] > total - _LITTLE and all(
            fits[n][1] <= fits[name][1] - _CLEAR and beside_it[n] <= beside_it[name] for n in fits if n != name)
        out.append(name if clear else None)
    order = iter(stored for t, stored in a if isinstance(t, str) and MASK[0] in t)
    if not all(name in order for name in out if name):   # sentences or just their words swapped? The text cannot say
        return [None] * lb
    return out


def _fill(x, names):
    """x with each ▇▇▇ replaced by the next name, in the order of _tokens."""
    if isinstance(x, str):
        return re.sub(f"{MASK}|{MASK[0]}", lambda m: next(names), x)
    if isinstance(x, list):
        return [_fill(v, names) for v in x]
    if isinstance(x, dict):
        filled = {k: _fill(x[k], names) for k in sorted(x)}
        return {k: filled[k] for k in x}
    return x
