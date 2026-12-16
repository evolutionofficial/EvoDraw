# Task card: CorelDRAW-style dockers (desktop focus)
Work in /home/claude/evodraw (branch dockers; do NOT commit/push). Edit src/ and test.py, run build.py.
Desktop (>=900px): the permanent right properties panel goes away. By default only the colour palette is at the right edge and the canvas takes the freed width. Settings live in DOCKERS opened on demand, docked between the vertical scrollbar and the palette (~260px), each with title bar and close (X); several open = tabs in one column, like CorelDRAW. Open/closed state and active tab persisted (localStorage, try/catch).
New menu "Window" > Dockers with checkmarks, plus:
- Transformations (sub-tabs Position Alt+F7, Rotate Alt+F8, Scale and Mirror Alt+F9, Size Alt+F10, Skew): each with a "Copies" field and Apply; relative position checkbox.
- Step and Repeat (Ctrl+Shift+D)
- Align and Distribute
- Object Manager (layers: all current layer functions)
- Properties (Alt+Enter): fill (solid/gradient, HEX/RGB/CMYK), outline (colour, width, cap, join, dash), opacity, text settings, corner radius/sides
- Create Object (the current "Buat objek presisi")
- Trace Bitmap, Convert to Bitmap
- Page Setup (size, orientation, units)
Every control that exists in the current panel must still exist in some docker: list the mapping in your report. Menu items that used to reveal panel sections now open the matching docker. Double-clicking the Fill / Outline indicator in the status bar opens Properties (fill/outline). Dockers must not steal keyboard shortcuts from the canvas after Apply. Scrollbars, rulers, guides, pointer math stay correct when a docker opens/closes (resize canvas, keep view centre). No dedicated Delete button anywhere new.
Phone layout is frozen: do not redesign it; its "Properti" sheet must keep showing the same controls and old phone tests must pass.
Tests: default has no panel, each docker opens/works (run one action each), tabs/close, shortcuts, persistence, canvas width change with a correct click afterwards. All old tests pass (update only how controls are reached, no weakened assertions). Screenshots dock1.png (nothing open) and dock2.png (Transformations + Object Manager open), 1440x900, add to .gitignore. Report honestly.
