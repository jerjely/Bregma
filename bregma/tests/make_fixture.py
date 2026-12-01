"""Generate a fixture for the JS round-trip test.

Runs the real exporter over a phantom atlas, then dumps one slice's raw RGBA
and the labels it should decode to, so the browser-side unpacking can be
checked against the Python that produced the file.
"""

import json
import sys
import types
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Bregma" / "tools"))
sys.path.insert(0, str(ROOT / "Bregma" / "tests"))

import export_web  # noqa: E402
from test_export_web import PhantomBG  # noqa: E402

out = Path(__file__).parent / "_fixture"
fake = types.ModuleType("brainglobe_atlasapi")
fake.BrainGlobeAtlas = lambda name: PhantomBG()
sys.modules["brainglobe_atlasapi"] = fake
export_web.main(["--atlas", "phantom", "--out", str(out / "data")])

AP = 15
png = out / "data" / "coronal" / f"{AP:04d}.png"
rgba = np.asarray(Image.open(png).convert("RGBA"))
h, w = rgba.shape[:2]

meta = json.loads((out / "data" / "meta.json").read_text())
lut = {p["i"]: p["acronym"] for p in meta["palette"]}
expected_index = (rgba[..., 0].astype(int) | (rgba[..., 1].astype(int) << 8)).ravel()

(Path(__file__).parent / "fixture.json").write_text(json.dumps({
    "width": w,
    "height": h,
    "rgba": rgba.ravel().tolist(),
    "expectedIndices": expected_index.tolist(),
    "expectedGrey": rgba[..., 2].ravel().tolist(),
    "palette": lut,
    "meta": {k: meta[k] for k in ("shape", "resolution_um", "midline_ml_um",
                                  "bl_reference_mm", "bregma")},
    "structures": meta["structures"],
}, separators=(",", ":")))
print(f"fixture written: {w}x{h}")
