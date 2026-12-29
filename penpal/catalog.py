"""Which handwriting-capable model fits which computer.

Numbers come from our own tests on real pupils' pages (see docs/model-tests.md).
`need_gb` = memory the model needs to run at full speed (weights + image part +
a small working area). `download_gb` = size of the download.
"""

# quality: 1..5 judgement (used to pick the assessing model; reading quality is in NOTES → our_test)
# open_source: True only for OSI-approved licences (Apache-2.0, MIT)
# small: for computers with 8 GB, proposed only where no other model runs well (#315). It works without thinking (it finds no
# end) and says what it cannot do: read = % of the words recognisable on untidy pages; sec = seconds per page we measured on
# four processor cores and on a graphics card, and what we expect on a Mac with 8 GB.
MODELS = [
    {
        # OpenAI's open model: a good all-rounder for the ASSISTANT (conversation, explanations, looking things up).
        # Text only – it cannot see photos, so it never reads handwriting and is not offered for assessing.
        "key": "gpt-oss-20b",
        "think": {"medium": "medium", "high": "medium"},  # "high" thought past 6000 tokens without an answer (#161)
        "pull": "gpt-oss:20b",
        "aliases": ["gpt-oss:20b-64k"],
        "name": "gpt-oss · 20B",
        "family": "OpenAI",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 13.8,
        "need_gb": 14.5,
        "moe": True,
        "quality": 4,
        "tested": False,
        "text_only": True,
    },
    {
        "key": "qwen38-q4",
        "think": {"medium": "medium", "high": "xhigh"},
        "pull": "qwen3.8:latest",
        "like": "qwen38-q3",  # same model, less compressed: speed and reading worked out from our measurement of it
        "name": "Qwen 3.8 · 27B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 18.0,
        "need_gb": 20.5,
        "moe": False,
        "quality": 5,
        "tested": False,
    },
    {
        "key": "qwen38-q3",
        "think": {"medium": "medium", "high": "xhigh"},  # measured #161: medium ≈ 1000 tokens, xhigh ≈ 3900 per expectation
        "pull": "hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL",
        "create": {"renderer": "qwen3.8", "parser": "qwen3.5"},  # HF import needs the proper chat format
        "aliases": ["qwen3.8:27b-ud-q3_k_xl"],  # same model, if already set up by hand
        "name": "Qwen 3.8 · 27B compact",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 14.0,
        "need_gb": 14.6,
        "moe": False,
        "quality": 5,
        "tested": True,
    },
    {
        "key": "qwen35-9b",
        "think": {"medium": True, "high": True},
        "pull": "qwen3.5:9b-q8_0",
        "name": "Qwen 3.5 · 9B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 10.0,
        "need_gb": 11.5,
        "moe": False,
        "quality": 4.5,  # between the 4B and the 27B – reads best in our test, assessing untested
        "tested": True,
    },
    {
        "key": "qwen35-4b",
        "think": {"medium": True, "high": True},
        "pull": "qwen3.5:4b-q8_0",
        "name": "Qwen 3.5 · 4B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 5.2,
        "need_gb": 6.5,
        "moe": False,
        "quality": 4,
        "tested": True,
    },
    {
        "key": "ministral3-8b",
        "pull": "ministral-3:8b",
        "name": "Ministral 3 · 8B",
        "family": "Mistral (France)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 6.0,
        "need_gb": 7.5,
        "moe": False,
        "quality": 3,
        "tested": True,
    },
    {
        "key": "gemma4-12b",
        "think": {"medium": True, "high": True},
        "pull": "gemma4:12b-it-qat",
        "name": "Gemma 4 · 12B",
        "family": "Gemma (Google)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 7.2,
        "need_gb": 8.5,
        "moe": False,
        "quality": 3,
        "tested": True,
    },
    {
        "key": "qwen3vl-30b",
        "pull": "qwen3-vl:30b-a3b-instruct",
        "name": "Qwen3-VL · 30B (fast mix)",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 20.0,
        "need_gb": 21.5,
        "moe": True,
        "quality": 4,
        "tested": True,
    },
    {
        "key": "gemma4-e4b",
        "think": {"medium": True, "high": True},
        "pull": "gemma4:e4b-it-qat",
        "name": "Gemma 4 · E4B",
        "family": "Gemma (Google)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 6.1,
        "need_gb": 7.0,
        "moe": False,
        "quality": 2,
        "tested": True,
    },
    {
        "key": "qwen35-4b-s",
        "pull": "qwen3.5:4b-q4_K_M",
        "name": "Qwen 3.5 · 4B compact",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 3.4,
        "need_gb": 4.7,
        "moe": False,
        "quality": 2,
        "tested": True,
        "small": {"read": 88, "sec": {"cpu": 220, "apple": 120, "gpu": 20}},
    },
    {
        "key": "qwen35-2b",
        "pull": "qwen3.5:2b-q8_0",
        "name": "Qwen 3.5 · 2B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 2.7,
        "need_gb": 3.6,
        "moe": False,
        "quality": 1,
        "tested": True,
        "small": {"read": 84, "sec": {"cpu": 210, "apple": 90, "gpu": 10}},
    },
    {
        "key": "olmocr2-7b",
        "pull": "richardyoung/olmocr2:7b-q8",  # community package of Ai2's olmOCR 2 (8-bit)
        "name": "olmOCR 2 · 7B",
        "family": "olmOCR (Ai2)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 9.5,
        "need_gb": 11.0,
        "moe": False,
        "quality": 3,
        "tested": True,
        "read_only": True,  # a pure text reader – it cannot assess
    },
    {
        "key": "qwen3vl-8b",
        "pull": "qwen3-vl:8b-instruct",
        "name": "Qwen3-VL · 8B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 6.2,
        "need_gb": 7.5,
        "moe": False,
        "quality": 3,
        "tested": False,
    },
    {
        "key": "qwen3vl-4b",
        "pull": "qwen3-vl:4b-instruct",
        "name": "Qwen3-VL · 4B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 3.3,
        "need_gb": 4.5,
        "moe": False,
        "quality": 2,
        "tested": False,
    },
    {
        "key": "qwen3vl-2b",
        "pull": "qwen3-vl:2b-instruct",
        "name": "Qwen3-VL · 2B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 1.9,
        "need_gb": 3.0,
        "moe": False,
        "quality": 1,
        "tested": False,
    },
]

