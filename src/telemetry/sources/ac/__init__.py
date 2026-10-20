"""Assetto Corsa plugin: live shared-memory source (and, later, track geometry)."""
from .. import register_live_source
from .live import ACLiveSource

register_live_source("ac")(ACLiveSource)
