"""Every kind of work says what it did when it ends – the status bar never shows a bare 'Done.'"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_job_kind_has_a_text_for_its_end():
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "penpal").glob("*.py"))
    kinds = set(re.findall(r'submit\("([a-z_]+)"', src)) | set(re.findall(r'"kind": "([a-z_]+)", "label"', src))
    i18n = (ROOT / "web" / "i18n-app.js").read_text(encoding="utf-8")
    for lang_block in i18n.split("\n};")[:2]:  # English, then German
        missing = sorted(k for k in kinds if not re.search(rf"\bjob_{k}:", lang_block))
        assert not missing, missing
        # … and a name for the job itself ("assessing") – shown when it was stopped, paused or failed
        unnamed = sorted(k for k in kinds if not re.search(rf"\bpz_k_{k}:", lang_block))
        assert not unnamed, unnamed
