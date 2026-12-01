"""Exercise the web exporter against a phantom atlas.

Checks the part that would be invisible until it was wrong in a browser:
that the palette index and the template grey survive the trip into a PNG
and back out of the red, green and blue channels.
"""

import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import export_web  # noqa: E402

CTX, HPF, SUB_L, SUB_R, TH = 10, 20, 30, 31, 40


class PhantomBG:
    orientation = "asr"
    resolution = (100.0, 100.0, 100.0)

    def __init__(self):
        ann = np.zeros((20, 30, 40), dtype=np.uint32)
        ann[:, 5:25, 5:35] = CTX
        ann[:, 12:16, 8:32] = HPF
        ann[12:18, 12:16, 10:16] = SUB_L
        ann[12:18, 12:16, 24:30] = SUB_R
        ann[:, 18:24, 14:26] = TH
        self.annotation = ann
        self.reference = (ann > 0).astype(np.float32) * 280.0
        self.structures = {
            CTX: {"acronym": "CTX", "name": "cortex", "structure_id_path": [CTX]},
            HPF: {"acronym": "HPF", "name": "hippocampal formation",
                  "structure_id_path": [HPF]},
            SUB_L: {"acronym": "SUBl", "name": "subiculum left",
                    "structure_id_path": [HPF, 99, SUB_L]},
            SUB_R: {"acronym": "SUBr", "name": "subiculum right",
                    "structure_id_path": [HPF, 99, SUB_R]},
            TH: {"acronym": "TH", "name": "thalamus", "structure_id_path": [TH]},
            99: {"acronym": "SUB", "name": "subiculum",
                 "structure_id_path": [HPF, 99]},
        }


@pytest.fixture
def exported(tmp_path, monkeypatch):
    fake = types.ModuleType("brainglobe_atlasapi")
    fake.BrainGlobeAtlas = lambda name: PhantomBG()
    monkeypatch.setitem(sys.modules, "brainglobe_atlasapi", fake)
    out = tmp_path / "data"
    assert export_web.main(["--atlas", "phantom", "--out", str(out)]) == 0
    return out


# ------------------------------------------------------------- layout -- #
def test_writes_one_png_per_slice_on_both_axes(exported):
    assert len(list((exported / "coronal").glob("*.png"))) == 20
    assert len(list((exported / "sagittal").glob("*.png"))) == 40


def test_slice_dimensions_match_the_viewing_plane(exported):
    # coronal is ml wide and dv tall; sagittal is ap wide and dv tall
    assert Image.open(exported / "coronal" / "0000.png").size == (40, 30)
    assert Image.open(exported / "sagittal" / "0000.png").size == (20, 30)


# ------------------------------------------------------------ encoding -- #
def decode(path, row, col):
    """Mirror of what the browser does with the pixel data."""
    px = np.asarray(Image.open(path).convert("RGB"))[row, col]
    return int(px[0]) + (int(px[1]) << 8), int(px[2])


def test_label_survives_the_round_trip(exported):
    meta = json.loads((exported / "meta.json").read_text())
    by_index = {p["i"]: p["acronym"] for p in meta["palette"]}

    idx, grey = decode(exported / "coronal" / "0015.png", 13, 12)
    assert by_index[idx] == "SUBl"
    assert grey > 0

    idx, _ = decode(exported / "coronal" / "0015.png", 13, 26)
    assert by_index[idx] == "SUBr"

    idx, grey = decode(exported / "coronal" / "0015.png", 0, 0)
    assert idx == 0  # outside the brain
    assert grey == 0


def test_sagittal_is_transposed_consistently(exported):
    meta = json.loads((exported / "meta.json").read_text())
    by_index = {p["i"]: p["acronym"] for p in meta["palette"]}
    # the same voxel, reached through the other plane: rows dv, cols ap
    idx, _ = decode(exported / "sagittal" / "0012.png", 13, 15)
    assert by_index[idx] == "SUBl"


def test_grey_is_not_all_or_nothing(exported):
    px = np.asarray(Image.open(exported / "coronal" / "0010.png").convert("RGB"))
    assert px[..., 2].max() > 200


# ---------------------------------------------------------------- meta -- #
def test_meta_records_the_geometry(exported):
    meta = json.loads((exported / "meta.json").read_text())
    assert meta["shape"] == {"ap": 20, "dv": 30, "ml": 40}
    assert meta["midline_ml_um"] == pytest.approx(2000.0)
    assert meta["bl_reference_mm"] == pytest.approx(4.21)


def test_parent_structure_is_searchable_and_rolls_up(exported):
    meta = json.loads((exported / "meta.json").read_text())
    by_acronym = {s["acronym"]: s for s in meta["structures"]}

    assert "SUB" in by_acronym, "the parent must be searchable, not just leaves"
    sub = by_acronym["SUB"]
    assert 12 <= sub["ap"] < 18
    assert sub["ap_min"] == 12 and sub["ap_max"] == 17

    # HPF contains SUB, so its AP span must cover it
    hpf = by_acronym["HPF"]
    assert hpf["ap_min"] <= sub["ap_min"] and hpf["ap_max"] >= sub["ap_max"]


def test_centroid_sits_in_one_hemisphere_not_on_the_midline(exported):
    meta = json.loads((exported / "meta.json").read_text())
    sub = {s["acronym"]: s for s in meta["structures"]}["SUB"]
    assert sub["ml"] > 20, "a bilateral structure must not centre on the midline"

    idx, _ = decode(exported / "coronal" / f"{sub['ap']:04d}.png", sub["dv"], sub["ml"])
    by_index = {p["i"]: p["acronym"] for p in meta["palette"]}
    assert by_index[idx] == "SUBr"


def test_palette_indices_start_at_one(exported):
    meta = json.loads((exported / "meta.json").read_text())
    assert min(p["i"] for p in meta["palette"]) == 1


def test_structures_carry_their_palette_members(exported):
    meta = json.loads((exported / "meta.json").read_text())
    by_acronym = {s["acronym"]: s for s in meta["structures"]}
    by_index = {p["i"]: p["acronym"] for p in meta["palette"]}

    sub = by_acronym["SUB"]
    covered = {by_index[i] for i in sub["members"]}
    assert covered == {"SUBl", "SUBr"}, "the parent must cover both leaves"

    # and a leaf covers only itself
    assert {by_index[i] for i in by_acronym["TH"]["members"]} == {"TH"}

    # the highlight for HPF must include the subiculum voxels too
    assert set(sub["members"]) <= set(by_acronym["HPF"]["members"])
