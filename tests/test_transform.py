"""Checks on the CCF -> stereotaxic conversion."""

import numpy as np
import pytest

from bregma.transform import (
    DEFAULT_BL_REFERENCE_MM,
    DEFAULT_BREGMA_AP_UM,
    DEFAULT_BREGMA_DV_UM,
    StereotaxicFrame,
)

MIDLINE = 5700.0


def frame(**kw) -> StereotaxicFrame:
    return StereotaxicFrame(midline_ml_um=MIDLINE, **kw)


# ---------------------------------------------------------------- basics -- #
def test_bregma_is_the_origin():
    f = frame()
    assert f.ap_from_bregma(DEFAULT_BREGMA_AP_UM) == pytest.approx(0.0)
    assert f.dv_from_bregma(DEFAULT_BREGMA_DV_UM) == pytest.approx(0.0)
    assert f.ml_from_midline(MIDLINE)[0] == pytest.approx(0.0)


def test_posterior_points_are_negative():
    f = frame()
    # 3.4 mm behind bregma along the CCF AP axis
    ap_um = DEFAULT_BREGMA_AP_UM + 3400
    assert f.ap_from_bregma(ap_um) == pytest.approx(-3.4)


def test_lambda_reference_is_bregma_plus_bl():
    f = frame(bl_measured_mm=4.2)
    ap_um = DEFAULT_BREGMA_AP_UM + 3400
    # dorsal subiculum ~3.4 mm behind bregma sits ~0.8 mm anterior to lambda
    # (a measured 4.20 against the 4.21 reference scales AP by 0.998)
    assert f.ap_from_lambda(ap_um) == pytest.approx(0.8, abs=0.01)
    # lambda itself reads as zero
    lambda_um = f.ap_um_from_bregma_mm(-4.2)
    assert f.ap_from_lambda(lambda_um) == pytest.approx(0.0, abs=1e-9)


def test_ml_reported_as_magnitude_with_side():
    f = frame()
    mm, side = f.ml_from_midline(MIDLINE + 2000)
    assert mm == pytest.approx(2.0)
    assert side == f.ml_increases_to

    mm, other = f.ml_from_midline(MIDLINE - 2000)
    assert mm == pytest.approx(2.0)
    assert other != side


def test_depth_below_surface_is_negative():
    f = frame()
    surface = 600.0
    assert f.dv_from_surface(surface + 1800, surface) == pytest.approx(-1.8)


# ----------------------------------------------------------- bl scaling -- #
def test_scale_is_one_at_the_reference_distance():
    assert frame(bl_measured_mm=DEFAULT_BL_REFERENCE_MM).scale == pytest.approx(1.0)


def test_longer_skull_pushes_ap_further_out():
    short = frame(bl_measured_mm=4.0)
    long = frame(bl_measured_mm=4.4)
    ap_um = DEFAULT_BREGMA_AP_UM + 3400
    assert abs(long.ap_from_bregma(ap_um)) > abs(short.ap_from_bregma(ap_um))
    assert long.ap_from_bregma(ap_um) == pytest.approx(-3.4 * 4.4 / 4.21, abs=1e-6)


def test_ml_and_dv_unscaled_unless_asked():
    f = frame(bl_measured_mm=4.6)
    assert f.ml_from_midline(MIDLINE + 2000)[0] == pytest.approx(2.0)

    g = frame(bl_measured_mm=4.6, scale_ml_dv=True)
    assert g.ml_from_midline(MIDLINE + 2000)[0] == pytest.approx(2.0 * 4.6 / 4.21)


def test_bad_bl_values_rejected():
    with pytest.raises(ValueError):
        frame(bl_measured_mm=0).scale
    with pytest.raises(ValueError):
        frame(bl_reference_mm=0).scale


# ------------------------------------------------------------- inverses -- #
@pytest.mark.parametrize("bl", [3.9, 4.21, 4.5])
@pytest.mark.parametrize("ap_mm", [-4.0, -3.4, 0.0, 1.8])
def test_ap_round_trip(bl, ap_mm):
    f = frame(bl_measured_mm=bl)
    assert f.ap_from_bregma(f.ap_um_from_bregma_mm(ap_mm)) == pytest.approx(ap_mm)


@pytest.mark.parametrize("ml_mm", [0.0, 1.25, 2.0, 3.6])
def test_ml_round_trip(ml_mm):
    f = frame()
    for side in ("left", "right"):
        um = f.ml_um_from_mm(ml_mm, side)
        back_mm, back_side = f.ml_from_midline(um)
        assert back_mm == pytest.approx(ml_mm)
        if ml_mm > 0:
            assert back_side == side


def test_dv_round_trip():
    f = frame()
    for dv_mm in (-0.5, -1.8, -4.2):
        assert f.dv_from_bregma(f.dv_um_from_bregma_mm(dv_mm)) == pytest.approx(dv_mm)


# -------------------------------------------------------------- describe -- #
def test_describe_is_self_consistent():
    f = frame(bl_measured_mm=4.2)
    ap_um = DEFAULT_BREGMA_AP_UM + 3400
    surface = 700.0
    d = f.describe(ap_um, surface + 1750, MIDLINE + 2000, surface)

    assert d["ap_bregma_mm"] == pytest.approx(-3.4, abs=0.01)
    assert d["ap_lambda_mm"] == pytest.approx(0.8, abs=0.01)
    assert d["ml_mm"] == pytest.approx(2.0)
    assert d["dv_surface_mm"] == pytest.approx(-1.75)
    assert d["ap_lambda_mm"] - d["ap_bregma_mm"] == pytest.approx(4.2, abs=0.01)


def test_describe_without_surface():
    f = frame()
    d = f.describe(DEFAULT_BREGMA_AP_UM, DEFAULT_BREGMA_DV_UM, MIDLINE)
    assert d["dv_surface_mm"] is None


def test_depth_typed_from_the_dura_round_trips():
    f = frame()
    surface = 640.0
    for dv_mm in (-0.5, -1.75, -3.0):
        um = f.dv_um_from_surface_mm(dv_mm, surface)
        assert f.dv_from_surface(um, surface) == pytest.approx(dv_mm)


def test_typed_depth_respects_the_lateral_scaling_switch():
    f = frame(bl_measured_mm=4.6, scale_ml_dv=True)
    um = f.dv_um_from_surface_mm(-2.0, 500.0)
    assert f.dv_from_surface(um, 500.0) == pytest.approx(-2.0)
