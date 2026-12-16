# Task card: CorelDRAW-style top area
Work in /home/claude/evodraw (branch corel-menus; do NOT commit/push). Edit src/ and test.py, run build.py. Replace the two rows of text buttons with three rows. Reuse existing actions (do not rewrite features). Command names in English as in CorelDRAW; tooltips = "Name (shortcut) — short Indonesian explanation". Shortcut labels: ⌘ on Mac, Ctrl elsewhere.

Row 1 MENU BAR (compact dropdown menus; click opens, hover switches between open menus, Esc/outside click closes, keyboard arrows work, unavailable items greyed out, shortcuts shown right-aligned, separators, checkmarks for toggles):
 File: New, Open…, Save, Import… (SVG or image in one picker), Export SVG…, Export PNG… (the two Export items open a small dialog: area Page/Selection/All, PNG scale 1x/2x/4x, transparent)
 Edit: Undo, Redo, Cut, Copy, Paste, Duplicate, Step and Repeat…, Select All, Delete
 View: Zoom In, Zoom Out, Zoom to Page, Zoom to All, Rulers, Grid, Snap to Grid, Snap to Page
 Layout: Page Setup (size presets + custom), Add Layer
 Object: Group, Ungroup, Combine, submenu Order (To Front, Forward One, Back One, To Back), submenu Shaping (Weld, Trim, Intersect, Exclude), submenu Align and Distribute, Mirror Horizontal, Mirror Vertical, Convert to Curves
 Bitmaps: Convert to Bitmap…, Trace Bitmap…
 Text: Text tool, Edit Text, Convert to Curves
Row 2 STANDARD TOOLBAR: icon-only (inline SVG, 24 viewBox, currentColor, original drawings): New, Open, Save | Cut, Copy, Paste | Undo, Redo | Import, Export | zoom level combo (To Page, To All, 25/50/100/200/400%) | Show Rulers, Show Grid, Snap toggles (pressed state).
Row 3 PROPERTY BAR (fixed height so canvas never jumps; context sensitive, like CorelDRAW):
 nothing selected: page preset, page W/H, portrait/landscape, units, nudge distance, duplicate offset x/y
 one object: X, Y, W, H, scale % x/y with lock ratio, rotation angle, mirror H/V icons, outline width, To Front/To Back icons, Convert to Curves; plus polygon sides / star points / rect corner radius when relevant; for text: font, size, B, I, alignment; for bitmap: Trace Bitmap button
 2+ objects: X,Y,W,H, rotation, mirror, then ICONS for Group, Ungroup, Combine, Weld, Trim, Intersect, Exclude, Align, Distribute, To Front, To Back
 Shape icons must be recognisable (two overlapping shapes with the result shaded). Values accept comma or dot, Enter applies, undoable.
The right panel stays but remove nothing from it. Phone (<900px / max-height 500): keep the current single top bar; the Menu sheet shows these same menus as collapsible sections; property bar hidden.
No horizontal overflow at 1280px width. Keep all existing keyboard shortcuts.
Tests: open each menu and run representative items, context switching of property bar, weld via icon, edit X/W in property bar, export dialog, phone menu, no overflow at 1280. Update old tests that clicked removed buttons to use the new menus without weakening their assertions. Screenshots menus.png (1440x900, two objects selected, Object menu open with Shaping submenu), menus2.png (one object selected, menu closed); add to .gitignore. Report honestly.