# Models for engines other than Ollama: where the engine gets them ("engines"), how large they are there. A model without
# "engines" is Ollama's. Qwen 4 was measured on the RX 6800 with Magnitude (20 Dec 2026, 4 pages and 8 assessments, see
# docs/model-tests.md) – too few pages for the content/keep values, so only its speed is known ("page_sec").
MODELS += [
    {
        "key": "qwen4-35b-s",
        "think": {"medium": "low", "high": "high"},
        "engines": {"magnitude": "unsloth/Qwen4-35B-A3B-GGUF:UD-IQ2_XS"},
        "name": "Qwen 4 · 35B compact",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 25.3,
        "need_gb": 14.6,
        "moe": True,
        "quality": 4.8,
        "tested": True,
        "page_sec": 18,
        # Magnitude spreads it over graphics card, RAM and disk: measured with 8 GB of graphics memory and 12 GB of RAM for
        # the program (29 Dec 2026, #322); with 6 GB it did not start. A little below 8 and 16 GB: computers report less.
        "spread": {"vram_gb": 7.5, "ram_gb": 15, "page_sec": 31},
    },
    {
        "key": "qwen4-35b-l",
        "think": {"medium": "low", "high": "high"},
        "engines": {"magnitude": "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M",
                    # it keeps a prepared copy beside the download; pictures are read by the processor
                    "strata": {"pull": "UD-Q4_K_M", "download_gb": 38.2, "disk_gb": 62, "page_sec": 58,
                               "min_ram_gb": 22}},  # it starts only with 18 GB free (engines.Strata)
        "name": "Qwen 4 · 35B",
        "family": "Qwen (Alibaba)",
        "license": "Apache-2.0",
        "open_source": True,
        "download_gb": 36.0,
        "need_gb": 18.5,  # the rest of it is read from the disk as needed
        "moe": True,
        "quality": 4.8,
        "tested": True,
        "page_sec": 27,
    },
]
_ALSO = {  # Ollama's models that another engine offers, too – in another compression: our Ollama test does not count there
    "gemma4-12b": {"magnitude": {"pull": "unsloth/gemma-4-12B-it-qat-GGUF:UD-Q4_K_XL", "download_gb": 7.2}},
    "qwen35-4b": {"magnitude": {"pull": "unsloth/Qwen3.5-4B-MTP-GGUF:UD-Q8_K_XL", "download_gb": 7.5, "need_gb": 8.2}},
}

