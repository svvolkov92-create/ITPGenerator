import pytest
from conftest import ROOT

from generators.dxf.geometry import Rect, rotate
from generators.dxf.manifest import Manifest

MAN = Manifest(ROOT / "library" / "ITP_UGO_manifest.json")


@pytest.mark.parametrize("rot,expected", [(0, (2, 1)), (90, (-1, 2)), (180, (-2, -1)), (270, (1, -2))])
def test_rotate_exact(rot, expected):
    assert rotate((2, 1), rot) == expected


def test_mirror_is_about_block_y_axis():
    assert rotate((2, 1), 0, mirror=True) == (-2, 1)
    assert rotate((2, 1), 90, mirror=True) == (-1, -2)


def test_rotation_not_multiple_of_90_rejected():
    with pytest.raises(ValueError):
        rotate((1, 0), 45)


@pytest.mark.parametrize("name", sorted(MAN.blocks))
@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_insert_for_puts_port_at_target(name, rot):
    bd = MAN.block(name)
    for pname, pd in bd.ports.items():
        pl = bd.insert_for(pname, (10.0, -20.0), rot)
        assert pl.point(pd.pos) == (10.0, -20.0)


def test_mirror_forbidden_by_manifest():
    with pytest.raises(ValueError):
        MAN.block("ITP_NASOS").insert_for("in", (0, 0), 0, mirror=True)


def test_rect_segment_hits():
    r = Rect(0, 0, 10, 10)
    assert r.hits_segment((-5, 5), (15, 5))
    assert not r.hits_segment((-5, 0), (15, 0))   # по границе — не пересечение
    assert not r.hits_segment((-5, 12), (15, 12))
    assert r.overlaps(Rect(9, 9, 12, 12)) and not r.overlaps(Rect(10, 0, 12, 10))
