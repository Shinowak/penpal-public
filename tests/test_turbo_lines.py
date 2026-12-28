"""The Handschrift-Turbo finds the lines of flat pictures on a sheet of page proportions (#252); Kraken is a stand-in."""
import sys
from types import ModuleType, SimpleNamespace

import pytest
from PIL import Image
from test_turbo_train import _turbo


@pytest.fixture
def kraken(monkeypatch):
    """Kraken stand-in: remembers the picture searched, finds the lines given and reads each as 'text'."""
    k = SimpleNamespace(searched=None, read_on=None, found=[])

    def segment(im):
        k.searched = im
        return SimpleNamespace(lines=[SimpleNamespace(baseline=b, boundary=p) for b, p in k.found])

    def rpred(model, im, seg):
        k.read_on = im
        return [SimpleNamespace(boundary=l.boundary, baseline=l.baseline, prediction="text", confidences=[1.0]) for l in seg.lines]
    mod = ModuleType("kraken")
    mod.blla, mod.rpred = SimpleNamespace(segment=segment), SimpleNamespace(rpred=rpred)
    monkeypatch.setitem(sys.modules, "kraken", mod)
    return k


def _read(tmp_path, monkeypatch, size, mode="RGB"):
    t = _turbo()
    monkeypatch.setattr(t, "_model", lambda path: None)
    Image.new(mode, size, 1 if mode == "1" else "white").save(tmp_path / "p.png")
    return t.read(str(tmp_path / "p.png"))["lines"]


def _line(x1, y1, x2, y2, base):
    return [(x1, base), (x2, base)], [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]


@pytest.mark.parametrize("mode", ["RGB", "L", "1", "P", "RGBA"])
def test_a_flat_picture_is_searched_as_a_page_and_its_lines_keep_their_place(tmp_path, monkeypatch, kraken, mode):
    kraken.found = [_line(160, 30, 800, 150, 120)]
    lines = _read(tmp_path, monkeypatch, (1600, 300), mode)
    assert kraken.searched.size == (1600, 2262)   # not 9600 × 1800 for Kraken any more, but 1273 × 1800
    assert kraken.read_on.size == (1600, 300)     # read on the picture itself
    assert lines[0]["box"] == [0.1, 0.1, 0.5, 0.5]


def test_a_line_at_the_lower_edge_of_a_flat_picture_ends_with_the_picture(tmp_path, monkeypatch, kraken):
    kraken.found = [_line(160, 210, 800, 330, 290), _line(160, 900, 800, 990, 960)]   # the second: only empty sheet
    lines = _read(tmp_path, monkeypatch, (1600, 300))
    assert [l["box"] for l in lines] == [[0.1, 0.7, 0.5, 0.9967]]   # inside the picture – else Kraken leaves it out


@pytest.mark.parametrize("size", [(1240, 1754), (1754, 1240), (200, 1800), (30, 1800)])
def test_pages_and_narrow_pictures_are_searched_as_they_are(tmp_path, monkeypatch, kraken, size):
    _read(tmp_path, monkeypatch, size)
    assert kraken.searched.size == size
