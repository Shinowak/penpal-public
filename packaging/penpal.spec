# PyInstaller recipe: one folder with PenPal, Python and every library it needs – Windows and macOS.
# Linux is not frozen (system GTK + WebKit, see packaging/linux/install.sh and the build workflow).
# Build:  pyinstaller packaging/penpal.spec --noconfirm   (result in dist/PenPal, on macOS dist/PenPal.app)
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'VERSION = "([^"]+)"', (ROOT / "penpal" / "__init__.py").read_text()).group(1)
ICON = str(ROOT / "packaging" / "icons" / {"win32": "penpal.ico", "darwin": "penpal.icns"}.get(sys.platform, "penpal.png"))

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "web"), "web"), (str(ROOT / "penpal" / "data"), "penpal/data"), (str(ROOT / "LICENSE"), "."),
           (str(ROOT / "LICENCES.txt"), ".")],  # tools/collect_licences.py writes it before (#314)
    # loaded on demand inside PenPal – PyInstaller cannot see these imports
    hiddenimports=["penpal.app", "penpal.pipeline", "penpal.export", "penpal.handwriting", "penpal.students",
                   "penpal.readers", "penpal.feedback_blocks", "qrcode", "pi_heif", "xlrd", "openpyxl", "docx", "pypdfium2", "cryptography"]
                  + ["penpal.printocr", "penpal.typed"]
                  + (["objc", "Foundation", "Vision"] if sys.platform == "darwin" else [])  # Apple's text recognition
                  + (["winrt.windows.media.ocr", "winrt.windows.globalization", "winrt.windows.graphics.imaging",
                      "winrt.windows.storage", "winrt.windows.storage.streams", "winrt.windows.foundation"]
                     if sys.platform == "win32" else []),  # the text recognition built into Windows (printed text)
    # never needed: other GUI toolkits pywebview could use, test tools
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "qtpy", "pytest", "ruff",
              "readline"],
    # Linux (GTK): only the default theme and our two languages – not every icon theme of the build machine
    hooksconfig={"gi": {"icons": ["Adwaita"], "themes": ["Adwaita"], "languages": ["de", "en"]}},
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PenPal", icon=ICON,
          console=False,  # a window, no black console box
          upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PenPal", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="PenPal.app", icon=ICON, bundle_identifier="org.penpal.PenPal", version=VERSION,
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": VERSION,
                             "LSMinimumSystemVersion": "11.0", "NSHumanReadableCopyright": "EUPL-1.2"})
