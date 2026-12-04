import pytest
from helpers import circle_ai

from lapbench.sources.ac.ai_file import ACGeometryProvider
from lapbench.sources.ac.install import find_ac_root
from lapbench.sources.ac.sections import read_sections
from lapbench.sources.base import TrackSection

# Sections 2 and 3 are malformed. Section 4 has no TEXT, so it is named after its header.
INI = """[SECTION_0]
IN=0.978
OUT=1
TEXT=Pits Straight

[SECTION_1]
IN=0.058
OUT=0.098
TEXT=Würth

[SECTION_2]
IN=0.3
TEXT=no out, skipped

[SECTION_3]
IN=abc
OUT=0.5
TEXT=not a number, skipped

[SECTION_4]
IN=0.6
OUT=0.7
"""


def test_read_sections(tmp_path):
    path = tmp_path / "sections.ini"
    path.write_bytes(INI.encode("utf-8"))

    assert read_sections(path) == (
        TrackSection("Pits Straight", 0.978, 1.0),
        TrackSection("Würth", 0.058, 0.098),
        TrackSection("SECTION_4", 0.6, 0.7),
    )


def test_read_sections_latin1_and_missing(tmp_path):
    path = tmp_path / "sections.ini"
    path.write_bytes(INI.encode("latin-1"))

    assert read_sections(path)[1].name == "Würth"
    assert read_sections(tmp_path / "nope.ini") == ()


def test_provider_reads_layout_sections(tmp_path):
    tracks = tmp_path / "content" / "tracks"

    circle_ai(tracks / "bar" / "gp" / "ai" / "fast_lane.ai")
    data = tracks / "bar" / "gp" / "data"
    data.mkdir(parents=True)
    (data / "sections.ini").write_text(INI, encoding="utf-8")

    # foo has no sections.ini
    circle_ai(tracks / "foo" / "ai" / "fast_lane.ai")

    provider = ACGeometryProvider(root=tmp_path)

    assert len(provider.get("bar", "gp").sections) == 3
    assert provider.get("foo", "").sections == ()


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_real_silverstone_corners():
    geometry = ACGeometryProvider().get("ks_silverstone", "gp")
    names = [section.name for section in geometry.sections]

    assert "Club Corner" in names
    assert "Becketts Corner" in names
