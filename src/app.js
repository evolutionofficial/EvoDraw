/* Evo Draw v1 - vector editor on Paper.js 0.12 (offline, no network) */
(function () {
'use strict';

var SVGNS = 'http://www.w3.org/2000/svg';
var HIST_MAX = 100;
var AUTOSAVE_KEY = 'evodraw.autosave.v1';
var ROT_OFFSET = 26;
var PRESETS = { A4: [794, 1123], A3: [1123, 1587], SQ: [1080, 1080], HD: [1920, 1080] };
// Palette: greys, CMYK and RGB primaries, then hues in three tints (base, lighter, pale).
function buildPaletteColors() {
  var out = ['#000000', '#1a1a1a', '#333333', '#4d4d4d', '#666666', '#808080', '#999999', '#b3b3b3', '#cccccc', '#e6e6e6', '#ffffff',
    '#00aeef', '#ec008c', '#fff200', '#000000', '#00a651', '#ed1c24', '#2e3192',
    '#ff0000', '#00ff00', '#0000ff'];
  var hues = [[255, 0, 0], [255, 128, 0], [255, 255, 0], [128, 255, 0], [0, 255, 0], [0, 255, 128],
    [0, 255, 255], [0, 128, 255], [0, 0, 255], [128, 0, 255], [255, 0, 255], [255, 0, 128]];
  var tints = [0, 0.4, 0.7];
  hues.forEach(function (h) {
    tints.forEach(function (t) {
      out.push('#' + h.map(function (c) { return Math.round(c + (255 - c) * t).toString(16).padStart(2, '0'); }).join(''));
    });
  });
  return out.filter(function (c, i) { return out.indexOf(c) === i; });
}
var PALETTE = buildPaletteColors();
var TOOL_KEYS = { v: 'select', a: 'node', b: 'pen', p: 'free', r: 'rect', e: 'ellipse', g: 'polygon',
  s: 'star', l: 'line', t: 'text', i: 'pick', h: 'hand', z: 'zoom' };
var HINTS = {
  select: 'Pilih: klik objek, Shift multi-pilih, seret area kosong untuk marquee, klik ganda teks/garis untuk edit',
  node: 'Node: seret titik/pegangan, klik ganda garis untuk tambah node, Delete hapus node',
  pen: 'Pena: klik = sudut, seret = halus, klik titik awal untuk menutup, Enter/Esc selesai',
  free: 'Bebas: seret untuk menggambar garis tangan',
  rect: 'Persegi: seret. Shift = bujur sangkar, Alt = dari pusat',
  ellipse: 'Elips: seret. Shift = lingkaran, Alt = dari pusat',
  polygon: 'Poligon: seret dari pusat. Atur jumlah sisi di panel',
  star: 'Bintang: seret dari pusat. Atur jumlah titik di panel',
  line: 'Garis: seret. Shift = kelipatan 45°, Alt = dari pusat',
  text: 'Teks: klik untuk menaruh teks. Cmd/Ctrl+Enter selesai, Esc batal',
  pick: 'Pipet: klik objek untuk mengambil warna isi',
  hand: 'Geser: seret kanvas (atau tahan Spasi). Roda = zoom, Shift+roda = geser vertikal, Alt+roda = geser horizontal',
  zoom: 'Zoom: klik = perbesar, Alt+klik = perkecil, seret = zoom ke area. Roda = zoom di kursor'
};

var S = {
  pageW: 794, pageH: 1123,
  tool: 'select',
  selection: [],
  showGrid: false, snapGrid: false, snapPage: false, gridSize: 10,
  showRulers: true, nudge: 1, dupX: 10, dupY: 10,
  defFill: null, defStroke: '#000000', defStrokeWidth: 1, defSides: 5, units: 'mm',
  textFill: '#000000', fontFamily: 'Arial', fontSize: 36,
  undo: [], redo: [], clip: [],
  lastClick: null,
  spaceDown: false,
  node: { path: null, seg: -1 },
  pen: null,
  textEdit: null,
  marquee: null,
  // Guides (not objects): positions in project px. o = ruler origin, page top-left by default.
  guides: { h: [], v: [] },
  origin: { x: 0, y: 0 },
  showGuides: true, snapGuides: true, lockGuides: false,
  guideSel: null,        // {dir, idx} of the selected guide, shown red
  gdrag: null,           // guide being dragged or created: {dir, idx, pos, over, isNew}
  gdEdit: null,          // guide open in the exact-position dialog
  pointerVP: null        // pointer in stage coordinates, for the ruler cursor marks
};
var G = null;          // active pointer gesture {drag(e), up(e)}
var touchInput = false; // true once a touch has been seen: hit areas grow for fingers
var dpr = window.devicePixelRatio || 1;   // device pixels per CSS pixel; kept in step with the screen
var RUL = 22;          // ruler thickness, CSS px (same as --rul in app.css)
var ov, ovCtx, ovPending = false, saveTimer = null;

// Canvas backing-store size for a CSS size. Paper.js truncates the same way, so the layers line up.
function devPx(css) { return Math.floor(css * dpr); }
// Centre of a 1-device-pixel line on the device pixel that covers CSS position v (crisp, half-pixel offset).
function pixelLine(v) { return (Math.floor(v * dpr) + 0.5) / dpr; }
// Centre of a wd-device-pixel line: odd widths are centred on a pixel, even ones on a pixel edge.
function wideLine(v, wd) { return wd % 2 ? pixelLine(v) : Math.round(v * dpr) / dpr; }

// Paper.js reads devicePixelRatio once, at setup. When the window moves to another screen or the
// browser zoom changes, the main canvas, the overlay and both rulers are re-sized to the new ratio.
function syncDpr() {
  var d = window.devicePixelRatio || 1;
  if (d === dpr) return;
  dpr = d;
  paper.view._pixelRatio = d;
  var vs = paper.view.viewSize;
  paper.view._setElementSize(vs.width, vs.height);
  paper.view._needsUpdate = true;
  resizeStage();
  paper.view.update();
}
var dprMedia = null;
function watchDpr() {
  if (!window.matchMedia) return;
  dprMedia = window.matchMedia('(resolution: ' + (window.devicePixelRatio || 1) + 'dppx)');
  var again = function () { syncDpr(); watchDpr(); };
  if (dprMedia.addEventListener) dprMedia.addEventListener('change', again, { once: true });
  else dprMedia.addListener(again);
}

function $(s) { return document.querySelector(s); }
function $$(s) { return Array.prototype.slice.call(document.querySelectorAll(s)); }
function P(x, y) { return new paper.Point(x, y); }
function R(x, y, w, h) { return new paper.Rectangle(x, y, w, h); }
function zoom() { return paper.view.zoom; }
function toView(p) { return paper.view.projectToView(p); }
function layers() { return paper.project.layers.slice(); }
function activeLayer() { return paper.project.activeLayer; }
function parseNum(v) { var n = parseFloat(String(v).replace(',', '.')); return isNaN(n) ? null : n; }
function num(v, d) { var n = parseNum(v); return n === null ? d : n; }
function round(v) { return Math.round(v * 100) / 100; }
function inserted(i) { return !!i && i.isInserted(); }
function isPath(i) { return i && (i._class === 'Path' || i._class === 'CompoundPath'); }

function topItemOf(item) {
  var it = item;
  while (it.parent && it.parent._class !== 'Layer') it = it.parent;
  return it;
}
function zKey(item) { return layers().indexOf(item.layer) * 1000000 + item.index; }
function sortedByZ(items) { return items.slice().sort(function (a, b) { return zKey(a) - zKey(b); }); }

function hitTopLevel(pt) {
  var opts = { fill: true, stroke: true, segments: false, tolerance: hitPad(5) / zoom() };
  var ls = layers().reverse();
  for (var k = 0; k < ls.length; k++) {
    var l = ls[k];
    if (!l.visible || (l.data && l.data.locked)) continue;
    var res = l.hitTest(pt, opts);
    if (res && res.item) {
      var top = topItemOf(res.item);
      if (top.visible) return top;
    }
  }
  return hollowHit(pt);
}
// Unfilled closed shapes only answer to their outline above, so a click inside one selects it
// when nothing else is hit. The smallest containing shape wins, then the topmost.
function hollowHit(pt) {
  var best = null, bestArea = Infinity, bestZ = -1;
  layers().forEach(function (l) {
    if (!l.visible || (l.data && l.data.locked)) return;
    l.getItems({ class: paper.Path }).forEach(function (p) {
      if (!p.visible || !p.closed || !p.bounds.contains(pt)) return;
      if (!p.isInserted() || !p.contains(pt)) return;
      var area = p.bounds.width * p.bounds.height, z = zKey(p);
      if (area < bestArea || (area === bestArea && z > bestZ)) { best = p; bestArea = area; bestZ = z; }
    });
  });
  return best ? topItemOf(best) : null;
}

function selBounds(items) {
  var b = null;
  items.forEach(function (i) {
    var r = i.bounds;
    if (r.width === 0 && r.height === 0 && !b) { b = r.clone(); return; }
    b = b ? b.unite(r) : r.clone();
  });
  return b;
}

function isDouble(item) {
  var now = Date.now(), last = S.lastClick;
  S.lastClick = { item: item, t: now };
  if (last && last.item === item && now - last.t < 400) { S.lastClick = null; return true; }
  return false;
}

/* ---------- history ---------- */
function snapshot() {
  return JSON.stringify({
    w: S.pageW, h: S.pageH,
    a: layers().indexOf(activeLayer()),
    j: paper.project.exportJSON({ asString: true }),
    g: guideState()
  });
}
// Guides and the ruler origin, as stored in snapshots and .evodraw files.
function guideState() {
  return { h: S.guides.h.slice(), v: S.guides.v.slice(), o: [S.origin.x, S.origin.y] };
}
function setGuideState(g) {
  g = g || {};   // files saved before guides existed have none
  S.guides = { h: (g.h || []).slice(), v: (g.v || []).slice() };
  S.origin = g.o ? { x: Number(g.o[0]) || 0, y: Number(g.o[1]) || 0 } : { x: 0, y: 0 };
  S.guideSel = null;
  S.gdrag = null;
}
function restore(str) {
  var s = JSON.parse(str);
  S.pen = null; S.textEdit && cancelText(); S.node = { path: null, seg: -1 };
  setSelectionRaw([]);
  setGuideState(s.g);
  var keep = new paper.Layer();
  layers().forEach(function (l) { if (l !== keep) l.remove(); });
  paper.project.importJSON(s.j);
  keep.remove();
  S.pageW = s.w; S.pageH = s.h;
  var ls = layers();
  if (!ls.length) ls = [new paper.Layer()];
  var idx = (s.a >= 0 && s.a < ls.length) ? s.a : ls.length - 1;
  ls[idx].activate();
}
function pushUndo(before) {
  if (before == null) return;
  S.undo.push(before);
  if (S.undo.length > HIST_MAX) S.undo.shift();
  S.redo.length = 0;
}
function commitGesture(before) {
  if (before == null) return;
  if (snapshot() !== before) pushUndo(before);
}
function mutate(fn) {
  var b = snapshot();
  fn();
  commitGesture(b);
  afterChange();
}
function doUndo() {
  if (!S.undo.length) return;
  var cur = snapshot();
  var prev = S.undo.pop();
  S.redo.push(cur);
  restore(prev);
  afterChange();
  setHint('Urungkan');
}
function doRedo() {
  if (!S.redo.length) return;
  var cur = snapshot();
  var next = S.redo.pop();
  S.undo.push(cur);
  restore(next);
  afterChange();
  setHint('Ulangi');
}

/* ---------- state refresh ---------- */
function afterChange() {
  refreshAll();
}
function refreshAll() {
  applyRulerMode();
  updatePage();
  refreshLayers();
  refreshProps();
  refreshPropBar();
  refreshMenus();
  refreshTools();
  refreshIndicators();
  requestOverlay();
  scheduleSave();
}
// Rulers can be hidden; the canvas then takes their space, so the stage has to be resized.
function applyRulerMode() {
  var off = !S.showRulers;
  if (document.body.classList.contains('no-rulers') !== off) {
    document.body.classList.toggle('no-rulers', off);
    resizeStage();
  }
}
function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(function () {
    try { localStorage.setItem(AUTOSAVE_KEY, snapshot()); } catch (e) { /* storage unavailable */ }
  }, 300);
}
function setHint(text) {
  var h = $('#hint');
  h.textContent = text || HINTS[S.tool] || '';
}

function setSelectionRaw(items) {
  S.selection = items.filter(inserted);
  if (S.tool === 'node') {
    var one = S.selection.length === 1 && isPath(S.selection[0]) ? S.selection[0] : null;
    S.node = { path: one, seg: -1 };
  }
}
function setSelection(items) {
  setSelectionRaw(items);
  refreshAll();
}

function setTool(t) {
  if (S.pen) finishPen();
  if (S.textEdit) commitText();
  G = null;
  S.tool = t;
  S.guideSel = null;
  if (t !== 'node') S.node = { path: null, seg: -1 };
  else {
    var one = S.selection.length === 1 && isPath(S.selection[0]) ? S.selection[0] : null;
    S.node = { path: one, seg: -1 };
  }
  $('#stage').setAttribute('data-tool', t);
  refreshAll();
}
function refreshTools() {
  $$('#tools button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-tool') === S.tool); });
  $$('[data-tog]').forEach(function (b) {
    var on = S[b.getAttribute('data-tog')] ? 'true' : 'false';
    b.setAttribute(b.getAttribute('role') === 'menuitemcheckbox' ? 'aria-checked' : 'aria-pressed', on);
  });
  var hint = $('#hint');
  if (!hint.dataset.sticky) hint.textContent = HINTS[S.tool] || '';
}

/* ---------- view ---------- */
function updatePage() {
  var v = paper.view;
  var tl = v.projectToView(P(0, 0)), br = v.projectToView(P(S.pageW, S.pageH));
  var pg = $('#page');
  pg.style.left = tl.x + 'px';
  pg.style.top = tl.y + 'px';
  pg.style.width = (br.x - tl.x) + 'px';
  pg.style.height = (br.y - tl.y) + 'px';
  $('#zoomLbl').textContent = Math.round(v.zoom * 100) + ' %';
  var zs = $('#zoomSel');
  if (zs) {
    var cur = Math.round(v.zoom * 100);
    zs.options[0].textContent = cur + ' %';
    zs.value = [25, 50, 100, 200, 400].indexOf(cur) >= 0 ? String(cur) : 'cur';
  }
  requestOverlay();
}
function clampZoom(z) { return Math.min(64, Math.max(0.05, z)); }
function zoomAt(vp, f) {
  var v = paper.view;
  var before = v.viewToProject(vp);
  v.zoom = clampZoom(v.zoom * f);
  var after = v.viewToProject(vp);
  v.center = v.center.add(before.subtract(after));
  updatePage();
}
function zoomCenter(f) {
  var s = paper.view.viewSize;
  zoomAt(P(s.width / 2, s.height / 2), f);
}
// Page fills about 70% of the canvas (90% on phones) so the pasteboard around it stays visible.
function fitPage() {
  var s = paper.view.viewSize;
  var f = isPhone() ? 0.9 : 0.7;
  var z = Math.min(s.width * f / S.pageW, s.height * f / S.pageH);
  paper.view.zoom = clampZoom(z > 0 ? z : 1);
  paper.view.center = P(S.pageW / 2, S.pageH / 2);
  updatePage();
}
// Bounds of every visible object on every visible, unlocked layer (page excluded).
function allBounds() {
  var b = null;
  layers().forEach(function (l) {
    if (!l.visible || (l.data && l.data.locked)) return;
    l.children.forEach(function (c) {
      if (!c.visible || c.isEmpty()) return;
      b = b ? b.unite(c.bounds) : c.bounds.clone();
    });
  });
  return b;
}
function fitAll() {
  var b = allBounds();
  if (!b) return fitPage();
  var s = paper.view.viewSize;
  var w = Math.max(b.width, 1), h = Math.max(b.height, 1);
  paper.view.zoom = clampZoom(Math.min(s.width * 0.9 / w, s.height * 0.9 / h));
  paper.view.center = b.center;
  updatePage();
}
function resizeStage() {
  var st = $('#stage');
  var w = Math.max(10, st.clientWidth), h = Math.max(10, st.clientHeight);
  paper.view.viewSize = new paper.Size(w, h);
  ov.width = devPx(w);
  ov.height = devPx(h);
  ov.style.width = w + 'px';
  ov.style.height = h + 'px';
  sizeRuler($('#rulH'), w, RUL);
  sizeRuler($('#rulV'), RUL, h);
  updatePage();
  requestOverlay();
}

/* ---------- scrollbars ---------- */
// Scroll range (project units): the page, every visible object and the current view. The objects and
// the page get a margin of half a screen; the view is added without margin, so the thumb reaches both ends.
var SB_MIN_THUMB = 24;   // px
var SB_PAGE = 0.9;       // a track click pages by this share of the view
var SB_ARROW_PX = 40;    // one arrow click, in screen px
var sbDrag = null;

function scrollRange() {
  if (sbDrag) return sbDrag.g.R;   // fixed while a thumb is dragged, so the thumb follows the pointer
  var v = paper.view, s = v.viewSize;
  var mx = 0.5 * s.width / v.zoom, my = 0.5 * s.height / v.zoom;
  var r = new paper.Rectangle(0, 0, S.pageW, S.pageH);
  var b = allBounds();
  if (b) r = r.unite(b);
  r = new paper.Rectangle(r.x - mx, r.y - my, r.width + 2 * mx, r.height + 2 * my);
  return r.unite(v.bounds);
}
// Thumb geometry for one bar, from the range R and the current view.
function barGeom(horiz, R) {
  var bar = $(horiz ? '#sbH' : '#sbV');
  var track = bar.querySelector('.sbtrack');
  var k = horiz ? 'x' : 'y', sz = horiz ? 'width' : 'height';
  var vb = paper.view.bounds;
  var len = horiz ? track.clientWidth : track.clientHeight;
  var span = R[sz], view = vb[sz];
  var scrollable = Math.max(0, span - view);
  var thumbLen = Math.max(Math.min(SB_MIN_THUMB, len), len * Math.min(1, view / span));
  var travel = Math.max(0, len - thumbLen);
  var pos = Math.min(scrollable, Math.max(0, vb[k] - R[k]));
  return {
    bar: bar, thumb: bar.querySelector('.sbthumb'), track: track, horiz: horiz, k: k, sz: sz, R: R,
    len: len, thumbLen: thumbLen, travel: travel, scrollable: scrollable,
    frac: scrollable > 0 ? pos / scrollable : 0
  };
}
function updateScrollbars() {
  if (isPhone()) return;
  var R = scrollRange();
  [true, false].forEach(function (horiz) {
    var g = barGeom(horiz, R);
    if (!g.len) return;
    var t = g.thumb.style;
    t[horiz ? 'left' : 'top'] = Math.round(g.frac * g.travel) + 'px';
    t[horiz ? 'width' : 'height'] = Math.round(g.thumbLen) + 'px';
  });
}
// Moves the view by px screen pixels along one axis.
function scrollBy(horiz, px) {
  var v = paper.view, d = px / v.zoom;
  v.center = horiz ? v.center.add(P(d, 0)) : v.center.add(P(0, d));
  updatePage();
}
// Holds an arrow: one step at once, then repeats while the button stays down.
function holdRepeat(fn) {
  var t1 = null, t2 = null;
  function stop() {
    clearTimeout(t1); clearInterval(t2);
    window.removeEventListener('pointerup', stop);
    window.removeEventListener('pointercancel', stop);
  }
  fn();
  t1 = setTimeout(function () { t2 = setInterval(fn, 50); }, 350);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', stop);
}
function wireScrollbars() {
  [true, false].forEach(function (horiz) {
    var bar = $(horiz ? '#sbH' : '#sbV');
    var track = bar.querySelector('.sbtrack'), thumb = bar.querySelector('.sbthumb');
    bar.querySelectorAll('.sba').forEach(function (b) {
      b.addEventListener('pointerdown', function (ev) {
        ev.preventDefault();           // keep focus off the arrow so Space and arrow keys still work
        if (ev.button) return;
        var dir = Number(b.getAttribute('data-dir'));
        holdRepeat(function () { scrollBy(horiz, dir * SB_ARROW_PX); });
      });
    });
    // Click on the track (not the thumb) pages towards the click.
    track.addEventListener('pointerdown', function (ev) {
      if (ev.button || ev.target === thumb) return;
      ev.preventDefault();
      var rc = track.getBoundingClientRect();
      var g = barGeom(horiz, scrollRange());
      var at = horiz ? ev.clientX - rc.left : ev.clientY - rc.top;
      var tp = g.frac * g.travel;
      var page = paper.view.viewSize[horiz ? 'width' : 'height'] * SB_PAGE;
      scrollBy(horiz, at < tp ? -page : page);
    });
    // Dragging the thumb pans; the range is fixed for the length of the drag.
    thumb.addEventListener('pointerdown', function (ev) {
      if (ev.button) return;
      ev.preventDefault();
      ev.stopPropagation();
      thumb.setPointerCapture(ev.pointerId);
      var g = barGeom(horiz, scrollRange());
      sbDrag = { g: g, start: horiz ? ev.clientX : ev.clientY, off: g.frac * g.travel };
      thumb.classList.add('drag');
    });
    thumb.addEventListener('pointermove', function (ev) {
      if (!sbDrag || sbDrag.g.horiz !== horiz) return;
      var g = sbDrag.g;
      var d = (horiz ? ev.clientX : ev.clientY) - sbDrag.start;
      var off = Math.min(g.travel, Math.max(0, sbDrag.off + d));
      var pos = g.travel > 0 ? off / g.travel * g.scrollable : 0;
      var vb = paper.view.bounds, c = paper.view.center;
      if (horiz) c = P(g.R.x + pos + vb.width / 2, c.y);
      else c = P(c.x, g.R.y + pos + vb.height / 2);
      paper.view.center = c;
      updatePage();
    });
    var endDrag = function (ev) {
      if (!sbDrag || sbDrag.g.horiz !== horiz) return;
      sbDrag = null;
      thumb.classList.remove('drag');
      if (thumb.hasPointerCapture && thumb.hasPointerCapture(ev.pointerId)) thumb.releasePointerCapture(ev.pointerId);
    };
    thumb.addEventListener('pointerup', endDrag);
    thumb.addEventListener('pointercancel', endDrag);
  });
}