# What we know about each model: strengths/weaknesses in plain words and our own test (RX 6800 graphics card,
# 7 Nov 2026: 25 real pupils' pages – 14 Human Sciences worksheets, 3 English texts, 8 biology test pages – every key
# point and every pupil's mistake checked by hand against the photo; see docs/model-tests.md):
# content = share of key points read correctly, keep = share of the pupils' own mistakes left as they were
# (silent "corrections" are a reading error), sec = seconds per page.
NOTES = {  # key: (strengths de, weaknesses de, strengths en, weaknesses en, our test or None)
    'qwen4-35b-s': (
        'Schnell: rund 30 s je Aufgabe, in einer kurzen Messung so nah an den Punkten der Lehrkraft wie das 27B; liest die Testseiten zu 87 % wie die geprüfte Fassung',
        'Erst an vier Arbeiten gemessen; 25 GB herunterzuladen',
        'Fast: about 30 s per task, in a short test as close to the teacher’s points as the 27B; reads the test pages 87 % like the checked text',
        'Measured on four pieces of work only; 25 GB to download',
        None),
    'qwen4-35b-l': (
        'Wie die kompakte Fassung, weniger stark verkleinert; liest die Testseiten zu 88 % wie die geprüfte Fassung',
        'Passt nicht ganz in 16 GB Grafikspeicher: langsamer, und es belegt viel Arbeitsspeicher (32 GB empfohlen)',
        'Like the compact version, less compressed; reads the test pages 88 % like the checked text',
        'Does not fit into 16 GB of graphics memory completely: slower, and it takes a lot of RAM (32 GB recommended)',
        None),
    'qwen38-q4': (
        'Stärkstes Urteilsvermögen, gutes Deutsch – erste Wahl fürs Bewerten',
        'Braucht rund 20 GB Grafikspeicher',
        'Strongest judgement, good German – first choice for assessing',
        'Needs about 20 GB of graphics memory',
        None),
    'qwen38-q3': (
        'Stärkstes Urteilsvermögen – im Bewertungstest 84 % gleiche Urteile wie die Lehrkraft, streng und einheitlich; liest 97 % des Inhalts richtig',
        'Braucht ≥ 16 GB Grafikspeicher; verbessert beim Lesen gut die Hälfte der Schülerfehler still',
        'Strongest judgement – 84 % same judgements as the teacher in our assessment test, strict and consistent; reads 97 % of the content correctly',
        'Needs ≥ 16 GB of graphics memory; silently corrects about half of the pupils’ mistakes while reading',
        {'content': 97, 'keep': 48, 'sec': 39}),
    'qwen35-9b': (
        'Bester Leser in unserem Test: liest den Inhalt am genauesten (98 %) und lässt Schülerfehler am häufigsten stehen (60 %)',
        'Bewertet großzügiger und weniger einheitlich als das 27B (70 % statt 84 % gleiche Urteile wie die Lehrkraft); 10 GB',
        'Best reader in our test: reads the content most accurately (98 %) and keeps pupils’ mistakes most often (60 %)',
        'Assesses more generously and less consistently than the 27B (70 % instead of 84 % same judgements as the teacher); 10 GB',
        {'content': 98, 'keep': 60, 'sec': 37}),
    'qwen35-4b': (
        'Klein und recht schnell, liest den Inhalt gut (94 %)',
        'Verbessert gut die Hälfte der Schülerfehler still; fürs Bewerten nicht getestet',
        'Small and fairly fast, reads the content well (94 %)',
        'Silently corrects about half of the pupils’ mistakes; not tested for assessing',
        {'content': 94, 'keep': 45, 'sec': 29}),
    'qwen3vl-30b': (
        'Liest sehr gut (96 %) und lässt viele Schülerfehler stehen (58 %); schnell, wenn es ganz in den Speicher passt',
        'Braucht rund 21 GB; auf 16 GB läuft ein Teil auf dem Prozessor (langsamer)',
        'Reads very well (96 %) and keeps many pupils’ mistakes (58 %); fast when it fits into memory completely',
        'Needs about 21 GB; on 16 GB part of it runs on the processor (slower)',
        {'content': 96, 'keep': 58, 'sec': 52}),
    'qwen35-4b-s': (
        'Für wenig Speicher; liest auch unsaubere Schrift erkennbar (88 % der Wörter), eine volle, hastig geschriebene A4-Seite zu 89 %',
        'Auf dem Prozessor langsam (mehrere Minuten je Seite) und mit 8 GB nur, wenn sonst nichts läuft; Punktvorschläge weichen stark von denen eines großen Modells ab, meist strenger – nur ein grober Anhaltspunkt',
        'For little memory; reads untidy writing recognisably, too (88 % of the words), a full page in hasty writing 89 %',
        'Slow on the processor (several minutes per page), and with 8 GB only when nothing else is running; suggested points differ a lot from those of a large model, mostly stricter – only a rough starting point',
        None),
    'qwen35-2b': (
        'Läuft mit 8 GB Arbeitsspeicher ohne Grafikkarte; liest unsaubere Schrift zu 84 %, eine volle, hastig geschriebene A4-Seite zu 80 %',
        'Auf dem Prozessor langsam (mehrere Minuten je Seite); Punktvorschläge sind nur ein grober Anhaltspunkt – für eine Antwort, der ein großes Modell keine Punkte gab, schlug es mehr als die Hälfte vor',
        'Runs with 8 GB of memory without a graphics card; reads 84 % of untidy writing, a full page in hasty writing 80 %',
        'Slow on the processor (several minutes per page); suggested points are only a rough starting point – for an answer a large model gave no points it suggested more than half',
        None),
    'gemma4-12b': (
        'Schnell, liest den Inhalt gut (95 %)',
        'Verbessert Schülerfehler oft still (bei Bio alle) – nur, wenn Sprache nicht bewertet wird',
        'Fast, reads the content well (95 %)',
        'Often corrects pupils’ mistakes silently (all of them in biology) – only when language is not assessed',
        {'content': 95, 'keep': 32, 'sec': 26}),
    'gemma4-e4b': (
        'Sehr klein und schnell',
        'Liest ungenauer (89 %, Biologie 84 %) und verbessert oft still',
        'Very small and fast',
        'Reads less accurately (89 %, biology 84 %) and often corrects silently',
        {'content': 89, 'keep': 38, 'sec': 17}),
    'olmocr2-7b': (
        'Reines Lesemodell: liest den Inhalt sehr genau (97 %)',
        'Kann nicht bewerten; verbessert deutsche Schülerfehler oft still – nur, wenn Sprache nicht bewertet wird',
        'Pure reading model: reads the content very accurately (97 %)',
        'Cannot assess; often corrects German pupils’ mistakes silently – only when language is not assessed',
        {'content': 97, 'keep': 40, 'sec': 36}),
    'ministral3-8b': (
        'Mit Abstand am schnellsten; europäischer Anbieter',
        'Liest ungenauer (91 %) und verbessert die meisten Schülerfehler still',
        'By far the fastest; European provider',
        'Reads less accurately (91 %) and silently corrects most pupils’ mistakes',
        {'content': 91, 'keep': 28, 'sec': 16}),
    # first test only (November 2026): got stuck repeating themselves on PenPal's reading task
    'qwen3vl-8b': (
        'Gute Werte in Bestenlisten',
        'Verfängt sich bei PenPals Leseauftrag fast immer in Wiederholungen – nicht empfohlen',
        'Good scores on leaderboards',
        'Almost always gets stuck repeating itself on PenPal’s reading task – not recommended',
        {'content': 7, 'keep': 0, 'sec': 176}),
    'qwen3vl-4b': (
        'Klein',
        'Verfängt sich fast immer in Wiederholungen – nicht empfohlen',
        'Small',
        'Almost always gets stuck repeating itself – not recommended',
        {'content': 24, 'keep': 12, 'sec': 127}),
    'qwen3vl-2b': (
        'Sehr klein',
        'Liest Handschrift nicht brauchbar – nicht empfohlen',
        'Very small',
        'Cannot read handwriting usefully – not recommended',
        {'content': 0, 'keep': 0, 'sec': 73}),
}
for _m in MODELS:
    _n = NOTES.get(_m["key"])
    if _n:
        _m["notes"] = {"de": {"plus": _n[0], "minus": _n[1]}, "en": {"plus": _n[2], "minus": _n[3]}}
        _m["our_test"] = _n[4]
