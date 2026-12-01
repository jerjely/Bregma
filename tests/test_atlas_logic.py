"""Geometry checks for atlas_io, run against a synthetic volume.

The real Allen atlas is a few hundred MB and is downloaded on first launch,
so these tests build a small phantom brain with a known shape instead and
check the parts that are easy to get subtly wrong: where the dorsal surface
is found, what a vertical track passes through, and how structures are
located along the AP axis.
"""

import numpy as np
import pytest

from bregma.atlas_io import OUTSIDE, Atlas, StructureHit

# ids
CTX, HPF, SUB, THAL = 10, 20, 30, 40


class PhantomAtlas(Atlas):
    """An Atlas with a hand-built volume, bypassing brainglobe."""

    def __init__(self):  # noqa: D107 - deliberately skips the parent
        self.name = "phantom"
        self.res_ap = self.res_dv = self.res_ml = 100.0
        self.n_ap, self.n_dv, self.n_ml = 20, 30, 40

        ann = np.zeros((self.n_ap, self.n_dv, self.n_ml), dtype=np.uint32)
        # a brain occupying dv 5..25, ml 5..35, every ap slice
        ann[:, 5:25, 5:35] = CTX
        # hippocampal formation under the cortex, with cortex again below it
        ann[:, 12:16, 8:32] = HPF
        # subiculum: only in the posterior half, lateral on both sides
        ann[12:18, 12:16, 10:16] = SUB
        ann[12:18, 12:16, 24:30] = SUB
        # thalamus deep and central
        ann[:, 18:24, 14:26] = THAL
        self.annotation = ann

        self.reference = (ann > 0).astype(np.float32) * 300.0
        self.display = np.clip(self.reference / 300.0, 0, 1)

        self._structures_by_id = {
            CTX: StructureHit(CTX, "CTX", "cortex"),
            HPF: StructureHit(HPF, "HPF", "hippocampal formation"),
            SUB: StructureHit(SUB, "SUB", "subiculum"),
            THAL: StructureHit(THAL, "TH", "thalamus"),
        }
        self._descendants = {
            "CTX": (CTX,),
            "HPF": (HPF, SUB),
            "SUB": (SUB,),
            "TH": (THAL,),
        }

    def _descendant_ids(self, acronym):  # type: ignore[override]
        return self._descendants[acronym]


@pytest.fixture
def atlas() -> PhantomAtlas:
    return PhantomAtlas()


# ------------------------------------------------------------- lookups -- #
def test_midline_is_the_centre_of_the_volume(atlas):
    assert atlas.midline_ml_um == pytest.approx(40 * 100.0 / 2)


def test_voxel_lookup(atlas):
    assert atlas.at_index(15, 13, 12).acronym == "SUB"
    assert atlas.at_index(15, 20, 20).acronym == "TH"
    assert atlas.at_index(0, 0, 0) is OUTSIDE


def test_out_of_bounds_is_outside_not_an_error(atlas):
    assert atlas.at_index(-1, 5, 5) is OUTSIDE
    assert atlas.at_index(0, 999, 5) is OUTSIDE


def test_index_um_round_trip(atlas):
    assert atlas.um_to_index(*atlas.index_to_um(7, 11, 23)) == (7, 11, 23)


# ------------------------------------------------------------- surface -- #
def test_surface_is_the_first_annotated_voxel(atlas):
    # the brain starts at dv index 5, so 500 um down the CCF DV axis
    assert atlas.surface_dv_um(10, 20) == pytest.approx(500.0)


def test_surface_is_none_outside_the_brain(atlas):
    assert atlas.surface_dv_um(10, 0) is None


def test_surface_respects_bounds(atlas):
    assert atlas.surface_dv_um(999, 20) is None


# --------------------------------------------------------------- track -- #
def test_track_lists_structures_in_order_with_thickness(atlas):
    rows = atlas.path_structures(ap_i=15, ml_i=12, dv_i_target=14)
    acronyms = [hit.acronym for hit, _ in rows]
    # SUB sits directly under the cortex in this column
    assert acronyms == ["CTX", "SUB"]

    # cortex spans dv 5..11 inclusive = 7 voxels of 100 um
    assert rows[0][1] == pytest.approx(0.7)
    # and the track accounts for every voxel from the surface to the target
    total = sum(t for _, t in rows)
    assert total == pytest.approx((14 - 5 + 1) * 0.1)


def test_track_outside_the_brain_is_empty(atlas):
    assert atlas.path_structures(ap_i=10, ml_i=0, dv_i_target=20) == []


def test_track_collapses_repeated_labels(atlas):
    rows = atlas.path_structures(ap_i=0, ml_i=20, dv_i_target=23)
    # no SUB on this slice: cortex, then HPF, then cortex again, then thalamus
    assert [h.acronym for h, _ in rows] == ["CTX", "HPF", "CTX", "TH"]


# ---------------------------------------------------------- structures -- #
def test_best_slice_is_inside_the_structure(atlas):
    best = atlas.best_slice("SUB")
    assert best is not None
    assert 12 <= best < 18


def test_structure_absent_from_slices_outside_its_range(atlas):
    counts, _ = atlas.structure_profile("SUB")
    assert counts[:12].sum() == 0
    assert counts[18:].sum() == 0
    assert counts[12:18].min() > 0


def test_ap_extent_matches_the_phantom(atlas):
    extent = atlas.ap_extent_um("SUB")
    assert extent == (pytest.approx(1200.0), pytest.approx(1700.0))


def test_parent_structure_includes_descendants(atlas):
    mask = atlas.slice_mask("HPF", 15)
    # the HPF mask must cover the SUB voxels too
    assert mask[13, 12]
    assert mask[13, 20]


def test_hemisphere_centroid_picks_the_requested_side(atlas):
    high = atlas.hemisphere_centroid("SUB", 15, prefer_ml_index_high=True)
    low = atlas.hemisphere_centroid("SUB", 15, prefer_ml_index_high=False)
    assert high is not None and low is not None
    assert high[1] > atlas.n_ml / 2 > low[1]
    # and both land inside the structure
    assert atlas.at_index(15, *high).acronym == "SUB"
    assert atlas.at_index(15, *low).acronym == "SUB"


def test_sagittal_mask_matches_coronal(atlas):
    ml_i = 12
    sag = atlas.sagittal_mask("SUB", ml_i)
    assert sag[15, 13]
    assert not sag[0, 13]


def test_known_structures_are_recognised_by_acronym(atlas):
    assert atlas.has_structure("SUB")
    assert atlas.has_structure("CTX")


def test_unknown_acronyms_are_rejected_rather_than_raising(atlas):
    assert not atlas.has_structure("NOPE")
    assert not atlas.has_structure("")
