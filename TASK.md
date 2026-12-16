# Task card: Evo Draw v1 — CorelDRAW-like vector editor (web, offline, macOS user)

Work only in /home/claude/evodraw. Deliver `src/index.html`, `src/app.css`, `src/app.js` plus `build.py`
that inlines CSS, `node_modules/paper/dist/paper-core.min.js` and app.js into ONE `dist/EvoDraw.html`
(no CDN, works from file://). Escape `</script` in inlined JS. Use Paper.js 0.12 (PaperScope, `paper.setup(canvas)`, plain JS, own event handling via paper.Tool).
UI language: Indonesian (short labels). Dark UI, clean, desktop-first; Mac shortcuts (Cmd) and Ctrl.

## Layout
Top menu/action bar (New, Open, Save, Import SVG, Export SVG, Export PNG, undo/redo, weld/trim/intersect, group/ungroup, order, align/distribute, flip).
Left toolbox. Center: canvas with a page (artboard, default A4 px at 96dpi; presets A4/A3/1080x1080/1920x1080/custom) on grey pasteboard.
Right panel: properties (X,Y,W,H numeric with aspect lock, rotation, fill with none toggle, stroke with none toggle, stroke width, opacity, cap/join, dash; text font/size; corner radius for rect; sides for polygon/star) and layers list (add, delete, rename, reorder, hide, lock, active layer).
Bottom: status bar (cursor position, zoom %, hint for active tool), color swatch palette (click = fill, right-click = stroke, like CorelDRAW).

## Tools (keys)
V Pick: click select (topmost, fill or stroke), shift multi-select, marquee, move, 8 resize handles (shift = keep ratio, alt = from center), rotate handle, double-click text to edit, double-click path -> node tool. Arrows nudge 1px, shift 10px.
A Node/Shape: show anchors and bezier handles; drag them; double-click segment adds node; Delete removes selected node; buttons: smooth/corner, close/open path.
B Pen (bezier): click = corner, drag = smooth with handles, click first point closes, Enter/Esc finishes.
P Freehand: draw then simplify.
R Rectangle, E Ellipse, G Polygon, S Star, L Line (shift constrains square/circle/45°; alt from center).
T Text: click to place, type (on-screen textarea overlay or prompt-free inline input).
I Eyedropper, H Hand (also space-drag), Z Zoom. Wheel pans, pinch / ctrl|cmd+wheel zooms around cursor.

## Commands
Undo/redo (Cmd+Z / Cmd+Shift+Z, >=100 steps), copy/cut/paste/duplicate (Cmd+C/X/V/D), select all, delete,
group (Cmd+G) / ungroup (Cmd+Shift+G), front/back/forward/backward, weld (unite) / trim (top cuts others, remove cutter) / intersect / exclude, combine into compound path,
align left/center/right/top/middle/bottom (to selection, or to page if one item), distribute H/V, flip H/V,
snap to grid toggle + grid show, simple snap to page edges/center.

## Files
Save/Open project as `.evodraw` JSON (page size, layers, items via exportJSON). Autosave to localStorage (try/catch) and restore.
Import SVG (and PNG/JPG as raster). Export SVG cropped to the page (page size, viewBox) and PNG at 1x/2x/4x, transparent option.
Selection overlay/handles and page background must NEVER appear in exports, saves, layers or undo snapshots.
Keep handle sizes constant on screen at any zoom. Keyboard shortcuts must be ignored while typing in inputs.

## Acceptance
`python3 build.py` produces dist/EvoDraw.html. Write `test.py` (Python playwright, chromium, headless) that opens it via file://, fails on any console/page error, draws rect+ellipse with mouse, welds them, undoes, draws a pen path, adds text, exports SVG (check no overlay in it), takes screenshot shot.png. Run until it passes. Report briefly what is done and anything not working — be honest.
