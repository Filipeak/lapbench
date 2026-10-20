"""The core must not know about any particular source: AC (or any game) lives only in its plugin."""
import re
import subprocess
import sys
from pathlib import Path

from lapbench.__main__ import build_parser
from lapbench.config import load_settings

CORE = Path(__file__).parents[1] / "src" / "lapbench"
SOURCE_SPECIFIC = re.compile(r"sources\.ac|ac_root|Assetto|acpmf|shared memory", re.IGNORECASE)


def test_core_has_no_source_specifics():
    offenders = [f"{p.name}:{i}: {line.strip()}"
                 for p in sorted(CORE.glob("*.py"))
                 for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if SOURCE_SPECIFIC.search(line)]
    assert offenders == []


def test_core_imports_no_plugin():
    code = ("import sys, lapbench.__main__, lapbench.server, lapbench.recorder, lapbench.storage; "
            "print([m for m in sys.modules if m.startswith('lapbench.sources.') and m != 'lapbench.sources.base'])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_plugin_settings_section(tmp_path):
    cfg = tmp_path / "lapbench.toml"
    cfg.write_text('source = "ac"\n\n[ac]\nroot = "D:/AC"\n', encoding="utf-8")
    s = load_settings(cfg)
    assert s.source == "ac" and s.plugin("ac") == {"root": "D:/AC"} and s.plugin("x") == {}


def test_ac_probe_is_a_plugin_command():
    a = build_parser().parse_args(["ac-probe", "--out", "x.gz", "--seconds", "2"])
    assert (a.command, a.out, a.seconds) == ("ac-probe", Path("x.gz"), 2.0)
