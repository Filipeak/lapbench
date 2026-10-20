"""Assetto Corsa plugin: live shared-memory source and track geometry from AI line files."""
from .. import register_geometry, register_live_source
from .ai_file import ACGeometryProvider
from .live import ACLiveSource

register_live_source("ac")(ACLiveSource)
register_geometry("ac")(ACGeometryProvider)
