/* Bregma web viewer - coronal and sagittal slices of the Allen CCF,
 * streamed one slice at a time, with stereotaxic coordinates scaled to the
 * bregma-lambda distance measured on the animal. */
(function () {
  "use strict";

  var DATA = "data/";
  var CACHE_LIMIT = 48;

  var meta = null;
  var frame = null;
  var palette = {};            // palette index -> {acronym, name}
  var structures = [];
  var selected = null;         // the searched structure, highlighted
  var members = null;          // Set of palette indices to highlight

  var state = { ap: 0, dv: 0, ml: 0 };
  var slices = new Map();      // "plane:index" -> Promise<slice>
  var current = { coronal: null, sagittal: null };
  var views = {                // pan and zoom, per plane, in canvas pixels
    coronal: { zoom: 1, ox: 0, oy: 0 },
    sagittal: { zoom: 1, ox: 0, oy: 0 },
  };

  var saved = [];              // the saved site list, persisted locally

  var el = {};
  ["coronal", "sagittal", "apSlider", "mlSlider", "apLabel", "mlLabel",
   "hereName", "track", "bl", "bregmaAp", "bregmaDv", "scaleMlDv",
   "searchBtn", "searchPane", "searchInput", "searchResults", "searchClose",
   "flipBtn", "atlasNote", "siteLabel", "saveBtn", "savedList", "savedCount",
   "copyBtn", "csvBtn", "clearBtn", "saveNote", "shareBtn", "shareAllBtn",
   "fApB", "fApL", "fMl", "fMlSide", "fDvS", "fDvB", "fScale"].forEach(function (id) {
    el[id] = document.getElementById(id);
  });

  /* ------------------------------------------------------------ data -- */

  function sliceUrl(plane, i) {
    return DATA + plane + "/" + String(i).padStart(4, "0") + ".png";
  }

  function loadSlice(plane, i) {
    var key = plane + ":" + i;
    if (slices.has(key)) return slices.get(key);

    var p = fetch(sliceUrl(plane, i))
      .then(function (r) {
        if (!r.ok) throw new Error("slice " + i + " missing");
        return r.blob();
      })
      .then(createImageBitmap)
      .then(function (bmp) {
        var w = bmp.width, h = bmp.height;
        var src = document.createElement("canvas");
        src.width = w; src.height = h;
        var sctx = src.getContext("2d", { willReadFrequently: true });
        sctx.drawImage(bmp, 0, 0);
        bmp.close && bmp.close();

        var raw = sctx.getImageData(0, 0, w, h);
        var split = Coords.unpackSlice(raw.data, w, h);

        var pic = document.createElement("canvas");
        pic.width = w; pic.height = h;
        pic.getContext("2d").putImageData(new ImageData(split.grey, w, h), 0, 0);
        return {
          w: w, h: h, indices: split.indices,
          pic: pic, tint: null, tintFor: null,
        };
      });

    slices.set(key, p);
    if (slices.size > CACHE_LIMIT) {
      var oldest = slices.keys().next().value;
      if (oldest !== key) slices.delete(oldest);
    }
    return p;
  }

  /* Pre-render the highlight for the selected structure, once per slice. */
  function tintFor(slice) {
    if (!members) return null;
    if (slice.tint && slice.tintFor === selected) return slice.tint;

    var img = new ImageData(slice.w, slice.h);
    var d = img.data;
    var any = false;
    for (var k = 0, o = 0; k < slice.indices.length; k++, o += 4) {
      if (members.has(slice.indices[k])) {
        d[o] = 255; d[o + 1] = 170; d[o + 2] = 60; d[o + 3] = 115;
        any = true;
      }
    }
    if (!any) { slice.tint = null; slice.tintFor = selected; return null; }
    var c = document.createElement("canvas");
    c.width = slice.w; c.height = slice.h;
    c.getContext("2d").putImageData(img, 0, 0);
    slice.tint = c; slice.tintFor = selected;
    return c;
  }

  /* -------------------------------------------------------- geometry -- */

  function um(axis, index) { return index * meta.resolution_um[axis]; }

  /* Where the marker sits in each plane: [column, row]. */
  function markerFor(plane) {
    return plane === "coronal" ? [state.ml, state.dv] : [state.ap, state.dv];
  }

  function setFromPlane(plane, col, row) {
    if (plane === "coronal") { state.ml = col; state.dv = row; }
    else { state.ap = col; state.dv = row; }
    clampState();
  }

  function clampState() {
    var s = meta.shape;
    state.ap = Math.max(0, Math.min(s.ap - 1, state.ap));
    state.dv = Math.max(0, Math.min(s.dv - 1, state.dv));
    state.ml = Math.max(0, Math.min(s.ml - 1, state.ml));
  }

  function surfaceDvUm(slice) {
    var row = Coords.surfaceRow(slice.indices, slice.w, slice.h, state.ml);
    return row === null ? null : um("dv", row);
  }

  /* --------------------------------------------------------- drawing -- */

  /** Scale at which a slice exactly fills the canvas width. */
  function baseScale(slice, canvas) {
    return canvas.width / slice.w;
  }

  /** Keep the image covering the canvas: no empty gutters when zoomed in. */
  function clampPan(plane, slice, canvas) {
    var v = views[plane];
    var s = baseScale(slice, canvas) * v.zoom;
    var w = slice.w * s, h = slice.h * s;
    v.ox = w <= canvas.width ? (canvas.width - w) / 2
      : Math.min(0, Math.max(canvas.width - w, v.ox));
    v.oy = h <= canvas.height ? (canvas.height - h) / 2
      : Math.min(0, Math.max(canvas.height - h, v.oy));
  }

  function zoomAt(plane, canvasX, canvasY, factor) {
    var slice = current[plane];
    var canvas = el[plane];
    if (!slice) return;
    var v = views[plane];
    var base = baseScale(slice, canvas);
    var before = base * v.zoom;
    var u = (canvasX - v.ox) / before;      // the voxel under the pointer
    var w = (canvasY - v.oy) / before;

    v.zoom = Math.max(1, Math.min(14, v.zoom * factor));
    var after = base * v.zoom;
    v.ox = canvasX - u * after;             // keep that voxel under it
    v.oy = canvasY - w * after;
    draw(plane);
  }

  function resetZoom(plane) {
    views[plane] = { zoom: 1, ox: 0, oy: 0 };
    draw(plane);
  }

  function draw(plane) {
    var slice = current[plane];
    var canvas = el[plane];
    if (!slice) return;

    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var cssW = canvas.clientWidth || 320;
    var cssH = cssW * slice.h / slice.w;
    if (canvas.width !== Math.round(cssW * dpr)) {
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
    }
    canvas.style.height = cssH + "px";

    var ctx = canvas.getContext("2d");
    var v = views[plane];
    clampPan(plane, slice, canvas);
    var s = baseScale(slice, canvas) * v.zoom;

    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(slice.pic, v.ox, v.oy, slice.w * s, slice.h * s);

    var tint = tintFor(slice);
    if (tint) ctx.drawImage(tint, v.ox, v.oy, slice.w * s, slice.h * s);

    var m = markerFor(plane);
    var x = v.ox + (m[0] + 0.5) * s, y = v.oy + (m[1] + 0.5) * s;

    ctx.strokeStyle = "rgba(255,122,89,.45)";
    ctx.lineWidth = Math.max(1, dpr);
    ctx.beginPath();
    ctx.moveTo(x, 0); ctx.lineTo(x, canvas.height);
    ctx.moveTo(0, y); ctx.lineTo(canvas.width, y);
    ctx.stroke();

    ctx.strokeStyle = "#fff";
    ctx.lineWidth = Math.max(2, 2 * dpr);
    ctx.beginPath(); ctx.arc(x, y, 7 * dpr, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = "#ff4646";
    ctx.lineWidth = Math.max(1, dpr);
    ctx.beginPath(); ctx.arc(x, y, 7 * dpr, 0, Math.PI * 2); ctx.stroke();


  }

  /* -------------------------------------------------------- readout -- */

  function nameOf(index) {
    if (!index) return { acronym: "-", name: "outside the brain" };
    return palette[index] || { acronym: "?", name: "unknown" };
  }

  function refreshReadout() {
    var cor = current.coronal;
    if (!cor) return;

    var here = nameOf(cor.indices[state.dv * cor.w + state.ml]);
    el.hereName.textContent = here.acronym === "-"
      ? "outside the brain"
      : here.acronym + " — " + here.name;

    var surf = surfaceDvUm(cor);
    var d = frame.describe(um("ap", state.ap), um("dv", state.dv), um("ml", state.ml), surf);

    setNum(el.fApB, d.apBregmaMm);
    setNum(el.fApL, d.apLambdaMm);
    setNum(el.fMl, d.mlMm);
    if (document.activeElement !== el.fMlSide) el.fMlSide.value = d.mlSide;
    setNum(el.fDvS, d.dvSurfaceMm);
    setNum(el.fDvB, d.dvBregmaMm);
    el.fScale.textContent = d.scale.toFixed(3);

    var track = Coords.trackDown(cor.indices, cor.w, cor.h, state.ml, state.dv);
    el.track.innerHTML = track.filter(function (t) { return t.index !== 0; })
      .map(function (t) {
        var n = nameOf(t.index);
        var mm = (t.voxels * meta.resolution_um.dv / 1000).toFixed(2);
        return "<li>" + n.acronym + " <em>" + mm + " mm</em></li>";
      }).join("") || "<li>the track does not enter the brain here</li>";

    el.apLabel.textContent = "AP " + fmt(d.apBregmaMm) + "  ·  λ " + fmt(d.apLambdaMm);
    el.mlLabel.textContent = "ML " + d.mlMm.toFixed(2) + " " + d.mlSide;
  }

  function fmt(mm) { return (mm >= 0 ? "+" : "") + mm.toFixed(2) + " mm"; }

  /** Write a value into a field, unless it is the one being typed in. */
  function setNum(input, value) {
    if (document.activeElement === input) return;
    input.value = value == null ? "" : value.toFixed(2);
  }

  /* Typing in a readout field moves the marker there. Each field is one
     way of naming the same voxel, so the rest follow on the next refresh. */
  function wireFields() {
    function onCommit(input, handler) {
      input.addEventListener("change", handler);
      input.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") { input.blur(); handler(); }
      });
    }
    var res = function () { return meta.resolution_um; };

    onCommit(el.fApB, function () {
      var v = parseFloat(el.fApB.value);
      if (isNaN(v)) return;
      state.ap = Math.round(frame.apUmFromBregmaMm(v) / res().ap);
      refresh();
    });
    onCommit(el.fApL, function () {
      var v = parseFloat(el.fApL.value);
      if (isNaN(v)) return;
      state.ap = Math.round(
        frame.apUmFromBregmaMm(v - frame.blMeasuredMm) / res().ap
      );
      refresh();
    });
    onCommit(el.fMl, function () { applyMl(); });
    el.fMlSide.addEventListener("change", function () { applyMl(); });
    onCommit(el.fDvS, function () {
      var v = parseFloat(el.fDvS.value);
      if (isNaN(v) || !current.coronal) return;
      var surf = surfaceDvUm(current.coronal);
      if (surf == null) return;             // no dura above this column
      state.dv = Math.round(frame.dvUmFromSurfaceMm(v, surf) / res().dv);
      refresh();
    });
    onCommit(el.fDvB, function () {
      var v = parseFloat(el.fDvB.value);
      if (isNaN(v)) return;
      state.dv = Math.round(frame.dvUmFromBregmaMm(v) / res().dv);
      refresh();
    });
  }

  function applyMl() {
    var v = parseFloat(el.fMl.value);
    if (isNaN(v)) return;
    state.ml = Math.round(
      frame.mlUmFromMm(Math.abs(v), el.fMlSide.value) / meta.resolution_um.ml
    );
    refresh();
  }

  /* ---------------------------------------------------------- update -- */

  function refresh(planes) {
    clampState();
    var jobs = (planes || ["coronal", "sagittal"]).map(function (plane) {
      var i = plane === "coronal" ? state.ap : state.ml;
      return loadSlice(plane, i).then(function (slice) {
        current[plane] = slice;
        draw(plane);
      });
    });
    el.apSlider.value = state.ap;
    el.mlSlider.value = state.ml;
    return Promise.all(jobs).then(refreshReadout).catch(function (err) {
      el.hereName.textContent = "Could not load a slice: " + err.message;
    });
  }

  /* ----------------------------------------------------- interaction -- */

  function voxelAt(plane, ev) {
    var canvas = el[plane];
    var slice = current[plane];
    if (!slice) return null;
    var r = canvas.getBoundingClientRect();
    var dpr = canvas.width / r.width;
    var v = views[plane];
    var s = baseScale(slice, canvas) * v.zoom;
    var col = Math.floor(((ev.clientX - r.left) * dpr - v.ox) / s);
    var row = Math.floor(((ev.clientY - r.top) * dpr - v.oy) / s);
    if (col < 0 || row < 0 || col >= slice.w || row >= slice.h) return null;
    return [col, row];
  }

  function wirePointer(plane) {
    var canvas = el[plane];
    var pointers = new Map();     // live contacts, by pointerId
    var pinch = null;             // {dist, x, y} while two fingers are down
    var moved = false;
    var lastTap = { t: 0, x: 0, y: 0 };

    function toCanvas(ev) {
      var r = canvas.getBoundingClientRect();
      var dpr = canvas.width / r.width;
      return { x: (ev.clientX - r.left) * dpr, y: (ev.clientY - r.top) * dpr, dpr: dpr };
    }

    function place(ev) {
      var vox = voxelAt(plane, ev);
      if (!vox) return;
      setFromPlane(plane, vox[0], vox[1]);
      refresh();
    }

    function spread() {
      var pts = Array.from(pointers.values());
      var dx = pts[0].x - pts[1].x, dy = pts[0].y - pts[1].y;
      return {
        dist: Math.hypot(dx, dy) || 1,
        x: (pts[0].x + pts[1].x) / 2,
        y: (pts[0].y + pts[1].y) / 2,
      };
    }

    canvas.addEventListener("pointerdown", function (ev) {
      canvas.setPointerCapture(ev.pointerId);
      pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      moved = false;
      if (pointers.size === 2) pinch = spread();
      ev.preventDefault();
    });

    canvas.addEventListener("pointermove", function (ev) {
      if (!pointers.has(ev.pointerId)) {
        if (ev.pointerType === "mouse") hoverReport(plane, ev);
        return;
      }
      var prev = pointers.get(ev.pointerId);
      var dx = ev.clientX - prev.x, dy = ev.clientY - prev.y;
      pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;

      if (pointers.size >= 2) {
        /* two fingers: zoom about the midpoint, and carry the view with it */
        var now = spread();
        if (pinch) {
          var r = canvas.getBoundingClientRect();
          var dpr = canvas.width / r.width;
          views[plane].ox += (now.x - pinch.x) * dpr;
          views[plane].oy += (now.y - pinch.y) * dpr;
          zoomAt(plane, (now.x - r.left) * dpr, (now.y - r.top) * dpr,
                 now.dist / pinch.dist);
        }
        pinch = now;
      } else {
        /* one finger, or the mouse: pan */
        var c = toCanvas(ev);
        views[plane].ox += dx * c.dpr;
        views[plane].oy += dy * c.dpr;
        draw(plane);
        if (ev.pointerType === "mouse") hoverReport(plane, ev);
      }
      ev.preventDefault();
    });

    ["pointerup", "pointercancel"].forEach(function (name) {
      canvas.addEventListener(name, function (ev) {
        pointers.delete(ev.pointerId);
        if (pointers.size < 2) pinch = null;
        if (pointers.size > 0 || moved) { draw(plane); return; }

        if (ev.pointerType === "mouse") {
          place(ev);                       // a plain click places the marker
        } else {
          /* a finger needs two taps, so that panning never moves the site */
          var t = Date.now();
          var near = Math.hypot(ev.clientX - lastTap.x, ev.clientY - lastTap.y) < 35;
          if (t - lastTap.t < 350 && near) {
            place(ev);
            lastTap.t = 0;
          } else {
            lastTap = { t: t, x: ev.clientX, y: ev.clientY };
          }
        }
        draw(plane);
      });
    });

    canvas.addEventListener("wheel", function (ev) {
      var c = toCanvas(ev);
      zoomAt(plane, c.x, c.y, Math.exp(-ev.deltaY * 0.0015));
      ev.preventDefault();
    }, { passive: false });

    /* a mouse double click resets; on touch, use the button in the header */
    canvas.addEventListener("dblclick", function (ev) {
      resetZoom(plane);
      ev.preventDefault();
    });

    canvas.addEventListener("pointerleave", function () {
      if (!pointers.size) refreshReadout();
    });
  }

  /* Naming what is under the cursor, without moving the marker. */
  function hoverReport(plane, ev) {
    var vox = voxelAt(plane, ev);
    var slice = current[plane];
    if (!vox || !slice) return;
    var hit = nameOf(slice.indices[vox[1] * slice.w + vox[0]]);
    el.hereName.textContent = hit.acronym === "-"
      ? "outside the brain"
      : hit.acronym + " — " + hit.name;
  }

  function wireControls() {
    el.apSlider.addEventListener("input", function () {
      state.ap = +el.apSlider.value;
      refresh(["coronal"]).then(function () { draw("sagittal"); });
    });
    el.mlSlider.addEventListener("input", function () {
      state.ml = +el.mlSlider.value;
      refresh(["sagittal"]).then(function () { draw("coronal"); });
    });

    document.querySelectorAll("[data-nudge]").forEach(function (b) {
      b.addEventListener("click", function () {
        var parts = b.dataset.nudge.split(":");
        state[parts[0]] += +parts[1];
        refresh();
      });
    });

    el.flipBtn.addEventListener("click", function () {
      state.ml = meta.shape.ml - 1 - state.ml;
      refresh();
    });

    el.bl.addEventListener("input", function () {
      var v = parseFloat(el.bl.value);
      if (v > 0) { frame.blMeasuredMm = v; refreshReadout(); }
    });
    el.bregmaAp.addEventListener("input", function () {
      frame.bregmaApUm = parseFloat(el.bregmaAp.value) || 0; refreshReadout();
    });
    el.bregmaDv.addEventListener("input", function () {
      frame.bregmaDvUm = parseFloat(el.bregmaDv.value) || 0; refreshReadout();
    });
    el.scaleMlDv.addEventListener("change", function () {
      frame.scaleMlDv = el.scaleMlDv.checked; refreshReadout();
    });

    document.querySelectorAll("[data-reset]").forEach(function (b) {
      b.addEventListener("click", function () { resetZoom(b.dataset.reset); });
    });

    window.addEventListener("resize", function () {
      draw("coronal"); draw("sagittal");
    });
  }

  /* ----------------------------------------------------------- search -- */

  function openSearch(open) {
    el.searchPane.hidden = !open;
    if (open) { el.searchInput.focus(); el.searchInput.select(); }
  }

  function runSearch(q) {
    q = q.trim().toLowerCase();
    var hits;
    if (!q) hits = structures.slice(0, 80);
    else {
      var exact = [], starts = [], contains = [];
      structures.forEach(function (s) {
        var a = s.acronym.toLowerCase();
        if (a === q) exact.push(s);
        else if (a.indexOf(q) === 0) starts.push(s);
        else if (s.name.toLowerCase().indexOf(q) >= 0) contains.push(s);
      });
      hits = exact.concat(starts, contains).slice(0, 120);
    }

    el.searchResults.innerHTML = hits.map(function (s, i) {
      return '<li data-i="' + i + '"><b>' + s.acronym + "</b><small>" + s.name + "</small></li>";
    }).join("");
    el.searchResults.querySelectorAll("li").forEach(function (li) {
      li.addEventListener("click", function () { choose(hits[+li.dataset.i]); });
    });
  }

  /** Tint a structure wherever it appears, by acronym. */
  function highlight(acronym) {
    if (!acronym) return false;
    var hit = null;
    for (var i = 0; i < structures.length; i++) {
      if (structures[i].acronym === acronym) { hit = structures[i]; break; }
    }
    if (!hit) return false;
    selected = hit.acronym;
    members = new Set(hit.members || []);
    slices.forEach(function (p) {
      p.then(function (sl) { sl.tint = null; sl.tintFor = null; });
    });
    return true;
  }

  function choose(s) {
    highlight(s.acronym);
    state.ap = s.ap; state.dv = s.dv; state.ml = s.ml;
    openSearch(false);
    refresh();
  }

  /* ------------------------------------------------------ saved sites -- */

  function describeHere() {
    var cor = current.coronal;
    var surf = cor ? surfaceDvUm(cor) : null;
    return frame.describe(um("ap", state.ap), um("dv", state.dv),
                          um("ml", state.ml), surf);
  }

  function structureHere() {
    var cor = current.coronal;
    if (!cor) return "";
    return nameOf(cor.indices[state.dv * cor.w + state.ml]).acronym;
  }

  function renderSaved() {
    el.savedCount.textContent = saved.length;
    if (!saved.length) {
      el.savedList.innerHTML =
        '<li class="empty"><span class="what"><small>nothing saved yet</small>' +
        "</span></li>";
      return;
    }
    el.savedList.innerHTML = saved.map(function (s, i) {
      var dv = s.dv_surface_mm == null ? "n/a" : s.dv_surface_mm.toFixed(2);
      return '<li><span class="what" data-go="' + i + '">' +
        "<b>" + escapeHtml(s.label) + "</b><small>AP " + s.ap_bregma_mm.toFixed(2) +
        " · λ " + s.ap_lambda_mm.toFixed(2) + " · ML " + s.ml_mm.toFixed(2) + " " +
        s.ml_side + " · DV " + dv + " · B-L " + s.bregma_lambda_mm +
        '</small></span><button class="drop" data-drop="' + i +
        '" aria-label="Remove">×</button></li>';
    }).join("");

    el.savedList.querySelectorAll("[data-go]").forEach(function (node) {
      node.addEventListener("click", function () {
        var s = saved[+node.dataset.go];
        highlight(s.structure || s.label);
        state.ap = s.ap; state.dv = s.dv; state.ml = s.ml;
        refresh();
      });
    });
    el.savedList.querySelectorAll("[data-drop]").forEach(function (node) {
      node.addEventListener("click", function () {
        saved.splice(+node.dataset.drop, 1);
        persist();
      });
    });
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"]/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch];
    });
  }

  function persist() {
    var ok = Sites.save(window.localStorage, saved);
    el.saveNote.textContent = ok
      ? "Kept in this browser. Export the CSV for anything you need to keep."
      : "This browser will not store the list (private mode?) - export the CSV.";
    renderSaved();
  }

  function download(name, text, type) {
    var blob = new Blob([text], { type: type });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = name;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  /** Hand text (and a CSV file where the platform allows it) to the OS
   *  share sheet, falling back to the clipboard on desktop browsers. */
  function shareOut(title, text, file) {
    if (navigator.share) {
      var payload = { title: title, text: text };
      if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
        payload.files = [file];
      }
      navigator.share(payload).then(function () {
        el.saveNote.textContent = "Shared.";
      }, function (err) {
        if (err && err.name === "AbortError") return;   // the user dismissed it
        copyOut(text);
      });
      return;
    }
    copyOut(text);
  }

  function copyOut(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        el.saveNote.textContent = "Copied to the clipboard.";
      }, function () { download("sites.txt", text, "text/plain"); });
    } else {
      download("sites.txt", text, "text/plain");
    }
  }

  function currentSite() {
    return Sites.makeSite({
      label: el.siteLabel.value,
      structure: selected || structureHere(),
      ap: state.ap, dv: state.dv, ml: state.ml,
      described: describeHere(),
      blMeasuredMm: frame.blMeasuredMm,
    });
  }

  function wireSaving() {
    el.saveBtn.addEventListener("click", function () {
      if (!current.coronal) return;
      saved.push(currentSite());
      el.siteLabel.value = "";
      persist();
    });

    el.shareBtn.addEventListener("click", function () {
      if (!current.coronal) return;
      var site = currentSite();
      var link = Sites.shareLink(window.location.href, site);
      shareOut("Bregma - " + site.label,
               Sites.toText([site]) + "\n" + link);
    });

    el.shareAllBtn.addEventListener("click", function () {
      if (!saved.length) return;
      var csv = Sites.toCSV(saved);
      var file = null;
      try {
        file = new File([csv], "injection_sites.csv", { type: "text/csv" });
      } catch (e) {
        file = null;                       // older browsers have no File ctor
      }
      shareOut("Bregma - " + saved.length + " sites", Sites.toText(saved), file);
    });

    el.copyBtn.addEventListener("click", function () {
      if (!saved.length) return;
      var text = Sites.toText(saved);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          el.saveNote.textContent = "Copied " + saved.length + " site(s).";
        }, function () { download("sites.txt", text, "text/plain"); });
      } else {
        download("sites.txt", text, "text/plain");
      }
    });

    el.csvBtn.addEventListener("click", function () {
      if (!saved.length) return;
      download("injection_sites.csv", Sites.toCSV(saved), "text/csv");
    });

    el.clearBtn.addEventListener("click", function () {
      if (!saved.length) return;
      if (!window.confirm("Remove all " + saved.length + " saved sites?")) return;
      saved = [];
      persist();
    });
  }

  /* ------------------------------------------------------------- boot -- */

  function boot() {
    fetch(DATA + "meta.json")
      .then(function (r) {
        if (!r.ok) throw new Error("meta.json not found - run tools/export_web.py");
        return r.json();
      })
      .then(function (m) {
        meta = m;
        m.palette.forEach(function (p) { palette[p.i] = p; });
        structures = m.structures;

        frame = new Coords.Frame({
          midlineMlUm: m.midline_ml_um,
          bregmaApUm: m.bregma.ap_um,
          bregmaDvUm: m.bregma.dv_um,
          blReferenceMm: m.bl_reference_mm,
          blMeasuredMm: m.bl_reference_mm,
        });

        el.bl.value = m.bl_reference_mm;
        el.bregmaAp.value = m.bregma.ap_um;
        el.bregmaDv.value = m.bregma.dv_um;
        el.apSlider.max = m.shape.ap - 1;
        el.mlSlider.max = m.shape.ml - 1;
        el.atlasNote.textContent =
          m.atlas + " · " + m.shape.ap + "×" + m.shape.dv + "×" + m.shape.ml +
          " voxels at " + m.resolution_um.ap + " µm";

        var params = new URLSearchParams(window.location.search);
        var shared = Sites.fromQuery(function (k) { return params.get(k); });
        if (shared) {
          state.ap = shared.ap; state.dv = shared.dv; state.ml = shared.ml;
          if (shared.bregma_lambda_mm) {
            frame.blMeasuredMm = shared.bregma_lambda_mm;
            el.bl.value = shared.bregma_lambda_mm;
          }
          if (shared.label) el.siteLabel.value = shared.label;
          highlight(shared.structure);
        } else {
          state.ap = Math.round(m.shape.ap * 0.62);
          state.dv = Math.round(m.shape.dv * 0.35);
          state.ml = Math.round(m.shape.ml * 0.62);
        }

        wirePointer("coronal");
        wirePointer("sagittal");
        wireControls();
        wireFields();
        wireSaving();
        saved = Sites.load(window.localStorage);
        renderSaved();
        runSearch("");
        return refresh();
      })
      .catch(function (err) {
        el.hereName.textContent = err.message;
      });

    el.searchBtn.addEventListener("click", function () { openSearch(true); });
    el.searchClose.addEventListener("click", function () { openSearch(false); });
    el.searchInput.addEventListener("input", function () { runSearch(el.searchInput.value); });

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("sw.js").catch(function () {});
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
