<p align="center">
  <img src="assets/bregma_256.png" width="128" alt="Bregma">
</p>

<h1 align="center">Bregma</h1>

<p align="center">
  Stereotaxic injection planning on the Allen Mouse Brain Atlas.<br>
  Pick a target, enter the bregma&ndash;lambda distance you measured, read off the coordinates.
</p>

---

## What it does

- Search the Allen CCF for any structure by acronym or name (`SUB`, `subiculum`, `SCs`, …)
  and jump straight to the slice where it is largest.
- **Hover anywhere on the slice and it names the structure under the cursor**, with live
  AP / ML / DV readout in the status bar.
- Click to place the injection site. Coordinates are reported four ways:
  AP from bregma, AP from lambda, ML from the midline, and depth from the dura at the
  burr hole as well as from the surface at bregma.
- Type in **this animal's measured bregma&ndash;lambda distance** and every AP value is
  rescaled, instead of using a textbook number that fits the average skull.
- See what a vertical track passes through on the way down, listed with thickness,
  so you know how much cortex is above the target before you lower the pipette.
- Collect several sites and export them to CSV for the surgery sheet.

## Install (macOS, miniconda)

1. Install miniconda if you don't have it —
   [Apple silicon build](https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.pkg).
2. Download or clone this repository.
3. Double-click **`installers/install_macos.command`**.

The installer creates the `bregma` conda environment, installs the app, downloads the
atlas once (a few hundred MB), and puts **Bregma.app** in `~/Applications` with the icon.

> macOS may refuse to open a downloaded `.command` file the first time. Right-click it and
> choose Open, or run `xattr -d com.apple.quarantine installers/install_macos.command`.

Afterwards launch it from `~/Applications/Bregma.app`, or double-click `Bregma.command`.

Windows machines in the lab: run `installers\install_windows.bat`, then `Bregma.bat`.

To use a different resolution, set the atlas before launching:

```bash
BREGMA_ATLAS=allen_mouse_10um ./Bregma.command
```

`allen_mouse_25um` is the default and the right trade-off for surgery planning.
`10um` is sharper but needs roughly 8 GB of RAM.

## Worked example: dorsal subiculum

Search `SUB`, pick the dorsal part on the AP slider, enter your measured
bregma&ndash;lambda, click the site. For a 4.20 mm skull you should land near:

| | |
|---|---|
| AP | −3.4 mm from bregma |
| AP | +0.8 mm from lambda |
| ML | ±2.0 mm |
| DV | −1.5 to −1.8 mm from the dura |

## How the coordinates are derived

The Allen CCF is an averaged template of brain tissue. It has no skull, so bregma is not
a landmark in it and has to be placed by convention. Bregma defaults to 5400 µm along the
CCF AP axis and 332 µm along the DV axis — the values in common use — and both are
editable in the app, because they carry a few hundred microns of uncertainty.

AP values are scaled by `measured bregma–lambda / reference bregma–lambda`, with the
reference defaulting to 4.21 mm. ML and DV are left unscaled unless you tick the box:
skull length and brain width do not covary tightly, and scaling depth usually does more
harm than good.

**Depth is the number to pilot.** Zero the pipette on the dura at the craniotomy rather
than at bregma; the skull falls away posteriorly, and a bregma-referenced depth will put
you several hundred microns too deep at posterior targets. For any new target, run one or
two animals with dye and section before committing a cohort.

## Phone version

`tools/export_web.py` exports the atlas into the per-slice files the browser
viewer reads, for the copy of Bregma that lives on
[jerjely.github.io/bregma](https://jerjely.github.io/bregma/):

```bash
conda activate bregma
python tools/export_web.py --out ~/code/jerjely.github.io/bregma/data
```

Each slice becomes one small PNG carrying the template picture in its blue
channel and the structure label packed into red and green, so the phone
fetches one file per slice and gets both the image and the lookup.

## Development

```bash
conda env create -f environment.yml
conda activate bregma
pip install -e .
pytest tests/ -q
python -m bregma
```

`bregma/transform.py` holds the coordinate maths and has no Qt or atlas dependency, so it
is easy to reuse from a notebook:

```python
from bregma.transform import StereotaxicFrame
frame = StereotaxicFrame(midline_ml_um=5700.0, bl_measured_mm=4.20)
frame.ap_from_lambda(8800.0)   # mm anterior to lambda
```

## Licence

MIT.