/* ---------- overlay (selection, handles, grid; never exported) ---------- */
function sizeRuler(cv, w, h) {
  cv.width = devPx(w);
  cv.height = devPx(h);
  cv.style.width = w + 'px';
  cv.style.height = h + 'px';
}
/* ---------- rulers ----------
 * Values are measured from the ruler origin (S.origin, the page's top-left corner by default).
 * The label step and the graduation step are both "nice" numbers of the current unit: the label step is the
 * first one that leaves LABEL_PX between labels, the graduation is the finest divisor of it that is still
 * at least GRAD_PX apart on screen. Ticks are at toView(origin + value), so they sit exactly on their value.
 * The canvas holds only ticks and labels (transparent elsewhere); the light background is CSS on the element.
 */
var RULER_NICE = {
  mm: [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000],
  cm: [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000],
  in: [1 / 16, 1 / 8, 1 / 4, 1 / 2, 1, 2, 5, 10, 20, 50, 100, 200, 500],
  px: [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
};
var LABEL_PX = 56, GRAD_PX = 3;
var TICK_LEN = { major: 12, medium: 8, minor: 4 };   // from the ruler's inner edge, CSS px
var RULER_FONT = '11px ui-monospace,Menlo,Consolas,monospace';   // monospace: digits line up

function rulerStep(unit, perUnit) {
  var list = RULER_NICE[unit], L = list[list.length - 1], i, m = null;
  for (i = 0; i < list.length; i++) { if (list[i] * perUnit >= LABEL_PX) { L = list[i]; break; } }
  for (i = 0; i < list.length; i++) {
    var v = list[i];
    if (v >= L) break;
    var q = L / v;
    if (Math.abs(q - Math.round(q)) > 1e-9) continue;   // graduations must divide the label step exactly
    if (v * perUnit >= GRAD_PX) { m = v; break; }
  }
  if (m === null) m = L;
  return { L: L, m: m, r: Math.round(L / m) };
}
// Tick class of graduation index idx: 0 major (labelled), 1 medium, 2 minor.
function tickClass(idx, r) {
  var q = ((idx % r) + r) % r;
  if (q === 0) return 0;
  if (r % 2 === 0 && r >= 4 && q % (r / 2) === 0) return 1;
  return 2;
}
function vround(x) { var y = Math.round(x * 1e6) / 1e6; return Math.abs(y) < 1e-9 ? 0 : y; }
function fmtInch(v) {
  var a = Math.abs(v), whole = Math.floor(a + 1e-9), eighths = Math.round((a - whole) * 16);
  var num = eighths, den = 16;
  while (num && num % 2 === 0 && den > 1) { num /= 2; den /= 2; }
  var sign = v < 0 ? '-' : '';
  if (!num) return sign + whole;
  return sign + (whole ? whole + ' ' : '') + num + '/' + den;
}
function rulerLabel(v, unit, L) {
  if (unit === 'in') return fmtInch(v);
  if (L >= 1) return String(Math.round(v));
  return v.toFixed(Math.min(4, Math.ceil(-Math.log10(L) - 1e-9)));
}
// Text for a guide value in the current unit, as the rulers show it.
function unitText(v) {
  return S.units === 'in' ? fmtInch(v) : String(round(v));
}

function drawRulers() {
  var rh = $('#rulH'), rv = $('#rulV');
  if (isPhone() || !rh.width) return;
  var unit = S.units, perUnit = zoom() * UNIT[unit];
  var st = rulerStep(unit, perUnit);
  var o = S.origin, vb = paper.view.bounds;
  var cH = rh.getContext('2d'), cV = rv.getContext('2d');
  [cH, cV].forEach(function (c, i) {
    var cv = i ? rv : rh;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, cv.clientWidth, cv.clientHeight);
    c.font = RULER_FONT;
    c.fillStyle = '#1d2129';
    c.strokeStyle = '#4b5264';
    c.lineWidth = 1 / dpr;            // one device pixel
    c.textBaseline = 'alphabetic';
  });
  var m = st.m, r = st.r;
  var endL = rh.clientWidth, endV = rv.clientHeight;
  var v0 = toU(vb.left - o.x) - m, v1 = toU(vb.right - o.x) + m;
  var w0 = toU(vb.top - o.y) - m, w1 = toU(vb.bottom - o.y) + m;   // the vertical ruler covers the view's height
  var last, idx, val, cls, x, y, lbl;
  // Horizontal ruler: ticks rise from the bottom edge, labels sit to the right of major ticks.
  cH.beginPath();
  last = -1e9;
  for (idx = Math.floor(v0 / m); idx * m <= v1; idx++) {
    val = vround(idx * m);
    x = pixelLine(toView(P(o.x + fromU(val), 0)).x);
    if (x < 0 || x > endL) continue;
    cls = tickClass(idx, r);
    cH.moveTo(x, RUL); cH.lineTo(x, RUL - TICK_LEN[['major', 'medium', 'minor'][cls]]);
    if (cls === 0) {
      lbl = rulerLabel(val, unit, st.L);
      var tw = cH.measureText(lbl).width;
      if (x + 3 >= last + 4) { cH.fillText(lbl, x + 3, 9); last = x + 3 + tw; }
    }
  }
  cH.stroke();
  // Vertical ruler: ticks reach in from the right edge, labels are rotated and read upwards.
  cV.beginPath();
  last = -1e9;   // bottom edge of the previous label; labels are drawn downwards
  for (idx = Math.floor(w0 / m); idx * m <= w1; idx++) {
    val = vround(idx * m);
    y = pixelLine(toView(P(0, o.y + fromU(val))).y);
    if (y < 0 || y > endV) continue;
    cls = tickClass(idx, r);
    cV.moveTo(RUL, y); cV.lineTo(RUL - TICK_LEN[['major', 'medium', 'minor'][cls]], y);
    if (cls === 0) {
      lbl = rulerLabel(val, unit, st.L);
      var lw = cV.measureText(lbl).width;
      if (y - 3 - lw >= last + 2) {
        cV.save(); cV.translate(9, y - 3); cV.rotate(-Math.PI / 2); cV.fillText(lbl, 0, 0); cV.restore();
        last = y - 3;
      }
    }
  }
  cV.stroke();
}
// Live cursor position on both rulers: a thin red mark, shown while the pointer is over the stage.
function placeRulerMarks() {
  var mh = $('#rulMarkH'), mv = $('#rulMarkV'), p = S.pointerVP;
  var on = !!p && !isPhone() && S.showRulers;
  mh.hidden = mv.hidden = !on;
  if (!on) return;
  // The marks are positioned in the same box as the rulers (#body), so their offset is taken from it.
  var rc = $('#stage').getBoundingClientRect(), bx = $('#body').getBoundingClientRect();
  mh.style.left = (rc.left + p.x - bx.left) + 'px';
  mv.style.top = (rc.top + p.y - bx.top) + 'px';
}
function requestOverlay() {
  if (window.devicePixelRatio !== dpr) syncDpr();   // any redraw also catches a ratio change
  if (ovPending) return;
  ovPending = true;
  requestAnimationFrame(function () { ovPending = false; drawOverlay(); });
}
function selHandles(a, b) {
  var cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
  return [[a.x, a.y], [cx, a.y], [b.x, a.y], [b.x, cy], [b.x, b.y], [cx, b.y], [a.x, b.y], [a.x, cy], [cx, a.y - ROT_OFFSET]];
}
function handleAt(vp) {
  if (!S.selection.length || S.tool !== 'select') return -1;
  var B = selBounds(S.selection);
  var a = toView(B.topLeft), b = toView(B.bottomRight);
  var hs = selHandles(a, b);
  for (var i = 0; i < hs.length; i++) {
    if (Math.abs(hs[i][0] - vp.x) <= hitPad(6) && Math.abs(hs[i][1] - vp.y) <= hitPad(6)) return i;
  }
  return -1;
}
function drawOverlay() {
  if (!ovCtx) return;
  var ctx = ovCtx;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, ov.width / dpr, ov.height / dpr);
  if (S.showGrid) drawGrid(ctx);
  if (S.tool === 'node' && S.node.path && inserted(S.node.path)) {
    drawNodes(ctx, S.node.path);
  } else if (S.selection.length) {
    drawSelection(ctx);
  }
  if (S.marquee) {
    var a = toView(S.marquee.topLeft), b = toView(S.marquee.bottomRight);
    ctx.setLineDash([4, 3]);
    ctx.strokeStyle = '#4d8bff';
    ctx.fillStyle = 'rgba(77,139,255,0.08)';
    ctx.fillRect(a.x, a.y, b.x - a.x, b.y - a.y);
    ctx.strokeRect(a.x + .5, a.y + .5, b.x - a.x, b.y - a.y);
    ctx.setLineDash([]);
  }
  drawRulers();
  placeRulerMarks();
  updateScrollbars();
  drawGuides(ctx);
}
/* ---------- guides ----------
 * Guides are not objects: they live in S.guides, never in the Paper project, so export, selection, bounds
 * and the layers list cannot see them. Drawn on the overlay as 1 CSS px dashed lines that span the stage.
 */
var GUIDE_BLUE = '#2f80ff', GUIDE_RED = '#ff2d2d';
// Every guide to draw, including the one being dragged (at its live position) or created.
function guideItems() {
  var out = [], d = S.gdrag;
  ['h', 'v'].forEach(function (dir) {
    S.guides[dir].forEach(function (pos, idx) {
      if (d && !d.isNew && d.dir === dir && d.idx === idx) pos = d.pos;
      out.push({ dir: dir, idx: idx, pos: pos });
    });
  });
  if (d && d.isNew) out.push({ dir: d.dir, idx: -1, pos: d.pos });
  return out;
}
function drawGuides(ctx) {
  if (!S.showGuides) return;
  var items = guideItems();
  if (!items.length) return;
  var wd = Math.max(1, Math.round(dpr)), w = ov.width / dpr, h = ov.height / dpr;
  ctx.lineWidth = wd / dpr;
  ctx.setLineDash([6, 4]);
  items.forEach(function (g) {
    var sel = (S.guideSel && S.guideSel.dir === g.dir && S.guideSel.idx === g.idx) || (S.gdrag && S.gdrag.isNew && g.idx < 0);
    ctx.strokeStyle = sel ? GUIDE_RED : GUIDE_BLUE;
    ctx.beginPath();
    if (g.dir === 'h') {
      var y = wideLine(toView(P(0, g.pos)).y, wd);
      ctx.moveTo(0, y); ctx.lineTo(w, y);
    } else {
      var x = wideLine(toView(P(g.pos, 0)).x, wd);
      ctx.moveTo(x, 0); ctx.lineTo(x, h);
    }
    ctx.stroke();
  });
  ctx.setLineDash([]);
}
function drawGrid(ctx) {
  var g = S.gridSize, z = zoom();
  if (g * z < 6) return;
  var vb = paper.view.bounds;
  ctx.strokeStyle = 'rgba(140,160,190,0.22)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  var x, y, v;
  for (x = Math.floor(vb.left / g) * g; x <= vb.right; x += g) {
    v = Math.round(toView(P(x, 0)).x) + .5;
    ctx.moveTo(v, 0); ctx.lineTo(v, ov.height / dpr);
  }
  for (y = Math.floor(vb.top / g) * g; y <= vb.bottom; y += g) {
    v = Math.round(toView(P(0, y)).y) + .5;
    ctx.moveTo(0, v); ctx.lineTo(ov.width / dpr, v);
  }
  ctx.stroke();
}
function drawSelection(ctx) {
  var B = selBounds(S.selection);
  var a = toView(B.topLeft), b = toView(B.bottomRight);
  ctx.strokeStyle = '#2d8cff';
  ctx.lineWidth = 1;
  ctx.strokeRect(Math.round(a.x) + .5, Math.round(a.y) + .5, Math.round(b.x - a.x), Math.round(b.y - a.y));
  if (S.tool !== 'select') return;
  var hs = selHandles(a, b);
  ctx.beginPath();
  ctx.moveTo(hs[1][0], hs[1][1]);
  ctx.lineTo(hs[8][0], hs[8][1]);
  ctx.stroke();
  hs.forEach(function (h, i) {
    ctx.beginPath();
    if (i === 8) {
      ctx.fillStyle = '#ffffff';
      ctx.arc(h[0], h[1], 5, 0, Math.PI * 2);
    } else {
      ctx.fillStyle = '#ffffff';
      ctx.rect(Math.round(h[0]) - 4 + .5, Math.round(h[1]) - 4 + .5, 8, 8);
    }
    ctx.fill();
    ctx.stroke();
  });
}
function drawNodes(ctx, path) {
  var segs = path.segments;
  var sel = S.node.seg;
  ctx.lineWidth = 1;
  if (sel >= 0 && segs[sel]) {
    var s = segs[sel], base = toView(s.point);
    [['in', s.handleIn], ['out', s.handleOut]].forEach(function (pair) {
      if (pair[1].isZero()) return;
      var hp = toView(s.point.add(pair[1]));
      ctx.strokeStyle = '#8f97a8';
      ctx.beginPath(); ctx.moveTo(base.x, base.y); ctx.lineTo(hp.x, hp.y); ctx.stroke();
      ctx.fillStyle = '#ffffff'; ctx.strokeStyle = '#2d8cff';
      ctx.beginPath(); ctx.arc(hp.x, hp.y, 4, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    });
  }
  segs.forEach(function (s, i) {
    var v = toView(s.point);
    ctx.fillStyle = i === sel ? '#2d8cff' : '#ffffff';
    ctx.strokeStyle = '#2d8cff';
    ctx.beginPath();
    ctx.rect(Math.round(v.x) - 4 + .5, Math.round(v.y) - 4 + .5, 8, 8);
    ctx.fill(); ctx.stroke();
  });
}
function nodeHit(path, vp) {
  var segs = path.segments, i, v, best = -1, bd = 1e9;
  for (i = 0; i < segs.length; i++) {
    v = toView(segs[i].point);
    var d = Math.hypot(v.x - vp.x, v.y - vp.y);
    if (d < hitPad(7) && d < bd) { bd = d; best = i; }
  }
  if (best >= 0) return { type: 'anchor', i: best };
  if (S.node.seg >= 0 && segs[S.node.seg]) {
    var s = segs[S.node.seg];
    if (!s.handleIn.isZero()) {
      v = toView(s.point.add(s.handleIn));
      if (Math.hypot(v.x - vp.x, v.y - vp.y) < hitPad(6)) return { type: 'in', i: S.node.seg };
    }
    if (!s.handleOut.isZero()) {
      v = toView(s.point.add(s.handleOut));
      if (Math.hypot(v.x - vp.x, v.y - vp.y) < hitPad(6)) return { type: 'out', i: S.node.seg };
    }
  }
  return null;
}

/* ---------- snapping ---------- */
function gridTargets(v) {
  var g = S.gridSize, r = Math.round(v / g) * g;
  return [r];
}
function pageTargets() {
  return [0, S.pageW / 2, S.pageW];
}
function pageYTargets() {
  return [0, S.pageH / 2, S.pageH];
}
// Guides snap only while they are shown, so nothing snaps to a line the user cannot see.
function guidesSnap() { return S.snapGuides && S.showGuides; }
function snapOn() { return S.snapGrid || S.snapPage || guidesSnap(); }
// Nearest value among the candidates for one coordinate (within 6 screen px), as the delta to add.
function nearestDelta(vals, axis) {
  var best = null, bd = 6 / zoom();
  vals.forEach(function (v) {
    var cands = [];
    if (S.snapGrid) cands = cands.concat(gridTargets(v));
    if (S.snapPage) cands = cands.concat(axis === 'x' ? pageTargets() : pageYTargets());
    if (guidesSnap()) cands = cands.concat(S.guides[axis === 'x' ? 'v' : 'h']);
    cands.forEach(function (c) {
      var d = Math.abs(c - v);
      if (d < bd) { bd = d; best = c - v; }
    });
  });
  return best;
}
// One coordinate pulled onto the nearest guide within 6 screen px (resize: the edge being moved).
function guideSnap(v, dir) {
  if (!guidesSnap()) return v;
  var best = v, bd = 6 / zoom();
  S.guides[dir].forEach(function (g) {
    var d = Math.abs(g - v);
    if (d < bd) { bd = d; best = g; }
  });
  return best;
}
function snapPoint(p) {
  if (!snapOn()) return p;
  var x = p.x, y = p.y, t;
  if ((t = nearestDelta([x], 'x')) !== null) x += t;
  if ((t = nearestDelta([y], 'y')) !== null) y += t;
  return P(x, y);
}
function snapDelta(b, d) {
  if (!snapOn()) return d;
  var nb = R(b.x + d.x, b.y + d.y, b.width, b.height);
  var dx = nearestDelta([nb.left, nb.center.x, nb.right], 'x');
  var dy = nearestDelta([nb.top, nb.center.y, nb.bottom], 'y');
  return P(d.x + (dx || 0), d.y + (dy || 0));
}

/* ---------- styles ---------- */
function copyStyle(from, to) {
  if (!from || !to) return;
  ['fillColor', 'strokeColor', 'strokeWidth', 'strokeCap', 'strokeJoin', 'dashArray', 'opacity'].forEach(function (k) {
    try { to[k] = from[k] ? (from[k].clone ? from[k].clone() : from[k]) : from[k]; } catch (e) { /* ignore */ }
  });
}
function applyDefaults(item, kind) {
  if (kind === 'line' || kind === 'pen' || kind === 'free') item.fillColor = null;
  else item.fillColor = S.defFill;
  item.strokeColor = S.defStroke;
  item.strokeWidth = S.defStrokeWidth;
}
function firstFill(item) {
  if (item.fillColor) return item.fillColor;
  if (item.children) {
    for (var k = 0; k < item.children.length; k++) {
      var f = firstFill(item.children[k]);
      if (f) return f;
    }
  }
  return null;
}
function forSel(fn) {
  S.selection.forEach(function (i) { if (inserted(i)) fn(i); });
}

/* ---------- shapes ---------- */
function buildShape(kind, a, b, mods) {
  var alt = !!mods.alt, shift = !!mods.shift;
  var dx = b.x - a.x, dy = b.y - a.y, it = null;
  if (kind === 'rect' || kind === 'ellipse') {
    if (shift) {
      var m = Math.max(Math.abs(dx), Math.abs(dy));
      dx = (dx < 0 ? -1 : 1) * m; dy = (dy < 0 ? -1 : 1) * m;
    }
    if (kind === 'rect') {
      var rect = alt ? R(a.x - Math.abs(dx), a.y - Math.abs(dy), 2 * Math.abs(dx), 2 * Math.abs(dy))
        : R(Math.min(a.x, a.x + dx), Math.min(a.y, a.y + dy), Math.abs(dx), Math.abs(dy));
      it = new paper.Path.Rectangle(rect, 0);
      it.data = { kind: 'rect', radius: 0 };
    } else {
      var rx = alt ? Math.abs(dx) : Math.abs(dx) / 2, ry = alt ? Math.abs(dy) : Math.abs(dy) / 2;
      var c = alt ? a : P(a.x + dx / 2, a.y + dy / 2);
      it = new paper.Path.Ellipse({ center: c, radius: [rx, ry] });
      it.data = { kind: 'ellipse' };
    }
  } else if (kind === 'polygon' || kind === 'star') {
    var r = Math.hypot(dx, dy);
    var ang = Math.atan2(dy, dx) * 180 / Math.PI + 90;
    if (kind === 'polygon') {
      it = new paper.Path.RegularPolygon({ center: a, sides: S.defSides, radius: r });
      it.data = { kind: 'polygon', sides: S.defSides };
    } else {
      it = new paper.Path.Star({ center: a, points: S.defSides, radius1: r, radius2: r * 0.5 });
      it.data = { kind: 'star', sides: S.defSides };
    }
    if (r > 0) it.rotate(ang, a);
  } else if (kind === 'line') {
    var from = a, to = b;
    if (shift) {
      var len = Math.hypot(dx, dy);
      var sa = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4);
      to = P(a.x + Math.cos(sa) * len, a.y + Math.sin(sa) * len);
    }
    if (alt) from = P(2 * a.x - to.x, 2 * a.y - to.y);
    it = new paper.Path.Line({ from: from, to: to });
    it.data = { kind: 'line' };
  }
  if (it) applyDefaults(it, kind);
  return it;
}
function rebuildShape(item, patch) {
  var d = Object.assign({}, item.data || {}, patch);
  var bb = item.bounds, c = bb.center, rad = Math.max(bb.width, bb.height) / 2;
  var ni = null;
  if (d.kind === 'rect') ni = new paper.Path.Rectangle(bb, d.radius || 0);
  else if (d.kind === 'polygon') ni = new paper.Path.RegularPolygon({ center: c, sides: d.sides, radius: rad });
  else if (d.kind === 'star') ni = new paper.Path.Star({ center: c, points: d.sides, radius1: rad, radius2: rad * 0.5 });
  if (!ni) return item;
  copyStyle(item, ni);
  ni.data = d;
  ni.insertAbove(item);
  item.remove();
  return ni;
}

