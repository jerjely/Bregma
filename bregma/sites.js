/* Bregma - the saved site list.
 *
 * Pure functions, so they can be tested under node: the browser only supplies
 * a storage object and the clipboard.
 *
 * A saved site is frozen at the moment you save it, coordinates and
 * bregma-lambda together, because a list usually spans several animals and
 * yesterday's plan should not silently move when today's skull is measured.
 * The voxel indices ride along so tapping a row can return the view to it.
 */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory();
  else root.Sites = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var KEY = "bregma.sites.v1";
  var LIMIT = 200;

  var COLUMNS = [
    "label", "structure", "ap_bregma_mm", "ap_lambda_mm", "ml_mm",
    "ml_side", "dv_surface_mm", "dv_bregma_mm", "bregma_lambda_mm", "saved",
  ];

  function round(v, n) {
    if (v == null || isNaN(v)) return null;
    var f = Math.pow(10, n);
    return Math.round(v * f) / f;
  }

  /** Freeze the current position into a saved record. */
  function makeSite(opts) {
    var d = opts.described;
    return {
      label: (opts.label || "").trim() || opts.structure || "site",
      structure: opts.structure || "",
      ap: opts.ap, dv: opts.dv, ml: opts.ml,
      ap_bregma_mm: round(d.apBregmaMm, 2),
      ap_lambda_mm: round(d.apLambdaMm, 2),
      ml_mm: round(d.mlMm, 2),
      ml_side: d.mlSide,
      dv_surface_mm: round(d.dvSurfaceMm, 2),
      dv_bregma_mm: round(d.dvBregmaMm, 2),
      bregma_lambda_mm: round(opts.blMeasuredMm, 2),
      saved: opts.now || new Date().toISOString().slice(0, 16).replace("T", " "),
    };
  }

  function escapeCell(value) {
    if (value == null) return "";
    var s = String(value);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function toCSV(sites) {
    var lines = [COLUMNS.join(",")];
    sites.forEach(function (s) {
      lines.push(COLUMNS.map(function (c) { return escapeCell(s[c]); }).join(","));
    });
    return lines.join("\n") + "\n";
  }

  /** One line per site, for pasting into a surgery sheet or a message. */
  function toText(sites) {
    return sites.map(function (s) {
      var dv = s.dv_surface_mm == null ? "n/a" : s.dv_surface_mm.toFixed(2);
      return s.label + ": AP " + s.ap_bregma_mm.toFixed(2) +
        " (lambda " + s.ap_lambda_mm.toFixed(2) + "), ML " +
        s.ml_mm.toFixed(2) + " " + s.ml_side + ", DV " + dv +
        " from dura  [B-L " + s.bregma_lambda_mm + "]";
    }).join("\n");
  }

  function load(storage) {
    try {
      var raw = storage.getItem(KEY);
      if (!raw) return [];
      var parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];   // private browsing, quota, or a corrupt value
    }
  }

  function save(storage, sites) {
    try {
      storage.setItem(KEY, JSON.stringify(sites.slice(-LIMIT)));
      return true;
    } catch (e) {
      return false;
    }
  }

  /* --- sharing: a site survives a round trip through a URL, so a colleague
     opening the link lands on exactly the same voxel --- */

  function toQuery(site) {
    var parts = [
      "ap=" + site.ap, "dv=" + site.dv, "ml=" + site.ml,
      "bl=" + site.bregma_lambda_mm,
    ];
    /* the structure travels too, so the receiver sees it highlighted */
    if (site.structure) parts.push("s=" + encodeURIComponent(site.structure));
    if (site.label) parts.push("label=" + encodeURIComponent(site.label));
    return parts.join("&");
  }

  /** Read a shared link back. Returns null unless the voxel is complete. */
  function fromQuery(get) {
    var ap = parseInt(get("ap"), 10);
    var dv = parseInt(get("dv"), 10);
    var ml = parseInt(get("ml"), 10);
    if (isNaN(ap) || isNaN(dv) || isNaN(ml)) return null;
    var bl = parseFloat(get("bl"));
    return {
      ap: ap, dv: dv, ml: ml,
      bregma_lambda_mm: isNaN(bl) ? null : bl,
      structure: get("s") || "",
      label: get("label") || "",
    };
  }

  /* The published address, used when the page is being served locally: a
     localhost link is useless to whoever receives it. */
  var PUBLIC_BASE = "https://jerjely.github.io/bregma/";

  function isLocal(base) {
    return /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(:|\/|$)/
      .test(base) || base.indexOf("file://") === 0;
  }

  function shareLink(base, site) {
    var root = isLocal(base) ? PUBLIC_BASE : base.replace(/[?#].*$/, "");
    return root + "?" + toQuery(site);
  }

  return {
    KEY: KEY,
    LIMIT: LIMIT,
    COLUMNS: COLUMNS,
    makeSite: makeSite,
    toCSV: toCSV,
    toText: toText,
    load: load,
    save: save,
    toQuery: toQuery,
    fromQuery: fromQuery,
    shareLink: shareLink,
    PUBLIC_BASE: PUBLIC_BASE,
  };
});