BY_KEY = {m["key"]: m for m in MODELS}

# Names and providers in German where the English one contains words (product names stay as they are)
_DE = {
    "qwen38-q3": {"name": "Qwen 3.8 · 27B kompakt"},
    "qwen4-35b-s": {"name": "Qwen 4 · 35B kompakt"},
    "qwen3vl-30b": {"name": "Qwen3-VL · 30B (schneller Mix)"},
    "ministral3-8b": {"family": "Mistral (Frankreich)"},
    "qwen35-4b-s": {"name": "Qwen 3.5 · 4B kompakt"},
}


def _lang(lang: str | None) -> str:
    if lang:
        return lang
    from . import config
    return config.load().get("language", "en")


def localize(m: dict, lang: str | None = None) -> dict:
    """A model entry with its name and provider in the teacher's language."""
    return {**m, **_DE.get(m.get("key"), {})} if _lang(lang) == "de" else dict(m)


def _engine(engine: str | None) -> str:
    if engine:
        return engine
    from . import engines
    return engines.name()


def offered(engine: str | None = None) -> list[dict]:
    """The catalogue's models this engine can run, with their values there ("pull" is what the engine downloads)."""
    engine, out = _engine(engine), []
    for m in MODELS:
        if engine == "ollama":
            if "engines" not in m:
                out.append(m)
        elif engine in m.get("engines", {}):
            there = m["engines"][engine]
            out.append({**m, **(there if isinstance(there, dict) else {"pull": there})})
        elif engine in _ALSO.get(m["key"], {}):
            other = {k: v for k, v in m.items() if k not in ("our_test", "notes", "aliases", "create", "like")}
            out.append({**other, "tested": False, **_ALSO[m["key"]][engine]})
    return out


