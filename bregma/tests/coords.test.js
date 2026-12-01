/* Parity tests: these mirror tests/test_transform.py in the desktop app.
 * Run with:  node tests/coords.test.js
 */
const assert = require("assert");
const { Frame, surfaceRow, trackDown } = require("../coords.js");

const MIDLINE = 5700;
const BREGMA_AP = 5400;
const BREGMA_DV = 332;

let passed = 0;
function test(name, fn) {
  try {
    fn();
    passed++;
  } catch (err) {
    console.error(`FAIL  ${name}\n      ${err.message}`);
    process.exitCode = 1;
  }
}
const near = (a, b, tol = 1e-9) =>
  assert.ok(Math.abs(a - b) <= tol, `${a} != ${b} (tol ${tol})`);

const frame = (o = {}) => new Frame(Object.assign({ midlineMlUm: MIDLINE }, o));

/* ---------------------------------------------------------- basics --- */
test("bregma is the origin", () => {
  const f = frame();
  near(f.apFromBregma(BREGMA_AP), 0);
  near(f.dvFromBregma(BREGMA_DV), 0);
  near(f.mlFromMidline(MIDLINE).mm, 0);
});

test("posterior points are negative", () => {
  near(frame().apFromBregma(BREGMA_AP + 3400), -3.4, 1e-9);
});

test("lambda reference is bregma plus the measured distance", () => {
  const f = frame({ blMeasuredMm: 4.2 });
  near(f.apFromLambda(BREGMA_AP + 3400), 0.8, 0.01);
  near(f.apFromLambda(f.apUmFromBregmaMm(-4.2)), 0, 1e-9);
});

test("ml is a magnitude plus a side", () => {
  const f = frame();
  const right = f.mlFromMidline(MIDLINE + 2000);
  const left = f.mlFromMidline(MIDLINE - 2000);
  near(right.mm, 2.0);
  near(left.mm, 2.0);
  assert.notStrictEqual(right.side, left.side);
});

test("depth below the surface is negative", () => {
  near(frame().dvFromSurface(600 + 1800, 600), -1.8, 1e-9);
});

/* ------------------------------------------------------- bl scaling --- */
test("scale is one at the reference distance", () => {
  near(frame({ blMeasuredMm: 4.21 }).scale(), 1);
});

test("a longer skull pushes ap further out", () => {
  const short = frame({ blMeasuredMm: 4.0 });
  const long = frame({ blMeasuredMm: 4.4 });
  const ap = BREGMA_AP + 3400;
  assert.ok(Math.abs(long.apFromBregma(ap)) > Math.abs(short.apFromBregma(ap)));
  near(long.apFromBregma(ap), (-3.4 * 4.4) / 4.21, 1e-9);
});

test("ml and dv are unscaled unless asked", () => {
  near(frame({ blMeasuredMm: 4.6 }).mlFromMidline(MIDLINE + 2000).mm, 2.0);
  near(
    frame({ blMeasuredMm: 4.6, scaleMlDv: true }).mlFromMidline(MIDLINE + 2000).mm,
    (2.0 * 4.6) / 4.21,
    1e-9
  );
});

test("bad bregma-lambda values are rejected", () => {
  assert.throws(() => frame({ blMeasuredMm: 0 }).scale());
  assert.throws(() => frame({ blReferenceMm: 0 }).scale());
});

/* --------------------------------------------------------- inverses --- */
test("ap round trips at several skull lengths", () => {
  for (const bl of [3.9, 4.21, 4.5]) {
    const f = frame({ blMeasuredMm: bl });
    for (const ap of [-4.0, -3.4, 0.0, 1.8]) {
      near(f.apFromBregma(f.apUmFromBregmaMm(ap)), ap, 1e-9);
    }
  }
});

test("ml round trips on both sides", () => {
  const f = frame();
  for (const side of ["left", "right"]) {
    for (const mm of [1.25, 2.0, 3.6]) {
      const back = f.mlFromMidline(f.mlUmFromMm(mm, side));
      near(back.mm, mm, 1e-9);
      assert.strictEqual(back.side, side);
    }
  }
});

test("dv round trips", () => {
  const f = frame();
  for (const dv of [-0.5, -1.8, -4.2]) near(f.dvFromBregma(f.dvUmFromBregmaMm(dv)), dv, 1e-9);
});

/* --------------------------------------------------------- describe --- */
test("describe is self consistent", () => {
  const f = frame({ blMeasuredMm: 4.2 });
  const d = f.describe(BREGMA_AP + 3400, 700 + 1750, MIDLINE + 2000, 700);
  near(d.apBregmaMm, -3.4, 0.01);
  near(d.apLambdaMm, 0.8, 0.01);
  near(d.mlMm, 2.0);
  near(d.dvSurfaceMm, -1.75, 1e-9);
  near(d.apLambdaMm - d.apBregmaMm, 4.2, 0.01);
});

test("describe without a surface reports no depth", () => {
  assert.strictEqual(frame().describe(BREGMA_AP, BREGMA_DV, MIDLINE).dvSurfaceMm, null);
});

/* ----------------------------------------------------- slice helpers --- */
/* a 6 wide, 8 tall phantom slice: empty, then CTX(1), then SUB(2) */
const W = 6, H = 8;
const idx = new Uint16Array(W * H);
for (let r = 2; r < 6; r++) for (let c = 1; c < 5; c++) idx[r * W + c] = 1;
for (let r = 4; r < 6; r++) for (let c = 2; c < 4; c++) idx[r * W + c] = 2;

test("surface row is the first voxel inside the brain", () => {
  assert.strictEqual(surfaceRow(idx, W, H, 2), 2);
  assert.strictEqual(surfaceRow(idx, W, H, 0), null);
  assert.strictEqual(surfaceRow(idx, W, H, 99), null);
});

test("track lists structures in order and collapses repeats", () => {
  const rows = trackDown(idx, W, H, 2, 5);
  assert.deepStrictEqual(rows, [
    { index: 1, voxels: 2 },
    { index: 2, voxels: 2 },
  ]);
});

test("track outside the brain is empty", () => {
  assert.deepStrictEqual(trackDown(idx, W, H, 0, 7), []);
});

test("track stops at the target row", () => {
  const rows = trackDown(idx, W, H, 2, 3);
  assert.deepStrictEqual(rows, [{ index: 1, voxels: 2 }]);
});

console.log(`${passed} passed`);

test("a depth typed in from the dura round trips", () => {
  const f = frame();
  const surface = 640;
  for (const dv of [-0.5, -1.75, -3.0]) {
    const um = f.dvUmFromSurfaceMm(dv, surface);
    near(f.dvFromSurface(um, surface), dv, 1e-9);
  }
});

test("typed depth respects the ml/dv scaling switch", () => {
  const f = frame({ blMeasuredMm: 4.6, scaleMlDv: true });
  const um = f.dvUmFromSurfaceMm(-2.0, 500);
  near(f.dvFromSurface(um, 500), -2.0, 1e-9);
});

console.log(`${passed} passed (including coordinate entry)`);