/* ---------- gestures ---------- */
function onDown(e) {
  if (e.event && e.event.button > 0) return;
  if (S.textEdit) commitText();
  if (S.spaceDown && S.tool !== 'text') { G = panGesture(); return; }
  var fn = TOOLS[S.tool];
  G = fn ? fn(e) : null;
  if (!G) requestOverlay();
}
function onDrag(e) {
  if (G && G.drag) G.drag(e);
}
function onUp(e) {
  var g = G;
  G = null;
  if (g && g.up) g.up(e);
  refreshAll();
}
function onMove(e) {
  $('#cursor').textContent = 'X: ' + round(e.point.x) + '  Y: ' + round(e.point.y) + ' px';
  if (S.pen && S.pen.path) requestOverlay();
  hoverGuide(e);
}
function hoverGuide(e) {
  var st = $('#stage'), vp = toView(e.point), hit = null;
  if (S.tool === 'select' && !S.gdrag && handleAt(vp) < 0 && !pick(e)) hit = guideAt(vp);
  if (hit) st.setAttribute('data-guide', hit.dir);
  else st.removeAttribute('data-guide');
}

function panGesture() {
  return {
    drag: function (e) { paper.view.center = paper.view.center.subtract(e.delta); updatePage(); },
    up: function () {}
  };
}

function pick(e) { return hitTopLevel(e.point); }

var TOOLS = {};

TOOLS.select = function (e) {
  var vp = toView(e.point);
  var h = handleAt(vp);
  var before = snapshot();
  if (h >= 0) {
    return h === 8 ? rotateGesture(before) : resizeGesture(h, before);
  }
  var item = pick(e);
  if (item) {
    S.guideSel = null;
    if (isDouble(item)) {
      if (item._class === 'PointText') { beginTextEdit(item, null); return null; }
      if (isPath(item)) { setTool('node'); setSelection([item]); return null; }
    }
    if (e.modifiers.shift) {
      if (S.selection.indexOf(item) >= 0) S.selection = S.selection.filter(function (i) { return i !== item; });
      else S.selection = S.selection.concat([item]);
      refreshAll();
      return null;
    }
    if (S.selection.indexOf(item) < 0) setSelectionRaw([item]);
    refreshAll();
    return moveGesture(e.point, before);
  }
  var g = guideAt(vp);
  if (g) return guideGesture(g, e);
  if (!e.modifiers.shift) setSelectionRaw([]);
  S.guideSel = null;
  refreshAll();
  return marqueeGesture(e.point);
};

/* ---------- guide interaction ---------- */
// The guide under a stage point (within 4 px of its line), or null. Locked guides cannot be picked.
function guideAt(vp) {
  if (!S.showGuides || S.lockGuides) return null;
  var best = null, bd = hitPad(4);
  ['h', 'v'].forEach(function (dir) {
    S.guides[dir].forEach(function (pos, idx) {
      var d = dir === 'h' ? Math.abs(toView(P(0, pos)).y - vp.y) : Math.abs(toView(P(pos, 0)).x - vp.x);
      if (d <= bd) { bd = d; best = { dir: dir, idx: idx }; }
    });
  });
  return best;
}
// The position of a guide along its axis for a project point.
function guidePosAt(dir, pt) { return dir === 'h' ? pt.y : pt.x; }
// Dropping a guide back on its ruler (the strip outside the stage) deletes it.
function overRuler(dir, vp) { return dir === 'h' ? vp.y < 0 : vp.x < 0; }

// A press on an existing guide: a click selects it, a drag moves it, a double click opens the position dialog.
function guideGesture(hit, e) {
  var dbl = isDouble('guide:' + hit.dir + ':' + hit.idx);
  S.guideSel = { dir: hit.dir, idx: hit.idx };
  if (dbl) { openGuideDialog(hit.dir, hit.idx); return null; }
  var before = snapshot();
  var dir = hit.dir, idx = hit.idx;
  var grab = S.guides[dir][idx] - guidePosAt(dir, e.point);   // keep the grab point, so the guide does not jump
  S.gdrag = { dir: dir, idx: idx, pos: S.guides[dir][idx], over: false, isNew: false };
  refreshAll();
  return {
    drag: function (ev) {
      var vp = toView(ev.point);
      S.gdrag.pos = guidePosAt(dir, ev.point) + grab;
      S.gdrag.over = overRuler(dir, vp);
      showGuideTip(dir, S.gdrag.pos, vp, S.gdrag.over);
      requestOverlay();
    },
    up: function () { guideCommit(dir, idx, S.gdrag ? S.gdrag.pos : null, S.gdrag ? S.gdrag.over : false, before); }
  };
}
// Ends a guide gesture. idx -1 creates a guide, anything else moves or deletes that guide.
function guideCommit(dir, idx, pos, over, before) {
  var list = S.guides[dir];
  if (idx < 0) { if (!over && pos !== null) list.push(pos); }
  else if (over) { list.splice(idx, 1); S.guideSel = null; }
  else if (pos !== null) list[idx] = pos;
  S.gdrag = null;
  hideGuideTip();
  commitGesture(before);
  refreshAll();
}
function guideTipValue(dir, pos) {
  var o = S.origin[dir === 'h' ? 'y' : 'x'];
  return (dir === 'h' ? 'Y ' : 'X ') + unitText(toU(pos - o)) + ' ' + S.units;
}
function showGuideTip(dir, pos, vp, over) {
  var tip = $('#guideTip'), rc = $('#stage').getBoundingClientRect();
  tip.textContent = guideTipValue(dir, pos) + (over ? '  (release on ruler to delete)' : '');
  tip.style.left = (rc.left + vp.x + 16) + 'px';
  tip.style.top = (rc.top + vp.y + 16) + 'px';
  tip.hidden = false;
}
function hideGuideTip() { $('#guideTip').hidden = true; }

function deleteGuideSel() {
  var g = S.guideSel, list = g ? S.guides[g.dir] : null;
  S.guideSel = null;
  if (!list || S.lockGuides || g.idx >= list.length) { refreshAll(); return; }
  mutate(function () { list.splice(g.idx, 1); });
}
function clearGuides() {
  mutate(function () { S.guides = { h: [], v: [] }; S.guideSel = null; });
}

// Exact position: the value is taken from the ruler origin, in the current unit, as the rulers show it.
function openGuideDialog(dir, idx) {
  if (S.lockGuides) return;
  S.gdEdit = { dir: dir, idx: idx };
  var o = S.origin[dir === 'h' ? 'y' : 'x'];
  $('#gdTitle').textContent = dir === 'h' ? 'Horizontal guide' : 'Vertical guide';
  $('#gdLabel').textContent = (dir === 'h' ? 'Y' : 'X') + ' position (' + S.units + ', from ruler origin)';
  $('#gdPos').value = String(round(toU(S.guides[dir][idx] - o)));
  $('#gdDlg').hidden = false;
  $('#gdPos').focus();
  $('#gdPos').select();
}
function closeGuideDialog() {
  $('#gdDlg').hidden = true;
  S.gdEdit = null;
  // Leave no focus in the hidden field, or it would swallow Ctrl+Z and the other shortcuts.
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
}
function applyGuideDialog() {
  var e = S.gdEdit, v = parseNum($('#gdPos').value);
  closeGuideDialog();
  if (!e || v === null) return;
  var o = S.origin[e.dir === 'h' ? 'y' : 'x'];
  mutate(function () { S.guides[e.dir][e.idx] = fromU(v) + o; });
}
function wireGuideDialog() {
  $('#gdOk').addEventListener('click', applyGuideDialog);
  $('#gdCancel').addEventListener('click', closeGuideDialog);
  $('#gdDlg').addEventListener('click', function (ev) { if (ev.target === this) closeGuideDialog(); });
  $('#gdPos').addEventListener('keydown', function (ev) {
    ev.stopPropagation();
    if (ev.key === 'Enter') { ev.preventDefault(); applyGuideDialog(); }
    else if (ev.key === 'Escape') { ev.preventDefault(); closeGuideDialog(); }
  });
}

// Rulers: drag from the top ruler for a horizontal guide, from the left ruler for a vertical one,
// and drag the corner box to move the origin (double click resets it).
function wireRulers() {
  $('#rulH').addEventListener('pointerdown', function (ev) { rulerGuideDrag('h', ev); });
  $('#rulV').addEventListener('pointerdown', function (ev) { rulerGuideDrag('v', ev); });
  $('#rulCorner').addEventListener('pointerdown', cornerOriginDrag);
  $('#rulCorner').addEventListener('dblclick', function () {
    mutate(function () { S.origin = { x: 0, y: 0 }; });
  });
}
// Stage pointer position feeds the live cursor marks on both rulers.
function wireStagePointer() {
  var st = $('#stage');
  st.addEventListener('pointermove', function (ev) { S.pointerVP = stageVP(ev.clientX, ev.clientY); requestOverlay(); });
  st.addEventListener('pointerleave', function () { S.pointerVP = null; requestOverlay(); });
}

// A press on a ruler starts a new guide that follows the pointer until release.
function rulerGuideDrag(dir, ev) {
  if (ev.button || isPhone()) return;
  ev.preventDefault();
  var before = snapshot();
  var g = { dir: dir, idx: -1, pos: 0, over: true, isNew: true };
  function track(e) {
    var vp = stageVP(e.clientX, e.clientY);
    g.over = overRuler(dir, vp);
    g.pos = guidePosAt(dir, paper.view.viewToProject(vp));
    S.gdrag = g;
    showGuideTip(dir, g.pos, vp, g.over);
    requestOverlay();
  }
  function stop(e, cancelled) {
    window.removeEventListener('pointermove', track);
    window.removeEventListener('pointerup', stop);
    window.removeEventListener('pointercancel', stop);
    if (cancelled) g.over = true;
    guideCommit(dir, -1, g.pos, g.over, before);
  }
  track(ev);
  window.addEventListener('pointermove', track);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', function (e) { stop(e, true); });
}
// The corner box moves the ruler origin; a double click puts it back on the page's top-left corner.
function cornerOriginDrag(ev) {
  if (ev.button || isPhone()) return;
  ev.preventDefault();
  var before = snapshot();
  function track(e) {
    var pt = paper.view.viewToProject(stageVP(e.clientX, e.clientY));
    S.origin = { x: pt.x, y: pt.y };
    requestOverlay();
  }
  function stop() {
    window.removeEventListener('pointermove', track);
    window.removeEventListener('pointerup', stop);
    window.removeEventListener('pointercancel', stop);
    commitGesture(before);
    refreshAll();
  }
  window.addEventListener('pointermove', track);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', stop);
}

function moveGesture(origin, before) {
  var sel = S.selection.slice();
  var start = selBounds(sel);
  var applied = P(0, 0);
  return {
    drag: function (e) {
      var raw = e.point.subtract(origin);
      var fin = snapDelta(start, raw);
      var d = fin.subtract(applied);
      if (d.x || d.y) {
        sel.forEach(function (i) { if (inserted(i)) i.translate(d); });
        applied = fin;
      }
      requestOverlay();
    },
    up: function () { commitGesture(before); }
  };
}

function marqueeGesture(start) {
  var cur = start;
  S.marquee = R(start.x, start.y, 0, 0);
  requestOverlay();
  return {
    drag: function (e) {
      cur = e.point;
      S.marquee = R(Math.min(start.x, cur.x), Math.min(start.y, cur.y), Math.abs(cur.x - start.x), Math.abs(cur.y - start.y));
      requestOverlay();
    },
    up: function (e) {
      var mr = S.marquee;
      S.marquee = null;
      var hits = [];
      layers().forEach(function (l) {
        if (!l.visible || (l.data && l.data.locked)) return;
        l.children.forEach(function (c) {
          if (c.visible && mr && mr.width + mr.height > 0 && mr.intersects(c.bounds)) hits.push(c);
        });
      });
      if (e && e.modifiers && e.modifiers.shift) {
        hits = S.selection.concat(hits.filter(function (h) { return S.selection.indexOf(h) < 0; }));
      }
      setSelectionRaw(hits);
    }
  };
}

function resizeGesture(h, before) {
  var sel = S.selection.slice();
  var B0 = selBounds(sel), cen = B0.center;
  var hl = (h === 0 || h === 6 || h === 7), hr = (h === 2 || h === 3 || h === 4);
  var ht = (h === 0 || h === 1 || h === 2), hb = (h === 4 || h === 5 || h === 6);
  var corner = (h === 0 || h === 2 || h === 4 || h === 6);
  var ratio = B0.height > 0 ? B0.width / B0.height : 1;
  return {
    drag: function (e) {
      var p = P(hl || hr ? guideSnap(e.point.x, 'v') : e.point.x, ht || hb ? guideSnap(e.point.y, 'h') : e.point.y);
      var l = B0.left, r = B0.right, t = B0.top, b = B0.bottom;
      if (e.modifiers.alt) {
        if (hl || hr) { var hw = Math.max(0.5, Math.abs(p.x - cen.x)); l = cen.x - hw; r = cen.x + hw; }
        if (ht || hb) { var hh = Math.max(0.5, Math.abs(p.y - cen.y)); t = cen.y - hh; b = cen.y + hh; }
      } else {
        if (hl) l = p.x;
        if (hr) r = p.x;
        if (ht) t = p.y;
        if (hb) b = p.y;
        if (e.modifiers.shift && corner && B0.height > 0) {
          var w = Math.abs(r - l), hgt = Math.abs(b - t);
          var s = Math.max(w / B0.width, hgt / B0.height);
          var nw = B0.width * s, nh = B0.height * s;
          if (hl) l = B0.right - nw; else r = B0.left + nw;
          if (ht) t = B0.bottom - nh; else b = B0.top + nh;
        }
        if (r - l < 1) { if (hl) l = r - 1; else r = l + 1; }
        if (b - t < 1) { if (ht) t = b - 1; else b = t + 1; }
      }
      var target = R(l, t, Math.max(1, r - l), Math.max(1, b - t));
      var cur = selBounds(sel);
      var sx = cur.width > 0.0001 ? target.width / cur.width : 1;
      var sy = cur.height > 0.0001 ? target.height / cur.height : 1;
      var pivot;
      if (e.modifiers.alt) pivot = cur.center;
      else {
        var px = hl ? cur.right : (hr ? cur.left : cur.center.x);
        var py = ht ? cur.bottom : (hb ? cur.top : cur.center.y);
        pivot = P(px, py);
      }
      if (!hl && !hr) sx = 1;
      if (!ht && !hb) sy = 1;
      if (Math.abs(sx - 1) > 1e-9 || Math.abs(sy - 1) > 1e-9) {
        sel.forEach(function (i) { if (inserted(i)) i.scale(sx, sy, pivot); });
      }
      requestOverlay();
    },
    up: function () { commitGesture(before); }
  };
}

function rotateGesture(before) {
  var sel = S.selection.slice();
  var cen = selBounds(sel).center;
  var last = null;
  return {
    drag: function (e) {
      var a = Math.atan2(e.point.y - cen.y, e.point.x - cen.x);
      if (last === null) { last = a; return; }
      var d = (a - last) * 180 / Math.PI;
      if (d > 180) d -= 360;
      if (d < -180) d += 360;
      last = a;
      sel.forEach(function (i) { if (inserted(i)) i.rotate(d, cen); });
      requestOverlay();
    },
    up: function () { commitGesture(before); }
  };
}

TOOLS.hand = function () { return panGesture(); };

TOOLS.zoom = function (e) {
  var start = e.point, startV = toView(start), alt = e.modifiers.alt;
  var moved = false, rect = null;
  return {
    drag: function (ev) {
      moved = true;
      rect = R(Math.min(start.x, ev.point.x), Math.min(start.y, ev.point.y), Math.abs(ev.point.x - start.x), Math.abs(ev.point.y - start.y));
      S.marquee = rect;
      requestOverlay();
    },
    up: function () {
      S.marquee = null;
      if (moved && rect && rect.width > 4 && rect.height > 4) {
        var s = paper.view.viewSize;
        paper.view.zoom = clampZoom(Math.min(s.width / rect.width, s.height / rect.height) * 0.95);
        paper.view.center = rect.center;
        updatePage();
      } else {
        zoomAt(startV, alt ? 0.5 : 2);
      }
    }
  };
};

