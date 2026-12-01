/* Bregma - CCF voxel space to stereotaxic coordinates.
 *
 * Deliberately a mirror of bregma/transform.py in the desktop app: the two
 * must agree to the last decimal, so this file holds no DOM code and is
 * covered by its own tests.
 */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory();
  else root.Coords = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function Frame(opts) {
    opts = opts || {};
    this.midlineMlUm = opts.midlineMlUm;
    this.bregmaApUm = opts.bregmaApUm != null ? opts.bregmaApUm : 5400;
    this.bregmaDvUm = opts.bregmaDvUm != null ? opts.bregmaDvUm : 332;
    this.blReferenceMm = opts.blReferenceMm != null ? opts.blReferenceMm : 4.21;
    this.blMeasuredMm = opts.blMeasuredMm != null ? opts.blMeasuredMm : 4.21;
    this.scaleMlDv = !!opts.scaleMlDv;
    this.mlIncreasesTo = opts.mlIncreasesTo || "left";
  }

  Frame.prototype.scale = function () {
    if (!(this.blReferenceMm > 0)) throw new Error("blReferenceMm must be positive");
    if (!(this.blMeasuredMm > 0)) throw new Error("blMeasuredMm must be positive");
    return this.blMeasuredMm / this.blReferenceMm;
  };

  Frame.prototype.lateralScale = function () {
    return this.scaleMlDv ? this.scale() : 1;
  };

  Frame.prototype.apFromBregma = function (apUm) {
    return ((this.bregmaApUm - apUm) / 1000) * this.scale();
  };

  Frame.prototype.apFromLambda = function (apUm) {
    return this.apFromBregma(apUm) + this.blMeasuredMm;
  };

  Frame.prototype.mlFromMidline = function (mlUm) {
    var delta = (mlUm - this.midlineMlUm) * this.lateralScale();
    var other = this.mlIncreasesTo === "left" ? "right" : "left";
    return { mm: Math.abs(delta) / 1000, side: delta >= 0 ? this.mlIncreasesTo : other };
  };

  Frame.prototype.dvFromBregma = function (dvUm) {
    return (-(dvUm - this.bregmaDvUm) / 1000) * this.lateralScale();
  };

  Frame.prototype.dvFromSurface = function (dvUm, surfaceDvUm) {
    return (-(dvUm - surfaceDvUm) / 1000) * this.lateralScale();
  };

  Frame.prototype.describe = function (apUm, dvUm, mlUm, surfaceDvUm) {
    var ml = this.mlFromMidline(mlUm);
    return {
      apBregmaMm: this.apFromBregma(apUm),
      apLambdaMm: this.apFromLambda(apUm),
      mlMm: ml.mm,
      mlSide: ml.side,
      dvBregmaMm: this.dvFromBregma(dvUm),
      dvSurfaceMm: surfaceDvUm == null ? null : this.dvFromSurface(dvUm, surfaceDvUm),
      scale: this.scale(),
    };
  };

  /* inverses, for typing a coordinate in and finding the voxel */
  Frame.prototype.apUmFromBregmaMm = function (apMm) {
    return this.bregmaApUm - (apMm * 1000) / this.scale();
  };

  Frame.prototype.mlUmFromMm = function (mlMm, side) {
    var signed = side === this.mlIncreasesTo ? Math.abs(mlMm) : -Math.abs(mlMm);
    return this.midlineMlUm + (signed * 1000) / this.lateralScale();
  };

  /** Inverse of dvFromSurface: where a depth below the dura lands. */
  Frame.prototype.dvUmFromSurfaceMm = function (dvMm, surfaceDvUm) {
    return surfaceDvUm - (dvMm * 1000) / this.lateralScale();
  };

  Frame.prototype.dvUmFromBregmaMm = function (dvMm) {
    return this.bregmaDvUm - (dvMm * 1000) / this.lateralScale();
  };

  /* --- slice helpers, shared by the viewer and its tests --- */

  /** First row of a column that is inside the brain, or null. */
  function surfaceRow(indices, width, height, col) {
    if (col < 0 || col >= width) return null;
    for (var row = 0; row < height; row++) {
      if (indices[row * width + col] !== 0) return row;
    }
    return null;
  }

  /** Structures a vertical track crosses, collapsed, with voxel counts. */
  function trackDown(indices, width, height, col, targetRow) {
    var start = surfaceRow(indices, width, height, col);
    if (start === null) return [];
    var out = [];
    var last = -1;
    for (var row = start; row <= Math.min(targetRow, height - 1); row++) {
      var idx = indices[row * width + col];
      if (idx === last && out.length) out[out.length - 1].voxels += 1;
      else {
        out.push({ index: idx, voxels: 1 });
        last = idx;
      }
    }
    return out;
  }

  /** Split a slice PNG's pixels into label indices and a grey image.
   *
   * The exporter packs the palette index into red and green and the
   * template brightness into blue, so one fetch serves both purposes.
   */
  function unpackSlice(rgba, width, height) {
    var n = width * height;
    var indices = new Uint16Array(n);
    var grey = new Uint8ClampedArray(n * 4);
    for (var k = 0, o = 0; k < n; k++, o += 4) {
      indices[k] = rgba[o] | (rgba[o + 1] << 8);
      var v = rgba[o + 2];
      grey[o] = v; grey[o + 1] = v; grey[o + 2] = v; grey[o + 3] = 255;
    }
    return { indices: indices, grey: grey };
  }

  return {
    Frame: Frame,
    surfaceRow: surfaceRow,
    trackDown: trackDown,
    unpackSlice: unpackSlice,
  };
});
