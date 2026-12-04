import numpy as np
import pytest
from helpers import circle_ai, write_ai_file

from lapbench.sources import geometry_provider
from lapbench.sources.ac.ai_file import ACGeometryProvider, ai_edges, read_ai_line
from lapbench.sources.ac.install import find_ac_root


def test_read_ai_line_parses_points_and_sides(tmp_path):
    path = write_ai_file(
        tmp_path / "fast_lane.ai",
        points=[(1, 2, 3), (4, 5, 6), (7, 8, 9)],
        lengths=[0, 5, 10],
        side_left=[1, 2, 3],
        side_right=[4, 5, 6],
    )

    ai = read_ai_line(path)

    assert ai.points.shape == (3, 3)
    assert np.allclose(ai.points[1], (4, 5, 6))
    assert np.allclose(ai.length, (0, 5, 10))
    assert np.allclose(ai.side_left, (1, 2, 3))
    assert np.allclose(ai.side_right, (4, 5, 6))


def test_edges_orientation(tmp_path):
    path = circle_ai(tmp_path / "a.ai", left=4.0, right=6.0)

    left, right = ai_edges(read_ai_line(path))

    # The line is a circle of radius 100: the right edge is 6 m inside, the left 4 m outside.
    right_radii = np.hypot(right[:, 0], right[:, 1])
    left_radii = np.hypot(left[:, 0], left[:, 1])
    assert np.allclose(right_radii, 94, atol=0.5)
    assert np.allclose(left_radii, 104, atol=0.5)


def test_zero_sides_gives_no_edges(tmp_path):
    path = circle_ai(tmp_path / "a.ai", left=0.0, right=0.0)
    ai = read_ai_line(path)

    assert ai_edges(ai) is None


def _ac_root(tmp_path):
    """A fake AC install with track foo (no layouts) and track bar, layout gp (radius 50)."""
    tracks = tmp_path / "content" / "tracks"
    circle_ai(tracks / "foo" / "ai" / "fast_lane.ai")
    circle_ai(tracks / "bar" / "gp" / "ai" / "fast_lane.ai", r=50.0)

    ui = tracks / "bar" / "ui" / "gp"
    ui.mkdir(parents=True)
    (ui / "ui_track.json").write_text('{"name": "Bar GP"}', encoding="utf-8")

    return tmp_path


def test_provider_resolves_layout_paths(tmp_path):
    provider = ACGeometryProvider(root=_ac_root(tmp_path))

    foo = provider.get("foo", "")
    bar = provider.get("bar", "gp")

    assert foo.left is not None
    assert foo.center.shape[1] == 2
    assert bar.name == "Bar GP"
    # the length runs to the last of the 720 points, one point short of the full circle
    expected_length = 2 * np.pi * 50 * 719 / 720
    assert abs(bar.length - expected_length) < 1


def test_provider_missing_track_returns_none(tmp_path):
    provider = ACGeometryProvider(root=_ac_root(tmp_path))
    assert provider.get("baz", "") is None


def test_provider_corrupt_file_returns_none(tmp_path):
    bad = tmp_path / "content" / "tracks" / "bad" / "ai" / "fast_lane.ai"
    bad.parent.mkdir(parents=True)
    # two bytes: not even a full header
    bad.write_bytes(b"\x07\x00")

    provider = ACGeometryProvider(root=tmp_path)

    assert provider.get("bad", "") is None


def test_ac_geometry_registered(tmp_path):
    import lapbench.sources.ac  # noqa: F401

    assert isinstance(geometry_provider("ac"), ACGeometryProvider)


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_real_brands_hatch():
    geometry = ACGeometryProvider().get("ks_brands_hatch", "gp")

    assert abs(geometry.length - 3886) < 5
    assert geometry.left is not None
    assert geometry.name
