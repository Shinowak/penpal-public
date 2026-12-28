"""Collect the licence texts of everything that goes into a package, while it is built (#314):

    python tools/collect_licences.py <LICENCES.txt> [--turbo] [--package <finished folder>] [--site <folder>]

Reads the libraries installed for this Python (or in <folder>). packaging/licences/ holds what a project left out of its own
package; --turbo adds the models that come with the Handschrift-Turbo; --package looks through what was built, because PyInstaller
also copies libraries from the build computer that no Python package names. The build stops when a text is missing, and when a
library is under the GPL: passing it on would ask for more than a text (its source, for instance) – leave it out or decide."""
import argparse
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEPT, WEB = ROOT / "packaging" / "licences", ROOT / "web"
# needed to build and test, not in the packages. PyInstaller's starter program is in them; its licence allows that for any
# program, so its text is collected, but it does not count as GPL.
TOOLS = {"pip", "pytest", "iniconfig", "pluggy", "coverage", "ruff", "altgraph", "macholib", "pefile", "pywin32-ctypes"}
GPL_ALLOWED = {"pyinstaller", "pyinstaller-hooks-contrib"}
UNSAID = {"clr-loader": "MIT"}  # says no licence in its package data; read from its licence text
TEXT = re.compile(r"licen[sc]e|copying|notice", re.I)
# in the text of a library: another one packed inside it is under the GPL (the compilers' libraries may be passed on: "exception")
GPL_INSIDE = re.compile(r"^\W*licen[sc]e[^:\n]{0,60}:(?!.*exception)(?!.*(?:lgpl|lesser)).*(?:gpl|general public)", re.I | re.M)
GPL_FILES = re.compile(r"libreadline|libgdbm|_gdbm|libx26[45]|pillow_jxl", re.I)
NOT_TEXT = {".py", ".pyc", ".pyi", ".json", ".h", ".so", ".dll", ".pyd", ".dylib"}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def licence(d: metadata.Distribution) -> str:
    said = d.metadata.get("License-Expression")
    if not said:
        said = " / ".join(c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier") or [] if c.startswith("License ::"))
    return said or (d.metadata.get("License") or "").strip().split("\n")[0][:80] or UNSAID.get(norm(d.metadata["Name"]), "")


def is_gpl(said: str) -> bool:
    """GPL or AGPL with no other choice; the LGPL allows using a library unchanged."""
    gpl = re.compile(r"(?<!L)GPL|GNU (Affero )?General Public", re.I)
    return any(all(gpl.search(x) for x in re.split(r"\bOR\b", part)) for part in re.split(r"\bAND\b", said))


def texts(d: metadata.Distribution) -> list[str]:
    found = []
    for f in d.files or []:
        if TEXT.search(f.name) and f.suffix.lower() not in NOT_TEXT or "licenses" in f.parts[:-1] and ".dist-info" in f.parts[0]:
            path = Path(d.locate_file(f))
            if path.is_file():
                found.append(path.read_text(encoding="utf-8", errors="replace").strip())
    name = norm(d.metadata["Name"])
    for kept in KEPT.glob("*.txt"):
        k = norm(kept.stem)
        if name == k or k == "pyobjc" and name.startswith("pyobjc-"):
            found.append(kept.read_text(encoding="utf-8").strip())
    return list(dict.fromkeys(t for t in found if t))


def python_text() -> str:
    lib = f"lib/python{sys.version_info[0]}.{sys.version_info[1]}"
    for p in (Path(sys.base_prefix, "LICENSE.txt"), Path(sys.base_prefix, lib, "LICENSE.txt"), Path(sys.base_prefix, "LICENSE")):
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def collect(site: str | None, turbo: bool, package: str | None) -> str:
    libraries = {}
    for d in metadata.distributions(**({"path": [site]} if site else {})):
        name = norm(d.metadata["Name"] or "")
        if name and name not in TOOLS:
            libraries.setdefault(name, d)
    parts = [(f"Python {sys.version.split()[0]}", "PSF-2.0", [t] if (t := python_text()) else [])]
    parts += [(f"{d.metadata['Name']} {d.version}", licence(d), texts(d)) for _, d in sorted(libraries.items())]
    wrong = [f"{n}: its licence text is missing – add it to packaging/licences/" for n, _, t in parts if not t]
    wrong += [f"{n}: does not say its licence – read its text and add it to UNSAID" for n, said, _ in parts if not said]
    wrong += [f"{n}: {said} – leave it out of the package or decide" for (n, said, _), key in zip(parts[1:], sorted(libraries))
              if said and is_gpl(said) and key not in GPL_ALLOWED]
    wrong += [f"{n}: a library packed inside it is under the GPL ({m.group().strip()})" for (n, _, t), key in zip(parts[1:], sorted(libraries))
              if key not in GPL_ALLOWED and (m := GPL_INSIDE.search("\n".join(t)))]
    wrong += [f"{f.name}: under the GPL, copied from the build computer – leave its module out (PyInstaller --exclude-module)"
              for f in sorted(Path(package).rglob("*") if package else []) if GPL_FILES.search(f.name)]
    if wrong:
        raise SystemExit("Licences (#314):\n" + "\n".join(wrong))
    line = "=" * 100
    out = ["Licences of the parts in this package / Lizenzen der Bausteine in diesem Paket", "",
           *(f"  {n} – {said}" for n, said, _ in parts)]
    if turbo:
        out += ["", line, (KEPT / "turbo-models.txt").read_text(encoding="utf-8").strip()]
    else:
        out += ["", line, "Inter (the font of the window) – SIL OFL 1.1", line, "", (WEB / "fonts" / "OFL-Inter.txt").read_text(encoding="utf-8").strip()]
    for n, said, found in parts:
        out += ["", line, f"{n} – {said}", line, "", "\n\n--------\n\n".join(found)]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--turbo", action="store_true")
    a.add_argument("--site")
    a.add_argument("--package")
    args = a.parse_args()
    args.out.write_text(collect(args.site, args.turbo, args.package), encoding="utf-8")