def budget(hw: dict) -> dict:
    """How much memory a model may use here, and whether it runs on a fast chip."""
    accel = hw.get("accel", "cpu")
    ram = float(hw.get("ram_gb") or 0)
    if accel == "apple":
        # macOS lets the graphics part use roughly 2/3 (small Macs) to 3/4 of memory
        share = 0.67 if ram <= 36 else 0.75
        return {"fast_gb": max(0.0, ram * share - 1.0), "slow_gb": 0.0}
    if accel == "gpu":
        return {"fast_gb": max(0.0, float(hw.get("vram_gb") or 0) - 1.2),
                "slow_gb": max(0.0, ram - 6.0)}
    # processor only: leave room for Windows/browser
    return {"fast_gb": 0.0, "slow_gb": max(0.0, ram - 5.0)}


SMALL_ROOM = 2.0  # GB a small model may take of what is otherwise left to other programs: the teacher is asked to close them
APPLE_SPEED = 0.6  # an Apple chip against the graphics card we measured on (a rough estimate, not measured)


def assess(model: dict, hw: dict) -> dict:
    """fit: 'fast' | 'ok' | 'slow' | 'no'  and a rough seconds-per-page estimate."""
    b = budget(hw)
    need = model["need_gb"]
    disk_ok = float(hw.get("disk_free_gb") or 0) >= model.get("disk_gb", model["download_gb"]) + 2
    if float(hw.get("ram_gb") or 0) < model.get("min_ram_gb", 0):
        fit = "no"
    elif need <= b["fast_gb"]:
        fit = "fast"
    elif need <= b["fast_gb"] + b["slow_gb"] and b["fast_gb"] > 0 and need - b["fast_gb"] < need * 0.25:
        fit = "ok"      # mostly on the graphics card, a little on the processor
    elif need <= b["slow_gb"] + b["fast_gb"]:
        fit = "slow"
    else:
        fit = "no"
    if fit == "slow" and not model["moe"] and need > 8:
        fit = "no"      # a big dense model on a laptop processor: minutes per page, not useful
    if model.get("small"):
        tight = fit == "no" and hw.get("accel") != "gpu" and need <= b["fast_gb"] + b["slow_gb"] + SMALL_ROOM
        chip = "apple" if hw.get("accel") == "apple" else "gpu" if fit == "fast" else "cpu"
        return {"fit": "slow" if tight or fit == "ok" else fit, "disk_ok": disk_ok, "sec_per_page": model["small"]["sec"][chip], "tight": tight}
    spread = model.get("spread")
    if spread and fit != "fast" and hw.get("accel") == "gpu" and float(hw.get("vram_gb") or 0) >= spread["vram_gb"] \
            and float(hw.get("ram_gb") or 0) >= spread["ram_gb"]:
        return {"fit": "ok", "disk_ok": disk_ok, "sec_per_page": spread["page_sec"], "spread_here": True}
    sec = _estimate(model, hw, fit)
    measured, scale = model.get("our_test"), 1.0
    if not measured and model.get("like") in BY_KEY:  # untested variant of a measured model: scale by its size
        sib = BY_KEY[model["like"]]
        measured, scale = sib.get("our_test"), model["need_gb"] / sib["need_gb"]
    if measured and fit in ("fast", "ok"):  # measured on a 16 GB graphics card – better than any formula
        sec = int(measured["sec"] * scale * (1 if fit == "fast" else 1.6))  # partly in memory: clearly slower
    elif model.get("page_sec") and fit in ("fast", "ok"):
        sec = model["page_sec"]
    if hw.get("accel") == "apple" and fit in ("fast", "ok") and (measured or model.get("page_sec")):
        sec = round(sec / APPLE_SPEED)
    return {"fit": fit, "disk_ok": disk_ok, "sec_per_page": sec}


