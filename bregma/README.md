# Bregma on the web

The phone version of [Bregma](https://github.com/jerjely/Bregma): the whole
Allen CCF at full resolution, one slice fetched at a time, coronal and
sagittal, with the same coordinate maths as the desktop app.

## Using it

- **Pinch** to zoom, **one finger** to pan, **double-tap** to place the site.
  With a mouse: scroll to zoom, drag to pan, click to place, double-click to
  reset. Hovering with a mouse names the structure without moving anything.
- **Type into any readout field** - AP from bregma, AP from lambda, ML, DV
  from dura, DV from bregma - and the marker moves there. They are five ways
  of naming the same voxel, so the others follow.
- **Search** jumps to a structure and tints it in both planes, parents
  included: searching `SUB` highlights the whole subiculum, not one leaf.
- **Save** keeps a site in this browser, with the bregma-lambda it was
  planned with frozen alongside it. **Share** opens the system share sheet
  with a link that reopens Bregma on exactly that voxel.
- Export the list as CSV for the surgery sheet.

## Putting the data in

The `data/` folder is generated, not written by hand, and it **must be
committed** - GitHub Pages serves it as static files. From a machine that
already has the atlas (the desktop app downloads it on first launch):

```bash
cd ~/code/Bregma
conda activate bregma
python tools/export_web.py --out ~/code/jerjely.github.io/bregma/data
```

That writes one PNG per coronal and per sagittal slice, plus `meta.json`.
Each PNG carries the picture in its blue channel and the structure label
packed into red and green, so one fetch per slice serves both the image and
the hover lookup. For the 25 µm atlas it comes to about 59 MB.

## Checking it before pushing

`file://` will not do - the service worker and `fetch` need a real origin:

```bash
cd ~/code/jerjely.github.io/bregma
python -m http.server 8000      # then open http://localhost:8000
```

Tests, which mirror the desktop app's where the maths is shared:

```bash
node tests/coords.test.js
node tests/sites.test.js
node tests/slice.test.js
```

## Linking it from the site

`CARD.html` holds a card for the index page, pointing at `bregma/`.
