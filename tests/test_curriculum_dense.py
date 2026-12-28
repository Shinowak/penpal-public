"""Dense curriculum pages: an answer that is cut off is not kept as a part – the piece is read in halves; and 'Read
again' after an incomplete reading reads only the pages concerned."""
from penpal import assess, library, ollama, vault
import json


def _pages(n=4):
    return [{"page": i, "text": "\n".join(f"K{i}.{k} Kompetenz Nummer {i} {k} beschreiben" for k in range(40))} for i in range(1, n + 1)]


def test_a_cut_off_answer_is_read_again_in_halves(monkeypatch):
    pages = _pages()
    calls = []

    def chat_json(model, messages, schema, **kw):
        text = messages[0]["content"]
        nums = [p["page"] for p in pages if f"[[page {p['page']}]]" in text]
        calls.append(nums)
        items = [{"code": "", "title": f"Kompetenz {i}", "quote": f"K{i}.0 Kompetenz Nummer {i} 0 beschreiben"} for i in nums]
        if len(nums) > 2:                       # too much for one answer: cut off, only the first entry rescued
            return {"items": items[:1], "_salvaged": True}
        return {"items": items}
    monkeypatch.setattr(ollama, "chat_json", chat_json)
    ch = {"from": 1, "to": 4, "text": "".join(f"\n[[page {p['page']}]]\n{p['text']}" for p in pages)}
    items, complete = assess._index_chunk("m", ch, pages)
    assert complete and sorted(it["page"] for it in items) == [1, 2, 3, 4]
    assert calls[0] == [1, 2, 3, 4] and len(calls) == 3   # the whole piece once, then its two halves


def test_read_again_reads_only_the_incomplete_pages_and_keeps_the_rest(sandbox, monkeypatch):
    from penpal.pipeline import Runner
    pages = _pages(6)
    c = library.create_class("7b", "history", "7", "de-1-6", ["Lena"])
    d = library.class_dir(c["id"]) / "curriculum"
    d.mkdir(parents=True, exist_ok=True)
    vault.write_text(d / "plan.pdf.pages.json", json.dumps(pages))
    old = [{"code": "", "title": f"alt {p}", "quote": "q", "page": p, "kind": "topic"} for p in (1, 2, 3, 5, 6)]
    c["curricula"] = [{"id": "cu1", "file": "plan.pdf", "title": "Plan", "items": old, "complete": False,
                       "skipped": [[3, 4]], "edited": True, "pages": 6}]
    library.save_class(c)
    r = Runner(lambda e: None)
    monkeypatch.setattr(r, "_wake", lambda *a, **k: None)
    monkeypatch.setattr(r, "organise_curriculum", lambda *a, **k: None)
    seen = {}

    def index(model, pgs, **kw):
        seen["pages"] = [p["page"] for p in pgs]
        return [{"code": "", "title": f"neu {p}", "quote": "q", "page": p} for p in (3, 3, 4)], []
    monkeypatch.setattr(assess, "curriculum_index", index)
    monkeypatch.setattr(Runner, "model", staticmethod(lambda: "m"))
    r.reindex_curriculum(lambda **kw: None, c["id"], "cu1")
    cu = library.get_class(c["id"])["curricula"][0]
    assert seen["pages"] == [3, 4]                                         # only the pages not read completely
    assert [it["title"] for it in cu["items"]] == ["alt 1", "alt 2", "neu 3", "neu 3", "neu 4", "alt 5", "alt 6"]
    assert cu["complete"] and cu["skipped"] == [] and cu["edited"]        # the teacher's corrections elsewhere stay
