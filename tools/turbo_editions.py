"""Which Handschrift-Turbo editions a run by hand builds (#96): the one chosen, or all six. Each edition costs GitHub
minutes (Windows count twice, Mac ten times), so a run builds only what is asked for.
    python tools/turbo_editions.py matrix linux   → the editions to build, as JSON for GitHub's matrix
    python tools/turbo_editions.py drop           → the Turbo releases that may go: the newest 3 of each edition stay;
                                                    a release goes only when none of its editions needs it
    python tools/turbo_editions.py newest <file>  → the newest Turbo release that holds this file (empty if none)
    python tools/turbo_editions.py unpack <folder> → unpacks every zip in the folder there and removes the zip; a damaged
                                                    one stops the build. Without 'unzip': GitHub's Windows has none (#306)
drop and newest read the repository's releases (GitHub API JSON) on stdin.
Used by .github/workflows/build-turbo.yml (matrix, drop) and build.yml (newest, unpack: the installer takes each edition, and
the party model, from its own newest release – a run of one edition holds only that one)."""
import json
import os
import shutil
import stat
import sys
import zipfile
from collections import Counter
from pathlib import Path

EDITIONS = [
    {"os": "windows-latest", "kind": "windows", "exe": "penpal-turbo.exe", "torch": "cpu"},
    {"os": "macos-latest", "kind": "macos", "exe": "penpal-turbo", "torch": "cpu"},   # Apple silicon (M1 and newer)
    {"os": "ubuntu-24.04", "kind": "linux", "exe": "penpal-turbo", "torch": "cpu"},
    # Grafikkarten-Lernpaket
    {"os": "windows-latest", "kind": "windows-nvidia", "exe": "penpal-turbo.exe", "torch": "cu128"},
    {"os": "ubuntu-24.04", "kind": "linux-nvidia", "exe": "penpal-turbo", "torch": "cu128"},
    {"os": "ubuntu-24.04", "kind": "linux-amd", "exe": "penpal-turbo", "torch": "rocm7.0"},
]


def matrix_for(edition: str) -> list[dict]:
    if edition == "all":
        return EDITIONS
    chosen = [e for e in EDITIONS if e["kind"] == edition]
    if not chosen:
        raise SystemExit(f"Unknown Turbo edition '{edition}'. Choose one of: "
                         + ", ".join(e["kind"] for e in EDITIONS) + ", all")
    return chosen


KEEP = 3  # the newest 3 builds of each edition (the teacher's choice) – never by date
PREFIX = "PenPal-Handschrift-Turbo-"


def _turbo_newest_first(releases: list[dict]) -> list[dict]:
    return sorted((r for r in releases if r["tag_name"].startswith("turbo-")), key=lambda r: r["created_at"], reverse=True)


def drop(releases: list[dict]) -> list[str]:
    newest_first = _turbo_newest_first(releases)
    kept = Counter()
    needed = set()
    for release in newest_first:
        for asset in release.get("assets") or []:
            name = asset["name"]
            if name.startswith(PREFIX) and name.endswith(".zip"):
                edition = name[len(PREFIX):-len(".zip")]
                if kept[edition] < KEEP:
                    kept[edition] += 1
                    needed.add(release["tag_name"])
    return [r["tag_name"] for r in reversed(newest_first) if r["tag_name"] not in needed]


def newest(releases: list[dict], file: str) -> str:
    return next((r["tag_name"] for r in _turbo_newest_first(releases)
                 if any(a["name"] == file for a in r.get("assets") or [])), "")


def unpack(folder: Path, links: bool = os.name != "nt") -> None:
    """links=False (Windows): the real file takes the place of each link. The party model is packed on Linux as Hugging
    Face stores it – names linked to files in blobs/; without links its reader takes the named files alone (#306)."""
    linked = []
    for file in sorted(folder.glob("*.zip")):
        try:
            with zipfile.ZipFile(file) as z:
                for entry in z.infolist():
                    mode = entry.external_attr >> 16 if entry.create_system == 3 else 0  # 3: packed on Linux or Mac
                    if stat.S_ISLNK(mode):
                        link = folder / entry.filename
                        link.parent.mkdir(parents=True, exist_ok=True)
                        target = z.read(entry).decode()
                        if links:
                            os.symlink(target, link)
                        else:
                            linked.append((Path(os.path.normpath(link.parent / target)), link))
                        continue
                    out = z.extract(entry, folder)
                    if mode and not entry.is_dir():
                        os.chmod(out, stat.S_IMODE(mode))  # zipfile drops it – the programs must stay executable
        except (zipfile.BadZipFile, OSError) as e:
            raise SystemExit(f"{file.name} could not be unpacked: {e}")
        file.unlink()
    for target, link in linked:
        shutil.copyfile(target, link)
    for target in {t for t, _ in linked if t.parent.name == "blobs"}:
        target.unlink()  # not everything twice


USAGE = "usage: turbo_editions.py matrix <edition> | drop | newest <file> | unpack <folder> [no-links]"

if __name__ == "__main__":
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if cmd == "matrix" and len(args) == 1:
        print(json.dumps(matrix_for(args[0])))
    elif cmd == "drop" and not args:
        print(json.dumps(drop(json.load(sys.stdin))))
    elif cmd == "newest" and len(args) == 1:
        print(newest(json.load(sys.stdin), args[0]))
    elif cmd == "unpack" and len(args) == 1:
        unpack(Path(args[0]))
    elif cmd == "unpack" and args[1:] == ["no-links"]:
        unpack(Path(args[0]), links=False)
    else:
        raise SystemExit(USAGE)