TOOLS.pick = function (e) {
  var item = pick(e);
  if (!item) { setHint('Pipet: tidak ada objek di titik itu'); return null; }
  var f = firstFill(item);
  if (!f) { setHint('Objek tidak punya isi'); return null; }
  var hex = f.toCSS(true);
  if (S.selection.length) mutate(function () { forSel(function (i) { i.fillColor = hex; }); });
  else S.defFill = hex;
  setHint('Warna diambil: ' + hex);
  return null;
};

TOOLS.text = function (e) {
  beginTextEdit(null, snapPoint(e.point));
  return null;
};

TOOLS.free = function (e) {
  var before = snapshot();
  var path = new paper.Path();
  applyDefaults(path, 'free');
  path.add(e.point);
  var last = e.point;
  return {
    drag: function (ev) {
      if (ev.point.getDistance(last) > 1.5 / zoom()) { path.add(ev.point); last = ev.point; }
      requestOverlay();
    },
    up: function () {
      if (path.segments.length < 2) { path.remove(); return; }
      path.simplify(2.5 / zoom());
      commitGesture(before);
      setSelectionRaw([path]);
    }
  };
};

function penGesture(path, pt) {
  return {
    drag: function (e) {
      var seg = path.lastSegment;
      if (!seg) return;
      var d = e.point.subtract(pt);
      seg.handleOut = d;
      seg.handleIn = d.multiply(-1);
      requestOverlay();
    },
    up: function () {}
  };
}

TOOLS.pen = function (e) {
  var pt = snapPoint(e.point);
  if (!S.pen) {
    var before = snapshot();
    var path = new paper.Path();
    path.strokeColor = S.defStroke;
    path.strokeWidth = S.defStrokeWidth;
    path.fillColor = null;
    path.data = { kind: 'pen' };
    path.add(pt);
    S.pen = { path: path, before: before };
    return penGesture(path, pt);
  }
  var p = S.pen.path;
  if (p.segments.length >= 2 && pt.getDistance(p.firstSegment.point) < 8 / zoom()) {
    p.closed = true;
    finishPen();
    return null;
  }
  p.add(pt);
  return penGesture(p, pt);
};

function finishPen() {
  var pen = S.pen;
  if (!pen) return;
  S.pen = null;
  var p = pen.path;
  if (!inserted(p)) return;
  if (p.segments.length < 2) { p.remove(); }
  else {
    commitGesture(pen.before);
    setSelectionRaw([p]);
  }
  refreshAll();
}

function shapeGesture(kind, before, start) {
  var item = null;
  return {
    drag: function (e) {
      var cur = snapPoint(e.point);
      if (item) item.remove();
      item = buildShape(kind, start, cur, e.modifiers);
      requestOverlay();
    },
    up: function () {
      if (!item) return;
      if (item.bounds.width < 1 && item.bounds.height < 1) { item.remove(); return; }
      commitGesture(before);
      setSelectionRaw([item]);
    }
  };
}
['rect', 'ellipse', 'polygon', 'star', 'line'].forEach(function (k) {
  TOOLS[k === 'ellipse' ? 'ellipse' : k] = function (e) {
    var start = snapPoint(e.point);
    return shapeGesture(k, snapshot(), start);
  };
});

TOOLS.node = function (e) {
  var vp = toView(e.point);
  var path = S.node.path && inserted(S.node.path) ? S.node.path : null;
  if (path) {
    var hit = nodeHit(path, vp);
    if (hit) {
      S.node.seg = hit.i;
      var before = snapshot();
      if (hit.type === 'anchor') {
        return {
          drag: function (ev) { path.segments[hit.i].point = ev.point; requestOverlay(); },
          up: function () { commitGesture(before); }
        };
      }
      return {
        drag: function (ev) {
          var s = path.segments[hit.i];
          if (hit.type === 'out') s.handleOut = ev.point.subtract(s.point);
          else s.handleIn = ev.point.subtract(s.point);
          requestOverlay();
        },
        up: function () { commitGesture(before); }
      };
    }
    if (path.curves && path.curves.length) {
      var loc = path.getNearestLocation(e.point);
      var dbl = isDouble(path);
      if (dbl && loc && loc.distance * zoom() < hitPad(6)) {
        var b2 = snapshot();
        var seg = path.divideAt(loc);
        if (seg) S.node.seg = seg.index;
        commitGesture(b2);
        refreshAll();
        return null;
      }
    }
  }
  var item = pick(e);
  if (item && isPath(item)) {
    if (item !== path) setSelectionRaw([item]);
    S.node = { path: item, seg: -1 };
  } else {
    S.node.seg = -1;
  }
  refreshAll();
  return null;
};

TOOLS.hand = function () { return panGesture(); };

/* ---------- text editing ---------- */
function beginTextEdit(item, pt) {
  if (S.textEdit) commitText();
  var ta = $('#textEdit');
  var point = item ? item.point.clone() : pt.clone();
  var fs = item ? item.fontSize : S.fontSize;
  var ff = item ? item.fontFamily : S.fontFamily;
  S.textEdit = { item: item, point: point, before: item ? snapshot() : snapshot() };
  ta.value = item ? item.content : '';
  // iOS zooms the page when a focused field is under 16px, so phones never go below that.
  ta.style.fontSize = Math.max(isPhone() ? 16 : 0, fs * zoom()) + 'px';
  ta.style.fontFamily = ff;
  ta.style.color = item && item.fillColor ? item.fillColor.toCSS(true) : S.textFill;
  var vp = toView(point);
  ta.style.left = Math.round(vp.x) + 'px';
  ta.style.top = Math.round(vp.y - fs * zoom() * 0.95) + 'px';
  ta.style.height = Math.round(fs * zoom() * 1.3) + 'px';
  ta.hidden = false;
  ta.focus();
  if (item) ta.select();
}
function commitText() {
  var t = S.textEdit;
  if (!t) return;
  S.textEdit = null;
  var ta = $('#textEdit');
  var val = ta.value;
  ta.hidden = true;
  if (t.item) {
    if (!inserted(t.item)) return;
    if (val.trim() === '') t.item.remove();
    else if (val !== t.item.content) t.item.content = val;
  } else {
    if (val.trim() === '') return;
    var txt = new paper.PointText({
      point: t.point, content: val, fontFamily: S.fontFamily, fontSize: S.fontSize, fillColor: S.textFill
    });
    txt.data = { kind: 'text' };
    setSelectionRaw([txt]);
  }
  commitGesture(t.before);
  afterChange();
}
function cancelText() {
  S.textEdit = null;
  $('#textEdit').hidden = true;
}

/* ---------- edit operations ---------- */
function deleteSel() {
  if (!S.selection.length) return;
  mutate(function () { forSel(function (i) { i.remove(); }); S.selection = []; });
  setSelectionRaw([]);
  refreshAll();
}
function copySel() {
  S.clip = S.selection.filter(inserted).map(function (i) { return i.clone({ insert: false }); });
  setHint('Disalin ' + S.clip.length + ' objek');
}
function pasteClip() {
  if (!S.clip.length) return;
  var made = [];
  mutate(function () {
    S.clip.forEach(function (c) { var n = c.clone({ insert: false }); n.addTo(activeLayer()); made.push(n); });
  });
  setSelectionRaw(made);
  refreshAll();
}
function duplicateSel() {
  if (!S.selection.length) return;
  var made = [];
  mutate(function () {
    forSel(function (i) {
      var n = i.clone({ insert: true });
      n.translate(P(S.dupX, S.dupY));
      made.push(n);
    });
  });
  setSelectionRaw(made);
  refreshAll();
}
function cutSel() { copySel(); deleteSel(); }
function selectAll() {
  var all = [];
  layers().forEach(function (l) {
    if (!l.visible || (l.data && l.data.locked)) return;
    l.children.forEach(function (c) { if (c.visible) all.push(c); });
  });
  setSelectionRaw(all);
  refreshAll();
}
function groupSel() {
  var items = sortedByZ(S.selection.filter(inserted));
  if (items.length < 2) return;
  mutate(function () {
    var g = new paper.Group();
    g.insertAbove(items[items.length - 1]);
    items.forEach(function (i) { g.addChild(i); });
    setSelectionRaw([g]);
  });
}
function ungroupSel() {
  var groups = S.selection.filter(function (i) { return inserted(i) && i._class === 'Group'; });
  if (!groups.length) return;
  var out = [];
  mutate(function () {
    groups.forEach(function (g) {
      var kids = g.children.slice();
      var ref = g;
      kids.forEach(function (c) { c.insertAbove(ref); ref = c; out.push(c); });
      g.remove();
    });
  });
  setSelectionRaw(out);
  refreshAll();
}
function combineSel() {
  var items = sortedByZ(S.selection.filter(isPath));
  if (items.length < 2) return msg('Pilih minimal dua path untuk digabung');
  mutate(function () {
    var cp = new paper.CompoundPath({ children: items.map(function (i) { return i.clone({ insert: false }); }) });
    copyStyle(items[0], cp);
    cp.insertAbove(items[items.length - 1]);
    items.forEach(function (i) { i.remove(); });
    setSelectionRaw([cp]);
  });
}
function msg(t) { setHint(t); }
function booleanSel(op) {
  var items = sortedByZ(S.selection.filter(isPath));
  if (items.length < 2) return msg('Pilih minimal dua path');
  var made = [];
  mutate(function () {
    if (op === 'trim') {
      var cutter = items[items.length - 1];
      items.slice(0, -1).forEach(function (t) {
        var r = t.subtract(cutter, { insert: false });
        if (r && !r.isEmpty()) { r.insertAbove(t); copyStyle(t, r); made.push(r); }
        t.remove();
      });
      cutter.remove();
    } else {
      var acc = items[0].clone({ insert: false });
      for (var k = 1; k < items.length; k++) {
        var other = items[k].clone({ insert: false });
        if (op === 'weld') acc = acc.unite(other, { insert: false });
        else if (op === 'intersect') acc = acc.intersect(other, { insert: false });
        else acc = acc.exclude(other, { insert: false });
      }
      if (!acc || acc.isEmpty()) {
        items.forEach(function (i) { i.remove(); });
      } else {
        acc.insertAbove(items[items.length - 1]);
        copyStyle(items[0], acc);
        made.push(acc);
        items.forEach(function (i) { i.remove(); });
      }
    }
  });
  setSelectionRaw(made);
  refreshAll();
}

function orderSel(op) {
  var items = sortedByZ(S.selection.filter(inserted));
  if (!items.length) return;
  mutate(function () {
    if (op === 'front') items.forEach(function (i) { i.bringToFront(); });
    else if (op === 'back') items.slice().reverse().forEach(function (i) { i.sendToBack(); });
    else if (op === 'forward') {
      items.slice().reverse().forEach(function (i) {
        var sib = i.parent.children, idx = i.index;
        var next = sib[idx + 1];
        if (next && items.indexOf(next) < 0) i.insertAbove(next);
      });
    } else if (op === 'backward') {
      items.forEach(function (i) {
        var idx = i.index;
        var prev = i.parent.children[idx - 1];
        if (prev && items.indexOf(prev) < 0) i.insertBelow(prev);
      });
    }
  });
}

function alignSel(dir) {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  var B = sel.length === 1 ? R(0, 0, S.pageW, S.pageH) : selBounds(sel);
  mutate(function () {
    sel.forEach(function (i) {
      var b = i.bounds, dx = 0, dy = 0;
      if (dir === 'left') dx = B.left - b.left;
      else if (dir === 'right') dx = B.right - b.right;
      else if (dir === 'centerH') dx = B.center.x - b.center.x;
      else if (dir === 'top') dy = B.top - b.top;
      else if (dir === 'bottom') dy = B.bottom - b.bottom;
      else if (dir === 'centerV') dy = B.center.y - b.center.y;
      if (dx || dy) i.translate(P(dx, dy));
    });
  });
}
function distributeSel(axis) {
  var sel = S.selection.filter(inserted);
  if (sel.length < 3) return msg('Distribusi butuh minimal 3 objek');
  var B = selBounds(sel);
  var horiz = axis === 'H';
  mutate(function () {
    var items = sel.slice().sort(function (a, b) { return horiz ? a.bounds.left - b.bounds.left : a.bounds.top - b.bounds.top; });
    var total = items.reduce(function (s, i) { return s + (horiz ? i.bounds.width : i.bounds.height); }, 0);
    var gap = ((horiz ? B.width : B.height) - total) / (items.length - 1);
    var pos = horiz ? B.left : B.top;
    items.forEach(function (i) {
      var b = i.bounds;
      if (horiz) { i.translate(P(pos - b.left, 0)); pos += b.width + gap; }
      else { i.translate(P(0, pos - b.top)); pos += b.height + gap; }
    });
  });
}
function flipSel(axis) {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  var c = selBounds(sel).center;
  mutate(function () {
    sel.forEach(function (i) { i.scale(axis === 'H' ? -1 : 1, axis === 'V' ? -1 : 1, c); });
  });
}
function nudge(dx, dy) {
  if (!S.selection.length) return;
  var b = snapshot();
  forSel(function (i) { i.translate(P(dx, dy)); });
  commitGesture(b);
  afterChange();
}

/* ---------- node editing ---------- */
function smoothNode(path, i) {
  var segs = path.segments, s = segs[i];
  var prev = segs[i - 1] || (path.closed ? segs[segs.length - 1] : null);
  var next = segs[i + 1] || (path.closed ? segs[0] : null);
  if (!prev || !next || prev === s || next === s) return;
  var d = next.point.subtract(prev.point).divide(4);
  s.handleOut = d;
  s.handleIn = d.multiply(-1);
}
function nodeAction(kind) {
  var path = S.node.path;
  if (!path || !inserted(path)) return;
  var i = S.node.seg;
  mutate(function () {
    if (kind === 'close') path.closed = !path.closed;
    else if (kind === 'smooth' && i >= 0) smoothNode(path, i);
    else if (kind === 'corner' && i >= 0) {
      path.segments[i].handleIn = P(0, 0);
      path.segments[i].handleOut = P(0, 0);
    } else if (kind === 'del' && i >= 0) {
      path.removeSegment(i);
      S.node.seg = -1;
    }
  });
}

/* ---------- panels ---------- */
function refreshLayerButtons() {
  var ls = layers(), act = activeLayer();
  var idx = ls.indexOf(act);
  $('#lDel').disabled = ls.length < 2;
  $('#lUp').disabled = idx >= ls.length - 1;
  $('#lDown').disabled = idx <= 0;
}
function uniqueLayerName(base, except) {
  var name = base, n = 2;
  var taken = function (nm) {
    return layers().some(function (l) { return l !== except && l.name === nm; });
  };
  while (taken(name)) { name = base + ' ' + n; n++; }
  return name;
}
function refreshLayers() {
  var box = $('#layers');
  box.innerHTML = '';
  var act = activeLayer();
  layers().slice().reverse().forEach(function (l) {
    var row = document.createElement('div');
    row.className = 'lrow' + (l === act ? ' act' : '');
    var eye = document.createElement('button');
    eye.className = 'ib'; eye.title = 'Tampilkan / sembunyikan';
    eye.textContent = l.visible ? '◉' : '○';
    eye.onclick = function (ev) { ev.stopPropagation(); mutate(function () { l.visible = !l.visible; }); };
    var lock = document.createElement('button');
    lock.className = 'ib'; lock.title = 'Kunci / buka kunci';
    var locked = !!(l.data && l.data.locked);
    lock.textContent = locked ? '🔒' : '•';
    lock.onclick = function (ev) { ev.stopPropagation(); mutate(function () { l.data = Object.assign({}, l.data, { locked: !locked }); }); };
    var nm = document.createElement('span');
    nm.className = 'nm';
    nm.textContent = l.name || 'Layer';
    nm.title = 'Klik untuk aktifkan, klik ganda untuk ganti nama';
    nm.ondblclick = function (ev) {
      ev.stopPropagation();
      var inp = document.createElement('input');
      inp.value = l.name || '';
      inp.onclick = function (x) { x.stopPropagation(); };
      inp.onkeydown = function (x) {
        x.stopPropagation();
        if (x.key === 'Enter') inp.blur();
        if (x.key === 'Escape') { inp.value = l.name; inp.blur(); }
      };
      inp.onblur = function () {
        var v = inp.value.trim();
        if (v && v !== l.name) {
          var nn = uniqueLayerName(v, l);
          mutate(function () { l.name = nn; });
        } else refreshAll();
      };
      nm.replaceWith(inp);
      inp.focus(); inp.select();
    };
    row.onclick = function () { l.activate(); refreshAll(); };
    row.appendChild(eye); row.appendChild(lock); row.appendChild(nm);
    box.appendChild(row);
  });
  refreshLayerButtons();
}

/* ---------- layer commands ---------- */
function addLayer() {
  mutate(function () {
    var nl = new paper.Layer();
    nl.name = uniqueLayerName('Layer ' + (layers().length + 1));
    nl.data = {};
    nl.activate();
  });
}
function deleteLayer() {
  var ls = layers(), act = activeLayer();
  if (ls.length < 2) return;
  var idx = ls.indexOf(act);
  mutate(function () {
    act.remove();
    var rest = layers();
    rest[Math.min(idx, rest.length - 1)].activate();
  });
  setSelectionRaw([]);
  refreshAll();
}
function moveLayer(dir) {
  var ls = layers(), act = activeLayer(), idx = ls.indexOf(act);
  mutate(function () {
    if (dir > 0 && idx < ls.length - 1) act.insertAbove(ls[idx + 1]);
    if (dir < 0 && idx > 0) act.insertBelow(ls[idx - 1]);
  });
}

