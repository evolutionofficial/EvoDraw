# Task card: phone layout (iPhone Safari) for Evo Draw
Work in /home/claude/evodraw (branch mobile-layout, do NOT commit or push). Edit only src/, test.py; run build.py.
Bug: at 390x844 the two toolbars and right panel cover the screen; canvas is gone, zoom shows 5%.
Desktop (>=900px wide) must look and behave exactly as now. Under 900px (and for landscape phones: max-height 500px):
- Top: ONE 44px bar: Evo Draw, undo, redo, "Menu" button, "Properti" button. Menu = scrollable bottom sheet with all other top-bar actions.
- Right panel = bottom sheet (max 60% height), closed by default, close button. Only one sheet open at a time.
- Toolbox = one horizontally scrollable row at bottom, buttons >=44px, no key letters. Colour palette = one scrollable row above it; long-press = stroke colour. Status text hidden.
- Canvas fills everything else (use 100dvh, safe-area insets). Re-size Paper view on resize/orientationchange and fit page to view on first load and on rotation.
- Touch: canvas has touch-action:none; one finger draws/moves with the active tool; two fingers pinch-zoom and pan WITHOUT drawing or leaving a stray object; handle hit radius >=22px for touch pointers; Teks tool opens keyboard; double-tap edits text.
- Inputs font-size 16px on phone (stops iOS zoom). No horizontal page scroll.
Test: add to test.py a Playwright context 390x844, has_touch, is_mobile: canvas visible >=55% of viewport height, sheets open/close, tap-drag draws a rectangle, two-finger pinch (CDP Input.dispatchTouchEvent) changes zoom and creates no item; save screenshot mobile.png. All old tests must still pass. Report honestly.
