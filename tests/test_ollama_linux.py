"""Ollama on Linux: from the distribution's packages where they exist (updated by the system), else ollama.com's
script (PenPal offers its updates). The root script must fall back only where a package may really be missing."""

import subprocess
from pathlib import Path

from penpal import ollama


def plan(tools, vendor=None):
    return ollama.linux_plan(vendor, which=lambda n: n in tools)


def test_package_manager_per_distribution():
    assert plan({"pacman"})["manager"] == "pacman"
    assert plan({"dnf"})["manager"] == "dnf"
    assert plan({"zypper"})["manager"] == "zypper"
    for other in ({"apt", "snap"}, {"apt"}, set()):  # Debian, Ubuntu (no snap any more), anything else
        p = plan(other)
        assert p["manager"] == "script" and p["install"] is None and p["command"] == ollama.OFFICIAL_LINUX


def test_arch_takes_the_graphics_cards_variant():
    assert "ollama-cuda" in plan({"pacman"}, "nvidia")["install"]
    assert "ollama-rocm" in plan({"pacman"}, "amd")["install"]
    assert plan({"pacman"}, "intel")["install"].endswith(" ollama")
    assert plan({"pacman"})["fallback"] is False  # Arch always has the package
    assert plan({"dnf"})["fallback"] is True and plan({"zypper"})["fallback"] is True


def _run(script: str, tmp_path: Path, fake: dict) -> tuple[int, str]:
    """Run the root script with fake package managers/systemctl/sh on PATH (nothing real is installed)."""
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    for name, code in fake.items():
        f = bin_ / name
        f.write_text(f"#!/bin/sh\necho {name} \"$@\" >> '{tmp_path}/calls'\nexit {code}\n")
        f.chmod(0o755)
    (tmp_path / "calls").write_text("")
    s = tmp_path / "root.sh"
    s.write_text(script)
    r = subprocess.run(["/bin/sh", str(s)], env={"PATH": f"{bin_}:/usr/bin:/bin"}, capture_output=True, text=True)
    return r.returncode, (tmp_path / "calls").read_text()


def test_root_script_package_then_service(tmp_path):
    official = tmp_path / "install.sh"
    official.write_text("echo official >> '%s/calls'\n" % tmp_path)
    code, calls = _run(ollama.linux_root_script(plan({"dnf"}), official), tmp_path, {"dnf": 0, "systemctl": 0})
    assert code == 0 and "dnf install -y ollama" in calls and "systemctl enable --now ollama.service" in calls
    assert "official" not in calls


def test_root_script_falls_back_where_the_package_may_be_missing(tmp_path):
    official = tmp_path / "install.sh"
    official.write_text("echo official >> '%s/calls'\n" % tmp_path)
    code, calls = _run(ollama.linux_root_script(plan({"zypper"}), official), tmp_path, {"zypper": 104, "systemctl": 0})
    assert code == 0 and "official" in calls and "systemctl" not in calls


def test_root_script_on_arch_never_installs_beside_pacman(tmp_path):
    official = tmp_path / "install.sh"
    official.write_text("echo official >> '%s/calls'\n" % tmp_path)
    code, calls = _run(ollama.linux_root_script(plan({"pacman"}), official), tmp_path, {"pacman": 1, "systemctl": 0})
    assert code == 3 and "official" not in calls  # → the setup shows the pacman command instead


def test_root_script_without_package_manager_runs_the_official_script(tmp_path):
    official = tmp_path / "install.sh"
    official.write_text("echo official >> '%s/calls'\n" % tmp_path)
    code, calls = _run(ollama.linux_root_script(plan({"apt"}), official), tmp_path, {})
    assert code == 0 and "official" in calls
    assert ollama.linux_root_script(plan({"apt"}), None).strip().endswith("exit 3")  # offline: nothing to run


def test_update_only_for_a_newer_release(monkeypatch):
    monkeypatch.setattr(ollama, "from_official_script", lambda: True)
    monkeypatch.setattr(ollama, "version", lambda: "0.40.2")
    monkeypatch.setattr(ollama, "latest_release", lambda timeout=5: "0.40.15")
    assert ollama.update_available()["latest"] == "0.40.15"  # 15 > 2 as numbers, not as text
    monkeypatch.setattr(ollama, "latest_release", lambda timeout=5: "0.40.2")
    assert ollama.update_available() is None
    monkeypatch.setattr(ollama, "latest_release", lambda timeout=5: None)  # offline
    assert ollama.update_available() is None


def test_packaged_ollama_is_never_offered_an_update(monkeypatch):
    monkeypatch.setattr(ollama.sys, "platform", "linux")
    monkeypatch.setattr(ollama, "find_binary", lambda: "/usr/bin/ollama")
    assert ollama.from_official_script() is False
    monkeypatch.setattr(ollama, "find_binary", lambda: "/usr/local/bin/ollama")
    assert ollama.from_official_script() is True


def test_a_too_old_or_missing_distribution_package_is_not_used():
    tools = {"dnf"}
    assert ollama.choose_linux_plan(None, lambda n: n in tools, lambda m, p: "0.9.4")["manager"] == "script"  # Fedora 43
    assert ollama.choose_linux_plan(None, lambda n: n in tools, lambda m, p: None)["manager"] == "script"  # no package
    assert ollama.choose_linux_plan(None, lambda n: n in tools, lambda m, p: "0.40.15-1.fc44")["manager"] == "dnf"
    asked = []
    ollama.choose_linux_plan("nvidia", lambda n: n == "pacman", lambda m, p: asked.append((m, p)) or "0.40.15-1")
    assert asked == [("pacman", "ollama-cuda")]  # the variant that would be installed
