import pytest

from helpers import circle_ai
from lapbench.sources.ac.ai_file import ACGeometryProvider
from lapbench.sources.ac.install import find_ac_root
from lapbench.sources.ac.sections import read_sections
from lapbench.sources.base import TrackSection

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
    p = tmp_path / "sections.ini"
    p.write_bytes(INI.encode("utf-8"))
    assert read_sections(p) == (TrackSection("Pits Straight", 0.978, 1.0), TrackSection("Würth", 0.058, 0.098),
                                TrackSection("SECTION_4", 0.6, 0.7))


def test_read_sections_latin1_and_missing(tmp_path):
    p = tmp_path / "sections.ini"
    p.write_bytes(INI.encode("latin-1"))
    assert read_sections(p)[1].name == "Würth"
    assert read_sections(tmp_path / "nope.ini") == ()


def test_provider_reads_layout_sections(tmp_path):
    circle_ai(tmp_path / "content" / "tracks" / "bar" / "gp" / "ai" / "fast_lane.ai")
    data = tmp_path / "content" / "tracks" / "bar" / "gp" / "data"
    data.mkdir(parents=True)
    (data / "sections.ini").write_text(INI, encoding="utf-8")
    circle_ai(tmp_path / "content" / "tracks" / "foo" / "ai" / "fast_lane.ai")
    prov = ACGeometryProvider(root=tmp_path)
    assert len(prov.get("bar", "gp").sections) == 3 and prov.get("foo", "").sections == ()


@pytest.mark.skipif(find_ac_root() is None, reason="AC not installed")
def test_real_silverstone_corners():
    names = [s.name for s in ACGeometryProvider().get("ks_silverstone", "gp").sections]
    assert "Club Corner" in names and "Becketts Corner" in names
