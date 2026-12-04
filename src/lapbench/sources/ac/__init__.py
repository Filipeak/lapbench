"""Assetto Corsa plugin.

Provides the live shared-memory source, track geometry from AI line files, and the
`lapbench ac-probe` raw-capture command. Its constants (install folder, sample rate) live in
install.py and live.py.
"""

from .. import register_command, register_geometry, register_live_source, register_source_info
from .ai_file import ACGeometryProvider
from .live import ACLiveSource
from .probe import configure_command, run_command

register_source_info("ac", "Assetto Corsa")
register_live_source("ac")(ACLiveSource)
register_geometry("ac")(ACGeometryProvider)
register_command(
    "ac-probe",
    "capture raw Assetto Corsa shared memory to a file (for debugging the mapping)",
    configure_command,
    run_command,
)