/* ---------- units and color helpers ---------- */
var UNIT = { mm: 96 / 25.4, cm: 96 / 2.54, in: 96, px: 1 };
function toU(px) { return px / UNIT[S.units]; }
function fromU(u) { return u * UNIT[S.units]; }
function fmt(v) { return String(Math.round(v * 100) / 100); }
function clamp255(v) { return Math.max(0, Math.min(255, Math.round(v))); }
function rgbHex(r, g, b) {
  return '#' + [r, g, b].map(function (v) { return clamp255(v).toString(16).padStart(2, '0'); }).join('');
}
function hexRgb(h) {
  h = String(h || '').trim();
  if (h[0] !== '#') h = '#' + h;
  if (!/^#[0-9a-fA-F]{6}$/.test(h)) return null;
  return [parseInt(h.substr(1, 2), 16), parseInt(h.substr(3, 2), 16), parseInt(h.substr(5, 2), 16)];
}
function rgbCmyk(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  var k = 1 - Math.max(r, g, b);
  if (k >= 1) return [0, 0, 0, 100];
  return [(1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k), k].map(function (v) { return Math.round(v * 100); });
}
function cmykRgb(c, m, y, k) {
  c /= 100; m /= 100; y /= 100; k /= 100;
  return [255 * (1 - c) * (1 - k), 255 * (1 - m) * (1 - k), 255 * (1 - y) * (1 - k)].map(Math.round);
}
function intIn(v, lo, hi, d) { var n = Math.round(num(v, d)); return Math.max(lo, Math.min(hi, n)); }

/* ---------- properties panel ---------- */
function setVal(id, v) {
  var el = $('#' + id);
  if (!el || document.activeElement === el) return;
  el.value = v;
}
function setChecked(id, v) { var el = $('#' + id); if (el) el.checked = !!v; }
function show(id, on) { var el = $('#' + id); if (el) el.style.display = on ? '' : 'none'; }
function hex(c) { return c && c.toCSS ? c.toCSS(true) : null; }

var BOX = {};
function buildColorBox(key, allowGrad) {
  var box = $(key === 'fill' ? '#boxFill' : '#boxStroke');
  box.innerHTML = '';
  var b = {};
  function mk(tag, attrs, parent) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { e[k] = attrs[k]; });
    (parent || box).appendChild(e);
    return e;
  }
  b.type = mk('select', { className: 'ctype' });
  var types = allowGrad ? [['none', 'Tanpa isi'], ['solid', 'Solid'], ['linear', 'Gradien linear'], ['radial', 'Gradien radial']]
    : [['none', 'Tanpa garis'], ['solid', 'Solid']];
  types.forEach(function (t) { mk('option', { value: t[0], textContent: t[1] }, b.type); });
  var r1 = mk('div', { className: 'sw2' });
  b.sw = mk('input', { type: 'color', value: '#000000' }, r1);
  b.hex = mk('input', { type: 'text', maxLength: 7, value: '#000000' }, r1);
  b.hex.style.width = '90px';
  var r2 = mk('div', { className: 'crow' });
  b.rgb = ['R', 'G', 'B'].map(function (n) { var l = mk('label', { textContent: n }, r2); return mk('input', { type: 'text', inputMode: 'decimal' }, l); });
  var r3 = mk('div', { className: 'crow' });
  b.cmyk = ['C', 'M', 'Y', 'K'].map(function (n) { var l = mk('label', { textContent: n + '%' }, r3); return mk('input', { type: 'text', inputMode: 'decimal' }, l); });
  b.c2wrap = mk('div', { className: 'sw2' });
  mk('span', { textContent: 'Warna 2' }, b.c2wrap);
  b.c2 = mk('input', { type: 'color', value: '#ffffff' }, b.c2wrap);
  b.c2wrap.style.display = 'none';
  BOX[key] = b;
  b.type.onchange = function () { b.c2wrap.style.display = (b.type.value === 'linear' || b.type.value === 'radial') ? 'flex' : 'none'; applyColor(key); };
  b.sw.oninput = function () { syncColorFields(key, b.sw.value); applyColor(key); };
  b.hex.onchange = function () { var v = hexRgb(b.hex.value); if (v) { syncColorFields(key, rgbHex(v[0], v[1], v[2])); applyColor(key); } else refreshAll(); };
  b.rgb.concat(b.cmyk).forEach(function (inp, idx) {
    inp.onchange = function () {
      var hx;
      if (idx < 3) {
        var rv = b.rgb.map(function (x) { return intIn(x.value, 0, 255, 0); });
        hx = rgbHex(rv[0], rv[1], rv[2]);
      } else {
        var cv = b.cmyk.map(function (x) { return intIn(x.value, 0, 100, 0); });
        var rgb = cmykRgb(cv[0], cv[1], cv[2], cv[3]);
        hx = rgbHex(rgb[0], rgb[1], rgb[2]);
      }
      syncColorFields(key, hx);
      applyColor(key);
    };
  });
  b.c2.oninput = function () { applyColor(key); };
}
function syncColorFields(key, hx) {
  var b = BOX[key], rgb = hexRgb(hx);
  if (!rgb) return;
  b.sw.value = hx;
  b.hex.value = hx;
  b.rgb.forEach(function (x, i) { x.value = rgb[i]; });
  var cm = rgbCmyk(rgb[0], rgb[1], rgb[2]);
  b.cmyk.forEach(function (x, i) { x.value = cm[i]; });
}
function gradientColor(c1, c2, type, B) {
  var radial = type === 'radial';
  return new paper.Color({
    gradient: { stops: [[c1, 0], [c2, 1]], radial: radial },
    origin: radial ? B.center : P(B.left, B.center.y),
    destination: P(B.right, B.center.y)
  });
}
function applyColor(key) {
  var b = BOX[key], type = b.type.value, c1 = b.hex.value, c2 = b.c2.value;
  if (!hexRgb(c1)) c1 = b.sw.value;
  var sel = S.selection.filter(inserted);
  if (key === 'fill' && !sel.length) {
    S.defFill = type === 'none' ? null : c1;
    return refreshAll();
  }
  if (key === 'stroke' && !sel.length) {
    S.defStroke = type === 'none' ? null : c1;
    return refreshAll();
  }
  mutate(function () {
    sel.forEach(function (i) {
      if (key === 'stroke') { i.strokeColor = type === 'none' ? null : c1; return; }
      if (type === 'none') i.fillColor = null;
      else if (type === 'solid') i.fillColor = c1;
      else i.fillColor = gradientColor(c1, c2, type, i.bounds);
    });
  });
}
function refreshColorBox(key, col) {
  var b = BOX[key];
  if (!b) return;
  var type = 'none', c1 = '#000000', c2 = '#ffffff';
  if (col) {
    if (col.type === 'gradient' && col.gradient) {
      type = col.gradient.radial ? 'radial' : 'linear';
      var st = col.gradient.stops;
      c1 = hex(st[0].color); c2 = hex(st[st.length - 1].color);
    } else {
      type = 'solid';
      c1 = hex(col);
    }
  }
  if (document.activeElement !== b.type) b.type.value = type;
  b.c2wrap.style.display = (type === 'linear' || type === 'radial') ? 'flex' : 'none';
  if (type !== 'none') syncColorFields(key, c1);
  b.c2.value = c2;
}

function presetName() {
  for (var k in PRESETS) {
    if (PRESETS[k][0] === S.pageW && PRESETS[k][1] === S.pageH) return k;
  }
  return 'custom';
}

function refreshProps() {
  var sel = S.selection.filter(inserted);
  var one = sel.length === 1 ? sel[0] : null;
  var hasSel = sel.length > 0;
  // On the phone these sections follow the selection; on the desktop they stay open as dockers (greyed out when empty).
  var keepDesk = !isPhone();
  document.body.setAttribute('data-sel', hasSel ? '1' : '0');
  show('secPage', !hasSel || keepDesk);
  show('secTransform', hasSel || keepDesk);
  show('secFill', hasSel || keepDesk);
  show('secStroke', hasSel || keepDesk);
  show('secRepeat', hasSel || keepDesk);
  show('secBitmap', hasSel || keepDesk);
  var hasText = sel.some(function (i) { return i._class === 'PointText'; });
  show('secText', hasText);
  var shapeOk = one && one.data && (one.data.kind === 'rect' || one.data.kind === 'polygon' || one.data.kind === 'star');
  show('secShape', !!shapeOk);
  show('lblRadius', !!(one && one.data && one.data.kind === 'rect'));
  show('lblSides', !!(one && one.data && (one.data.kind === 'polygon' || one.data.kind === 'star')));
  show('secNode', S.tool === 'node' && !!S.node.path);
  setVal('unitSel', S.units);
  setVal('pgUnit', S.units);
  setPressed('pgPortrait', S.pageH >= S.pageW);
  setPressed('pgLandscape', S.pageW > S.pageH);
  setVal('pgPreset', presetName());
  setVal('pgW', fmt(toU(S.pageW)));
  setVal('pgH', fmt(toU(S.pageH)));
  if (hasSel) {
    var B = selBounds(sel);
    var relPos = !!$('#posRel') && $('#posRel').checked;
    setVal('pX', relPos ? '0' : fmt(round(toU(B.left))));
    setVal('pY', relPos ? '0' : fmt(round(toU(B.top))));
    setVal('pW', fmt(round(toU(B.width))));
    setVal('pH', fmt(round(toU(B.height))));
    setVal('pRot', one ? fmt(round(one.getRotation())) : '');
    var fs = sel[0];
    refreshColorBox('fill', firstFill(fs));
    refreshColorBox('stroke', fs.strokeColor || (fs.children && fs.children.length ? fs.children[0].strokeColor : null));
    setVal('pStrokeW', fmt(round(fs.strokeWidth || 0)));
    setVal('pOpacity', Math.round((fs.opacity == null ? 1 : fs.opacity) * 100));
    setVal('pCap', fs.strokeCap || 'butt');
    setVal('pJoin', fs.strokeJoin || 'miter');
    setVal('pDash', fs.dashArray && fs.dashArray.length ? fs.dashArray.join(',') : '');
    if (hasText) {
      var tx = sel.filter(function (i) { return i._class === 'PointText'; })[0];
      setVal('pFont', tx.fontFamily);
      setVal('pFontSize', fmt(round(tx.fontSize)));
      setVal('pAlign', tx.justification || 'left');
      $('#tBold').classList.toggle('on', tx.fontWeight === 'bold');
      $('#tItalic').classList.toggle('on', tx.fontStyle === 'italic');
    }
    if (shapeOk) {
      setVal('pRadius', fmt(round(toU(one.data.radius || 0))));
      setVal('pSides', one.data.sides || 5);
    }
  }
  $$('#sidesBtns button').forEach(function (b) {
    var n = +b.getAttribute('data-n');
    var cur = one && one.data && one.data.sides ? one.data.sides : S.defSides;
    b.classList.toggle('on', n === cur);
  });
  if (S.tool === 'node' && S.node.path) {
    $('#nDel').disabled = S.node.seg < 0;
    $('#nSmooth').disabled = S.node.seg < 0;
    $('#nCorner').disabled = S.node.seg < 0;
  }
  refreshLayerButtons();
}

/* ---------- properties apply ---------- */
function applyPage() {
  var pres = $('#pgPreset').value;
  var w = S.pageW, h = S.pageH;
  if (PRESETS[pres]) { w = PRESETS[pres][0]; h = PRESETS[pres][1]; }
  else {
    var pw = parseNum($('#pgW').value), ph = parseNum($('#pgH').value);
    w = Math.max(1, Math.round(pw === null ? toU(w) : fromU(pw)));
    h = Math.max(1, Math.round(ph === null ? toU(h) : fromU(ph)));
  }
  if (w === S.pageW && h === S.pageH) return refreshAll();
  mutate(function () { S.pageW = w; S.pageH = h; });
  fitPage();
}
function applyTransform(which, val) {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  var B = selBounds(sel);
  var v = parseNum(val);
  if (v === null) return refreshAll();
  mutate(function () {
    var rel = !!$('#posRel') && $('#posRel').checked;   // relative position: the field is an offset
    if (which === 'x') sel.forEach(function (i) { i.translate(P(rel ? fromU(v) : fromU(v) - B.left, 0)); });
    else if (which === 'y') sel.forEach(function (i) { i.translate(P(0, rel ? fromU(v) : fromU(v) - B.top)); });
    else if (which === 'w' || which === 'h') {
      var pv = fromU(v);
      var nw = which === 'w' ? pv : B.width, nh = which === 'h' ? pv : B.height;
      if ($('#pLock').checked && B.width > 0 && B.height > 0) {
        if (which === 'w') nh = pv * B.height / B.width; else nw = pv * B.width / B.height;
      }
      var sx = B.width > 0 ? Math.max(nw, 0.01) / B.width : 1;
      var sy = B.height > 0 ? Math.max(nh, 0.01) / B.height : 1;
      sel.forEach(function (i) { i.scale(sx, sy, B.topLeft); });
    } else if (which === 'rot') {
      if (sel.length === 1) sel[0].rotate(v - sel[0].getRotation(), B.center);
      else sel.forEach(function (i) { i.rotate(v, B.center); });
    }
  });
}
// Operations that act on the selection, or on fresh duplicates when "applyDup" is checked.
function opTargets() {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return [];
  if ($('#applyDup').checked) return sel.map(function (i) { return i.clone({ insert: true }); });
  return sel;
}
function transformOp(fn) {
  mutate(function () {
    var t = opTargets();
    if (!t.length) return;
    fn(t, selBounds(t));
    setSelectionRaw(t);
  });
}
function setStyleProp(key, value) {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  mutate(function () { sel.forEach(function (i) { i[key] = value; }); });
}
function applySides(n) {
  var one = S.selection.length === 1 ? S.selection[0] : null;
  if (inserted(one) && one.data && (one.data.kind === 'polygon' || one.data.kind === 'star')) {
    mutate(function () { S.selection = [rebuildShape(one, { sides: n })]; });
    setSelectionRaw(S.selection);
  } else {
    S.defSides = n;
  }
  refreshAll();
}
function fitTo(item, W, H, c) {
  var b = item.bounds;
  if (b.width > 0 && b.height > 0) item.scale(W / b.width, H / b.height, b.center);
  item.position = c;
}
function createPrecise() {
  var kind = $('#cKind').value;
  var W = Math.max(0.1, fromU(parseNum($('#cW').value) || 1)), H = Math.max(0.1, fromU(parseNum($('#cH').value) || 1));
  var rr = Math.max(0, fromU(parseNum($('#cR').value) || 0));
  var sides = intIn($('#cSides').value, 3, 100, 6);
  var c = P(S.pageW / 2, S.pageH / 2);
  var it = null, kd = kind;
  mutate(function () {
    if (kind === 'rect' || kind === 'rrect') {
      it = new paper.Path.Rectangle(R(c.x - W / 2, c.y - H / 2, W, H), kind === 'rrect' ? rr : 0);
      it.data = { kind: 'rect', radius: kind === 'rrect' ? rr : 0 };
    } else if (kind === 'ellipse') {
      it = new paper.Path.Ellipse(R(c.x - W / 2, c.y - H / 2, W, H));
      it.data = { kind: 'ellipse' };
    } else if (kind === 'polygon') {
      it = new paper.Path.RegularPolygon({ center: c, sides: sides, radius: 100 });
      fitTo(it, W, H, c);
      it.data = { kind: 'polygon', sides: sides };
    } else if (kind === 'line') {
      it = new paper.Path.Line(P(c.x - W / 2, c.y - H / 2), P(c.x + W / 2, c.y + H / 2));
      it.data = { kind: 'line' };
    }
    if (it) { applyDefaults(it, kd); setSelectionRaw([it]); }
  });
  if (it) setHint('Dibuat: ' + kind + ' ' + fmt(round(toU(W))) + ' x ' + fmt(round(toU(H))) + ' ' + S.units);
  refreshAll();
}
function repeatSel() {
  var n = intIn($('#rpN').value, 1, 200, 3);
  var dx = fromU(parseNum($('#rpDx').value) || 0), dy = fromU(parseNum($('#rpDy').value) || 0);
  var made = [];
  mutate(function () {
    var src = S.selection.filter(inserted);
    if (!src.length) return;
    for (var k = 1; k <= n; k++) {
      src.forEach(function (i) {
        var c = i.clone({ insert: true });
        c.translate(P(dx * k, dy * k));
        made.push(c);
      });
    }
    setSelectionRaw(made);
  });
  refreshAll();
}
function rotateCopies() {
  var angle = parseNum($('#rotBy').value) || 0;
  var copies = intIn($('#rotCopies').value, 0, 500, 0);
  if (!copies) return transformOp(function (t, B) { t.forEach(function (i) { i.rotate(angle, B.center); }); });
  var made = [];
  mutate(function () {
    var src = S.selection.filter(inserted);
    if (!src.length) return;
    var B = selBounds(src);
    for (var k = 1; k <= copies; k++) {
      src.forEach(function (i) {
        var c = i.clone({ insert: true });
        c.rotate(angle * k, B.center);
        made.push(c);
      });
    }
    setSelectionRaw(made);
  });
  refreshAll();
}
// One step applied to the selection. With copies, copy k (1..n) is a clone that has had k steps, so each copy moves further.
function applyStep(stepFn, copiesRaw) {
  var copies = intIn(copiesRaw, 0, 500, 0);
  if (!copies) return transformOp(function (t, B) { t.forEach(function (i) { stepFn(i, B, 1); }); });
  var made = [];
  mutate(function () {
    var src = S.selection.filter(inserted);
    if (!src.length) return;
    var B = selBounds(src);
    for (var k = 1; k <= copies; k++) {
      src.forEach(function (i) {
        var c = i.clone({ insert: true });
        stepFn(c, B, k);
        made.push(c);
      });
    }
    setSelectionRaw(made);
  });
  refreshAll();
}
function scaleSel() {
  var sx = (parseNum($('#scW').value) || 100) / 100, sy = (parseNum($('#scH').value) || 100) / 100;
  applyStep(function (i, B, k) { i.scale(Math.pow(sx, k), Math.pow(sy, k), B.center); }, $('#scCopies').value);
}
function skewSel() {
  var hx = parseNum($('#skX').value) || 0, vy = parseNum($('#skY').value) || 0;
  applyStep(function (i, B, k) { i.skew(hx * k, vy * k, B.center); }, $('#skCopies').value);
}
// Position Apply: the X/Y fields are absolute, or offsets when "Relative position" is on.
function posApply() {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  var B = selBounds(sel);
  var rel = $('#posRel').checked;
  var xv = parseNum($('#pX').value), yv = parseNum($('#pY').value);
  var dx = xv === null ? 0 : (rel ? fromU(xv) : fromU(xv) - B.left);
  var dy = yv === null ? 0 : (rel ? fromU(yv) : fromU(yv) - B.top);
  applyStep(function (i, Bk, k) { i.translate(P(dx * k, dy * k)); }, $('#posCopies').value);
  // The offsets were used: clear them, so a second Apply does not move again.
  if (rel) { $('#pX').value = '0'; $('#pY').value = '0'; }
}
// Size Apply: W/H are the target size; "Kunci rasio" keeps the proportions from W.
function sizeApply() {
  var sel = S.selection.filter(inserted);
  if (!sel.length) return;
  var B = selBounds(sel);
  var wv = parseNum($('#pW').value), hv = parseNum($('#pH').value);
  var nw = wv === null ? B.width : fromU(wv), nh = hv === null ? B.height : fromU(hv);
  if ($('#pLock').checked && B.width > 0 && B.height > 0) {
    if (wv !== null) nh = nw * B.height / B.width; else nw = nh * B.width / B.height;
  }
  var fx = B.width > 0 ? Math.max(nw, 0.01) / B.width : 1, fy = B.height > 0 ? Math.max(nh, 0.01) / B.height : 1;
  applyStep(function (i, Bk, k) { i.scale(Math.pow(fx, k), Math.pow(fy, k), Bk.topLeft); }, $('#szCopies').value);
}
function mirrorSel(axis) {
  transformOp(function (t, B) { t.forEach(function (i) { i.scale(axis === 'H' ? -1 : 1, axis === 'V' ? -1 : 1, B.center); }); });
}
function textStyle(prop, value) {
  var sel = S.selection.filter(function (i) { return inserted(i) && i._class === 'PointText'; });
  if (!sel.length) return;
  mutate(function () { sel.forEach(function (i) { i[prop] = value; }); });
}

