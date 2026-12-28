"""Is a PDF pupils' typed work or a scan? School copiers add recognised text to a scan ("searchable PDF"): the pages are
still pictures of handwriting, of several pupils (#233)."""
import io

import pytest
from PIL import Image

from penpal import library, typed
from penpal.pipeline import Runner

LINE = "The forest is very old and the river runs through it"
IMAGE = "q {w} 0 0 {h} {x} {y} cm /Im Do Q\n"
PHOTO = IMAGE.format(w=595, h=673, x=0, y=20)  # 80 % of the page, the header stays free
FULL = IMAGE.format(w=595, h=842, x=0, y=0)
STRIPS = "".join(IMAGE.format(w=595, h=211, x=0, y=y) for y in (0, 211, 421, 631))


def text(*lines, mode=0):
    """mode 3 = invisible, as recognised text lies over a scan."""
    return f"BT {mode} Tr /F1 12 Tf 14 TL 60 760 Td " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET\n"


def ocr(name="Anna Berg"):
    return text(f"Name: {name}", *[LINE] * 6, mode=3)


ESSAY = text("Name: Anna Berg", *[LINE] * 6)


def pdf(path, *pages):
    """A small PDF, one content stream per page; "FORM" + content: the page's content packed in a form, as some copiers do."""
    buf = io.BytesIO()
    Image.new("RGB", (60, 85), "white").save(buf, "JPEG")
    img = buf.getvalue()
    res = b"/Resources << /Font << /F1 3 0 R >> /XObject << /Im 4 0 R %s >> >>"
    objs = {1: b"<< /Type /Catalog /Pages 2 0 R >>", 3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            4: b"<< /Type /XObject /Subtype /Image /Width 60 /Height 85 /ColorSpace /DeviceRGB /BitsPerComponent 8 "
               b"/Filter /DCTDecode /Length %d >>\nstream\n%s\nendstream" % (len(img), img)}
    kids = []
    for content in pages:
        n = 5 + 3 * len(kids)
        kids.append(b"%d 0 R" % n)
        data, form = content.encode(), b""
        if content.startswith("FORM"):
            data, inner = b"q 2 0 0 2 0 0 cm /Fm Do Q", content[4:].encode()
            objs[n + 2] = (b"<< /Type /XObject /Subtype /Form /BBox [0 0 600 850] " + res % b""
                           + b" /Length %d >>\nstream\n%s\nendstream" % (len(inner), inner))
            form = b"/Fm %d 0 R" % (n + 2)
        objs[n] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R " % (n + 1) + res % form + b" >>"
        objs[n + 1] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data)
    objs[2] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(kids))
    out, at = b"%PDF-1.5\n", {}
    for n, o in sorted(objs.items()):
        at[n] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    xref = len(out)
    out += b"xref\n0 1\n0000000000 65535 f \n" + b"".join(b"%d 1\n%010d 00000 n \n" % (n, p) for n, p in sorted(at.items()))
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (max(objs) + 1, xref)
    path.write_bytes(out)
    return path


@pytest.mark.parametrize("pages, scan", [
    ([FULL + ocr(), FULL + ocr("Ben Kurz")], True),                       # recognised text, invisible over the picture
    ([ESSAY + FULL, ESSAY + FULL], True),                                 # … or hidden behind it
    ([FULL + ocr() + text("Scan 22.12.2026")], True),                     # with the copier's visible stamp
    ([STRIPS + ocr()], True),                                             # the picture in strips
    (["FORM" + IMAGE.format(w=298, h=421, x=0, y=0) + ocr()], True),      # the picture inside a form
    ([ESSAY, FULL + ocr()], True),                                        # a typed cover sheet before the scan
    ([ESSAY, FULL], True),
    ([ESSAY, ESSAY], False),
    ([IMAGE.format(w=300, h=300, x=100, y=100) + ESSAY], False),          # a photo in an essay
    ([FULL + ESSAY, FULL + ESSAY], False),                                # a coloured background behind typed text
    ([ESSAY, text("Name: Anna Berg", "Abbildung 1") + PHOTO], False),      # a header, then a large photo
    ([ESSAY, ESSAY, FULL + ocr()], False),                                # one such page among typed ones
    ([FULL + text("Mein Aufsatz"), ESSAY, ESSAY], False),                 # a title page with a picture
])
def test_a_full_page_picture_is_a_scan_whatever_text_the_copier_added(tmp_path, pages, scan):
    assert typed.scanned_pdf(pdf(tmp_path / "a.pdf", *pages)) is scan


def test_a_searchable_scan_of_the_class_waits_to_be_read_page_by_page(tmp_path):
    c = library.create_class("7a", "history", "7", "de-1-6", ["Anna Berg", "Ben Kurz"])
    aid = library.create_assignment(c["id"], "KA", "", {"blocks": []})["id"]
    f = pdf(tmp_path / "Klassensatz.pdf", FULL + ocr(), FULL + ocr("Ben Kurz"))
    Runner(lambda e: None)._import(lambda **kw: None, aid, [str(f)])
    pages = library.get_assignment(aid)["pages"]
    assert len(pages) == 2 and all(p["status"] == "new" and not p["text"] and not p.get("typed") for p in pages)
