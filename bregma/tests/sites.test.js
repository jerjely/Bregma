/* node bregma/tests/sites.test.js */
const assert = require("assert");
const S = require("../sites.js");

let passed = 0;
function test(name, fn) {
  try { fn(); passed++; }
  catch (e) { console.error(`FAIL  ${name}\n      ${e.message}`); process.exitCode = 1; }
}

const described = {
  apBregmaMm: -3.4012, apLambdaMm: 0.7988, mlMm: 2.004, mlSide: "right",
  dvSurfaceMm: -1.7512, dvBregmaMm: -2.031, scale: 0.998,
};
const site = (over) => S.makeSite(Object.assign({
  label: "", structure: "SUB", ap: 400, dv: 80, ml: 280,
  described, blMeasuredMm: 4.2, now: "2026-12-01 08:20",
}, over));

/* ------------------------------------------------------------ record -- */
test("coordinates are rounded to two decimals", () => {
  const s = site();
  assert.strictEqual(s.ap_bregma_mm, -3.4);
  assert.strictEqual(s.ap_lambda_mm, 0.8);
  assert.strictEqual(s.ml_mm, 2.0);
  assert.strictEqual(s.dv_surface_mm, -1.75);
});

test("the label falls back to the structure", () => {
  assert.strictEqual(site().label, "SUB");
  assert.strictEqual(site({ label: "  " }).label, "SUB");
  assert.strictEqual(site({ label: " m14 left " }).label, "m14 left");
});

test("voxel indices are kept so the view can return to the site", () => {
  const s = site();
  assert.deepStrictEqual([s.ap, s.dv, s.ml], [400, 80, 280]);
});

test("the skull measurement is frozen with the site", () => {
  assert.strictEqual(site().bregma_lambda_mm, 4.2);
  assert.strictEqual(site({ blMeasuredMm: 4.455 }).bregma_lambda_mm, 4.46);
});

test("a missing depth is recorded as empty, not as zero", () => {
  const s = site({ described: Object.assign({}, described, { dvSurfaceMm: null }) });
  assert.strictEqual(s.dv_surface_mm, null);
  assert.ok(S.toCSV([s]).trim().split("\n")[1].includes(",,"));
});

/* --------------------------------------------------------------- csv -- */
test("csv has a header and one row per site", () => {
  const rows = S.toCSV([site(), site({ label: "second" })]).trim().split("\n");
  assert.strictEqual(rows.length, 3);
  assert.strictEqual(rows[0], S.COLUMNS.join(","));
});

test("a label with a comma or quote cannot break the csv", () => {
  const csv = S.toCSV([site({ label: 'm14, "left" hemisphere' })]);
  const row = csv.trim().split("\n")[1];
  assert.ok(row.startsWith('"m14, ""left"" hemisphere"'), row);
  // the row must still have the right number of fields once parsed
  assert.strictEqual((row.match(/,/g) || []).length >= S.COLUMNS.length - 1, true);
});

test("text export is one readable line per site", () => {
  const line = S.toText([site()]);
  assert.ok(line.includes("SUB: AP -3.40"));
  assert.ok(line.includes("lambda 0.80"));
  assert.ok(line.includes("ML 2.00 right"));
  assert.ok(line.includes("DV -1.75 from dura"));
  assert.ok(line.includes("B-L 4.2"));
});

/* ----------------------------------------------------------- storage -- */
function fakeStorage(initial) {
  const map = new Map(Object.entries(initial || {}));
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, v),
    _map: map,
  };
}

test("sites round trip through storage", () => {
  const st = fakeStorage();
  assert.ok(S.save(st, [site(), site({ label: "b" })]));
  const back = S.load(st);
  assert.strictEqual(back.length, 2);
  assert.strictEqual(back[1].label, "b");
});

test("an empty store gives an empty list", () => {
  assert.deepStrictEqual(S.load(fakeStorage()), []);
});

test("corrupt or unexpected stored values do not throw", () => {
  assert.deepStrictEqual(S.load(fakeStorage({ [S.KEY]: "not json" })), []);
  assert.deepStrictEqual(S.load(fakeStorage({ [S.KEY]: '{"a":1}' })), []);
});

