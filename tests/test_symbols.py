import pytest

from almanac.symbols import projectx_to_cme


def test_identity_root():
    assert projectx_to_cme("CON.F.US.MNQ.U26", {}) == "MNQU6"


def test_mapped_root():
    assert projectx_to_cme("CON.F.US.CLE.U26", {"CLE": "CL"}) == "CLU6"


@pytest.mark.parametrize("bad", ["MNQU6", "CON.F.US.MNQ", "CON.F.US.MNQ.UXX"])
def test_rejects_unrecognized(bad):
    with pytest.raises(ValueError):
        projectx_to_cme(bad, {})