function wireProps() {
  $('#unitSel').onchange = function () { S.units = this.value; refreshAll(); };
  $('#pgPreset').onchange = applyPage;
  $('#pgW').onchange = function () { $('#pgPreset').value = 'custom'; applyPage(); };
  $('#pgH').onchange = function () { $('#pgPreset').value = 'custom'; applyPage(); };
  // Phone: a changed field applies at once. Desktop: the Apply button (or Enter) applies, so Copies are made once.
  $('#pX').onchange = function () { if (isPhone()) applyTransform('x', this.value); };
  $('#pY').onchange = function () { if (isPhone()) applyTransform('y', this.value); };
  $('#pW').onchange = function () { if (isPhone()) applyTransform('w', this.value); };
  $('#pH').onchange = function () { if (isPhone()) applyTransform('h', this.value); };
  $('#pRot').onchange = function () { applyTransform('rot', this.value); };
  $('#btnScale').onclick = scaleSel;
  $('#btnRotate').onclick = rotateCopies;
  $('#btnMirH').onclick = function () { mirrorSel('H'); };
  $('#btnMirV').onclick = function () { mirrorSel('V'); };
  $('#btnSkew').onclick = skewSel;
  $('#pStrokeW').onchange = function () { setStyleProp('strokeWidth', Math.max(0, parseNum(this.value) === null ? 1 : parseNum(this.value))); };
  $('#pOpacity').onchange = function () { setStyleProp('opacity', Math.min(1, Math.max(0, (parseNum(this.value) === null ? 100 : parseNum(this.value)) / 100))); };
  $('#pCap').onchange = function () { setStyleProp('strokeCap', this.value); };
  $('#pJoin').onchange = function () { setStyleProp('strokeJoin', this.value); };
  $('#pDash').onchange = function () { setStyleProp('dashArray', this.value ? this.value.split(',').map(Number) : []); };
  $('#pFont').onchange = function () { textStyle('fontFamily', this.value); };
  $('#pFontSize').onchange = function () { var v = parseNum(this.value); textStyle('fontSize', Math.max(1, v === null ? 36 : v)); };
  $('#pAlign').onchange = function () { textStyle('justification', this.value); };
  $('#tBold').onclick = function () {
    var sel = S.selection.filter(function (i) { return i._class === 'PointText'; });
    var on = sel.length && sel[0].fontWeight !== 'bold';
    textStyle('fontWeight', on ? 'bold' : 'normal');
  };
  $('#tItalic').onclick = function () {
    var sel = S.selection.filter(function (i) { return i._class === 'PointText'; });
    var on = sel.length && sel[0].fontStyle !== 'italic';
    textStyle('fontStyle', on ? 'italic' : 'normal');
  };
  $('#tToCurves').onclick = textToCurves;
  $('#pRadius').onchange = function () {
    var one = S.selection.length === 1 ? S.selection[0] : null;
    if (!inserted(one) || !one.data || one.data.kind !== 'rect') return;
    var r = Math.max(0, fromU(parseNum(this.value) || 0));
    mutate(function () { S.selection = [rebuildShape(one, { radius: r })]; });
    setSelectionRaw(S.selection);
    refreshAll();
  };
  $('#pSides').onchange = function () { applySides(intIn(this.value, 3, 100, 5)); };
  $('#cMake').onclick = createPrecise;
  $('#rpGo').onclick = repeatSel;
  $('#trGo').onclick = traceSel;
  $('#bmGo').onclick = vectorToBitmap;
  $('#nSmooth').onclick = function () { nodeAction('smooth'); };
  $('#nCorner').onclick = function () { nodeAction('corner'); };
  $('#nClose').onclick = function () { nodeAction('close'); };
  $('#nDel').onclick = function () { nodeAction('del'); };
  $('#lAdd').onclick = addLayer;
  $('#lDel').onclick = deleteLayer;
  $('#lUp').onclick = function () { moveLayer(1); };
  $('#lDown').onclick = function () { moveLayer(-1); };
  buildColorBox('fill', true);
  buildColorBox('stroke', false);
  var sb = $('#sidesBtns');
  [3, 4, 5, 6, 8].forEach(function (n) {
    var b = document.createElement('button');
    b.textContent = String(n);
    b.setAttribute('data-n', n);
    b.onclick = function () { applySides(n); };
    sb.appendChild(b);
  });
}

/* ---------- bitmap: trace and convert ---------- */
function importTraced(svgText, B, fillColor) {
  var item = paper.project.importSVG(svgText, { insert: true });
  if (!item) return null;
  if (fillColor) item.fillColor = fillColor;
  item.fitBounds(B);
  return item;
}
function traceImageData(id, preset, colors, smooth, ignoreWhite) {
  if (ignoreWhite) {
    var d = id.data;
    for (var p = 0; p < d.length; p += 4) {
      if (d[p] > 245 && d[p + 1] > 245 && d[p + 2] > 245) d[p + 3] = 0;
    }
  }
  var opts = preset === 'logo'
    ? { numberofcolors: 2, colorsampling: 0, colorquantcycles: 3, ltres: 0.5 + smooth * 0.25, qtres: 0.5 + smooth * 0.5, pathomit: 8, roundcoords: 1, scale: 1 }
    : { numberofcolors: colors, colorsampling: 2, colorquantcycles: 3, ltres: 0.5 + smooth * 0.25, qtres: 0.5 + smooth * 0.5, pathomit: 8, roundcoords: 1, scale: 1 };
  return ImageTracer.imagedataToSVG(id, opts);
}
function traceSel() {
  var ras = S.selection.filter(function (i) { return inserted(i) && i._class === 'Raster'; })[0];
  if (!ras) return setHint('Pilih objek gambar (raster) dulu');
  var before = snapshot();
  var B = ras.bounds.clone();
  var svg = traceImageData(ras.getImageData(), $('#trPreset').value, intIn($('#trColors').value, 2, 64, 16),
    intIn($('#trSmooth').value, 0, 10, 2), $('#trIgnoreWhite').checked);
  var item = importTraced(svg, B, null);
  if (!item) return setHint('Trace gagal');
  item.insertAbove(ras);
  ras.remove();
  pushUndo(before);
  setSelectionRaw([item]);
  setHint('Trace selesai: ' + item.getItems({ class: paper.Path }).length + ' path');
  afterChange();
}
function renderSvgOf(items, vb, W, H) {
  var svg = document.createElementNS(SVGNS, 'svg');
  svg.setAttribute('xmlns', SVGNS);
  svg.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink');
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  svg.setAttribute('viewBox', vb.x + ' ' + vb.y + ' ' + vb.width + ' ' + vb.height);
  items.forEach(function (i) { svg.appendChild(i.exportSVG({ asString: false })); });
  return new XMLSerializer().serializeToString(svg);
}
function svgToPng(svgText, W, H, transparent, cb) {
  var url = URL.createObjectURL(new Blob([svgText], { type: 'image/svg+xml' }));
  var img = new Image();
  img.onload = function () {
    var c = document.createElement('canvas');
    c.width = W; c.height = H;
    var cx = c.getContext('2d');
    if (!transparent) { cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, W, H); }
    cx.drawImage(img, 0, 0, W, H);
    URL.revokeObjectURL(url);
    cb(c.toDataURL('image/png'));
  };
  img.onerror = function () { URL.revokeObjectURL(url); cb(null); };
  img.src = url;
}
function vectorToBitmap() {
  var items = S.selection.filter(function (i) { return inserted(i) && i._class !== 'Raster'; });
  if (!items.length) return setHint('Pilih objek vektor dulu');
  var dpi = num($('#dpiSel').value, 300), trans = $('#bmTrans').checked;
  var B = selBounds(items), k = dpi / 96;
  var W = Math.max(1, Math.round(B.width * k)), H = Math.max(1, Math.round(B.height * k));
  var before = snapshot();
  setHint('Merender bitmap ' + dpi + ' DPI...');
  svgToPng(renderSvgOf(items, B, W, H), W, H, trans, function (url) {
    if (!url) return setHint('Gagal merender bitmap');
    var ras = new paper.Raster({ source: url });
    ras.onLoad = function () {
      ras.fitBounds(B);
      items.forEach(function (i) { if (inserted(i)) i.remove(); });
      pushUndo(before);
      setSelectionRaw([ras]);
      setHint('Bitmap ' + dpi + ' DPI: ' + W + ' x ' + H + ' px');
      afterChange();
    };
  });
}
function textToCurves() {
  var texts = S.selection.filter(function (i) { return inserted(i) && i._class === 'PointText'; });
  if (!texts.length) return setHint('Pilih teks dulu');
  var before = snapshot();
  var made = [];
  var t = texts[0];
  var B = t.bounds.clone();
  var K = 4;
  var W = Math.max(1, Math.ceil(B.width * K)), H = Math.max(1, Math.ceil(B.height * K));
  var cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  var cx = cv.getContext('2d');
  cx.fillStyle = '#ffffff';
  cx.fillRect(0, 0, W, H);
  cx.scale(K, K);
  cx.fillStyle = '#000000';
  cx.font = (t.fontStyle === 'italic' ? 'italic ' : '') + (t.fontWeight === 'bold' ? 'bold ' : '') + t.fontSize + 'px "' + t.fontFamily + '"';
  cx.textBaseline = 'alphabetic';
  var lines = t.content.split('\n');
  var lh = t.leading || t.fontSize * 1.2;
  lines.forEach(function (ln, idx) { cx.fillText(ln, t.point.x - B.left, t.point.y - B.top + idx * lh - 0); });
  var id = cx.getImageData(0, 0, W, H);
  var svg = traceImageData(id, 'logo', 2, 1, true);
  var fillCol = t.fillColor ? t.fillColor.toCSS(true) : '#111111';
  var item = importTraced(svg, B, fillCol);
  if (!item) return setHint('Konversi gagal');
  item.insertAbove(t);
  t.remove();
  mutate(function () {});
  pushUndo(before);
  setSelectionRaw([item]);
  setHint('Teks dikonversi ke kurva (perkiraan dari hasil trace bitmap)');
  afterChange();
  void made;
}

/* ---------- files ---------- */
function download(name, blob) {
  var url = URL.createObjectURL(blob);
  var a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 1000);
}
function stamp() {
  var d = new Date(), p = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + p(d.getHours()) + p(d.getMinutes());
}
function saveFile() {
  var s = JSON.parse(snapshot());
  var doc = { format: 'evodraw', version: 1, page: { width: s.w, height: s.h }, activeLayer: s.a, project: s.j, guides: s.g };
  download('evodraw-' + stamp() + '.evodraw', new Blob([JSON.stringify(doc)], { type: 'application/json' }));
  setHint('Disimpan sebagai .evodraw');
}
function openFile(file) {
  var rd = new FileReader();
  rd.onload = function () {
    try {
      var doc = JSON.parse(rd.result);
      if (doc.format !== 'evodraw' || typeof doc.project !== 'string') throw new Error('format');
      mutate(function () {
        restore(JSON.stringify({ w: doc.page.width, h: doc.page.height, a: doc.activeLayer, j: doc.project, g: doc.guides }));
      });
      fitPage();
      setHint('Dibuka: ' + file.name);
    } catch (err) {
      setHint('Gagal membuka file .evodraw');
    }
  };
  rd.readAsText(file);
}
// Export area: 'page' = the page rectangle, 'sel' = selected objects, 'all' = bounds of every visible object.
// Rulers and the selection overlay are canvas-only, so they never reach the output.
function exportArea() {
  var v = $('#exArea') ? $('#exArea').value : 'page';
  if (v === 'sel') {
    var sel = S.selection.filter(inserted);
    if (!sel.length) { setHint('Pilih objek dulu untuk area Seleksi, memakai Halaman'); return 'page'; }
  }
  return v;
}
function exportItems(area) {
  var out = [];
  if (area === 'sel') return S.selection.filter(inserted).filter(function (i) { return i.layer && i.layer.visible; });
  layers().forEach(function (l) {
    if (!l.visible) return;
    l.children.forEach(function (c) { if (c.visible) out.push(c); });
  });
  return out;
}
function buildSvg(area, scale) {
  area = area || 'page';
  scale = scale || 1;
  var vb, items = exportItems(area);
  if (area === 'page') vb = R(0, 0, S.pageW, S.pageH);
  else {
    var b = null;
    items.forEach(function (c) { if (!c.isEmpty()) b = b ? b.unite(c.bounds) : c.bounds.clone(); });
    vb = b || R(0, 0, S.pageW, S.pageH);
  }
  var svg = document.createElementNS(SVGNS, 'svg');
  svg.setAttribute('xmlns', SVGNS);
  svg.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink');
  svg.setAttribute('width', Math.round(vb.width * scale));
  svg.setAttribute('height', Math.round(vb.height * scale));
  svg.setAttribute('viewBox', round(vb.x) + ' ' + round(vb.y) + ' ' + round(vb.width) + ' ' + round(vb.height));
  // One group per layer keeps the layer structure of the document in the output.
  layers().forEach(function (l) {
    if (!l.visible) return;
    var g = document.createElementNS(SVGNS, 'g');
    var kids = items.filter(function (c) { return c.layer === l; });
    kids.forEach(function (c) { g.appendChild(c.exportSVG({ asString: false })); });
    if (kids.length) svg.appendChild(g);
  });
  return { text: '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(svg), w: Math.round(vb.width * scale), h: Math.round(vb.height * scale) };
}
function exportSvg() {
  var area = exportArea();
  download('evodraw-' + stamp() + '.svg', new Blob([buildSvg(area, 1).text], { type: 'image/svg+xml' }));
  setHint('Ekspor SVG selesai (' + area + ')');
}
function exportPng() {
  var scale = num($('#pngScale').value, 1);
  var transparent = $('#pngTransparent').checked;
  var area = exportArea();
  var built = buildSvg(area, scale), W = built.w, H = built.h;
  var url = URL.createObjectURL(new Blob([built.text], { type: 'image/svg+xml' }));
  var img = new Image();
  img.onload = function () {
    var c = document.createElement('canvas');
    c.width = W; c.height = H;
    var cx = c.getContext('2d');
    if (!transparent) { cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, W, H); }
    cx.drawImage(img, 0, 0, W, H);
    URL.revokeObjectURL(url);
    c.toBlob(function (b) {
      if (b) { download('evodraw-' + stamp() + '-' + scale + 'x.png', b); setHint('Ekspor PNG selesai'); }
      else setHint('Gagal membuat PNG');
    }, 'image/png');
  };
  img.onerror = function () { URL.revokeObjectURL(url); setHint('Gagal merender PNG'); };
  img.src = url;
}
function importSvgText(text) {
  var before = snapshot();
  try {
    var item = paper.project.importSVG(text, { insert: true });
    if (!item) throw new Error('kosong');
    var B = item.bounds;
    var maxW = S.pageW * 0.9, maxH = S.pageH * 0.9;
    if (B.width > maxW || B.height > maxH) {
      var f = Math.min(maxW / B.width, maxH / B.height);
      item.scale(f, item.bounds.topLeft);
    }
    item.position = P(S.pageW / 2, S.pageH / 2);
    pushUndo(before);
    setSelectionRaw([item]);
    setHint('SVG diimpor');
  } catch (err) {
    setHint('Gagal mengimpor SVG');
  }
  afterChange();
}
function importImage(file) {
  var rd = new FileReader();
  rd.onload = function () {
    var before = snapshot();
    var ras = new paper.Raster({ source: rd.result });
    ras.onLoad = function () {
      var w = ras.width, h = ras.height;
      var f = Math.min(1, (S.pageW * 0.8) / w, (S.pageH * 0.8) / h);
      ras.scale(f);
      ras.position = P(S.pageW / 2, S.pageH / 2);
      pushUndo(before);
      setSelectionRaw([ras]);
      setHint('Gambar diimpor sebagai raster');
      afterChange();
    };
  };
  rd.readAsDataURL(file);
}

/* ---------- wiring ---------- */
var ACTIONS = {
  new: function () {
    mutate(function () {
      paper.project.clear && 0;
      var keep = new paper.Layer();
      layers().forEach(function (l) { if (l !== keep) l.remove(); });
      keep.name = 'Layer 1';
      keep.activate();
      S.pageW = 794; S.pageH = 1123;
    });
    setSelectionRaw([]);
    fitPage();
  },
  open: function () { $('#fileOpen').click(); },
  save: saveFile,
  importFile: function () { $('#fileImport').click(); },
  exportSvgDlg: function () { openExport('svg'); },
  exportPngDlg: function () { openExport('png'); },
  export: function () { openExport($('#exFmt').value); },
  undo: doUndo,
  redo: doRedo,
  cut: cutSel,
  copy: copySel,
  paste: pasteClip,
  duplicate: duplicateSel,
  stepRepeat: function () { revealPanel('repeat', 'rpN'); },
  selectAll: selectAll,
  delete: deleteSel,
  zoomIn: function () { zoomCenter(1.25); },
  zoomOut: function () { zoomCenter(0.8); },
  fit: fitPage,
  fitAll: fitAll,
  clearGuides: clearGuides,
  pageSetup: function () { setSelectionRaw([]); refreshAll(); revealPanel('page', 'pgPreset'); },
  addLayer: addLayer,
  textTool: function () { setTool('text'); },
  editText: function () {
    var t = S.selection.filter(function (i) { return inserted(i) && i._class === 'PointText'; })[0];
    if (t) beginTextEdit(t, null);
  },
  toCurves: convertToCurves,
  toBitmapPanel: function () { revealPanel('convert', 'dpiSel'); },
  tracePanel: function () { revealPanel('trace', 'trPreset'); },
  weld: function () { booleanSel('weld'); },
  trim: function () { booleanSel('trim'); },
  intersect: function () { booleanSel('intersect'); },
  exclude: function () { booleanSel('exclude'); },
  combine: combineSel,
  group: groupSel,
  ungroup: ungroupSel,
  front: function () { orderSel('front'); },
  back: function () { orderSel('back'); },
  forward: function () { orderSel('forward'); },
  backward: function () { orderSel('backward'); },
  alignL: function () { alignSel('left'); },
  alignCH: function () { alignSel('centerH'); },
  alignR: function () { alignSel('right'); },
  alignT: function () { alignSel('top'); },
  alignCV: function () { alignSel('centerV'); },
  alignB: function () { alignSel('bottom'); },
  distH: function () { distributeSel('H'); },
  distV: function () { distributeSel('V'); },
  flipH: function () { flipSel('H'); },
  flipV: function () { flipSel('V'); }
};

function wireToolbar() {
  $$('#topbar [data-act]').forEach(function (b) {
    b.addEventListener('click', function () {
      var fn = ACTIONS[b.getAttribute('data-act')];
      if (fn) fn();
      refreshAll();
    });
  });
  $$('#topbar [data-tog]').forEach(function (b) {
    b.addEventListener('click', function () {
      var k = b.getAttribute('data-tog');
      S[k] = !S[k];
      refreshAll();
    });
  });
  $$('#tools [data-tool]').forEach(function (b) {
    b.addEventListener('click', function () { setTool(b.getAttribute('data-tool')); });
  });
  $('#fileOpen').addEventListener('change', function () {
    if (this.files && this.files[0]) openFile(this.files[0]);
    this.value = '';
  });
  // One picker for both kinds: SVG becomes vector objects, anything else a raster image.
  $('#fileImport').addEventListener('change', function () {
    var f = this.files && this.files[0];
    if (f) {
      if (/svg/i.test(f.type) || /\.svg$/i.test(f.name)) {
        var rd = new FileReader();
        rd.onload = function () { importSvgText(String(rd.result)); };
        rd.readAsText(f);
      } else importImage(f);
    }
    this.value = '';
  });
  $('#zoomSel').addEventListener('change', function () {
    var v = this.value;
    if (v === 'page') fitPage();
    else if (v === 'all') fitAll();
    else if (v !== 'cur') zoomCenter(+v / 100 / zoom());
    refreshAll();
  });
}

/* ---------- menus, property bar, export dialog ---------- */
var IS_MAC = /Mac|iPhone|iPad|iPod/.test(navigator.platform || navigator.userAgent || '');
// Shortcuts are written as Cmd+X in the markup: the command key on Mac, Ctrl elsewhere.
function keyLabel(s) {
  return IS_MAC ? s.replace(/Cmd\+/g, '⌘').replace(/Shift\+/g, '⇧').replace(/Alt\+/g, '⌥').replace(/\+/g, '') : s.replace(/Cmd/g, 'Ctrl');
}
function labelShortcuts() {
  $$('#topbar .kb').forEach(function (e) { e.textContent = keyLabel(e.textContent); });
  $$('#topbar [data-tip]').forEach(function (e) { e.title = keyLabel(e.getAttribute('data-tip')); });
}