def _estimate(model: dict, hw: dict, fit: str) -> int:
    words = 250
    tokens = words * 1.6
    if fit == "fast":
        tps = {True: 60, False: 2200 / max(model["need_gb"], 1)}[model["moe"]]
        if hw.get("accel") == "apple":
            tps *= APPLE_SPEED
    elif fit == "ok":
        tps = 1600 / max(model["need_gb"], 1)
    else:
        active = 3.5 if model["moe"] else model["need_gb"]
        tps = 45 / max(active, 1)
    # ×4: calibrated on our measurements (reading also writes line positions and runs a check) – the plain
    # formula was about four times too optimistic
    return int(tokens / max(tps, 0.5) * 4 + 10)


def recommend(hw: dict, lang: str | None = None, engine: str | None = None) -> list[dict]:
    """All models with their fit; the best usable one first-ranked and flagged."""
    out = []
    lang = _lang(lang)
    for m in offered(engine):
        a = assess(m, hw)
        out.append(localize({**m, **a}, lang))
    # never recommend what failed our test (e.g. got stuck repeating itself), however fast it looks
    usable = [m for m in out if m["fit"] != "no" and m["disk_ok"] and (m.get("our_test") or {}).get("content", 100) >= 50
              and not m.get("read_only") and not m.get("text_only")
              and not (m.get("page_sec") and m["fit"] == "slow")]  # measured on a 16 GB card only
    # a small model only where every other one is slow and this one runs on the fast chip, or where nothing else runs at all
    full, small = ([m for m in usable if bool(m.get("small")) is s] for s in (False, True))
    full_runs_well = any(m["fit"] in ("fast", "ok") or m["sec_per_page"] <= 180 for m in full)
    small_fast = [m for m in small if m["fit"] == "fast"]
    if small_fast and not full_runs_well:
        usable = small_fast
    else:
        usable = full or sorted(small, key=lambda m: m["need_gb"])[:1]
    # prefer quality, but don't recommend anything slower than ~3 min/page
    usable.sort(key=lambda m: (m["sec_per_page"] <= 180, m["quality"], -m["sec_per_page"]), reverse=True)
    if usable:
        usable[0]["recommended"] = True
    return out


def engine_advice(hw: dict, lang: str | None = None) -> dict:
    """What each AI engine can do on THIS computer, for the teacher's choice in the setup (#308): the model it would
    assess with (None: none runs well here), its download, the time to expect per page – worked out from our own
    measurement or only estimated – and whether PenPal was tried with it on this kind of computer.
    Recommended (the teacher's rule, 2026-12-23 and 2026-12-29): Magnitude where the model we tested with it fits into the
    fast memory or was measured spread over graphics card and RAM ("spread", #322), otherwise Ollama."""
    from . import engines
    out, hw = {}, hw | {"disk_free_gb": 10_000}  # room on the disk is the folder's matter: the setup asks for another one
    linux, vendor = hw.get("os") == "linux", (hw.get("best_gpu") or {}).get("vendor")
    tried = {"ollama": linux and vendor != "nvidia"}  # the others only with an AMD card
    for engine in engines.NAMES:
        m = next((m for m in recommend(hw, lang, engine) if m.get("recommended")), None)
        out[engine] = {"recommended": False, "model": m and m["name"], "download_gb": m and m["download_gb"],
                       "sec_per_page": m and m["sec_per_page"],
                       "from_measured": bool(m and m["fit"] in ("fast", "ok") and hw.get("accel") != "apple" and (_measured(m) or m.get("page_sec"))),
                       "tried_here": tried.get(engine, linux and hw.get("accel") == "gpu" and vendor == "amd"), "spread": bool(m and m.get("spread_here")),
                       "fits": bool(m and m["tested"] and (m["fit"] == "fast" or m.get("spread_here")))}
    best = "magnitude" if out["magnitude"]["fits"] else "ollama"
    out[best]["recommended"] = bool(out[best]["model"])
    return out


