/* Round-trip test: the exporter wrote these pixels in Python, the browser
 * has to read the same labels back out of them.
 *   node tests/slice.test.js
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { unpackSlice, surfaceRow, trackDown, Frame } = require("../coords.js");

const fx = JSON.parse(fs.readFileSync(path.join(__dirname, "fixture.json"), "utf8"));
const rgba = Uint8ClampedArray.from(fx.rgba);

let passed = 0;
function test(name, fn) {
  try { fn(); passed++; }
  catch (e) { console.error(`FAIL  ${name}\n      ${e.message}`); process.exitCode = 1; }
}

const { indices, grey } = unpackSlice(rgba, fx.width, fx.height);
const at = (row, col) => indices[row * fx.width + col];
const acronym = (i) => fx.palette[String(i)] || "-";

test("every label survives the png round trip", () => {
  assert.strictEqual(indices.length, fx.expectedIndices.length);
  for (let k = 0; k < indices.length; k++) {
    assert.strictEqual(indices[k], fx.expectedIndices[k], `index ${k}`);
  }
});

test("grey channel is extracted to all three colour channels", () => {
  for (let k = 0; k < fx.expectedGrey.length; k++) {
    const o = k * 4;
    assert.strictEqual(grey[o], fx.expectedGrey[k]);
    assert.strictEqual(grey[o + 1], fx.expectedGrey[k]);
    assert.strictEqual(grey[o + 2], fx.expectedGrey[k]);
    assert.strictEqual(grey[o + 3], 255);
  }
});

test("known voxels decode to the right structures", () => {
  assert.strictEqual(acronym(at(13, 12)), "SUBl");
  assert.strictEqual(acronym(at(13, 26)), "SUBr");
  assert.strictEqual(at(0, 0), 0);
});

test("the surface is found above the subiculum", () => {
  // the phantom brain starts at dv row 5
  assert.strictEqual(surfaceRow(indices, fx.width, fx.height, 12), 5);
});

test("the track into the subiculum crosses cortex first", () => {
  const rows = trackDown(indices, fx.width, fx.height, 12, 13);
  const names = rows.map((r) => acronym(r.index));
  assert.deepStrictEqual(names, ["CTX", "SUBl"]);
  assert.strictEqual(rows.reduce((a, r) => a + r.voxels, 0), 13 - 5 + 1);
});

test("a searched structure highlights both of its leaves", () => {
  const sub = fx.structures.find((s) => s.acronym === "SUB");
  const members = new Set(sub.members);
  assert.ok(members.has(at(13, 12)), "left leaf must be highlighted");
  assert.ok(members.has(at(13, 26)), "right leaf must be highlighted");
  assert.ok(!members.has(at(20, 20)), "thalamus must not be");
});

test("the structure jump lands inside the structure", () => {
  const sub = fx.structures.find((s) => s.acronym === "SUB");
  // the phantom's subiculum is uniform across ap 12..17, so the exporter is
  // free to pick any of them; the fixture slice is one of them
  assert.ok(sub.ap >= 12 && sub.ap <= 17, `unexpected jump slice ${sub.ap}`);
  assert.ok(new Set(sub.members).has(at(sub.dv, sub.ml)),
    "the jump target must land on the structure, not next to it");
});

test("coordinates from the fixture metadata match the desktop app", () => {
  const f = new Frame({
    midlineMlUm: fx.meta.midline_ml_um,
    bregmaApUm: fx.meta.bregma.ap_um,
    bregmaDvUm: fx.meta.bregma.dv_um,
    blReferenceMm: fx.meta.bl_reference_mm,
    blMeasuredMm: 4.2,
  });
  const res = fx.meta.resolution_um;
  const sub = fx.structures.find((s) => s.acronym === "SUB");
  const d = f.describe(sub.ap * res.ap, sub.dv * res.dv, sub.ml * res.ml, 5 * res.dv);

  // the phantom is a toy volume, so only the relationships are meaningful
  assert.ok(Math.abs(d.apLambdaMm - d.apBregmaMm - 4.2) < 1e-9);
  assert.ok(d.dvSurfaceMm < 0, "the target is below the surface");
  assert.strictEqual(d.mlSide, "left");
});

console.log(`${passed} passed`);