function anyMenuOpen() { return document.querySelector('#topbar .menu.open'); }
function setExpanded(el, on) { if (el) el.setAttribute('aria-expanded', on ? 'true' : 'false'); }
function closeMenus() {
  $$('#topbar .menu.open').forEach(function (m) { m.classList.remove('open'); setExpanded(m.querySelector(':scope > .mtitle'), false); });
  $$('#topbar .sub.open').forEach(function (s) { s.classList.remove('open'); setExpanded(s.querySelector(':scope > .subt'), false); });
}
function openMenu(m) {
  closeMenus();
  m.classList.add('open');
  setExpanded(m.querySelector(':scope > .mtitle'), true);
}
function openSub(s) {
  Array.prototype.forEach.call(s.parentNode.querySelectorAll(':scope > .sub.open'), function (o) {
    o.classList.remove('open');
    setExpanded(o.querySelector(':scope > .subt'), false);
  });
  s.classList.add('open');
  setExpanded(s.querySelector(':scope > .subt'), true);
}
// Enabled items of one dropdown, in order (a submenu counts as its title button).
function ddItems(dd) {
  var out = [];
  Array.prototype.forEach.call(dd.children, function (c) {
    if (c.classList.contains('mi') && !c.disabled) out.push(c);
    else if (c.classList.contains('sub')) {
      var t = c.querySelector(':scope > .subt');
      if (!t.disabled) out.push(t);
    }
  });
  return out;
}
function wireMenus() {
  $$('#topbar .menu > .mtitle').forEach(function (t) {
    var m = t.parentNode;
    t.addEventListener('click', function () {
      var was = m.classList.contains('open');
      closeMenus();
      if (!was) openMenu(m);
    });
    // Once one menu of a bar is open, hovering its neighbour switches to it (desktop only).
    t.addEventListener('mouseenter', function () {
      var cur = anyMenuOpen();
      if (!isPhone() && cur && cur !== m && cur.parentNode === m.parentNode) openMenu(m);
    });
  });
  $$('#topbar .subt').forEach(function (t) {
    var s = t.parentNode;
    t.addEventListener('click', function (ev) {
      ev.stopPropagation();
      if (s.classList.contains('open')) { s.classList.remove('open'); setExpanded(t, false); }
      else openSub(s);
    });
    t.addEventListener('mouseenter', function () {
      if (!isPhone() && s.parentNode.closest('.menu.open')) openSub(s);
    });
  });
  $$('#topbar .mi:not(.subt)').forEach(function (b) {
    b.addEventListener('click', function () { closeMenus(); });
  });
  document.addEventListener('pointerdown', function (ev) {
    if (isPhone() || !anyMenuOpen()) return;
    if (!ev.target.closest || !ev.target.closest('#topbar .menu')) closeMenus();
  });
}
// Keys while a menu is open: arrows move, Right/Left switch menus or submenus, Esc closes.
function onMenuKeys(ev) {
  var m = anyMenuOpen();
  if (!m) return;
  var k = ev.key, act = document.activeElement;
  var stop = function () { ev.preventDefault(); ev.stopPropagation(); };
  if (k === 'Tab') { closeMenus(); return; }
  if (k === 'Escape') {
    var title = m.querySelector(':scope > .mtitle');
    closeMenus();
    title.focus();
    return stop();
  }
  var inner = act && act.closest ? act.closest('#topbar .dd') : null;
  var dd = inner && m.contains(inner) ? inner : m.querySelector(':scope > .dd');
  if (k === 'ArrowDown' || k === 'ArrowUp') {
    var items = ddItems(dd), n = items.length;
    if (n) {
      var i = items.indexOf(act);
      var j = k === 'ArrowDown' ? (i + 1) % n : (i < 0 ? n - 1 : (i - 1 + n) % n);
      items[j].focus();
    }
    return stop();
  }
  if (k === 'ArrowRight' && act && act.classList && act.classList.contains('subt')) {
    var sub = act.parentNode;
    openSub(sub);
    var first = ddItems(sub.querySelector(':scope > .dd'))[0];
    if (first) first.focus();
    return stop();
  }
  if (k === 'ArrowLeft' && dd.parentNode.classList.contains('sub')) {
    var parent = dd.parentNode, pt = parent.querySelector(':scope > .subt');
    parent.classList.remove('open');
    setExpanded(pt, false);
    pt.focus();
    return stop();
  }
  if (k === 'ArrowRight' || k === 'ArrowLeft') {
    var ms = Array.prototype.filter.call(m.parentNode.children, function (c) { return c.classList.contains('menu'); });
    var next = ms[(ms.indexOf(m) + (k === 'ArrowRight' ? 1 : ms.length - 1)) % ms.length];
    if (next !== m) {
      openMenu(next);
      next.querySelector(':scope > .mtitle').focus();
    }
    return stop();
  }
}

function exportOpen() { var d = $('#exDlg'); return !!d && !d.hidden; }
function openExport(fmt) {
  closeMenus();
  $('#exFmt').value = fmt === 'png' ? 'png' : 'svg';
  syncExport();
  $('#exDlg').hidden = false;
  $('#exGo').focus();
}
function syncExport() {
  var png = $('#exFmt').value === 'png';
  $('#exPng').hidden = !png;
  $('#exTitle').textContent = png ? 'Export PNG' : 'Export SVG';
}
function closeExport() { $('#exDlg').hidden = true; }
function runExport() {
  var png = $('#exFmt').value === 'png';
  closeExport();
  if (png) exportPng(); else exportSvg();
  refreshAll();
}
function wireExport() {
  $('#exFmt').addEventListener('change', syncExport);
  $('#exCancel').addEventListener('click', closeExport);
  $('#exGo').addEventListener('click', runExport);
  $('#exDlg').addEventListener('click', function (ev) { if (ev.target === this) closeExport(); });
}
// Capture phase: an open menu or export dialog takes the keys, so canvas shortcuts do not fire under it.
function onCaptureKeys(ev) {
  if (exportOpen()) {
    var tag = ev.target && ev.target.tagName;
    if (ev.key === 'Escape') closeExport();
    else if (ev.key === 'Enter' && tag !== 'SELECT' && tag !== 'BUTTON' && tag !== 'INPUT') runExport();
    if (ev.key !== 'Tab' && !/^(SELECT|INPUT|TEXTAREA|BUTTON)$/.test(tag || '')) ev.stopPropagation();
    return;
  }
  onMenuKeys(ev);
}

// Menu items that need a selection of some kind are greyed out when the selection does not allow them.
var NEED = {
  undo: function () { return S.undo.length > 0; },
  redo: function () { return S.redo.length > 0; },
  paste: function () { return S.clip.length > 0; },
  sel: function (c) { return c.n >= 1; },
  sel2: function (c) { return c.n >= 2; },
  sel3: function (c) { return c.n >= 3; },
  paths2: function (c) { return c.paths >= 2; },
  group: function (c) { return c.groups >= 1; },
  text: function (c) { return c.texts >= 1; },
  text1: function (c) { return c.n === 1 && c.texts === 1; },
  raster: function (c) { return c.rasters >= 1; },
  bitmapable: function (c) { return c.n > c.rasters; }
};
function refreshMenus() {
  var sel = S.selection.filter(inserted);
  var c = {
    n: sel.length,
    paths: sel.filter(isPath).length,
    groups: sel.filter(function (i) { return i._class === 'Group'; }).length,
    texts: sel.filter(function (i) { return i._class === 'PointText'; }).length,
    rasters: sel.filter(function (i) { return i._class === 'Raster'; }).length
  };
  $$('#topbar [data-need], #side [data-need]').forEach(function (b) {
    var f = NEED[b.getAttribute('data-need')];
    b.disabled = f ? !f(c) : false;
  });
}

// Opens a docker (or the properties sheet on a phone) and focuses one of its fields.
function revealPanel(key, field, tx) {
  if (isPhone()) { setSheet('props'); return; }
  openDock(key, tx);
  var f = $('#' + field);
  if (f && f.offsetParent) f.focus();
}
function setOrientation(landscape) {
  if (S.pageW === S.pageH || (S.pageW > S.pageH) === landscape) return;
  mutate(function () { var t = S.pageW; S.pageW = S.pageH; S.pageH = t; });
  fitPage();
}
function convertToCurves() {
  var sel = S.selection.filter(inserted);
  if (sel.some(function (i) { return i._class === 'PointText'; })) return textToCurves();
  var shapes = sel.filter(function (i) { return i.data && i.data.kind; });
  if (!shapes.length) return setHint('Objek ini sudah berupa kurva');
  mutate(function () { shapes.forEach(function (i) { delete i.data.kind; delete i.data.radius; delete i.data.sides; }); });
}
function setPressed(id, on) { var el = $('#' + id); if (el) el.setAttribute('aria-pressed', on ? 'true' : 'false'); }

// Property bar: sections for nothing / one / several objects. Fields hand their values to the
// right-hand panel's own inputs and handlers, so both stay in step and share the same undo.
function refreshPropBar() {
  var pb = $('#propbar');
  if (!pb) return;
  var sel = S.selection.filter(inserted);
  var one = sel.length === 1 ? sel[0] : null;
  var texts = sel.filter(function (i) { return i._class === 'PointText'; });
  var rasters = sel.filter(function (i) { return i._class === 'Raster'; });
  var kind = one && one.data ? one.data.kind : null;
  var sides = kind === 'polygon' || kind === 'star';
  var flags = {
    none: sel.length === 0, sel: sel.length > 0, one: !!one, multi: sel.length > 1,
    rect: kind === 'rect', sides: sides, text: texts.length > 0, raster: rasters.length > 0
  };
  pb.setAttribute('data-ctx', sel.length === 0 ? 'none' : sel.length === 1 ? 'one' : 'multi');
  $$('#propbar [data-show]').forEach(function (g) { g.hidden = !flags[g.getAttribute('data-show')]; });
  setVal('pbPreset', presetName());
  setVal('pbPgW', fmt(round(toU(S.pageW))));
  setVal('pbPgH', fmt(round(toU(S.pageH))));
  setVal('pbUnit', S.units);
  setVal('pbNudge', fmt(round(toU(S.nudge))));
  setVal('pbDupX', fmt(round(toU(S.dupX))));
  setVal('pbDupY', fmt(round(toU(S.dupY))));
  setPressed('pbPortrait', S.pageH >= S.pageW);
  setPressed('pbLandscape', S.pageW > S.pageH);
  if (sel.length) {
    var B = selBounds(sel);
    setVal('pbX', fmt(round(toU(B.left))));
    setVal('pbY', fmt(round(toU(B.top))));
    setVal('pbW', fmt(round(toU(B.width))));
    setVal('pbH', fmt(round(toU(B.height))));
    setVal('pbRot', one ? fmt(round(one.getRotation())) : '');
    setPressed('pbLock', $('#pLock').checked);
    if (one) {
      setVal('pbStroke', fmt(round(one.strokeWidth || 0)));
      if (kind === 'rect') setVal('pbRadius', fmt(round(toU(one.data.radius || 0))));
      if (sides) setVal('pbSides', one.data.sides || 5);
    }
  }
  if (texts.length) {
    var t = texts[0];
    setVal('pbFont', t.fontFamily);
    setVal('pbSize', fmt(round(t.fontSize)));
    setVal('pbAlign', t.justification || 'left');
    setPressed('pbBold', t.fontWeight === 'bold');
    setPressed('pbItalic', t.fontStyle === 'italic');
  }
}
function wirePropBar() {
  // Each field forwards its value to the panel input it mirrors, then fires that input's change.
  var fwd = function (bar, side) {
    $('#' + bar).addEventListener('change', function () {
      var el = $('#' + side);
      el.value = this.value;
      el.dispatchEvent(new Event('change'));
      refreshAll();
    });
  };
  fwd('pbPreset', 'pgPreset'); fwd('pbPgW', 'pgW'); fwd('pbPgH', 'pgH'); fwd('pbUnit', 'unitSel');
  // The bar's position and size fields always apply at once (the desktop panel applies with its Apply button).
  ['x', 'y', 'w', 'h'].forEach(function (which) {
    $('#pb' + which.toUpperCase()).addEventListener('change', function () { applyTransform(which, this.value); refreshAll(); });
  });
  fwd('pbRot', 'pRot');
  fwd('pbStroke', 'pStrokeW'); fwd('pbRadius', 'pRadius'); fwd('pbSides', 'pSides');
  fwd('pbFont', 'pFont'); fwd('pbSize', 'pFontSize'); fwd('pbAlign', 'pAlign');
  var nudgeOrOffset = function (id, apply) {
    $('#' + id).addEventListener('change', function () { var n = parseNum(this.value); if (n !== null) apply(n); refreshAll(); });
  };
  nudgeOrOffset('pbNudge', function (n) { if (n > 0) S.nudge = fromU(n); });
  nudgeOrOffset('pbDupX', function (n) { S.dupX = fromU(n); });
  nudgeOrOffset('pbDupY', function (n) { S.dupY = fromU(n); });
  $('#pbPortrait').addEventListener('click', function () { setOrientation(false); refreshAll(); });
  $('#pbLandscape').addEventListener('click', function () { setOrientation(true); refreshAll(); });
  $('#pbLock').addEventListener('click', function () { var lk = $('#pLock'); lk.checked = !lk.checked; refreshAll(); });
  var scale = function () {
    $('#scW').value = $('#pbScW').value;
    $('#scH').value = $('#pbScH').value;
    $('#btnScale').click();
  };
  $('#pbScW').addEventListener('change', scale);
  $('#pbScH').addEventListener('change', scale);
  $('#pbTrace').addEventListener('click', function () { $('#trGo').click(); });
  $('#pbBold').addEventListener('click', function () { $('#tBold').click(); });
  $('#pbItalic').addEventListener('click', function () { $('#tItalic').click(); });
  // Enter applies a field and leaves it, so Ctrl+Z and the arrow keys then act on the document.
  $('#propbar').addEventListener('keydown', function (ev) {
    if (ev.key === 'Enter' && ev.target.tagName === 'INPUT') ev.target.blur();
  });
  $('#pbFont').innerHTML = $('#pFont').innerHTML;
  $('#pbScW').value = '100';
  $('#pbScH').value = '100';
}

function buildPalette() {
  var box = $('#palette');
  var none = $('#palNone');
  none.onclick = function () {
    if (S.selection.length) mutate(function () { forSel(function (i) { i.fillColor = null; }); });
    else { S.defFill = null; refreshAll(); }
  };
  none.oncontextmenu = function (ev) {
    ev.preventDefault();
    if (S.selection.length) mutate(function () { forSel(function (i) { i.strokeColor = null; }); });
    else { S.defStroke = null; refreshAll(); }
  };
  longPress(none, function () { none.oncontextmenu({ preventDefault: function () {} }); });
  PALETTE.forEach(function (col) {
    var b = document.createElement('button');
    b.className = 'sw';
    b.style.background = col;
    b.title = col + ' (klik = isi, klik kanan = garis)';
    b.setAttribute('aria-label', 'Warna ' + col);
    b.onclick = function () {
      if (S.selection.length) mutate(function () { forSel(function (i) { i.fillColor = col; }); });
      else { S.defFill = col; setHint('Isi default: ' + col); refreshAll(); }
    };
    b.oncontextmenu = function (ev) {
      ev.preventDefault();
      if (S.selection.length) mutate(function () { forSel(function (i) { i.strokeColor = col; }); });
      else { S.defStroke = col; setHint('Garis default: ' + col); refreshAll(); }
    };
    longPress(b, function () { b.oncontextmenu({ preventDefault: function () {} }); });
    box.appendChild(b);
  });
  // Arrow buttons scroll the strip one step at a time.
  var step = function (dir) { return function () { box.scrollBy({ top: dir * 60, behavior: 'smooth' }); }; };
  $('#palUp').onclick = step(-1);
  $('#palDown').onclick = step(1);
}
function refreshIndicators() {
  var fillSw = $('#indFill .ind'), strokeSw = $('#indStroke .ind');
  var sel = S.selection.filter(inserted);
  var fillC = sel.length ? (sel.length === 1 ? firstFill(sel[0]) : null) : S.defFill;
  var strokeC = sel.length === 1 ? (sel[0].strokeColor || null) : (sel.length ? null : S.defStroke);
  var fh = fillC && fillC.toCSS ? fillC.toCSS(true) : null;
  var sh = strokeC && strokeC.toCSS ? strokeC.toCSS(true) : (typeof strokeC === 'string' ? strokeC : null);
  fillSw.style.background = fh || 'linear-gradient(to top right,transparent calc(50% - 0.7px),#e33 calc(50% - 0.7px),#e33 calc(50% + 0.7px),transparent calc(50% + 0.7px))';
  strokeSw.style.background = sh || 'transparent';
  strokeSw.style.borderColor = sh ? '#111' : '#777';
  $('#indFill span').textContent = 'Isi: ' + (fh ? fh.toUpperCase() : 'tanpa');
  $('#indStroke span').textContent = 'Garis: ' + (sh ? sh.toUpperCase() : 'tanpa');
}

// Wheel over the canvas: a notch (100 px) zooms about 15%; the step is clamped so fast gestures stay smooth.
var WHEEL_NOTCH_PX = 100, WHEEL_ZOOM_K = 0.0014;
// Wheel deltas as pixels, whatever the browser's deltaMode says (lines are ~33 px, pages a view height).
function wheelPx(ev) {
  var m = ev.deltaMode === 1 ? 100 / 3 : ev.deltaMode === 2 ? paper.view.viewSize.height : 1;
  return [ev.deltaX * m, ev.deltaY * m];
}
function wheelZoom(ev, dyPx) {
  var c = Math.min(WHEEL_NOTCH_PX, Math.max(-WHEEL_NOTCH_PX, dyPx));
  zoomAt(stageVP(ev.clientX, ev.clientY), Math.exp(-c * WHEEL_ZOOM_K));
}
function wireStage() {
  var st = $('#stage');
  st.addEventListener('wheel', function (ev) {
    ev.preventDefault();
    var w = wheelPx(ev);
    // macOS moves the delta into deltaX while Shift or Alt is held, so use whichever axis moved.
    if (ev.ctrlKey || ev.metaKey) wheelZoom(ev, w[1]);
    else if (ev.shiftKey) scrollBy(false, w[1] || w[0]);
    else if (ev.altKey) scrollBy(true, w[1] || w[0]);
    else if (Math.abs(w[0]) > Math.abs(w[1])) scrollBy(true, w[0]);
    else wheelZoom(ev, w[1]);
  }, { passive: false });
  st.addEventListener('contextmenu', function (ev) { ev.preventDefault(); });
}

function wireKeys() {
  document.addEventListener('keydown', function (ev) {
    var t = ev.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    var k = ev.key, kl = k.length === 1 ? k.toLowerCase() : k;
    var mod = ev.metaKey || ev.ctrlKey;
    if (k === ' ') { S.spaceDown = true; ev.preventDefault(); return; }
    if (mod) {
      var handled = true;
      if (kl === 'z') { ev.shiftKey ? doRedo() : doUndo(); }
      else if (kl === 'y') doRedo();
      else if (kl === 'c') copySel();
      else if (kl === 'x') cutSel();
      else if (kl === 'v') pasteClip();
      else if (kl === 'd') duplicateSel();
      else if (kl === 'a') selectAll();
      else if (kl === 'g') { ev.shiftKey ? ungroupSel() : groupSel(); }
      else if (kl === 's') saveFile();
      else if (kl === 'o') $('#fileOpen').click();
      else if (kl === 'n') ACTIONS.new();
      else if (k === '=' || k === '+') zoomCenter(1.25);
      else if (k === '-') zoomCenter(0.8);
      else if (k === '0') fitPage();
      else if (k === ']') { ev.shiftKey ? orderSel('front') : orderSel('forward'); }
      else if (k === '[') { ev.shiftKey ? orderSel('back') : orderSel('backward'); }
      else handled = false;
      if (handled) { ev.preventDefault(); refreshAll(); }
      return;
    }
    if (k === 'Delete' || k === 'Backspace') {
      ev.preventDefault();
      if (S.guideSel) deleteGuideSel();
      else if (S.tool === 'node' && S.node.seg >= 0) nodeAction('del');
      else deleteSel();
      return;
    }
    if (k === 'ArrowLeft' || k === 'ArrowRight' || k === 'ArrowUp' || k === 'ArrowDown') {
      ev.preventDefault();
      var d = (ev.shiftKey ? 10 : 1) * S.nudge;
      nudge(k === 'ArrowLeft' ? -d : k === 'ArrowRight' ? d : 0, k === 'ArrowUp' ? -d : k === 'ArrowDown' ? d : 0);
      return;
    }
    if (k === 'Escape') {
      if (S.pen) finishPen();
      else if (S.tool === 'node' && S.node.seg >= 0) { S.node.seg = -1; refreshAll(); }
      else { setSelectionRaw([]); S.guideSel = null; refreshAll(); }
      return;
    }
    if (k === 'Enter') { if (S.pen) { finishPen(); ev.preventDefault(); } return; }
    if (kl.length === 1 && TOOL_KEYS[kl] && !ev.altKey) {
      setTool(TOOL_KEYS[kl]);
      ev.preventDefault();
    }
  });
  document.addEventListener('keyup', function (ev) {
    if (ev.key === ' ') S.spaceDown = false;
  });
}