PLAN_PAGES = 30  # "a class set" – what the time saving is worked out for


def _measured(m: dict) -> dict:
    """Our test values – for an untested variant those of its measured sibling (same model, other compression)."""
    return m.get("our_test") or (BY_KEY.get(m.get("like") or "", {}).get("our_test")) or {}


def plan(hw: dict, engine: str | None = None) -> dict:
    """What we suggest for THIS computer – never one fixed default. Up to three jobs:

    assess    – the model that processes and assesses (judgement, feedback): the strongest that runs well here.
    read      – reads the handwriting when LANGUAGE IS ASSESSED: must leave the pupils' mistakes as they are.
                A separate model only if it keeps clearly more mistakes than the assessing model (or as many,
                and is clearly faster) and still reads the content well.
    read_fix  – reads when language is NOT assessed: only the content counts. A separate model only if it reads
                (almost) as well, is clearly faster and the time saved on a class set beats a model switch.

    mode is 'multi' when at least one separate reader is worth it, else 'single'. Reasons per job are text keys +
    values, shown to the teacher as they are."""
    models = recommend(hw, engine=engine)
    a = next((m for m in models if m.get("recommended")), None)
    if not a:
        return {"mode": "single", "assess": None, "read": None, "read_fix": None,
                "reasons": {"assess": [{"key": "pl_none", "vars": {}}], "read": [], "read_fix": []}}
    b = budget(hw)
    gpu = b["fast_gb"] > 0
    mem = memory_gb(hw)
    memkey = "_apple" if hw.get("accel") == "apple" else "" if gpu else "_ram"
    am = _measured(a)
    ref = am.get("content") or max((_measured(m).get("content", 0) for m in models), default=90)
    ak = am.get("keep")
    usable = [m for m in models if m is not a and m["fit"] in ("fast", "ok") and m["disk_ok"]
              and (m.get("our_test") or {}).get("content", 0) >= 50]

    def memory(r):
        together = fits_together(hw, a["key"], r["key"])
        swap = 0 if together else int(a["need_gb"] * 1.5 + 5)  # loading the assessing model again after reading
        return swap, {"key": ("pl_together" if together else "pl_swap") + memkey,
                      "vars": {"gb": round(r["need_gb"] + a["need_gb"]), "mem": mem, "s": swap, "m": a["name"], "r": r["name"]}}

    def gain(r, swap):
        return round(((a["sec_per_page"] - r["sec_per_page"]) * PLAN_PAGES - swap) / 60)

    reasons = {"assess": [{"key": "pl_assess_" + ("spread" if a.get("spread_here") else a["fit"]), "vars": {"m": a["name"], "s": a["sec_per_page"]}}], "read": [], "read_fix": []}
    if a.get("small"):
        reasons["assess"] += [{"key": "pl_small", "vars": {"r": a["small"]["read"]}}] + [
            {"key": key, "vars": {}} for key, so in (("pl_small_slow", a["fit"] == "slow"), ("pl_small_tight", a["tight"])) if so]

    # language NOT assessed: content first, then speed
    fix = None
    cands = sorted((m for m in usable if m["our_test"]["content"] >= ref - 2 and m["sec_per_page"] <= a["sec_per_page"] * 0.75),
                   key=lambda m: (-m["our_test"]["content"], m["sec_per_page"]))
    if cands:
        r = cands[0]
        swap, mem_reason = memory(r)
        if gain(r, swap) >= 2:
            fix = r
            reasons["read_fix"] += [{"key": "pl_fix", "vars": {"r": r["name"], "rc": r["our_test"]["content"], "ac": am.get("content", "?"),
                                                               "rs": r["sec_per_page"], "as": a["sec_per_page"], "n": PLAN_PAGES, "min": gain(r, swap)}},
                                    mem_reason]
        else:
            reasons["read_fix"].append({"key": "pl_fix_small", "vars": {"m": a["name"], "r": r["name"]}})
    else:
        reasons["read_fix"].append({"key": "pl_fix_same", "vars": {"m": a["name"]}})

    # language assessed: the pupils' mistakes must stay – keep first, content must still be good
    keep = None
    if ak is not None:
        def better(m):
            t = m["our_test"]
            return t["content"] >= ref - 4 and (t["keep"] >= ak + 8 or (t["keep"] >= ak - 3 and m["sec_per_page"] <= a["sec_per_page"] * 0.75))
        cands = sorted((m for m in usable if better(m)), key=lambda m: (-m["our_test"]["keep"], m["sec_per_page"]))
        if cands:
            keep = cands[0]
            swap, mem_reason = memory(keep)
            kt = keep["our_test"]
            reasons["read"] += [{"key": "pl_keep_better" if kt["keep"] >= ak + 8 else "pl_keep_faster",
                                 "vars": {"r": keep["name"], "rk": kt["keep"], "ak": ak, "rc": kt["content"], "rs": keep["sec_per_page"], "as": a["sec_per_page"]}},
                                mem_reason]
    if keep is None:
        reasons["read"].append({"key": "pl_keep_same", "vars": {"m": a["name"], "ak": ak}} if ak is not None else {"key": "pl_keep_unknown", "vars": {"m": a["name"]}})
    if fix is not None and ak is not None and fix["our_test"]["keep"] < ak - 10 and keep is None:
        reasons["read_fix"].append({"key": "pl_fix_note", "vars": {"r": fix["name"]}})
    return {"mode": "multi" if (fix or keep) else "single", "assess": a["key"],
            "read": keep["key"] if keep else None, "read_fix": fix["key"] if fix else None, "reasons": reasons}


