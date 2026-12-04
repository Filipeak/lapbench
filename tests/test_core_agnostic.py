"""The core must not know about any particular source: AC (or any game) lives only in its plugin."""

import re
import subprocess
import sys
import textwrap
from pathlib import Path

from lapbench.__main__ import build_parser

CORE = Path(__file__).parents[1] / "src" / "lapbench"

# Any plugin module (sources.<name>, except the shared contracts in sources.base) or AC detail.
SOURCE_SPECIFIC = re.compile(
    r"sources\.(?!base\b)\w+|ac_root|Assetto|acpmf|shared memory", re.IGNORECASE
)


def test_core_has_no_source_specifics():
    offenders = []
    for path in sorted(CORE.glob("*.py")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, 1):
            if SOURCE_SPECIFIC.search(line):
                offenders.append(f"{path.name}:{number}: {line.strip()}")

    assert offenders == []


def test_core_imports_no_plugin():
    # In a fresh interpreter, import the core and list any plugin modules that came with it.
    code = textwrap.dedent(
        """
        import sys
        import lapbench.__main__, lapbench.server, lapbench.recorder, lapbench.storage

        plugins = [
            name
            for name in sys.modules
            if name.startswith("lapbench.sources.") and name != "lapbench.sources.base"
        ]
        print(plugins)
        """
    )

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


def test_ac_probe_is_a_plugin_command():
    args = build_parser().parse_args(["ac-probe", "--out", "x.gz", "--seconds", "2"])

    assert args.command == "ac-probe"
    assert args.out == Path("x.gz")
    assert args.seconds == 2.0


def test_demo_command_comes_from_the_demo_plugin():
    from lapbench.sources import load_plugins, plugin_commands

    load_plugins()
    command_names = {command.name for command in plugin_commands()}

    assert {"demo", "ac-probe"} <= command_names