function wireTextEdit() {
  var ta = $('#textEdit');
  ta.addEventListener('keydown', function (ev) {
    ev.stopPropagation();
    if (ev.key === 'Escape') { cancelText(); refreshAll(); }
    else if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { commitText(); refreshAll(); }
  });
  ta.addEventListener('blur', function () { if (S.textEdit) { commitText(); refreshAll(); } });
}

function setupCanvas() {
  var cv = $('#main');
  paper.setup(cv);
  ov = $('#ov');
  ovCtx = ov.getContext('2d');
  var tool = new paper.Tool();
  tool.onMouseDown = onDown;
  tool.onMouseDrag = onDrag;
  tool.onMouseUp = onUp;
  tool.onMouseMove = onMove;
  tool.activate();
  paper.view.onResize = null;
}

function loadAutosave() {
  try {
    var s = localStorage.getItem(AUTOSAVE_KEY);
    if (!s) return false;
    restore(s);
    return true;
  } catch (e) {
    return false;
  }
}

/* Shift+PageUp/Down = front/back, Cmd/Ctrl+PageUp/Down = forward/backward */
function wireLayerOrderKeys() {
  document.addEventListener('keydown', function (ev) {
    var t = ev.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    if (ev.key !== 'PageUp' && ev.key !== 'PageDown') return;
    ev.preventDefault();
    var up = ev.key === 'PageUp';
    if (ev.metaKey || ev.ctrlKey) orderSel(up ? 'forward' : 'backward');
    else if (ev.shiftKey) orderSel(up ? 'front' : 'back');
    refreshAll();
  });
}

/* ---------- phone: touch input, bottom sheets, viewport ---------- */
var PHONE_QUERY = '(max-width: 899px), (max-height: 500px)';
var TOUCH_SLOP = 8;      // px a finger must move before it counts as a drag
var TOUCH_HIT = 22;      // minimum hit radius for handles and nodes under a finger
var LONG_PRESS_MS = 450;
var T = null;            // touch state, created in resetTouch()

function isPhone() { return !!window.matchMedia && window.matchMedia(PHONE_QUERY).matches; }
function hitPad(mouse) { return touchInput ? Math.max(TOUCH_HIT, mouse) : mouse; }

function resetTouch() {
  T = { pts: {}, phase: 'idle', origin: null, last: null, preSnap: null, pinch: null, lastTap: null };
}
resetTouch();

function stageVP(cx, cy) {
  var rc = $('#stage').getBoundingClientRect();
  return P(cx - rc.left, cy - rc.top);
}
function evAt(pt, delta) {
  return {
    point: pt,
    delta: delta || P(0, 0),
    modifiers: { shift: false, alt: false, control: false, meta: false },
    event: { button: 0 }
  };
}
function touchesOf(list) {
  var out = [];
  for (var i = 0; i < list.length; i++) {
    out.push({ id: list[i].identifier, vp: stageVP(list[i].clientX, list[i].clientY) });
  }
  return out;
}
function touchIds() { return Object.keys(T.pts); }
function midOf(a, b) { return P((a.x + b.x) / 2, (a.y + b.y) / 2); }

/* Abort a one-finger tool gesture and undo whatever it already changed. */
function cancelToolGesture() {
  G = null;
  S.marquee = null;
  S.gdrag = null;
  if (T.preSnap !== null && snapshot() !== T.preSnap) restore(T.preSnap);
  T.preSnap = null;
  refreshAll();
}
function beginPinch() {
  var ids = touchIds();
  var a = T.pts[ids[0]], b = T.pts[ids[1]];
  var m0 = midOf(a, b);
  T.pinch = { d0: Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)), z0: paper.view.zoom, anchor: paper.view.viewToProject(m0) };
}
function pinchMove() {
  var ids = touchIds();
  if (ids.length < 2 || !T.pinch) return;
  var a = T.pts[ids[0]], b = T.pts[ids[1]];
  var m1 = midOf(a, b), d1 = Math.hypot(a.x - b.x, a.y - b.y);
  var z = clampZoom(T.pinch.z0 * d1 / T.pinch.d0);
  var s = paper.view.viewSize;
  paper.view.zoom = z;
  // Keep the document point that was under the fingers' midpoint under the new midpoint.
  paper.view.center = T.pinch.anchor.subtract(P((m1.x - s.width / 2) / z, (m1.y - s.height / 2) / z));
  updatePage();
}

function touchStart(ev) {
  if (ev.target === $('#textEdit')) return;
  ev.preventDefault();
  ev.stopPropagation();
  touchInput = true;
  touchesOf(ev.changedTouches).forEach(function (t) { T.pts[t.id] = t.vp; });
  var ids = touchIds();
  if (ids.length === 1) {
    // One finger: wait for movement or lift before running the tool (see touchMove / touchEnd).
    T.phase = 'pending';
    T.origin = T.pts[ids[0]];
    return;
  }
  // Two or more fingers: never start a tool, undo any drag already in progress.
  if (T.phase === 'tool') cancelToolGesture();
  T.phase = 'pinch';
  beginPinch();
}

function touchMove(ev) {
  ev.preventDefault();
  ev.stopPropagation();
  touchesOf(ev.changedTouches).forEach(function (t) { if (T.pts[t.id]) T.pts[t.id] = t.vp; });
  var ids = touchIds();
  if (T.phase === 'pending' && ids.length === 1) {
    var cur = T.pts[ids[0]];
    if (cur.getDistance(T.origin) < TOUCH_SLOP) return;
    T.phase = 'tool';
    T.preSnap = snapshot();
    var start = paper.view.viewToProject(T.origin);
    T.last = start;
    onDown(evAt(start));
  }
  if (T.phase === 'tool' && ids.length === 1) {
    var pt = paper.view.viewToProject(T.pts[ids[0]]);
    var delta = pt.subtract(T.last);
    T.last = pt;
    onDrag(evAt(pt, delta));
  } else if (T.phase === 'pinch') {
    pinchMove();
  }
}

/* Double tap on text opens the editor. Checked before handles, which may sit over a small text. */
function doubleTapText(vp, at) {
  var now = Date.now(), last = T.lastTap;
  T.lastTap = { vp: vp, t: now };
  if (S.tool !== 'select' || !last || now - last.t > 400 || last.vp.getDistance(vp) > 30) return false;
  var item = hitTopLevel(at);
  if (!item || item._class !== 'PointText') return false;
  T.lastTap = null;
  setSelectionRaw([item]);
  beginTextEdit(item, null);
  return true;
}

function touchEnd(ev) {
  ev.preventDefault();
  ev.stopPropagation();
  touchesOf(ev.changedTouches).forEach(function (t) { delete T.pts[t.id]; });
  if (touchIds().length > 0) return;   // other fingers still down: keep the current phase
  var phase = T.phase;
  T.phase = 'idle';
  if (phase === 'pending' && T.origin) {
    // A tap: run the tool as a click. Happens inside the touch event, so text focus works.
    var at = paper.view.viewToProject(T.origin);
    if (!doubleTapText(T.origin, at)) {
      onDown(evAt(at));
      onUp(evAt(at));
    }
  } else if (phase === 'tool') {
    onUp(evAt(T.last));
  } else if (phase === 'pinch') {
    T.pinch = null;
    refreshAll();
  }
  T.preSnap = null;
  T.origin = null;
  refreshAll();
}

function touchCancel(ev) {
  touchesOf(ev.changedTouches).forEach(function (t) { delete T.pts[t.id]; });
  if (touchIds().length > 0) return;
  if (T.phase === 'tool') cancelToolGesture();
  T.phase = 'idle';
  T.pinch = null;
  T.origin = null;
  T.preSnap = null;
  refreshAll();
}

function wireTouch() {
  var st = $('#stage');
  // Capture on the stage stops Paper.js from also handling touches (it reads only one finger).
  var opts = { capture: true, passive: false };
  st.addEventListener('touchstart', touchStart, opts);
  st.addEventListener('touchmove', touchMove, opts);
  st.addEventListener('touchend', touchEnd, opts);
  st.addEventListener('touchcancel', touchCancel, opts);
}

/* Palette swatches: a long press sets the stroke colour, like a right-click. */
function longPress(btn, onLong) {
  var timer = null, fired = false;
  btn.style.webkitTouchCallout = 'none';
  btn.addEventListener('touchstart', function () {
    fired = false;
    clearTimeout(timer);
    timer = setTimeout(function () { fired = true; onLong(); }, LONG_PRESS_MS);
  }, { passive: true });
  btn.addEventListener('touchmove', function () { clearTimeout(timer); }, { passive: true });
  btn.addEventListener('touchcancel', function () { clearTimeout(timer); }, { passive: true });
  btn.addEventListener('touchend', function (ev) {
    clearTimeout(timer);
    if (fired) ev.preventDefault();   // no click after a long press
  });
}

function setSheet(name) {
  if (name) document.body.setAttribute('data-sheet', name);
  else document.body.removeAttribute('data-sheet');
  $('#btnMenu').setAttribute('aria-expanded', name === 'menu' ? 'true' : 'false');
  $('#btnProps').setAttribute('aria-expanded', name === 'props' ? 'true' : 'false');
}
function wireSheets() {
  $('#btnMenu').addEventListener('click', function () { setSheet(document.body.getAttribute('data-sheet') === 'menu' ? '' : 'menu'); });
  $('#btnProps').addEventListener('click', function () { setSheet(document.body.getAttribute('data-sheet') === 'props' ? '' : 'props'); });
  $$('[data-close]').forEach(function (b) { b.addEventListener('click', function () { setSheet(''); }); });
  // Choosing an action from the menu closes it.
  $$('#menuSheet [data-act]').forEach(function (b) { b.addEventListener('click', function () { setSheet(''); }); });
}

/* ---------- desktop dockers: panels beside the canvas, opened on demand (phone: the Properti sheet, unchanged) ---------- */
var DOCK_TITLES = {
  transform: 'Transformations', repeat: 'Step and Repeat', align: 'Align and Distribute', objects: 'Object Manager',
  props: 'Properties', create: 'Create Object', trace: 'Trace Bitmap', convert: 'Convert to Bitmap', page: 'Page Setup'
};
var DOCK_TX = { pos: 'Position', rot: 'Rotate', scale: 'Scale and Mirror', size: 'Size', skew: 'Skew' };
var DOCK_KEY = 'evodraw.dockers';
var DK = { open: [], active: null, tx: 'pos' };   // open dockers in tab order, the shown one, the Transformations sub-tab

function dockAllowed() { return !isPhone(); }
function dockOpen(key) { return DK.open.indexOf(key) >= 0; }
function saveDock() {
  try { localStorage.setItem(DOCK_KEY, JSON.stringify({ open: DK.open, active: DK.active, tx: DK.tx })); } catch (e) { /* storage unavailable */ }
}
function loadDock() {
  try {
    var o = JSON.parse(localStorage.getItem(DOCK_KEY) || 'null');
    if (!o || !Array.isArray(o.open)) return;
    DK.open = o.open.filter(function (k) { return !!DOCK_TITLES[k]; });
    DK.active = DK.open.indexOf(o.active) >= 0 ? o.active : (DK.open[0] || null);
    if (DOCK_TX[o.tx]) DK.tx = o.tx;
  } catch (e) { /* unreadable saved state: start with nothing open */ }
}
// Applies DK to the DOM: column visibility, the shown docker, tabs, sub-tabs and the Window menu checks.
function renderDocks() {
  var on = dockAllowed() && DK.open.length > 0;
  document.body.classList.toggle('dock-open', on);
  Object.keys(DOCK_TITLES).forEach(function (k) {
    var act = on && DK.active === k;
    $$('#side [data-dock="' + k + '"]').forEach(function (el) { el.classList.toggle('dkact', act); });
  });
  $$('#side .dkt').forEach(function (t) {
    t.textContent = DOCK_TITLES[t.parentNode.parentNode.getAttribute('data-dock')] || '';
  });
  var tabs = $('#dkTabs');
  tabs.innerHTML = '';
  DK.open.forEach(function (k) {
    var b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-selected', k === DK.active ? 'true' : 'false');
    b.textContent = DOCK_TITLES[k];
    b.onclick = function () { activateDock(k); };
    tabs.appendChild(b);
  });
  $$('#txTabs button').forEach(function (b) {
    var cur = b.getAttribute('data-tx') === DK.tx;
    b.setAttribute('aria-selected', cur ? 'true' : 'false');
    b.classList.toggle('on', cur);
  });
  $$('#side .txp').forEach(function (p) { p.classList.toggle('txact', p.getAttribute('data-tx') === DK.tx); });
  $$('#topbar [data-dock]').forEach(function (m) {
    m.setAttribute('aria-checked', dockOpen(m.getAttribute('data-dock')) ? 'true' : 'false');
  });
}
// The canvas loses or gains the column's width; the view centre stays where it was.
function dockLayout(change) {
  var keep = paper.view.center;
  change();
  resizeStage();
  paper.view.center = keep;
  updatePage();
}
function openDock(key, tx) {
  if (!dockAllowed() || !DOCK_TITLES[key]) return;
  if (DOCK_TX[tx]) DK.tx = tx;
  dockLayout(function () {
    if (!dockOpen(key)) DK.open.push(key);
    DK.active = key;
    renderDocks();
  });
  $('#side').scrollTop = 0;
  saveDock();
}
function activateDock(key) {
  DK.active = key;
  renderDocks();
  $('#side').scrollTop = 0;
  saveDock();
}
function closeDock(key) {
  dockLayout(function () {
    DK.open = DK.open.filter(function (k) { return k !== key; });
    if (DK.active === key) DK.active = DK.open.length ? DK.open[DK.open.length - 1] : null;
    renderDocks();
  });
  $('#side').scrollTop = 0;
  saveDock();
}
function toggleDock(key) { if (dockOpen(key)) closeDock(key); else openDock(key); }

// Shortcuts that open dockers. Capture phase, so they win over the canvas keys they share a letter with.
function wireDockKeys() {
  document.addEventListener('keydown', function (ev) {
    if (!dockAllowed()) return;
    var k = ev.key, kl = k.length === 1 ? k.toLowerCase() : k;
    var tx = { F7: 'pos', F8: 'rot', F9: 'scale', F10: 'size' }[k];
    if (ev.altKey && !ev.metaKey && !ev.ctrlKey && tx) openDock('transform', tx);
    else if (ev.altKey && !ev.metaKey && !ev.ctrlKey && k === 'Enter') openDock('props');
    else if ((ev.metaKey || ev.ctrlKey) && ev.shiftKey && kl === 'd') openDock('repeat');
    else return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
  }, true);
}

// Dockers never keep the keyboard after a change: focus goes back to the canvas, so its shortcuts work.
function wireDock() {
  var side = $('#side');
  // Pressing a docker button keeps the focus where it was, so a typed value is still in its field when Apply runs.
  side.addEventListener('mousedown', function (ev) {
    if (dockAllowed() && ev.target.closest && ev.target.closest('button')) ev.preventDefault();
  });
  side.addEventListener('click', function () {
    var a = document.activeElement;
    if (dockAllowed() && a && a !== document.body && side.contains(a) && a.blur) a.blur();
  });
  // A typed number or text stays as typed until Apply (or Enter) uses it; checkboxes and menus refresh at once.
  side.addEventListener('change', function (ev) {
    var t = ev.target;
    if (!dockAllowed()) return;
    if (t.blur) t.blur();
    if (!(t.tagName === 'INPUT' && (t.type === 'text' || t.type === 'number'))) refreshAll();
  });
  side.addEventListener('keydown', function (ev) {
    if (dockAllowed() && ev.target.tagName === 'INPUT' && (ev.key === 'Enter' || ev.key === 'Escape')) ev.target.blur();
  });
  $$('#topbar [data-dock]').forEach(function (b) {
    b.addEventListener('click', function () { toggleDock(b.getAttribute('data-dock')); });
  });
  $$('#topbar [data-dock-tx]').forEach(function (b) {
    b.addEventListener('click', function () { openDock('transform', b.getAttribute('data-dock-tx')); });
  });
  $$('#side .dkx').forEach(function (b) {
    b.addEventListener('click', function () { closeDock(b.closest('[data-dock]').getAttribute('data-dock')); });
  });
  $$('#txTabs button').forEach(function (b) {
    b.addEventListener('click', function () { DK.tx = b.getAttribute('data-tx'); renderDocks(); saveDock(); });
  });
  // Buttons in dockers that run the same actions as the menus.
  $$('#side [data-act]').forEach(function (b) {
    b.addEventListener('click', function () {
      var fn = ACTIONS[b.getAttribute('data-act')];
      if (fn) fn();
      refreshAll();
    });
  });
  $('#posApply').onclick = posApply;
  // Enter in a position or size field applies it on the desktop.
  ['pX', 'pY'].forEach(function (id) {
    $('#' + id).addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && !isPhone()) posApply(); });
  });
  ['pW', 'pH'].forEach(function (id) {
    $('#' + id).addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && !isPhone()) sizeApply(); });
  });
  $('#szApply').onclick = sizeApply;
  $('#pgUnit').onchange = function () { S.units = this.value; refreshAll(); };
  $('#pgPortrait').onclick = function () { setOrientation(false); refreshAll(); };
  $('#pgLandscape').onclick = function () { setOrientation(true); refreshAll(); };
  // Double-clicking the fill or outline indicator opens Properties.
  ['indFill', 'indStroke'].forEach(function (id) {
    $('#' + id).addEventListener('dblclick', function () { openDock('props'); });
  });
}

var lastLandscape = null;
function onViewportResize() {
  var landscape = window.innerWidth > window.innerHeight;
  syncDpr();
  resizeStage();
  // Rotating a phone re-fits the page; a desktop window keeps its view.
  if (isPhone() && lastLandscape !== null && landscape !== lastLandscape) fitPage();
  lastLandscape = landscape;
}

function init() {
  setupCanvas();
  loadDock();
  renderDocks();
  var first = !loadAutosave();
  if (first) {
    var l = new paper.Layer();
    l.name = 'Layer 1';
    l.activate();
  }
  resizeStage();
  fitPage();
  lastLandscape = window.innerWidth > window.innerHeight;
  buildPalette();
  labelShortcuts();
  wireToolbar();
  wireMenus();
  wireExport();
  wireProps();
  wirePropBar();
  document.addEventListener('keydown', onCaptureKeys, true);
  wireLayerOrderKeys();
  wireStage();
  wireScrollbars();
  wireKeys();
  wireTextEdit();
  wireRulers();
  wireStagePointer();
  wireGuideDialog();
  watchDpr();
  window.addEventListener('resize', onViewportResize);
  window.addEventListener('orientationchange', function () { setTimeout(onViewportResize, 300); });
  wireTouch();
  wireSheets();
  wireDock();
  wireDockKeys();
  setTool('select');
  refreshAll();
  window.evoDraw = {
    S: S, snapshot: snapshot, restore: restore, setTool: setTool,
    select: function (items) { setSelection(items); },
    sel: function () { return S.selection; },
    // Read-only views of the ruler maths, for the tests.
    rulerInfo: function () { return rulerStep(S.units, zoom() * UNIT[S.units]); },
    unitPx: function () { return UNIT[S.units]; },
    refresh: function () { refreshAll(); },
    rulerLabel: function (v) { return rulerLabel(v, S.units, rulerStep(S.units, zoom() * UNIT[S.units]).L); }
  };
}

init();
})();