def fits_together(hw: dict, key_a: str | None, key_b: str | None) -> bool:
    """Do both models fit into the fast memory at the same time? (Unknown models: assume no – then PenPal frees the
    memory before loading the other one, which is never wrong, only a few seconds slower.)"""
    if key_a not in BY_KEY or key_b not in BY_KEY:
        return False
    b = budget(hw)
    cap = b["fast_gb"] if b["fast_gb"] > 0 else b["slow_gb"]
    return BY_KEY[key_a]["need_gb"] + BY_KEY[key_b]["need_gb"] <= cap


def memory_gb(hw: dict) -> int:
    """The memory the teacher knows from the computer's description (graphics memory, or RAM)."""
    return round(float(hw.get("vram_gb") or 0) if hw.get("accel") == "gpu" else float(hw.get("ram_gb") or 0))


def think_value(model: str, level: str | None):
    """What Ollama's "think" field is for this model at a thinking level ("medium", "high"; None = no thinking).
    Models spell the levels differently (Qwen 3.8: medium/xhigh, gpt-oss: low/medium/high, others on/off); a model
    the catalog does not know, or one without thinking, gets False."""
    if not level:
        return False
    base, theirs = model.split(":")[0], offered("ollama")
    found = BY_KEY.get(_key_elsewhere(model)) or next((m for m in theirs if model in [m["pull"], *ollama_names(m)]), None) or \
        next((m for m in theirs if base in [n.split(":")[0] for n in [m["pull"], *ollama_names(m)]]), None)
    return (found or {}).get("think", {}).get(level, False)


def _key_elsewhere(model: str) -> str | None:
    """The catalogue key of a model that another engine named itself."""
    from . import config
    return next((k for names in (config.load().get("engine_models") or {}).values() for k, n in names.items() if n == model), None)


def names(m: dict) -> list[str]:
    """The names a catalogue model can have in the engine in use (none: it was never set up there)."""
    engine = _engine(None)
    if engine == "ollama":
        return ollama_names(m) if m.get("pull") else []
    from . import config
    n = ((config.load().get("engine_models") or {}).get(engine) or {}).get(m["key"])
    return [n] if n else []


def ollama_names(m: dict) -> list[str]:
    """The names a catalogue model can have in Ollama: PenPal's own name when PenPal set it up itself (penpal-<key>),
    otherwise the download name – and the names of the same model set up by hand."""
    return [f"penpal-{m['key']}" if m.get("create") else m["pull"], *m.get("aliases", [])]


def name_of(key: str | None, fallback: str = "", lang: str | None = None) -> str:
    return localize(BY_KEY[key], lang)["name"] if key in BY_KEY else fallback
