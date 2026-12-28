"""The pages of an assessment document are shown sharp enough to zoom in on small table print (#67)."""
import base64
import io

from PIL import Image

from penpal import library


def test_a_curriculum_page_comes_large_enough_to_zoom_in(sandbox):
    from penpal.app import Api
    c = library.create_class("7a", "history", "7", "de-1-6", [])
    d = library.class_dir(c["id"]) / "curriculum"
    d.mkdir(exist_ok=True)
    Image.new("RGB", (595, 842), "white").save(d / "bew.pdf")      # one A4 page
    c = library.get_class(c["id"])
    c["curricula"] = [{"id": "cur1", "file": "bew.pdf", "title": "Bewertung", "pages": 1}]
    library.save_class(c)
    src = Api().curriculum_page(c["id"], "cur1", 1)
    img = Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1])))
    assert img.width >= 1700      # Breite on a large screen, and zoomed in, without blur