test("storage that refuses to write is reported, not thrown", () => {
  const blocked = {
    getItem: () => null,
    setItem: () => { throw new Error("QuotaExceededError"); },
  };
  assert.strictEqual(S.save(blocked, [site()]), false);
});

test("the list is capped so storage cannot grow without bound", () => {
  const st = fakeStorage();
  const many = Array.from({ length: S.LIMIT + 25 }, (_, i) => site({ label: "s" + i }));
  S.save(st, many);
  const back = S.load(st);
  assert.strictEqual(back.length, S.LIMIT);
  assert.strictEqual(back[back.length - 1].label, "s" + (S.LIMIT + 24));
});

console.log(`${passed} passed`);

/* --------------------------------------------------------- sharing -- */
test("a site survives a round trip through a shared link", () => {
  const s = site({ label: "m14 left" });
  const link = S.shareLink("https://jerjely.github.io/bregma/", s);
  const params = new URLSearchParams(link.split("?")[1]);
  const back = S.fromQuery((k) => params.get(k));
  assert.deepStrictEqual(
    [back.ap, back.dv, back.ml], [s.ap, s.dv, s.ml]
  );
  assert.strictEqual(back.bregma_lambda_mm, 4.2);
  assert.strictEqual(back.label, "m14 left");
});

test("the link drops any existing query or hash rather than stacking them", () => {
  const link = S.shareLink("https://x.io/bregma/?ap=1&dv=2#frag", site());
  assert.strictEqual(link.indexOf("#"), -1);
  assert.strictEqual((link.match(/\?/g) || []).length, 1);
  assert.strictEqual((link.match(/ap=/g) || []).length, 1);
});

test("a label with spaces and punctuation is encoded safely", () => {
  const s = site({ label: "m14, left & deep" });
  const link = S.shareLink("https://x.io/bregma/", s);
  assert.strictEqual(link.indexOf(" "), -1);
  const params = new URLSearchParams(link.split("?")[1]);
  assert.strictEqual(S.fromQuery((k) => params.get(k)).label, "m14, left & deep");
});

test("a link without a voxel is ignored rather than half applied", () => {
  const params = new URLSearchParams("bl=4.3&label=stray");
  assert.strictEqual(S.fromQuery((k) => params.get(k)), null);
  assert.strictEqual(S.fromQuery(() => null), null);
});

test("a link with a voxel but no skull measurement still opens", () => {
  const params = new URLSearchParams("ap=400&dv=80&ml=280");
  const back = S.fromQuery((k) => params.get(k));
  assert.strictEqual(back.bregma_lambda_mm, null);
  assert.strictEqual(back.ap, 400);
});

console.log(`${passed} passed (including sharing)`);

test("a link shared from a local test server points at the published site", () => {
  const s = site();
  for (const local of [
    "http://localhost:8000/", "http://127.0.0.1:8000/bregma/",
    "http://localhost:8000/?ap=1", "file:///C:/GITHUB/jerjely.github.io/bregma/",
  ]) {
    assert.ok(S.shareLink(local, s).startsWith(S.PUBLIC_BASE),
      `${local} -> ${S.shareLink(local, s)}`);
  }
});

test("a link shared from the real site keeps its own address", () => {
  const link = S.shareLink("https://jerjely.github.io/bregma/", site());
  assert.ok(link.startsWith("https://jerjely.github.io/bregma/?"));
});

test("a host merely containing 'localhost' is not treated as local", () => {
  const link = S.shareLink("https://localhost.example.com/bregma/", site());
  assert.ok(link.startsWith("https://localhost.example.com/bregma/?"), link);
});

console.log(`${passed} passed (including local-server links)`);

test("the structure travels in the link so the receiver sees it highlighted", () => {
  const link = S.shareLink("https://jerjely.github.io/bregma/", site());
  const params = new URLSearchParams(link.split("?")[1]);
  assert.strictEqual(S.fromQuery((k) => params.get(k)).structure, "SUB");
});

test("a link from before the structure was carried still opens", () => {
  const params = new URLSearchParams("ap=400&dv=80&ml=280&bl=4.2");
  const back = S.fromQuery((k) => params.get(k));
  assert.strictEqual(back.structure, "");
  assert.strictEqual(back.ap, 400);
});

console.log(`${passed} passed (including carried structure)`);
