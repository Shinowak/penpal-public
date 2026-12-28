"""A photo never goes to the AI with a readable name (#61, ADR 0014): without line positions from the reader, the
head of a submission's first page and of every page whose text holds a name is covered in full; pages with
positions are covered line by line as before."""
from PIL import Image

from penpal import privacy

PARTS = ["Lena", "Schmidt"]
GREY = (201, 201, 201)


def photo():
    return Image.new("RGB", (100, 200), (255, 255, 255))


def test_no_positions_and_a_name_in_the_text_cover_the_head():
    img = photo()
    assert privacy.cover_names(img, [], PARTS, text="Name: Lena Schmidt\nDie Industrialisierung …") is True
    assert img.getpixel((50, 5)) == GREY and img.getpixel((50, 190)) == (255, 255, 255)


def test_the_first_page_without_positions_is_covered_even_without_a_name_found():
    img = photo()
    assert privacy.cover_names(img, None, PARTS, text="unleserlich", first=True) is True
    assert img.getpixel((50, 5)) == GREY


def test_a_later_page_without_positions_and_without_a_name_stays_as_it_is():
    img = photo()
    assert privacy.cover_names(img, [], PARTS, text="Aufgabe 2 …") is False
    assert img.getpixel((50, 5)) == (255, 255, 255)


def test_pages_with_positions_are_covered_line_by_line_as_before():
    img = photo()
    lines = [{"text": "Lena Schmidt", "box": [0.1, 0.5, 0.9, 0.55]}, {"text": "Aufgabe 1", "box": [0.1, 0.1, 0.9, 0.15]}]
    assert privacy.cover_names(img, lines, PARTS, text="Aufgabe 1\nLena Schmidt", first=True) is False
    assert img.getpixel((50, 105)) == GREY and img.getpixel((50, 5)) == (255, 255, 255)


def test_a_name_in_the_text_but_missing_from_the_lines_covers_the_head():
    img = photo()
    lines = [{"text": "Aufgabe 1", "box": [0.1, 0.5, 0.9, 0.55]}]
    assert privacy.cover_names(img, lines, PARTS, text="Lena Schmidt\nAufgabe 1") is True
    assert img.getpixel((50, 5)) == GREY
