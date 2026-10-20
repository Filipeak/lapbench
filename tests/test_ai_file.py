import numpy as np
import pytest

from helpers import circle_ai, write_ai_file
from lapbench.config import Settings
from lapbench.sources import geometry_provider
from lapbench.sources.ac.ai_file import ACGeometryProvider, ai_edges, read_ai_line
from lapbench.sources.ac.install import find_ac_root


def test_read_ai_line_parses_points_and_sides(tmp_path):
    p = write_ai_file(tmp_path / "fast_lane.ai", [(1, 2, 3), (4, 5, 6), (7, 8, 9)], [0, 5, 10], [1, 2, 3], [4, 5, 6])
    ai = read_ai_line(p)
    assert ai.points.shape == (3, 3) and np.allclose(ai.points[1], (4, 5, 6))
    assert np.allclose(ai.length, (0, 5, 10))
    assert np.allclose(ai.side_left, (1, 2, 3)) and np.allclose(ai.side_right, (4, 5, 6))


def test_edges_orientation(tmp_path):
    left, right = ai_edges(read_ai_line(circle_ai(tmp_path / "a.ai", left=4.0, right=6.0)))
    assert np.allclose(np.hypot(*right.T), 94, atol=.5)
    assert np.allclose(np.hypot(*left.T), 104, atol=.5)


def test_zero_sides_gives_no_edges(tmp_path):
    assert ai_edges(read_ai_line(circle_ai(tmp_path / "a.ai", left=0.0, right=0.0))) is None


def _ac_root(tmp_path):
    circle_ai(tmp_path / "content" / "tracks" / "foo" / "ai" / "fast_lane.ai")
    circle_ai(tmp_path / "content" / "tracks" / "bar" / "gp" / "ai" / "fast_lane.ai", r=50.0)
    ui = tmp_path / "content" / "tracks" / "bar" / "ui" / "gp"
    ui.mkdir(parents=True)
    (ui / "ui_track.json").write_text('{"name": "Bar GP"}', encoding="utf-8")
    return tmp_path


def test_provider_resolves_layout_paths(tmp_path):
    prov = ACGeometryProvider(Settings(plugins={"ac": {"root": str(_ac_root(tmp_path))}}))
    foo, bar = prov.get("foo", ""), prov.get("bar", "gp")
    assert foo.left is not None and foo.center.shape[1] == 2
    assert bar.name == "Bar GP" and abs(bar.length - 2 * np.pi * 50 * 719 / 720) < 1


def test_provider_missing_track_returns_none(tmp_path):
    prov = ACGeometryProvider(Settings(plugins={"ac": {"root": str(_ac_root(tmp_path))}}))
    assert prov.get("baz", "") is None


def test_provider_corrupt_file_returns_none(tmp_path):
    bad = tmp_path / "content" / "tracks" / "bad" / "ai" / "fast_lane.ai"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"\x07\x00")
    assert ACGeometryProvider(Settings(plugins={"ac": {"root": str(tmp_path)}})).get("bad", "") is None


def test_ac_geometry_registered(tmp_path):
    import lapbench.sources.ac  # noqa: F401
    assert isinstance(geometry_provider("ac", Settings(plugins={"ac": {"root": str(tmp_path)}})), ACGeometryProvider)


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_real_brands_hatch():
    g = ACGeometryProvider(Settings()).get("ks_brands_hatch", "gp")
    assert abs(g.length - 3886) < 5 and g.left is not None and g.name
