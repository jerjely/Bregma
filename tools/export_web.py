"""Export a BrainGlobe atlas into the per-slice files the Bregma web viewer loads.

Each slice is a single PNG that carries both the picture and the labels:

    R  = low byte of the palette index
    G  = high byte of the palette index
    B  = 8-bit template grey value

So one fetch per slice gives the viewer something to draw and something to
look up, with no second request and no decoding library in the browser.

Run it once on a machine that already has the atlas (the Bregma desktop app
downloads it), pointing at the folder inside your site repository:

    python tools/export_web.py --out ~/code/jerjely.github.io/bregma/data
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

DEFAULT_BREGMA_AP_UM = 5400.0
DEFAULT_BREGMA_DV_UM = 332.0
DEFAULT_BL_REFERENCE_MM = 4.21


def build_palette(annotation: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """Map every id present in the volume onto a compact 16-bit index."""
    present = np.unique(annotation)
    present = present[present != 0]
    if present.size > 65534:
        raise RuntimeError("too many structures for a 16-bit palette")

    lut = np.zeros(int(annotation.max()) + 1, dtype=np.uint16)
    for i, sid in enumerate(present, start=1):
        lut[int(sid)] = i
    return lut, [int(s) for s in present]


def to_grey(reference: np.ndarray) -> np.ndarray:
    """Rescale the template to 8 bits once, for the whole volume."""
    ref = reference.astype(np.float32)
    inside = ref[ref > 0]
    hi = float(np.percentile(inside, 99.5)) if inside.size else 1.0
    return np.clip(ref / max(hi, 1e-6), 0, 1).astype(np.float32)


def encode(index_plane: np.ndarray, grey_plane: np.ndarray) -> Image.Image:
    h, w = index_plane.shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[..., 0] = (index_plane & 0xFF).astype(np.uint8)
    rgb[..., 1] = (index_plane >> 8).astype(np.uint8)
    rgb[..., 2] = (grey_plane * 255).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB")


def write_slices(
    out_dir: Path,
    index_vol: np.ndarray,
    grey_vol: np.ndarray,
    axis: int,
) -> int:
    """Write one PNG per slice along `axis`. Returns the number written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    n = index_vol.shape[axis]
    for i in range(n):
        if axis == 0:  # coronal: rows dv, cols ml
            idx, grey = index_vol[i], grey_vol[i]
        else:  # sagittal: rows dv, cols ap
            idx, grey = index_vol[:, :, i].T, grey_vol[:, :, i].T
        encode(idx, grey).save(out_dir / f"{i:04d}.png", optimize=True)
    return n


