"""Files given to their pupils right at the upload: the choice per file is kept like the teacher's own sorting."""
from PIL import Image

from penpal import library


def _class():
    c = library.create_class("7a", "history", "7", "de-1-6", ["Lena Schmidt", "Tom Becker"])
    return c, library.create_assignment(c["id"], "KA", "", {})["id"]


def test_the_upload_preview_reads_the_pupil_from_the_file_name(sandbox, tmp_path):
    from penpal.app import Api
    c, aid = _class()
    for name in ("Lena Schmidt Aufsatz.jpg", "IMG_0412.jpg"):
        Image.new("RGB", (300, 400), "white").save(tmp_path / name)
    files = Api().upload_preview(aid, [str(tmp_path)])
    by = {f["name"]: f for f in files}
    assert by["Lena Schmidt Aufsatz.jpg"]["guess"] == c["students"][0]["id"] and by["IMG_0412.jpg"]["guess"] is None
    assert all(f["kind"] == "photo" for f in files)


def test_files_assigned_at_the_upload_go_to_their_pupils(sandbox, tmp_path):
    from penpal.pipeline import Runner
    c, aid = _class()
    lena, tom = (s["id"] for s in c["students"])
    paths = []
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        Image.new("RGB", (300, 400), "white").save(tmp_path / name)
        paths.append(str(tmp_path / name))
    r = Runner(lambda e: None)
    r._import(lambda **kw: None, aid, paths, None, {paths[0]: lena, paths[1]: tom, paths[2]: "nobody-in-this-class"})
    pages = {p["original"]: p for p in library.get_assignment(aid)["pages"]}
    assert pages["a.jpg"]["student_id"] == lena and pages["a.jpg"]["sorted_by"] == "teacher"
    assert pages["b.jpg"]["student_id"] == tom
    assert pages["c.jpg"]["student_id"] is None        # left open (or a pupil not in the list): PenPal sorts it