def structure_index(bg, annotation: np.ndarray, lut: np.ndarray) -> list[dict]:
    """Per-structure AP profile and centroid, rolled up through the hierarchy.

    One pass over the volume accumulates counts and coordinate sums per leaf
    id per AP slice; those are then added into every ancestor, so searching
    for a parent such as SUB or SC behaves like the desktop app.
    """
    n_ap, n_dv, n_ml = annotation.shape
    mid = n_ml // 2

    counts: dict[int, np.ndarray] = {}
    sum_dv: dict[int, np.ndarray] = {}
    sum_ml: dict[int, np.ndarray] = {}

    for ap in range(n_ap):
        flat = annotation[ap].ravel()
        nz = np.flatnonzero(flat)
        if nz.size == 0:
            continue
        ids, inv = np.unique(flat[nz], return_inverse=True)
        dv_c, ml_c = np.divmod(nz, n_ml)

        c = np.bincount(inv)
        # centroids are taken from one hemisphere only, so a bilateral
        # structure does not place its centre on the midline
        side = ml_c >= mid
        c_side = np.bincount(inv[side], minlength=ids.size) if side.any() else np.zeros(ids.size)
        s_dv = np.bincount(inv[side], weights=dv_c[side], minlength=ids.size) if side.any() else np.zeros(ids.size)
        s_ml = np.bincount(inv[side], weights=ml_c[side], minlength=ids.size) if side.any() else np.zeros(ids.size)

        for k, sid in enumerate(ids):
            sid = int(sid)
            if sid not in counts:
                counts[sid] = np.zeros(n_ap)
                sum_dv[sid] = np.zeros(n_ap)
                sum_ml[sid] = np.zeros(n_ap)
            counts[sid][ap] += c[k]
            sum_dv[sid][ap] += s_dv[k]
            sum_ml[sid][ap] += s_ml[k]
            # keep the hemisphere count alongside, for the centroid divisor
            counts.setdefault(-sid, np.zeros(n_ap))[ap] += c_side[k]

    # roll leaves up into their ancestors
    roll_c: dict[int, np.ndarray] = {}
    roll_dv: dict[int, np.ndarray] = {}
    roll_ml: dict[int, np.ndarray] = {}
    roll_side: dict[int, np.ndarray] = {}
    members: dict[int, set[int]] = {}

    for sid in [s for s in counts if s > 0]:
        try:
            path = bg.structures[sid]["structure_id_path"]
        except KeyError:
            path = [sid]
        for anc in path:
            anc = int(anc)
            roll_c.setdefault(anc, np.zeros(n_ap))
            roll_dv.setdefault(anc, np.zeros(n_ap))
            roll_ml.setdefault(anc, np.zeros(n_ap))
            roll_side.setdefault(anc, np.zeros(n_ap))
            roll_c[anc] += counts[sid]
            roll_dv[anc] += sum_dv[sid]
            roll_ml[anc] += sum_ml[sid]
            roll_side[anc] += counts[-sid]
            members.setdefault(anc, set()).add(int(lut[sid]))

    out = []
    for sid, c in roll_c.items():
        if c.sum() == 0:
            continue
        best = int(np.argmax(c))
        n_side = roll_side[sid][best]
        if n_side > 0:
            dv = int(round(roll_dv[sid][best] / n_side))
            ml = int(round(roll_ml[sid][best] / n_side))
        else:
            dv, ml = n_dv // 2, mid
        hits = np.flatnonzero(c)
        meta = bg.structures.get(sid, {})
        out.append(
            {
                "id": sid,
                "acronym": str(meta.get("acronym", sid)),
                "name": str(meta.get("name", "")),
                "ap": best,
                "dv": dv,
                "ml": ml,
                "ap_min": int(hits[0]),
                "ap_max": int(hits[-1]),
                "members": sorted(members.get(sid, set())),
            }
        )
    out.sort(key=lambda s: s["acronym"])
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--atlas", default="allen_mouse_25um")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument(
        "--skip-slices",
        action="store_true",
        help="rewrite meta.json only",
    )
    args = p.parse_args(argv)

    from brainglobe_atlasapi import BrainGlobeAtlas

    print(f"loading {args.atlas} ...")
    bg = BrainGlobeAtlas(args.atlas)
    if bg.orientation != "asr":
        raise SystemExit(f"expected an 'asr' atlas, got {bg.orientation}")

    annotation = bg.annotation
    n_ap, n_dv, n_ml = annotation.shape
    res_ap, res_dv, res_ml = (float(r) for r in bg.resolution)
    print(f"  shape {annotation.shape}, resolution {bg.resolution}")

    lut, present = build_palette(annotation)
    index_vol = lut[annotation]
    template = getattr(bg, "template", None)
    grey_vol = to_grey(template if template is not None else bg.reference)

    args.out.mkdir(parents=True, exist_ok=True)

    if not args.skip_slices:
        print("writing coronal slices ...")
        write_slices(args.out / "coronal", index_vol, grey_vol, axis=0)
        print("writing sagittal slices ...")
        write_slices(args.out / "sagittal", index_vol, grey_vol, axis=2)

    print("indexing structures ...")
    structures = structure_index(bg, annotation, lut)

    palette = []
    for i, sid in enumerate(present, start=1):
        meta = bg.structures.get(int(sid), {})
        palette.append(
            {
                "i": i,
                "id": int(sid),
                "acronym": str(meta.get("acronym", sid)),
                "name": str(meta.get("name", "")),
            }
        )

    meta = {
        "atlas": args.atlas,
        "shape": {"ap": n_ap, "dv": n_dv, "ml": n_ml},
        "resolution_um": {"ap": res_ap, "dv": res_dv, "ml": res_ml},
        "bregma": {
            "ap_um": DEFAULT_BREGMA_AP_UM,
            "dv_um": DEFAULT_BREGMA_DV_UM,
        },
        "midline_ml_um": n_ml * res_ml / 2.0,
        "bl_reference_mm": DEFAULT_BL_REFERENCE_MM,
        "palette": palette,
        "structures": structures,
    }
    (args.out / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))

    size = sum(f.stat().st_size for f in args.out.rglob("*") if f.is_file())
    print(f"done: {len(palette)} labels, {len(structures)} searchable, "
          f"{size / 1e6:.1f} MB in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
