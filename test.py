#!/usr/bin/env python3
"""Acceptance tests for Evo Draw (headless Chromium via Playwright, file:// URL).

Fails on any console error or page error. Writes shot.png in the project root.
"""
import json
import math
import os
import re
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
HTML = 'file://' + os.path.join(ROOT, 'dist', 'EvoDraw.html')
SHOT = os.path.join(ROOT, 'shot.png')
MOBILE_SHOT = os.path.join(ROOT, 'mobile.png')
UI_SHOT = os.path.join(ROOT, 'ui.png')
UI_MOBILE_SHOT = os.path.join(ROOT, 'ui-mobile.png')
SCROLL_SHOT = os.path.join(ROOT, 'scroll.png')
MENUS_SHOT = os.path.join(ROOT, 'menus.png')
MENUS2_SHOT = os.path.join(ROOT, 'menus2.png')
MM = 96 / 25.4

results = []


def check(name, cond, detail=''):
    results.append((name, bool(cond), detail))
    print(('PASS' if cond else 'FAIL') + ': ' + name + (' ' + str(detail) if detail else ''))


def drag(pg, x1, y1, x2, y2):
    pg.mouse.move(x1, y1)
    pg.mouse.down()
    pg.mouse.move(x2, y2, steps=10)
    pg.mouse.up()


def click(pg, x, y):
    pg.mouse.move(x, y)
    pg.mouse.down()
    pg.mouse.up()


def paths(pg):
    return pg.evaluate("paper.project.getItems({class: paper.Path}).filter(function(i){return !i.isInsideCompound?true:true}).length")


def item_count(pg):
    return pg.evaluate("paper.project.layers.reduce(function(n,l){return n+l.children.length},0)")


def _re_vb(svg):
    """viewBox of an exported SVG as four floats, or None."""
    import re
    m = re.search(r'viewBox="([^"]+)"', svg)
    if not m:
        return None
    return [float(v) for v in m.group(1).split()]


def pick_page_point(pg, x_mm, y_mm):
    """Screen coordinates of a point on the page, given in mm from the top-left corner."""
    return pg.evaluate("""([x,y]) => {
        const p = paper.view.projectToView(new paper.Point(x*96/25.4, y*96/25.4));
        const r = document.getElementById('main').getBoundingClientRect();
        return [r.left + p.x, r.top + p.y];
    }""", [x_mm, y_mm])


def touch(cdp, steps):
    """Send raw touch events through CDP. steps: list of (type, [(id, x, y), ...])."""
    for kind, pts in steps:
        cdp.send('Input.dispatchTouchEvent', {
            'type': kind,
            'touchPoints': [{'x': x, 'y': y, 'id': i} for i, x, y in pts],
        })


def touch_glide(cdp, start, end, n=10):
    """One finger from start to end, in n steps, as a stream of touch events."""
    (x1, y1), (x2, y2) = start, end
    steps = [('touchStart', [(1, x1, y1)])]
    for k in range(1, n + 1):
        steps.append(('touchMove', [(1, x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n)]))
    steps.append(('touchEnd', []))
    touch(cdp, steps)


def menu_pick(pg, title, label):
    """Open a top menu by its title, then click an item whose text contains label (desktop menu bar)."""
    pg.click('#menubar .menu > .mtitle:text-is("%s")' % title)
    pg.click('#menubar .menu.open .dd .mi:has-text("%s")' % label)


DOCK_TITLE = {'transform': 'Transformations', 'repeat': 'Step and Repeat', 'align': 'Align and Distribute',
              'objects': 'Object Manager', 'props': 'Properties', 'create': 'Create Object', 'trace': 'Trace Bitmap',
              'convert': 'Convert to Bitmap', 'page': 'Page Setup'}


def dock_show(pg, key, tx=None):
    """Open a docker through Window > Dockers (if closed), make it the shown one, and pick a Transformations sub-tab."""
    if pg.get_attribute('#topbar [data-dock="%s"]' % key, 'aria-checked') != 'true':
        pg.click('#topbar .menu > .mtitle:text-is("Window")')
        pg.hover('#menubar .menu.open > .dd > .sub > .subt')   # a submenu opens on hover
        pg.click('#menubar .menu.open .sub.open > .dd > .mi[data-dock="%s"]' % key)
    elif not pg.evaluate("document.querySelector('#side [data-dock=\"%s\"]').classList.contains('dkact')" % key):
        pg.click('#dkTabs button:text-is("%s")' % DOCK_TITLE[key])
    if tx:
        pg.click('#txTabs button[data-tx="%s"]' % tx)


def export_file(pg, fmt, area, name):
    """Export through File > Export SVG/PNG… with the given area; returns the saved file's path."""
    menu_pick(pg, 'File', 'Export ' + fmt)
    pg.select_option('#exArea', area)
    with pg.expect_download() as dl:
        pg.click('#exGo')
    path = os.path.join(tempfile.mkdtemp(prefix='evo_'), name)
    dl.value.save_as(path)
    return path


def run_phone(browser):
    """Phone checks: iPhone-sized touch context. Returns the number of failed checks."""
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(400)
    cdp = ctx.new_cdp_session(pg)
    H = 844

    def box(sel):
        return pg.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", sel)

    def sheet_visible(sel):
        return pg.evaluate("(s) => getComputedStyle(document.querySelector(s)).visibility === 'visible'", sel)

    def items():
        return item_count(pg)

    main_h = box('#main')[3]
    check('phone: canvas is at least 55% of the viewport height', main_h >= 0.55 * H, (main_h, H))
    check('phone: no horizontal page scroll', pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
    check('phone: inputs are 16px (no iOS zoom)', pg.evaluate("getComputedStyle(document.querySelector('#cW')).fontSize") == '16px')
    check('phone: page fits the view on first load',
          pg.evaluate("paper.view.zoom * 794 <= window.innerWidth + 1 && paper.view.zoom > 0.2"), pg.evaluate("paper.view.zoom"))
    check('phone: status text hidden', not pg.evaluate("getComputedStyle(document.querySelector('#status')).display !== 'none'"))

    # Sheets: closed by default, one open at a time, close button works.
    check('phone: properties sheet closed by default', not sheet_visible('#side') and pg.evaluate("document.body.getAttribute('data-sheet')") is None)
    pg.tap('#btnProps')
    pg.wait_for_timeout(300)
    side = box('#side')
    check('phone: properties sheet opens from bottom, max 60% high',
          sheet_visible('#side') and abs(side[1] + side[3] - H) < 2 and side[3] <= 0.6 * H + 1, side)
    pg.tap('#btnMenu')
    pg.wait_for_timeout(300)
    check('phone: opening menu closes properties (one sheet at a time)',
          not sheet_visible('#side') and sheet_visible('#menuSheet'))
    menu = box('#menuSheet')
    check('phone: menu sheet max 60% high', menu[3] <= 0.6 * H + 1, menu)
    pg.tap('#menuSheet .sheetx')
    pg.wait_for_timeout(300)
    check('phone: menu closes with its close button', not sheet_visible('#menuSheet'))
    pg.tap('#btnProps')
    pg.wait_for_timeout(300)
    pg.tap('#side .sheetx')
    pg.wait_for_timeout(300)
    check('phone: properties closes with its close button', not sheet_visible('#side'))

    # Toolbox is one row at the bottom with 44px targets and no key letters.
    tools = box('#tools')
    tb = pg.evaluate("[...document.querySelectorAll('#tools button')].map(b => { const r = b.getBoundingClientRect(); return [r.width, r.height]; })")
    check('phone: toolbox is a bottom row', tools[1] > H * 0.8 and tools[2] > 300, tools)
    check('phone: toolbox buttons at least 44px', all(w >= 44 and h >= 44 for w, h in tb), tb[:3])
    check('phone: toolbox shows no key letters', pg.evaluate("[...document.querySelectorAll('#tools kbd')].every(k => getComputedStyle(k).display === 'none')"))

    # Tap-drag with the rectangle tool draws one rectangle.
    pg.tap('#tools [data-tool=rect]')
    before = items()
    a = pick_page_point(pg, 20, 20)
    b = pick_page_point(pg, 70, 50)
    touch_glide(cdp, a, b)
    kinds = pg.evaluate("paper.project.getItems({data: {kind: 'rect'}}).length")
    check('phone: one-finger drag draws a rectangle', items() == before + 1 and kinds >= 1, (before, items()))
    pg.keyboard.press('Control+z')
    pg.wait_for_timeout(100)

    # Two-finger pinch zooms and creates nothing, even after a drag already started.
    pg.tap('#tools [data-tool=rect]')
    before = items()
    z0 = pg.evaluate("paper.view.zoom")
    c = box('#main')
    cx, cy = c[0] + c[2] / 2, c[1] + c[3] / 2
    touch(cdp, [('touchStart', [(1, cx - 30, cy), (2, cx + 30, cy)])] +
          [('touchMove', [(1, cx - 30 - 6 * k, cy), (2, cx + 30 + 6 * k, cy)]) for k in range(1, 11)] +
          [('touchEnd', [])])
    z1 = pg.evaluate("paper.view.zoom")
    check('phone: two-finger pinch changes zoom', z1 > z0 * 1.5, (z0, z1))
    check('phone: pinch creates no item', items() == before, (before, items()))

    # Points are taken from the canvas centre: the pinch has zoomed the view.
    a = (cx - 80, cy + 40)
    b = (cx - 40, cy + 80)
    touch(cdp, [('touchStart', [(1, a[0], a[1])])] +
          [('touchMove', [(1, a[0] + (b[0] - a[0]) * k / 4, a[1] + (b[1] - a[1]) * k / 4)]) for k in range(1, 5)] +
          [('touchStart', [(1, b[0], b[1]), (2, cx - 30, cy)])] +
          [('touchMove', [(1, b[0], b[1]), (2, cx - 60, cy)]), ('touchMove', [(1, b[0], b[1]), (2, cx - 90, cy)])] +
          [('touchEnd', [])])
    check('phone: drag then second finger leaves no stray object', items() == before, (before, items()))
    pg.wait_for_timeout(100)

    # Text tool: a tap opens the keyboard (focused textarea); type and commit.
    pg.tap('#tools [data-tool=text]')
    pg.tap('#main', position={'x': 200, 'y': 300})
    pg.wait_for_timeout(150)
    focused = pg.evaluate("document.activeElement && document.activeElement.id")
    check('phone: text tool tap focuses the text field', focused == 'textEdit', focused)
    pg.keyboard.type('Sentuh')
    pg.keyboard.press('Control+Enter')
    pg.wait_for_timeout(100)
    texts = pg.evaluate("paper.project.getItems({class: paper.PointText}).map(function(t){return t.content})")
    check('phone: typed text is committed', 'Sentuh' in texts, texts)

    # Double tap on the text (a little above and right of its anchor) opens the editor again.
    pg.tap('#tools [data-tool=select]')
    mx, my = box('#main')[0], box('#main')[1]
    touch(cdp, [('touchStart', [(1, mx + 220, my + 290)]), ('touchEnd', []),
                ('touchStart', [(1, mx + 220, my + 290)]), ('touchEnd', [])])
    pg.wait_for_timeout(150)
    check('phone: double tap on text opens the text editor',
          pg.evaluate("!document.getElementById('textEdit').hidden"))
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(100)

    # Refit on rotation: swap the viewport and check the page still fits.
    pg.set_viewport_size({'width': 844, 'height': 390})
    pg.wait_for_timeout(200)
    pg.evaluate("window.dispatchEvent(new Event('orientationchange'))")
    pg.wait_for_timeout(500)
    fits = pg.evaluate("paper.view.zoom * 794 <= window.innerWidth + 1 && paper.view.zoom * 1123 <= paper.view.viewSize.height + 1")
    check('phone: page refits after rotation', fits, pg.evaluate("[paper.view.zoom, paper.view.viewSize.height]"))
    pg.set_viewport_size({'width': 390, 'height': 844})
    pg.wait_for_timeout(300)

    pg.evaluate("evoDraw.select([])")
    pg.tap('#tools [data-tool=select]')
    pg.wait_for_timeout(200)
    pg.screenshot(path=MOBILE_SHOT)
    pal = box('#pal')
    check('phone: palette is a narrow strip on the right edge', pal[0] + pal[2] > 389 and pal[2] <= 36, pal)
    check('phone: rulers hidden', pg.evaluate("getComputedStyle(document.getElementById('rulH')).display === 'none'"))
    check('phone: scrollbars hidden', pg.evaluate("['sbH','sbV'].every(function(i){return getComputedStyle(document.getElementById(i)).display === 'none'})"))
    check('phone: canvas does not run under the palette strip', box('#stage')[0] + box('#stage')[2] <= pal[0] + 1, (box('#stage'), pal))
    pg.set_viewport_size({'width': 390, 'height': 700})
    pg.wait_for_timeout(300)
    pg.screenshot(path=UI_MOBILE_SHOT)
    pg.set_viewport_size({'width': 390, 'height': 844})
    pg.wait_for_timeout(200)
    check('phone: no console or page errors', not errors, errors[:5])
    ctx.close()


VIEW_JS = "() => { const v = paper.view, b = v.bounds; return {z: v.zoom, cx: v.center.x, cy: v.center.y, l: b.left, t: b.top, w: b.width, h: b.height}; }"


def wheel(pg, **props):
    """Dispatch a synthetic WheelEvent on the stage at (clientX, clientY). Returns True if the page prevented it."""
    return pg.evaluate("""(o) => {
        const st = document.getElementById('stage');
        const ev = new WheelEvent('wheel', Object.assign({bubbles: true, cancelable: true}, o));
        return st.dispatchEvent(ev) === false;
    }""", props)


def stage_point(pg, x, y):
    """Screen point (inside the stage) as a document point, for checking that zoom keeps it fixed."""
    return pg.evaluate("""([x, y]) => {
        const rc = document.getElementById('stage').getBoundingClientRect();
        const p = paper.view.viewToProject(new paper.Point(x - rc.left, y - rc.top));
        return [p.x, p.y];
    }""", [x, y])


def frame(pg):
    """Wait for the app's next animation frame, where the scrollbars are repainted."""
    pg.evaluate("() => new Promise(function (r) { requestAnimationFrame(function () { requestAnimationFrame(r); }); })")


def bar_thumb(pg, horiz):
    frame(pg)
    sel = '#sbH' if horiz else '#sbV'
    return pg.evaluate("(s) => { const r = document.querySelector(s + ' .sbthumb').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", sel)


def track_box(pg, horiz):
    frame(pg)
    sel = '#sbH' if horiz else '#sbV'
    return pg.evaluate("(s) => { const r = document.querySelector(s + ' .sbtrack').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", sel)


def run_scroll(browser):
    """Scrollbars, wheel behaviour and ruler alignment at 1440x900."""
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(300)
    pg.evaluate("localStorage.clear()")
    pg.reload()
    pg.wait_for_timeout(400)
    pg.evaluate("evoDraw.select([])")
    # The docker column is shown so the layout checks below measure it (with no docker, the canvas takes its room).
    dock_show(pg, 'transform')
    # One object well off the page, so the scroll range is larger than the page.
    pg.evaluate("""() => { const r = new paper.Path.Rectangle(new paper.Point(-400, -300), new paper.Size(120, 80));
        r.fillColor = '#00ff00'; paper.view.update(); }""")
    pg.evaluate("window.dispatchEvent(new Event('resize'))")
    pg.wait_for_timeout(150)

    def v():
        return pg.evaluate(VIEW_JS)

    stage = pg.evaluate("(() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    main = pg.evaluate("(() => { const r = document.getElementById('main').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    sbh = pg.evaluate("(() => { const r = document.getElementById('sbH').getBoundingClientRect(); return [r.left, r.top, r.width, r.height, getComputedStyle(document.getElementById('sbH')).display]; })()")
    sbv = pg.evaluate("(() => { const r = document.getElementById('sbV').getBoundingClientRect(); return [r.left, r.top, r.width, r.height, getComputedStyle(document.getElementById('sbV')).display]; })()")
    side = pg.evaluate("(() => { const r = document.getElementById('side').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")

    # 1. Scrollbars are visible and sit outside the canvas; the canvas is resized to leave room for them.
    check('scrollbars: horizontal bar shown at canvas bottom', sbh[4] != 'none' and sbh[2] > 200 and abs(sbh[1] - (stage[1] + stage[3])) < 2, (sbh, stage))
    check('scrollbars: vertical bar shown between canvas and properties panel',
          sbv[4] != 'none' and sbv[3] > 200 and sbv[0] + sbv[2] <= side[0] + 1 and abs(sbv[0] - (stage[0] + stage[2])) < 2, (sbv, side, stage))
    check('scrollbars: canvas is resized, not covered', abs(main[2] - stage[2]) < 1 and abs(main[3] - stage[3]) < 1 and stage[1] + stage[3] <= sbh[1] + 1, (main, stage, sbh))
    check('scrollbars: thumbs have a size and a position', all(x > 0 for x in bar_thumb(pg, True)[2:]) and all(x > 0 for x in bar_thumb(pg, False)[2:]),
          (bar_thumb(pg, True), bar_thumb(pg, False)))

    # Rulers line up with the canvas: same left and top, and a tick sits at the page's top-left corner.
    rh = pg.evaluate("(() => { const r = document.getElementById('rulH').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    rv = pg.evaluate("(() => { const r = document.getElementById('rulV').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    check('rulers: aligned with canvas edges', abs(rh[0] - stage[0]) < 1 and abs(rh[2] - stage[2]) < 1 and abs(rv[1] - stage[1]) < 1 and abs(rv[3] - stage[3]) < 1,
          (rh, rv, stage))

    def ruler_ticks_at_origin():
        return pg.evaluate("""() => {
            const x0 = paper.view.projectToView(new paper.Point(0, 0));
            const dpr = window.devicePixelRatio || 1;
            const h = document.getElementById('rulH'), v = document.getElementById('rulV');
            const hd = h.getContext('2d').getImageData(0, 14 * dpr, h.width, 1).data;
            const vd = v.getContext('2d').getImageData(14 * dpr, 0, 1, v.height).data;
            const colHit = (c) => c >= 0 && hd[c * 4 + 3] > 0;
            const rowHit = (r) => r >= 0 && vd[r * 4 + 3] > 0;
            let okH = false, okV = false;
            for (let d = -2; d <= 2; d++) {
                if (colHit(Math.round(x0.x * dpr) + d)) okH = true;
                if (rowHit(Math.round(x0.y * dpr) + d)) okV = true;
            }
            return [okH, okV];
        }""")

    check('rulers: origin tick matches page corner at fit', ruler_ticks_at_origin() == [True, True], ruler_ticks_at_origin())

    # 2. Wheel over the canvas zooms about the cursor and keeps the point under it fixed.
    # Synthetic WheelEvent coordinates are whole pixels, so the test uses whole pixels too.
    cx, cy = round(stage[0] + stage[2] * 0.6), round(stage[1] + stage[3] * 0.4)
    z0 = v()['z']
    p_before = stage_point(pg, cx, cy)
    prevented = wheel(pg, deltaY=-100, clientX=cx, clientY=cy)
    z1 = v()['z']
    p_after = stage_point(pg, cx, cy)
    check('wheel: default is prevented', prevented)
    check('wheel: one notch zooms in about 15%', abs(z1 / z0 - 1.15) < 0.005, z1 / z0)
    check('wheel: point under cursor stays fixed while zooming',
          abs(p_before[0] - p_after[0]) < 1e-6 and abs(p_before[1] - p_after[1]) < 1e-6, (p_before, p_after))
    wheel(pg, deltaY=100, clientX=cx, clientY=cy)
    check('wheel: notch out returns to the same zoom', abs(v()['z'] - z0) < 1e-6 * z0, (v()['z'], z0))
    wheel(pg, deltaY=5000, clientX=cx, clientY=cy)
    check('wheel: a huge single event is clamped to one notch (out, 1/1.15)', abs(v()['z'] / z0 - 1 / 1.15) < 0.001, v()['z'] / z0)
    z_now = v()['z']
    wheel(pg, deltaY=5000, clientX=cx, clientY=cy)
    wheel(pg, deltaY=-5000, clientX=cx, clientY=cy)
    check('wheel: clamp is symmetric (out then in restores zoom)', abs(v()['z'] - z_now) < 1e-9 * z_now, (v()['z'], z_now))
    zt = v()['z']
    for _ in range(10):
        wheel(pg, deltaY=-3, clientX=cx, clientY=cy)
    check('wheel: trackpad-sized steps stay smooth (10 x 3px ~ 4.3%)', abs(v()['z'] / zt - 1.0432) < 0.003, v()['z'] / zt)

    # Real mouse wheel (trusted event) also zooms.
    z_real0 = v()['z']
    pg.mouse.move(cx, cy)
    pg.mouse.wheel(0, -100)
    pg.wait_for_timeout(120)
    check('wheel: real mouse wheel zooms', v()['z'] > z_real0 * 1.1, (z_real0, v()['z']))

    # Ctrl/Cmd+wheel and pinch: zoom, same as plain wheel.
    z0 = v()['z']
    p_before = stage_point(pg, cx, cy)
    wheel(pg, deltaY=-100, ctrlKey=True, clientX=cx, clientY=cy)
    p_after = stage_point(pg, cx, cy)
    check('ctrl+wheel zooms about the cursor', abs(v()['z'] / z0 - 1.15) < 0.005 and abs(p_before[0] - p_after[0]) < 1e-6, v()['z'] / z0)
    wheel(pg, deltaY=-100, metaKey=True, clientX=cx, clientY=cy)
    check('cmd+wheel zooms too', v()['z'] / z0 > 1.3, v()['z'] / z0)

    # deltaMode: lines count as ~33 px each, so 3 lines equal one notch.
    z0 = v()['z']
    wheel(pg, deltaY=-3, deltaMode=1, clientX=cx, clientY=cy)
    check('wheel: line-mode delta (3 lines) equals one notch', abs(v()['z'] / z0 - 1.15) < 0.01, v()['z'] / z0)

    # 3. Shift+wheel pans up/down only, zoom unchanged. Both delta variants (macOS moves deltaY into deltaX).
    z0, a0 = v(), v()
    prevented = wheel(pg, deltaY=120, shiftKey=True, clientX=cx, clientY=cy)
    a1 = v()
    check('shift+wheel: deltaY pans vertically', abs(a1['cy'] - a0['cy'] - 120 / a0['z']) < 1e-6 * max(1, abs(a0['cy'])) and abs(a1['cx'] - a0['cx']) < 1e-9 and a1['z'] == a0['z'] and prevented,
          (a0, a1))
    b0 = v()
    wheel(pg, deltaX=120, deltaY=0, shiftKey=True, clientX=cx, clientY=cy)
    b1 = v()
    check('shift+wheel: deltaX (macOS) pans vertically only', abs(b1['cy'] - b0['cy'] - 120 / b0['z']) < 1e-6 * max(1, abs(b0['cy'])) and abs(b1['cx'] - b0['cx']) < 1e-9 and b1['z'] == b0['z'], (b0, b1))

    # 4. Alt+wheel pans left/right only.
    c0 = v()
    wheel(pg, deltaY=120, altKey=True, clientX=cx, clientY=cy)
    c1 = v()
    check('alt+wheel: deltaY pans horizontally', abs(c1['cx'] - c0['cx'] - 120 / c0['z']) < 1e-6 * max(1, abs(c0['cx'])) and abs(c1['cy'] - c0['cy']) < 1e-9 and c1['z'] == c0['z'], (c0, c1))
    d0 = v()
    wheel(pg, deltaX=-120, deltaY=0, altKey=True, clientX=cx, clientY=cy)
    d1 = v()
    check('alt+wheel: deltaX pans horizontally (negative = left)', abs(d1['cx'] - d0['cx'] + 120 / d0['z']) < 1e-6 * max(1, abs(d0['cx'])) and d1['z'] == d0['z'], (d0, d1))

    # 5. Plain mostly-horizontal gesture pans; a vertical one zooms.
    e0 = v()
    wheel(pg, deltaX=80, deltaY=5, clientX=cx, clientY=cy)
    e1 = v()
    check('plain horizontal gesture pans left/right instead of zooming',
          e1['z'] == e0['z'] and abs(e1['cx'] - e0['cx'] - 80 / e0['z']) < 1e-6 * max(1, abs(e0['cx'])) and abs(e1['cy'] - e0['cy']) < 1e-9, (e0, e1))
    wheel(pg, deltaX=2, deltaY=50, clientX=cx, clientY=cy)
    check('plain mostly vertical gesture still zooms', v()['z'] != e1['z'])
    pg.evaluate("evoDraw.select([])")

    # Dragging each scrollbar thumb pans.
    pg.evaluate("paper.view.center = new paper.Point(0, 0); evoDraw.select([])")  # select() redraws the app's bars
    z_drag0 = v()['z']
    th = bar_thumb(pg, True)
    before = v()
    pg.mouse.move(th[0] + th[2] / 2, th[1] + th[3] / 2)
    pg.mouse.down()
    pg.mouse.move(th[0] + th[2] / 2 + 40, th[1] + th[3] / 2, steps=8)
    pg.mouse.up()
    after = v()
    th2 = bar_thumb(pg, True)
    check('horizontal thumb drag pans right', after['cx'] > before['cx'] + 1 and abs(after['cy'] - before['cy']) < 1e-9 and after['z'] == z_drag0 and th2[0] > th[0] + 10,
          (before['cx'], after['cx'], th[0], th2[0]))
    th = bar_thumb(pg, False)
    before = v()
    pg.mouse.move(th[0] + th[2] / 2, th[1] + th[3] / 2)
    pg.mouse.down()
    pg.mouse.move(th[0] + th[2] / 2, th[1] + th[3] / 2 + 40, steps=8)
    pg.mouse.up()
    after = v()
    th2 = bar_thumb(pg, False)
    check('vertical thumb drag pans down', after['cy'] > before['cy'] + 1 and abs(after['cx'] - before['cx']) < 1e-9 and after['z'] == z_drag0 and th2[1] > th[1] + 10,
          (before['cy'], after['cy'], th[1], th2[1]))

    # Arrow buttons: one click moves 40 screen px.
    before = v()
    pg.click('#sbV .sba[data-dir="-1"]')
    after = v()
    check('vertical up arrow moves view 40 px up', abs((after['cy'] - before['cy']) + 40 / before['z']) < 1e-6 * max(1, abs(before['cy'])) and after['cx'] == before['cx'], (before['cy'], after['cy']))
    before = v()
    pg.click('#sbH .sba[data-dir="1"]')
    after = v()
    check('horizontal right arrow moves view 40 px right', abs((after['cx'] - before['cx']) - 40 / before['z']) < 1e-6 * max(1, abs(before['cx'])) and after['cy'] == before['cy'], (before['cx'], after['cx']))

    # Track click pages towards the click.
    tk = track_box(pg, False)
    th = bar_thumb(pg, False)
    before = v()
    if th[1] + th[3] < tk[1] + tk[3] - 20:
        pg.mouse.click(tk[0] + tk[2] / 2, tk[1] + tk[3] - 4)
        after = v()
        check('vertical track click below the thumb pages down 90% of the view',
              abs((after['cy'] - before['cy']) - 0.9 * before['h']) < 1e-6 * max(1, abs(before['cy'])), (before['h'], after['cy'] - before['cy']))
    else:
        check('vertical track click below the thumb pages down 90% of the view', False, ('thumb already at bottom', th, tk))

    # Thumb stays inside its track however far the view goes.
    for _ in range(40):
        pg.click('#sbV .sba[data-dir="1"]')
    th = bar_thumb(pg, False); tk = track_box(pg, False)
    check('thumb stays inside the track at the far end', th[1] >= tk[1] - 1 and th[1] + th[3] <= tk[1] + tk[3] + 1, (th, tk))

    # Thumb size follows zoom and edits.
    pg.evaluate("paper.view.center = new paper.Point(0, 0); evoDraw.select([])")  # select() redraws the app's bars
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(120)
    h_before = bar_thumb(pg, False)[3]
    wheel(pg, deltaY=-300, clientX=cx, clientY=cy)
    pg.wait_for_timeout(120)
    h_zoom = bar_thumb(pg, False)[3]
    check('thumb grows when zooming out and shrinks when zooming in', h_zoom != h_before and bar_thumb(pg, False)[3] > 0, (h_before, h_zoom))
    w_before = bar_thumb(pg, True)[2]
    pg.evaluate("""() => { const r = new paper.Path.Rectangle(new paper.Point(20000, 0), new paper.Size(200, 200)); r.fillColor = '#ff0000'; evoDraw.select([]); }""")
    pg.wait_for_timeout(150)
    w_after = bar_thumb(pg, True)[2]
    check('thumb shrinks when an object is added far away', w_after < w_before - 1, (w_before, w_after))
    pg.evaluate("evoDraw.select([])")
    pg.evaluate("""() => { paper.project.getItems({class: paper.Path}).forEach(function (p) { if (p.bounds.left > 10000) p.remove(); }); evoDraw.select([]); }""")
    pg.wait_for_timeout(150)
    check('thumb grows back after the object is removed', abs(bar_thumb(pg, True)[2] - w_before) < 2, (w_before, bar_thumb(pg, True)[2]))

    # Resizing the window: the canvas and the horizontal track follow the new width.
    tw0 = track_box(pg, True)[2]
    pg.set_viewport_size({'width': 1200, 'height': 800})
    pg.wait_for_timeout(200)
    tw1 = track_box(pg, True)[2]
    st_w = pg.evaluate("document.getElementById('stage').getBoundingClientRect().width")
    cv_w = pg.evaluate("document.getElementById('main').getBoundingClientRect().width")
    check('resize: canvas and horizontal track follow the window width', tw1 < tw0 - 100 and abs(st_w - cv_w) < 1, (tw0, tw1, st_w, cv_w))
    pg.set_viewport_size({'width': 1440, 'height': 900})
    pg.wait_for_timeout(200)

    # Rulers follow pan and zoom: the origin tick is still on the page corner.
    pg.evaluate("evoDraw.select([])")
    menu_pick(pg, 'View', 'Zoom to Page')
    pg.wait_for_timeout(120)
    wheel(pg, deltaY=-100, clientX=cx, clientY=cy)
    wheel(pg, deltaY=-60, shiftKey=True, clientX=cx, clientY=cy)
    wheel(pg, deltaY=-60, altKey=True, clientX=cx, clientY=cy)
    pg.wait_for_timeout(120)
    check('rulers: origin tick matches page corner after pan and zoom', ruler_ticks_at_origin() == [True, True], ruler_ticks_at_origin())
    menu_pick(pg, 'View', 'Zoom to Page')
    pg.wait_for_timeout(150)
    pg.screenshot(path=SCROLL_SHOT)

    check('scroll: no console or page errors', not errors, errors[:5])
    ctx.close()


def mi_disabled(pg, label, index=0):
    """Whether the index-th menu item (or property-bar button) whose text contains label is disabled."""
    return pg.evaluate("""([l, i]) => {
        const all = [...document.querySelectorAll('#topbar button')].filter(b => b.textContent.includes(l) || b.getAttribute('aria-label') === l);
        return all[i] ? all[i].disabled : null;
    }""", [label, index])


def png_size(path):
    with open(path, 'rb') as f:
        head = f.read(24)
    return int.from_bytes(head[16:20], 'big'), int.from_bytes(head[20:24], 'big')


def add_rect(pg, x, y, w, h, fill=None):
    """Add a rectangle in project pixels and return its index in the layer; keeps the selection unchanged."""
    return pg.evaluate("""([x, y, w, h, f]) => {
        const r = new paper.Path.Rectangle(new paper.Point(x, y), new paper.Size(w, h));
        r.fillColor = f; return r.index; }""", [x, y, w, h, fill])


def run_menus(browser):
    """Menu bar, property bar, export dialog and rulers at 1440x900 (desktop)."""
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(300)
    pg.evaluate("localStorage.clear()")
    pg.reload()
    pg.wait_for_timeout(400)

    check('Undo is greyed out with nothing to undo', mi_disabled(pg, 'Undo', 0) is True, mi_disabled(pg, 'Undo', 0))

    # 1. Menu bar layout and behaviour.
    titles = pg.evaluate("[...document.querySelectorAll('#menubar .menu > .mtitle')].map(b => b.textContent)")
    check('menu bar has File, Edit, View, Layout, Object, Bitmaps, Text, Window', titles == ['File', 'Edit', 'View', 'Layout', 'Object', 'Bitmaps', 'Text', 'Window'], titles)
    pg.click('#menubar .menu > .mtitle:text-is("File")')
    check('clicking a menu title opens its dropdown', pg.is_visible('#menubar .menu.open .dd .mi:has-text("Export SVG")'))
    pg.hover('#menubar .menu > .mtitle:text-is("Edit")')
    check('hovering another title switches the open menu', pg.evaluate("document.querySelector('#menubar .menu.open > .mtitle').textContent") == 'Edit')
    pg.click('#menubar .menu > .mtitle:text-is("Edit")')
    check('clicking the open title closes the menu', pg.evaluate("document.querySelectorAll('#menubar .menu.open').length") == 0)
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    pg.keyboard.press('Escape')
    check('Esc closes the menu and returns focus to its title',
          pg.evaluate("document.querySelectorAll('#menubar .menu.open').length") == 0 and
          pg.evaluate("document.activeElement.textContent") == 'View')
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    pg.mouse.click(700, 500)
    check('a click outside closes the menu', pg.evaluate("document.querySelectorAll('#menubar .menu.open').length") == 0)

    # Keyboard: Right opens the next menu, Down moves through items, Enter runs one.
    pg.click('#menubar .menu > .mtitle:text-is("Layout")')
    pg.keyboard.press('ArrowDown')
    check('arrow down focuses the first menu item', pg.evaluate("document.activeElement.textContent.includes('Page Setup')"))
    pg.keyboard.press('ArrowDown')
    layers_before = pg.evaluate("paper.project.layers.length")
    pg.keyboard.press('Enter')
    check('keyboard: Enter runs Add Layer', pg.evaluate("paper.project.layers.length") == layers_before + 1, layers_before)
    pg.click('#menubar .menu > .mtitle:text-is("Layout")')
    pg.keyboard.press('ArrowRight')
    check('arrow right moves to the next menu (Object)', pg.evaluate("document.querySelector('#menubar .menu.open > .mtitle').textContent") == 'Object')
    pg.keyboard.press('Escape')

    # 2. Disabled items are greyed out when they cannot run.
    check('Cut and Delete are greyed out with nothing selected', mi_disabled(pg, 'Cut', 0) is True and mi_disabled(pg, 'Delete', 0) is True)

    # 3. Shortcut labels follow the platform (Ctrl on this machine) and tooltips use the same labels.
    k = pg.inner_text('#menubar .menu > .mtitle:text-is("File") + .dd .mi:has-text("New") .kb')
    check('menu shortcut shows Ctrl+N off the Mac', k == 'Ctrl+N', k)
    tip = pg.get_attribute('#stdbar button[data-act=save]', 'title')
    check('toolbar tooltip has name, shortcut and Indonesian text', tip == 'Save (Ctrl+S) — Simpan dokumen', tip)
    tips = pg.evaluate("[...document.querySelectorAll('#stdbar button, #propbar button')].map(b => b.title).filter(t => t.includes('Cmd'))")
    check('no tooltip still shows Cmd off the Mac', not tips, tips[:3])

    # 4. Edit menu and rest of the toolbar actions (rectangle drawn, then copy, paste, duplicate, select all, delete).
    pg.evaluate("evoDraw.select([])")
    add_rect(pg, 100, 100, 120, 80, '#ff0000')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    pg.wait_for_timeout(50)
    check('Undo enabled after an edit', mi_disabled(pg, 'Undo', 0) is False)
    menu_pick(pg, 'Edit', 'Duplicate')
    check('Edit > Duplicate adds one object', item_count(pg) == 2, item_count(pg))
    menu_pick(pg, 'Edit', 'Select All')
    check('Edit > Select All selects every object', len(pg.evaluate("evoDraw.sel()")) == 2)
    menu_pick(pg, 'Edit', 'Delete')
    check('Edit > Delete removes the selection', item_count(pg) == 0, item_count(pg))
    menu_pick(pg, 'Edit', 'Undo')
    check('Edit > Undo restores the deleted objects', item_count(pg) == 2, item_count(pg))
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    menu_pick(pg, 'Edit', 'Copy')
    menu_pick(pg, 'Edit', 'Paste')
    check('Edit > Copy then Paste adds an object', item_count(pg) == 3, item_count(pg))

    # 5. Object menu: Order submenu, Shaping submenu (greyed for one object), Align submenu.
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    pg.click('#menubar .menu > .mtitle:text-is("Object")')
    pg.hover('#menubar .menu.open .subt:has-text("Shaping")')
    check('Shaping submenu opens on hover', pg.evaluate("document.querySelector('#menubar .sub.open .subt').textContent.includes('Shaping')"))
    check('Weld is greyed out for one object', pg.evaluate("[...document.querySelectorAll('#menubar .mi[data-act=weld]')][0].disabled") is True)
    pg.keyboard.press('Escape')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])")
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])")
    top_before = pg.evaluate("paper.project.getItems({class: paper.Path})[0].index")
    pg.click('#menubar .menu > .mtitle:text-is("Object")')
    pg.hover('#menubar .menu.open .subt:has-text("Order")')
    pg.click('#menubar .menu.open .sub.open .mi:has-text("To Back")')
    check('Object > Order > To Back moves the selection to the back', pg.evaluate("evoDraw.sel()[0].index") == 0, (top_before, pg.evaluate("evoDraw.sel()[0].index")))
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])")
    menu_pick(pg, 'Object', 'Mirror Horizontal')
    check('Object > Mirror Horizontal keeps both objects', len(pg.evaluate("evoDraw.sel()")) == 2)

    # 6. Layout > Page Setup reveals the page section (and clears the selection); View toggles.
    pg.click('#menubar .menu > .mtitle:text-is("Layout")')
    pg.click('#menubar .menu.open .mi:has-text("Page Setup")')
    check('Page Setup clears the selection and shows the page section',
          pg.evaluate("evoDraw.sel().length") == 0 and pg.evaluate("document.getElementById('secPage').offsetParent !== null"))
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    check('Rulers is checked by default', pg.get_attribute('#menubar .mi[data-tog=showRulers]', 'aria-checked') == 'true')
    pg.click('#menubar .menu.open .mi[data-tog=showRulers]')
    stage_w = pg.evaluate("document.getElementById('stage').getBoundingClientRect().width")
    check('unticking Rulers hides them and gives the canvas their space',
          pg.evaluate("getComputedStyle(document.getElementById('rulH')).display") == 'none' and stage_w > 1000, stage_w)
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    pg.click('#menubar .menu.open .mi[data-tog=showRulers]')
    check('Rulers can be shown again', pg.evaluate("getComputedStyle(document.getElementById('rulH')).display") != 'none')
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    z0 = pg.evaluate("paper.view.zoom")
    pg.click('#menubar .menu.open .mi:has-text("Zoom In")')
    z1 = pg.evaluate("paper.view.zoom")
    pg.click('#menubar .menu > .mtitle:text-is("View")')
    pg.click('#menubar .menu.open .mi:has-text("Zoom to Page")')

    # Zoom combo on the standard toolbar.
    pg.select_option('#zoomSel', '200')
    check('zoom combo 200 % sets zoom to 2', abs(pg.evaluate("paper.view.zoom") - 2) < 0.001, pg.evaluate("paper.view.zoom"))
    pg.select_option('#zoomSel', 'page')
    check('zoom combo To Page fits the page', pg.evaluate("paper.view.zoom * 794 <= paper.view.viewSize.width + 1"))
    check('View > Zoom In raises the zoom', z1 > z0, (z0, z1))

    # 7. Property bar contexts: nothing / one / several / text / bitmap.
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(50)
    check('property bar: nothing selected shows page fields', pg.get_attribute('#propbar', 'data-ctx') == 'none' and pg.is_visible('#pbPreset')
          and not pg.is_visible('#pbX'))
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    pg.wait_for_timeout(50)
    check('property bar: one object shows X, scale and outline, not the page fields',
          pg.get_attribute('#propbar', 'data-ctx') == 'one' and pg.is_visible('#pbX') and pg.is_visible('#pbScW')
          and pg.is_visible('#pbStroke') and not pg.is_visible('#pbPreset') and not pg.is_visible('#pbFont'))
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])")
    pg.wait_for_timeout(50)
    check('property bar: several objects show group, weld and align icons',
          pg.get_attribute('#propbar', 'data-ctx') == 'multi' and pg.is_visible('#propbar button[data-act=group]')
          and pg.is_visible('#propbar button[data-act=weld]') and pg.is_visible('#pbAlignMenu') and pg.is_visible('#pbDistrMenu')
          and not pg.is_visible('#pbScW'))
    pg.evaluate("evoDraw.select([])")
    pg.click('#tools [data-tool=text]')
    click(pg, *pick_page_point(pg, 30, 260))
    pg.keyboard.type('Uji')
    pg.keyboard.press('Control+Enter')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.PointText})[0]])")
    pg.wait_for_timeout(50)
    check('property bar: text shows font, size, B, I and alignment',
          pg.is_visible('#pbFont') and pg.is_visible('#pbSize') and pg.is_visible('#pbBold') and pg.is_visible('#pbAlign'))
    pg.click('#pbBold')
    check('property bar B button makes the text bold', pg.evaluate("evoDraw.sel()[0].fontWeight") == 'bold')
    pg.evaluate("evoDraw.select([])")
    pg.click('#tools [data-tool=select]')

    # 8. Editing X and W in the property bar: comma and dot, Enter applies, undoable.
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    pg.wait_for_timeout(50)
    pg.fill('#pbX', '20')
    pg.press('#pbX', 'Enter')
    left = pg.evaluate("evoDraw.sel()[0].bounds.left")
    check('property bar X moves the object to 20 mm', abs(left - 20 * MM) < 0.5, left)
    w_before = pg.evaluate("evoDraw.sel()[0].bounds.width")
    sel_idx = pg.evaluate("paper.project.getItems({class: paper.Path}).indexOf(evoDraw.sel()[0])")
    pg.fill('#pbW', '12,5')
    pg.press('#pbW', 'Enter')
    check('property bar W "12,5" sets width to 12.5 mm', abs(pg.evaluate("evoDraw.sel()[0].bounds.width") - 12.5 * MM) < 0.5)
    pg.keyboard.press('Control+z')
    # Undo clears the selection, so read the rectangle from the project.
    w_after = pg.evaluate("paper.project.getItems({class: paper.Path})[%d].bounds.width" % sel_idx)
    check('property bar W edit is undone by Ctrl+Z', abs(w_after - w_before) < 0.5, (w_before, w_after))

    # 9. Property bar: nudge and duplicate offset; orientation.
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(50)
    pg.fill('#pbDupX', '5')
    pg.press('#pbDupX', 'Enter')
    pg.fill('#pbDupY', '0')
    pg.press('#pbDupY', 'Enter')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    x0 = pg.evaluate("evoDraw.sel()[0].bounds.left")
    menu_pick(pg, 'Edit', 'Duplicate')
    dx = pg.evaluate("evoDraw.sel()[0].bounds.left") - x0
    check('duplicate offset from the property bar (5 mm in x)', abs(dx - 5 * MM) < 0.5, dx / MM)
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(50)
    pg.click('#pbLandscape')
    check('landscape makes the page wider than tall', pg.evaluate("evoDraw.S.pageW > evoDraw.S.pageH"))
    pg.click('#pbPortrait')
    check('portrait restores the page', pg.evaluate("evoDraw.S.pageW < evoDraw.S.pageH"))
    pg.fill('#pbNudge', '2')
    pg.press('#pbNudge', 'Enter')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    nx = pg.evaluate("evoDraw.sel()[0].bounds.left")
    pg.keyboard.press('ArrowRight')
    check('arrow key nudges by the nudge distance (2 mm)', abs(pg.evaluate("evoDraw.sel()[0].bounds.left") - nx - 2 * MM) < 0.5)
    pg.evaluate("evoDraw.select([])")

    # 10. Bitmaps and Text menus are greyed out unless the selection allows them.
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    check('Convert to Bitmap enabled for vectors, Trace Bitmap greyed', mi_disabled(pg, 'Convert to Bitmap', 0) is False and mi_disabled(pg, 'Trace Bitmap', 0) is True)
    pg.evaluate("evoDraw.select([])")

    # 11. Export dialog: area, scale, transparent; Cancel and Esc close it.
    menu_pick(pg, 'File', 'Export PNG')
    check('Export PNG opens the dialog with scale and transparent', pg.is_visible('#exDlg') and pg.is_visible('#pngScale') and pg.is_visible('#pngTransparent'))
    pg.click('#exCancel')
    check('Cancel closes the export dialog', not pg.is_visible('#exDlg'))
    menu_pick(pg, 'File', 'Export SVG')
    check('Export SVG hides the PNG-only fields', pg.is_visible('#exDlg') and not pg.is_visible('#pngScale'))
    pg.keyboard.press('Escape')
    check('Esc closes the export dialog', not pg.is_visible('#exDlg'))
    menu_pick(pg, 'File', 'Export PNG')
    pg.select_option('#pngScale', '2')
    pg.check('#pngTransparent')
    pg.select_option('#exArea', 'page')
    with pg.expect_download() as dl:
        pg.click('#exGo')
    png_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'page2x.png')
    dl.value.save_as(png_path)
    pw, ph = png_size(png_path)
    check('PNG export at 2x is twice the page size', (pw, ph) == (794 * 2, 1123 * 2), (pw, ph))
    check('PNG export file name carries the scale', dl.value.suggested_filename.endswith('-2x.png'), dl.value.suggested_filename)

    # 12. Import picker accepts SVG and images; an SVG file becomes vector objects.
    accept = pg.get_attribute('#fileImport', 'accept')
    check('one import picker takes SVG and PNG/JPG', 'svg' in accept and 'png' in accept and 'jpg' in accept, accept)
    svg_dir = tempfile.mkdtemp(prefix='evo_')
    svg_file = os.path.join(svg_dir, 'in.svg')
    with open(svg_file, 'w', encoding='utf-8') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40" viewBox="0 0 60 40"><rect x="5" y="5" width="50" height="30" fill="#00ff00"/></svg>')
    pg.evaluate("evoDraw.select([])")
    before = item_count(pg)
    pg.set_input_files('#fileImport', svg_file)
    pg.wait_for_timeout(300)
    check('import picker turns an SVG into objects', item_count(pg) > before, (before, item_count(pg)))

    # 13. Standard toolbar toggles show their pressed state.
    pg.click('#stdbar button[data-tog=snapPage]')
    on = pg.get_attribute('#stdbar button[data-tog=snapPage]', 'aria-pressed')
    check('snap-to-page toggle in the standard toolbar shows pressed and sets the snap',
          on == 'true' and pg.evaluate("evoDraw.S.snapPage") is True, on)
    pg.click('#stdbar button[data-tog=snapPage]')

    # 14. No horizontal overflow at 1280 px, and the property bar does not move the canvas.
    pg.set_viewport_size({'width': 1280, 'height': 800})
    pg.wait_for_timeout(150)
    body_h = []
    for setup in ["evoDraw.select([])", "evoDraw.select([paper.project.getItems({class: paper.Path})[0]])",
                  "evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])",
                  "evoDraw.select([paper.project.getItems({class: paper.PointText})[0]])"]:
        pg.evaluate(setup)
        pg.wait_for_timeout(50)
        body_h.append(pg.evaluate("Math.round(document.getElementById('stage').getBoundingClientRect().top)"))
        ov = pg.evaluate("(function(){var p=document.getElementById('propbar');return [p.scrollWidth, p.clientWidth, document.documentElement.scrollWidth, document.documentElement.clientWidth]})()")
        check('no overflow at 1280 px in property context %s' % setup[:22], ov[0] <= ov[1] + 1 and ov[2] <= ov[3] + 1, ov)
    check('property bar keeps the canvas in place in every context', len(set(body_h)) == 1, body_h)
    pg.set_viewport_size({'width': 1440, 'height': 900})
    pg.wait_for_timeout(150)

    # 15. Screenshots for the README-style check: menus.png (Object menu with Shaping) and menus2.png.
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0], paper.project.getItems({class: paper.Path})[1]])")
    pg.wait_for_timeout(50)
    pg.click('#menubar .menu > .mtitle:text-is("Object")')
    pg.hover('#menubar .menu.open .subt:has-text("Shaping")')
    pg.wait_for_timeout(150)
    pg.screenshot(path=MENUS_SHOT)
    pg.keyboard.press('Escape')
    pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.Path})[0]])")
    pg.wait_for_timeout(150)
    pg.screenshot(path=MENUS2_SHOT)

    check('menus: no console or page errors', not errors, errors[:5])
    ctx.close()


def run_phone_menus(browser):
    """Phone: the Menu sheet shows the same menus as collapsible sections; the bars are hidden."""
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True, accept_downloads=True)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(400)
    H = 844

    def visible(sel):
        return pg.is_visible(sel)

    check('phone: standard toolbar and property bar are hidden', not visible('#stdbar') and not visible('#propbar'))
    pg.tap('#btnMenu')
    pg.wait_for_timeout(300)
    check('phone: Menu sheet lists the seven menus as sections',
          visible('#menuSheet') and pg.evaluate("[...document.querySelectorAll('#menubar .menu > .mtitle')].filter(function(t){return getComputedStyle(t.parentNode).display !== 'none'}).length") == 7)
    menu = pg.evaluate("(() => { const r = document.getElementById('menuSheet').getBoundingClientRect(); return [r.top, r.height]; })()")
    check('phone: Menu sheet at most 60% high', menu[1] <= 0.6 * H + 1, menu)
    check('phone: menu sections start collapsed', pg.evaluate("document.querySelectorAll('#menubar .menu.open').length") == 0)

    pg.tap('#menubar .menu > .mtitle:text-is("Edit")')
    pg.wait_for_timeout(100)
    check('phone: tapping a section title expands it', visible('#menubar .menu.open .dd .mi:has-text("Duplicate")'))
    pg.tap('#menubar .menu > .mtitle:text-is("File")')
    pg.wait_for_timeout(100)
    check('phone: opening one section collapses the others',
          pg.evaluate("[...document.querySelectorAll('#menubar .menu.open > .mtitle')].map(b => b.textContent)") == ['File'])
    sizes = pg.evaluate("[...document.querySelectorAll('#menubar .menu.open .dd .mi')].map(b => b.getBoundingClientRect().height)")
    check('phone: menu rows are at least 44 px tall', sizes and min(sizes) >= 44, min(sizes) if sizes else None)

    pg.tap('#menubar .menu.open .dd .mi:has-text("Export PNG")')
    pg.wait_for_timeout(300)
    check('phone: choosing Export PNG closes the Menu sheet and opens the export dialog',
          not visible('#menuSheet') and visible('#exDlg') and visible('#pngScale'))
    pg.tap('#exCancel')
    check('phone: export dialog closes with Cancel', not visible('#exDlg'))

    pg.tap('#btnMenu')
    pg.wait_for_timeout(200)
    pg.tap('#menubar .menu > .mtitle:text-is("Object")')
    pg.tap('#menubar .menu.open .subt:has-text("Shaping")')
    pg.wait_for_timeout(100)
    check('phone: a submenu expands inside its section', visible('#menubar .sub.open .dd .mi:has-text("Weld")'))
    pg.tap('#menuSheet .sheetx')
    pg.wait_for_timeout(300)
    check('phone: Menu sheet closes with its close button', not visible('#menuSheet'))

    check('phone: no horizontal page scroll', pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
    check('phone: no console or page errors', not errors, errors[:5])
    ctx.close()


GUIDES_SHOT = os.path.join(ROOT, 'guides.png')
TICK_ROW = 19          # CSS row/column inside every tick class (minor ticks reach 4 px in from the edge)

TICK_JS = """(axis) => {
    const dpr = window.devicePixelRatio || 1, v = paper.view, o = evoDraw.S.origin;
    const info = evoDraw.rulerInfo(), U = evoDraw.unitPx(), m = info.m;
    const h = axis === 'h';
    const cv = document.getElementById(h ? 'rulH' : 'rulV'), ctx = cv.getContext('2d');
    const line = h ? ctx.getImageData(0, Math.floor(%d * dpr), cv.width, 1).data
                   : ctx.getImageData(Math.floor(%d * dpr), 0, 1, cv.height).data;
    const n = h ? cv.width : cv.height, found = new Set();
    for (let i = 0; i < n; i++) if (line[i * 4 + 3] > 0) found.add(i);
    const size = h ? cv.clientWidth : cv.clientHeight, exp = new Set();
    const b = v.bounds, lo = h ? b.left : b.top, hi = h ? b.right : b.bottom, org = h ? o.x : o.y;
    for (let k = Math.floor((lo - org) / (m * U)) - 2; k <= Math.ceil((hi - org) / (m * U)) + 2; k++) {
        const p = new paper.Point(h ? org + k * m * U : 0, h ? 0 : org + k * m * U);
        const s = h ? v.projectToView(p).x : v.projectToView(p).y;
        if (s < 0 || s > size) continue;
        exp.add(Math.floor(s * dpr));
    }
    return { missing: [...exp].filter(c => !found.has(c)), extra: [...found].filter(c => !exp.has(c)), n: exp.size };
}""" % (TICK_ROW, TICK_ROW)


def tick_check(pg, axis):
    frame(pg)
    r = pg.evaluate(TICK_JS, axis)
    return (not r['missing'] and not r['extra'] and r['n'] > 2), r


def new_doc(browser, dpr=1.0, w=1440, h=900, accept=True):
    """A fresh document at the given size: no objects, no guides, page fitted."""
    ctx = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=dpr, accept_downloads=accept)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(300)
    pg.evaluate("localStorage.clear()")
    pg.reload()
    pg.wait_for_timeout(400)
    pg.evaluate("""() => { paper.project.activeLayer.removeChildren(); evoDraw.select([]);
        evoDraw.S.guides = {h: [], v: []}; evoDraw.S.origin = {x: 0, y: 0}; evoDraw.S.undo.length = 0; evoDraw.S.redo.length = 0; }""")
    pg.wait_for_timeout(100)
    return ctx, pg, errors


def proj_client(pg, x, y):
    """Client (window) coordinates of a document point, in CSS px."""
    return pg.evaluate("""([x, y]) => { const rc = document.getElementById('stage').getBoundingClientRect();
        const p = paper.view.projectToView(new paper.Point(x, y)); return [rc.left + p.x, rc.top + p.y]; }""", [x, y])


def zoom_now(pg):
    return pg.evaluate("paper.view.zoom")


def add_box(pg, x, y, w, h, colour='#4d8bff'):
    return pg.evaluate("""([x, y, w, h, c]) => { const r = new paper.Path.Rectangle(new paper.Point(x, y), new paper.Size(w, h));
        r.fillColor = c; evoDraw.select([]); return r.index; }""", [x, y, w, h, colour])


def guide_pixels(pg, dir):
    """Overlay pixels along the first guide of one direction, on the best row or column near it."""
    return pg.evaluate("""(dir) => {
        const ov = document.getElementById('ov'), dpr = window.devicePixelRatio || 1, ctx = ov.getContext('2d');
        const isH = dir === 'h', g = evoDraw.S.guides[dir];
        if (!g.length) return null;
        const vp = isH ? paper.view.projectToView(new paper.Point(0, g[0])) : paper.view.projectToView(new paper.Point(g[0], 0));
        const c = Math.floor((isH ? vp.y : vp.x) * dpr);
        let best = null;
        for (let k = c - 3; k <= c + 3; k++) {
            if (k < 0) continue;
            const d = isH ? ctx.getImageData(0, k, ov.width, 1).data : ctx.getImageData(k, 0, 1, ov.height).data;
            const n = d.length / 4; let blue = 0, red = 0, trans = 0, prev = false, first = -1, last = -1;
            for (let i = 0; i < n; i++) {
                const r = d[i * 4], gg = d[i * 4 + 1], b = d[i * 4 + 2], a = d[i * 4 + 3];
                if (a > 200 && b > 200 && r < 120 && gg > 100 && gg < 160) { blue++; if (first < 0) first = i; last = i; }
                if (a > 200 && r > 200 && gg < 90) red++;
                const on = a > 0; if (on !== prev) trans++; prev = on;
            }
            if (!best || blue + red > best.blue + best.red) best = { row: k, blue, red, trans, first, last, n };
        }
        return best;
    }""", dir)


def ruler_rects(pg):
    """Client boxes of the top ruler, left ruler and corner box, as [x, y, w, h]."""
    return pg.evaluate("""() => ['rulH', 'rulV', 'rulCorner'].map(function (id) {
        const r = document.getElementById(id).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })""")


def drag_guide_ruler(pg, dir, to_x, to_y):
    """Drag a new guide off its ruler: top ruler gives a horizontal guide, left ruler a vertical one."""
    rh, rv, _ = ruler_rects(pg)
    if dir == 'h':
        drag(pg, rh[0] + 300, rh[1] + 11, to_x, to_y)
    else:
        drag(pg, rv[0] + 6, rv[1] + 200, to_x, to_y)


def set_view(pg, z, cx=None, cy=None):
    """Set zoom and centre the way the app does (refresh rulers, page and scrollbars)."""
    pg.evaluate("""([z, cx, cy]) => { paper.view.zoom = z; if (cx !== null) paper.view.center = new paper.Point(cx, cy);
        evoDraw.refresh(); }""", [z, cx, cy])
    pg.wait_for_timeout(40)


def sdrag(pg, *a):
    """A drag after a pause: presses on the same item within 400 ms count as a double click in the app."""
    pg.wait_for_timeout(450)
    drag(pg, *a)


def sclick(pg, x, y):
    pg.wait_for_timeout(450)
    pg.mouse.click(x, y)


def run_rulers(browser):
    """Rulers: size, exact ticks, nice steps, labels, cursor marks, corner origin, at 1440x900 dpr 1."""
    ctx, pg, errors = new_doc(browser)
    rh = pg.evaluate("(() => { const r = document.getElementById('rulH').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    rv = pg.evaluate("(() => { const r = document.getElementById('rulV').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    corner = pg.evaluate("(() => { const r = document.getElementById('rulCorner').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    check('rulers: 22 px thick', abs(rh[3] - 22) < 0.5 and abs(rv[2] - 22) < 0.5, (rh, rv))
    check('rulers: corner box 22 x 22 at the ruler crossing', abs(corner[2] - 22) < 0.5 and abs(corner[3] - 22) < 0.5 and abs(corner[0] - rv[0]) < 0.5 and abs(corner[1] - rh[1]) < 0.5, corner)

    ok, r = tick_check(pg, 'h')
    check('rulers: horizontal ticks sit exactly on their values (fit)', ok, r)
    ok, r = tick_check(pg, 'v')
    check('rulers: vertical ticks sit exactly on their values (fit)', ok, r)

    # Labels are dark, 11 px monospace (tabular digits).
    font_ok = pg.evaluate("document.getElementById('rulH').getContext('2d').font.indexOf('monospace') >= 0 && document.getElementById('rulH').getContext('2d').font.indexOf('11px') >= 0")
    check('rulers: labels are 11 px monospace', font_ok)
    dark = pg.evaluate("""() => { const cv = document.getElementById('rulH'), dpr = window.devicePixelRatio || 1;
        const d = cv.getContext('2d').getImageData(0, 0, cv.width, Math.floor(10 * dpr)).data; let n = 0, worst = 0;
        for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 0) { n++; worst = Math.max(worst, d[i] + d[i + 1] + d[i + 2]); }
        return [n, worst]; }""")
    check('rulers: label pixels are dark on a light ruler', dark[0] > 50 and dark[1] < 3 * 120, dark)

    # Nice steps: label spacing at least 56 px, never more than about 2.6 times that.
    for z, unit in [(0.25, 'mm'), (1, 'mm'), (4, 'mm'), (16, 'mm'), (64, 'mm'), (1, 'in'), (1, 'px'), (1, 'cm')]:
        pg.evaluate("(u) => { evoDraw.S.units = u; }", unit)
        pg.evaluate("(z) => { paper.view.zoom = z; }", z)
        info = pg.evaluate("evoDraw.rulerInfo()")
        spacing = info['L'] * z * pg.evaluate("evoDraw.unitPx()")
        check('rulers: label step %s at %g%%: %.0f px apart' % (unit, z * 100, spacing), 56 <= spacing < 56 * 2.6, info)
    pg.evaluate("(u) => { evoDraw.S.units = u; }", 'mm')
    pg.evaluate("paper.view.zoom = 64")
    label_fine = pg.evaluate("evoDraw.rulerLabel(0.5)")
    check('rulers: very zoomed in, steps go finer than 1 mm with decimal labels', pg.evaluate("evoDraw.rulerInfo().L") < 1 and '.' in label_fine, label_fine)
    set_view(pg, 1)
    pg.evaluate("(u) => { evoDraw.S.units = u; }", 'mm')
    check('rulers: graduations reach 1 mm at 100%', pg.evaluate("evoDraw.rulerInfo().m") <= 1.0001, pg.evaluate("evoDraw.rulerInfo()"))

    pg.evaluate("(u) => { evoDraw.S.units = u; }", 'in')
    pg.evaluate("evoDraw.select([])")
    set_view(pg, 4)
    frac = pg.evaluate("evoDraw.rulerInfo()")
    check('rulers: inch steps use halves, quarters and eighths', frac['m'] in (1 / 8, 1 / 16, 1 / 4, 1 / 2) or frac['m'] * 96 * 4 < 1, frac)
    ok, r = tick_check(pg, 'h')
    check('rulers: inch ticks exact at 400%', ok, r)
    pg.evaluate("(u) => { evoDraw.S.units = u; }", 'mm')
    pg.evaluate("paper.view.zoom = 1")

    # Zoom and pan keep ticks on their values; the origin tick follows the page corner.
    set_view(pg, 4, 312, 97)
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(120)
    ok, r = tick_check(pg, 'h')
    check('rulers: ticks exact after zoom and pan (h)', ok, r)
    ok, r = tick_check(pg, 'v')
    check('rulers: ticks exact after zoom and pan (v)', ok, r)

    # Cursor marks follow the pointer on both rulers and hide when it leaves the stage.
    set_view(pg, 1, 397, 561.5)
    pg.evaluate("evoDraw.select([])"); pg.wait_for_timeout(60)
    pg.mouse.move(640, 430)
    pg.wait_for_timeout(80)
    mh = pg.evaluate("(() => { const e = document.getElementById('rulMarkH'); const r = e.getBoundingClientRect(); return [e.hidden, r.left + r.width / 2]; })()")
    mv = pg.evaluate("(() => { const e = document.getElementById('rulMarkV'); const r = e.getBoundingClientRect(); return [e.hidden, r.top + r.height / 2]; })()")
    check('rulers: cursor marks follow the pointer', (not mh[0]) and abs(mh[1] - 640) < 2 and (not mv[0]) and abs(mv[1] - 430) < 2, (mh, mv))
    pg.mouse.move(640, 880)
    pg.evaluate("document.getElementById('stage').dispatchEvent(new PointerEvent('pointerleave'))")
    pg.wait_for_timeout(60)
    hid = pg.evaluate("document.getElementById('rulMarkH').hidden && document.getElementById('rulMarkV').hidden")
    check('rulers: cursor marks hide when the pointer leaves the stage', hid)

    # Corner box: drag moves the origin, double click puts it back on the page corner.
    before_tick = pg.evaluate("evoDraw.S.origin")
    rh, rv, cb = ruler_rects(pg)
    sdrag(pg, cb[0] + 11, cb[1] + 11, 420, 330)
    moved = pg.evaluate("evoDraw.S.origin")
    tgt = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); const p = paper.view.viewToProject(new paper.Point(420 - rc.left, 330 - rc.top)); return [p.x, p.y]; })()")
    check('rulers: corner drag moves the ruler origin', before_tick == {'x': 0, 'y': 0} and abs(moved['x'] - tgt[0]) < 0.6 and abs(moved['y'] - tgt[1]) < 0.6, (moved, tgt))
    ok, r = tick_check(pg, 'h')
    check('rulers: ticks follow the moved origin', ok, r)
    pg.mouse.dblclick(cb[0] + 11, cb[1] + 11)
    pg.wait_for_timeout(60)
    check('rulers: double click on the corner resets the origin', pg.evaluate("evoDraw.S.origin") == {'x': 0, 'y': 0}, pg.evaluate("evoDraw.S.origin"))
    pg.keyboard.press('Control+z')
    pg.wait_for_timeout(40)
    check('rulers: origin change is undoable', abs(pg.evaluate("evoDraw.S.origin.x") - moved['x']) < 0.01, pg.evaluate("evoDraw.S.origin"))

    check('rulers: no console or page errors', not errors, errors[:5])
    ctx.close()


def run_guides(browser):
    """Guides: creating, moving, selecting, deleting, snapping, persistence and menus, with real mouse drags."""
    ctx, pg, errors = new_doc(browser, accept=True)
    base_items = pg.evaluate("evoDraw.S.guides.h.length + evoDraw.S.guides.v.length")
    check('guides: none at the start', base_items == 0)

    # Create by drag from the top ruler (horizontal) and the left ruler (vertical).
    p_top = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); return rc.top; })()")
    drag_guide_ruler(pg, 'h', 500, 300)
    pg.wait_for_timeout(40)
    hs = pg.evaluate("evoDraw.S.guides.h")
    target_y = pg.evaluate("(() => { const p = paper.view.viewToProject(new paper.Point(0, 300 - document.getElementById('stage').getBoundingClientRect().top)); return p.y; })()")
    check('guides: drag from the top ruler makes a horizontal guide under the pointer', len(hs) == 1 and abs(hs[0] - target_y) < 0.6, (hs, target_y))
    drag_guide_ruler(pg, 'v', 620, 520)
    pg.wait_for_timeout(40)
    vs = pg.evaluate("evoDraw.S.guides.v")
    target_x = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); return paper.view.viewToProject(new paper.Point(620 - rc.left, 0)).x; })()")
    check('guides: drag from the left ruler makes a vertical guide under the pointer', len(vs) == 1 and abs(vs[0] - target_x) < 0.6, (vs, target_x))

    # Dropping a new guide back on its ruler creates nothing.
    rh = ruler_rects(pg)[0]
    sdrag(pg, rh[0] + 300, rh[1] + 11, rh[0] + 300, rh[1] + 8)
    pg.wait_for_timeout(40)
    check('guides: dropping a new guide on the ruler creates none', len(pg.evaluate("evoDraw.S.guides.h")) == 1)

    # Look: dashed blue 1 CSS px, spanning the whole stage.
    gp = guide_pixels(pg, 'h')
    check('guides: drawn dashed (many on/off runs) in blue', gp and gp['blue'] > 100 and gp['trans'] >= 40, gp)
    check('guides: span the whole stage (both edges)', gp and gp['first'] < 20 and gp['last'] > gp['n'] - 20, gp)
    gv = guide_pixels(pg, 'v')
    check('guides: vertical guide is blue and dashed too', gv and gv['blue'] > 100 and gv['trans'] >= 40, gv)

    # Hover: a guide under the pointer shows the resize cursor for its direction.
    hy = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); const p = paper.view.projectToView(new paper.Point(0, evoDraw.S.guides.h[0])); return rc.top + p.y; })()")
    pg.mouse.move(800, hy)
    pg.wait_for_timeout(40)
    cur = pg.evaluate("getComputedStyle(document.getElementById('stage')).cursor")
    check('guides: hovering a horizontal guide shows the resize cursor', cur == 'ns-resize', cur)
    pg.mouse.move(800, hy + 80)
    pg.wait_for_timeout(40)
    check('guides: cursor is normal away from a guide', pg.evaluate("getComputedStyle(document.getElementById('stage')).cursor") != 'ns-resize')

    # Click selects (red), drag moves, drag back onto the ruler deletes, Delete removes.
    sclick(pg, 800, hy)
    pg.wait_for_timeout(40)
    red = guide_pixels(pg, 'h')
    check('guides: a click selects the guide and draws it red', pg.evaluate("evoDraw.S.guideSel") is not None and red and red['red'] > 100, red)
    cy0 = pg.evaluate("evoDraw.S.guides.h[0]")
    sdrag(pg, 800, hy, 800, hy + 60)
    pg.wait_for_timeout(40)
    cy1 = pg.evaluate("evoDraw.S.guides.h[0]")
    z = zoom_now(pg)
    check('guides: dragging moves the guide by the pointer distance', abs((cy1 - cy0) - 60 / z) < 0.6, (cy0, cy1, 60 / z))

    # Tooltip shows the value in the current unit while dragging, hidden after release.
    pg.wait_for_timeout(450)
    pg.mouse.move(800, hy + 60)
    pg.mouse.down()
    pg.mouse.move(800, hy + 90, steps=5)
    tip = pg.evaluate("(() => { const t = document.getElementById('guideTip'); return [t.hidden, t.textContent]; })()")
    pg.mouse.up()
    tip_after = pg.evaluate("document.getElementById('guideTip').hidden")
    check('guides: a value tooltip in the current unit shows while dragging', (not tip[0]) and tip[1].startswith('Y ') and ' mm' in tip[1] and tip_after, tip)

    # Drag the guide back onto the top ruler: it is removed.
    n_before = len(pg.evaluate("evoDraw.S.guides.h"))
    cur_y = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); const p = paper.view.projectToView(new paper.Point(0, evoDraw.S.guides.h[0])); return rc.top + p.y; })()")
    sdrag(pg, 800, cur_y, 800, ruler_rects(pg)[0][1] + 9)
    pg.wait_for_timeout(40)
    check('guides: dragging a guide back onto its ruler removes it', len(pg.evaluate("evoDraw.S.guides.h")) == n_before - 1)

    # Recreate, select and press Delete.
    drag_guide_ruler(pg, 'h', 500, 300)
    pg.wait_for_timeout(40)
    hy = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); const p = paper.view.projectToView(new paper.Point(0, evoDraw.S.guides.h[0])); return rc.top + p.y; })()")
    sclick(pg, 800, hy)
    pg.keyboard.press('Delete')
    pg.wait_for_timeout(40)
    check('guides: Delete removes the selected guide', len(pg.evaluate("evoDraw.S.guides.h")) == 0)

    # Double click opens the exact-position dialog; OK moves the guide to that value in mm.
    drag_guide_ruler(pg, 'v', 600, 500)
    pg.wait_for_timeout(40)
    vx = pg.evaluate("(() => { const rc = document.getElementById('stage').getBoundingClientRect(); const p = paper.view.projectToView(new paper.Point(evoDraw.S.guides.v[0], 0)); return rc.left + p.x; })()")
    pg.mouse.click(vx, 500)
    pg.mouse.click(vx, 500)
    pg.wait_for_timeout(80)
    check('guides: double click opens the exact position dialog', pg.evaluate("!document.getElementById('gdDlg').hidden"))
    pg.fill('#gdPos', '30')
    pg.press('#gdPos', 'Enter')
    pg.wait_for_timeout(40)
    check('guides: exact position in mm is applied', abs(pg.evaluate("evoDraw.S.guides.v[0]") - 30 * 96 / 25.4) < 0.01, pg.evaluate("evoDraw.S.guides.v"))
    check('guides: dialog closes after Enter', pg.evaluate("document.getElementById('gdDlg').hidden"))

    # Undo and redo.
    pg.keyboard.press('Control+z')
    pg.wait_for_timeout(30)
    check('guides: moving a guide is undoable', abs(pg.evaluate("evoDraw.S.guides.v[0]") - target_x) < 0.6, (pg.evaluate("evoDraw.S.guides.v"), target_x))
    # The document already had one vertical guide (created at the start), so undoing this creation leaves one.
    pg.keyboard.press('Control+z')
    pg.wait_for_timeout(30)
    check('guides: creating a guide is undoable', pg.evaluate("evoDraw.S.guides.v.length") == 1, pg.evaluate("evoDraw.S.guides.v"))
    pg.keyboard.press('Control+Shift+z')
    pg.wait_for_timeout(30)
    check('guides: redo brings the guide back', pg.evaluate("evoDraw.S.guides.v.length") == 2, pg.evaluate("evoDraw.S.guides.v"))

    # Objects take priority over a guide under them.
    add_box(pg, 480, 280, 120, 60)
    pg.evaluate("evoDraw.S.guides.h = [310]; evoDraw.S.guides.v = []; evoDraw.S.guideSel = null; paper.view.update();")
    pg.evaluate("evoDraw.select([])")
    obj_x, obj_y = proj_client(pg, 540, 310)
    pg.mouse.move(obj_x, obj_y)
    pg.wait_for_timeout(30)
    check('guides: over an object on a guide there is no resize cursor', pg.evaluate("getComputedStyle(document.getElementById('stage')).cursor") != 'ns-resize')
    sdrag(pg, obj_x, obj_y, obj_x + 50, obj_y)
    pg.wait_for_timeout(30)
    check('guides: dragging an object over a guide moves the object, not the guide',
          pg.evaluate("evoDraw.S.guides.h[0]") == 310 and pg.evaluate("paper.project.activeLayer.children[paper.project.activeLayer.children.length-1].bounds.left") > 500,
          pg.evaluate("evoDraw.S.guides.h"))

    # Guides are never objects: export, select all, layers, bounds and zoom to all are unaffected.
    pg.evaluate("evoDraw.S.guides.h = [310, 400]; evoDraw.S.guides.v = [50]")
    items_with = pg.evaluate("paper.project.layers.reduce(function(n,l){return n+l.children.length},0)")
    check('guides: no guide objects in the layers', items_with == 1, items_with)
    pg.evaluate("evoDraw.select([])")
    menu_pick(pg, 'Edit', 'Select All')
    check('guides: Select All selects objects only', len(pg.evaluate("evoDraw.sel()")) == items_with, pg.evaluate("evoDraw.sel().length"))
    pg.evaluate("evoDraw.select([])")
    zoom_a = pg.evaluate("paper.view.zoom")
    menu_pick(pg, 'View', 'Zoom to All')
    zoom_b = pg.evaluate("paper.view.zoom")
    pg.evaluate("evoDraw.S.guides.h.push(90000)")
    menu_pick(pg, 'View', 'Zoom to All')
    zoom_c = pg.evaluate("paper.view.zoom")
    check('guides: Zoom to All ignores guides', abs(zoom_b - zoom_c) < 1e-9, (zoom_b, zoom_c, zoom_a))
    pg.evaluate("evoDraw.S.guides.h.pop()")
    svg_path = export_file(pg, 'SVG', 'page', 'guides-check.svg')
    svg = open(svg_path, encoding='utf-8').read()
    check('guides: SVG export has no guide lines or guide colour', '#2f80ff' not in svg.lower() and not re.search(r'stroke-dasharray="\d', svg),
          re.findall(r'.{0,40}(?:#2f80ff|stroke-dasharray="\d).{0,20}', svg, flags=re.I)[:3])

    # Show, lock and clear from the View menu.
    menu_pick(pg, 'View', 'Guides')
    pg.wait_for_timeout(40)
    check('guides: View > Guides hides the guides', pg.evaluate("evoDraw.S.showGuides") is False and guide_pixels(pg, 'h')['blue'] == 0)
    menu_pick(pg, 'View', 'Guides')
    pg.wait_for_timeout(40)
    snapchk = pg.evaluate("document.querySelector('#menubar [data-tog=snapGuides]').getAttribute('aria-checked')")
    check('guides: Snap to Guides is on by default', snapchk == 'true', snapchk)
    menu_pick(pg, 'View', 'Lock Guides')
    pg.evaluate("evoDraw.S.guides.h = [310]")
    lk_x, lk_y = proj_client(pg, 20, 310)
    sdrag(pg, 800, proj_client(pg, 0, 310)[1], 800, proj_client(pg, 0, 340)[1])
    pg.wait_for_timeout(30)
    check('guides: a locked guide cannot be moved', pg.evaluate("evoDraw.S.guides.h[0]") == 310)
    menu_pick(pg, 'View', 'Lock Guides')
    menu_pick(pg, 'View', 'Clear Guides')
    pg.wait_for_timeout(30)
    check('guides: Clear Guides removes all guides', pg.evaluate("evoDraw.S.guides.h.length + evoDraw.S.guides.v.length") == 0)
    pg.keyboard.press('Control+z')
    pg.wait_for_timeout(30)
    check('guides: Clear Guides is undoable', pg.evaluate("evoDraw.S.guides.h.length + evoDraw.S.guides.v.length") > 0)

    # Snapping: an object edge within 6 screen px snaps to a guide; beyond that it does not.
    pg.evaluate("evoDraw.S.guides = {h: [], v: [300]}; evoDraw.S.guideSel = null; paper.view.update()")
    pg.evaluate("paper.project.activeLayer.removeChildren()")
    add_box(pg, 200, 500, 80, 60)
    set_view(pg, 1, 400, 500)
    pg.evaluate("evoDraw.select([])")
    z = zoom_now(pg)
    cx_, cy_ = proj_client(pg, 240, 530)
    sdrag(pg, cx_, cy_, cx_ + (300 + 3 / z - 280) * z, cy_)
    pg.wait_for_timeout(30)
    bl = pg.evaluate("paper.project.activeLayer.lastChild.bounds.right")
    check('snap: object right edge within 6 px snaps exactly onto a guide', abs(bl - 300) < 0.01, bl)
    cx_, cy_ = proj_client(pg, 240, 530)
    pg.evaluate("evoDraw.select([])")
    sdrag(pg, cx_, cy_, cx_ - (300 + 3 / z - 280) * z, cy_)   # back to the left
    pg.evaluate("paper.project.activeLayer.lastChild.position = new paper.Point(240, 530)")
    cx_, cy_ = proj_client(pg, 240, 530)
    sdrag(pg, cx_, cy_, cx_ + (300 + 9 / z - 280) * z, cy_)
    pg.wait_for_timeout(30)
    bl2 = pg.evaluate("paper.project.activeLayer.lastChild.bounds.right")
    check('snap: 9 px away does not snap', abs(bl2 - (300 + 9 / z)) < 0.05, (bl2, 300 + 9 / z))

    # Centre snapping on move.
    pg.evaluate("paper.project.activeLayer.lastChild.position = new paper.Point(240, 530)")
    cx_, cy_ = proj_client(pg, 240, 530)
    sdrag(pg, cx_, cy_, cx_ + (300 - 240 + 2 / z) * z, cy_)
    pg.wait_for_timeout(30)
    cen = pg.evaluate("paper.project.activeLayer.lastChild.bounds.center.x")
    check('snap: object centre snaps onto a guide', abs(cen - 300) < 0.01, cen)

    # Resize: the moving edge snaps.
    pg.evaluate("paper.project.activeLayer.lastChild.position = new paper.Point(240, 530)")
    pg.evaluate("evoDraw.select([paper.project.activeLayer.lastChild])")
    pg.wait_for_timeout(30)
    rb = pg.evaluate("(() => { const b = paper.project.activeLayer.lastChild.bounds; return {right: b.right, cy: b.center.y}; })()")
    hx, hy2 = proj_client(pg, rb['right'], rb['cy'])
    sdrag(pg, hx, hy2, hx + (300 + 2 / z - rb['right']) * z, hy2)
    pg.wait_for_timeout(30)
    rr = pg.evaluate("paper.project.activeLayer.lastChild.bounds.right")
    check('snap: resizing an edge snaps it to a guide', abs(rr - 300) < 0.01, rr)

    # Pen points snap; rectangle corners snap at creation.
    pg.evaluate("paper.project.activeLayer.removeChildren(); evoDraw.select([])")
    pg.keyboard.press('b')
    px_, py_ = proj_client(pg, 300 + 2 / z, 700)
    pg.mouse.click(px_, py_)
    qx, qy = proj_client(pg, 450, 800)
    pg.mouse.click(qx, qy)
    pg.keyboard.press('Escape')
    pg.wait_for_timeout(30)
    pen_x = pg.evaluate("(() => { const ps = paper.project.getItems({class: paper.Path}).filter(p => p.segments.length >= 2); return ps.length ? ps[0].firstSegment.point.x : null; })()")
    check('snap: pen points snap to a guide', pen_x is not None and abs(pen_x - 300) < 0.01, pen_x)
    pg.keyboard.press('r')
    rx, ry = proj_client(pg, 300 + 2 / z, 900)
    sdrag(pg, rx, ry, *proj_client(pg, 380, 960))
    pg.wait_for_timeout(30)
    rect_left = pg.evaluate("(() => { const r = paper.project.activeLayer.lastChild; return r.bounds.left; })()")
    check('snap: rectangle corners snap when created', abs(rect_left - 300) < 0.01, rect_left)
    pg.keyboard.press('v')

    # Snap to Guides off: no snapping.
    menu_pick(pg, 'View', 'Snap to Guides')
    pg.evaluate("paper.project.activeLayer.lastChild.position = new paper.Point(240, 530)")
    pg.evaluate("evoDraw.select([])")
    cx_, cy_ = proj_client(pg, 240, 530)
    r0 = pg.evaluate("paper.project.activeLayer.lastChild.bounds.right")
    sdrag(pg, cx_, cy_, cx_ + (300 + 2 / z - 280) * z, cy_)
    pg.wait_for_timeout(30)
    off = pg.evaluate("paper.project.activeLayer.lastChild.bounds.right")
    # The drag moves the box by exactly the pointer distance (20 + 2/z), so nothing snapped to x = 300.
    check('snap: with Snap to Guides off nothing snaps', abs((off - r0) - (20 + 2 / z)) < 0.05, (off, r0, z))
    menu_pick(pg, 'View', 'Snap to Guides')

    # Persistence: .evodraw has the guides; a reload restores them from autosave; an old file still opens.
    pg.evaluate("evoDraw.S.guides = {h: [123], v: [45]}; evoDraw.S.origin = {x: 7, y: 9}; evoDraw.refresh()")
    with pg.expect_download() as dl:
        menu_pick(pg, 'File', 'Save')
    saved = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'saved.evodraw')
    dl.value.save_as(saved)
    doc = json.load(open(saved, encoding='utf-8'))
    check('files: .evodraw stores guides and origin', doc.get('guides', {}).get('h') == [123] and doc['guides'].get('v') == [45] and doc['guides'].get('o') == [7, 9], doc.get('guides'))
    pg.wait_for_timeout(400)   # autosave is written a moment after a change
    pg.reload()
    pg.wait_for_timeout(400)
    check('files: autosave restores guides after reload', pg.evaluate("evoDraw.S.guides.h[0] === 123 && evoDraw.S.guides.v[0] === 45 && evoDraw.S.origin.x === 7"))
    old = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'old.evodraw')
    json.dump({'format': 'evodraw', 'version': 1, 'page': doc['page'], 'activeLayer': doc['activeLayer'], 'project': doc['project']}, open(old, 'w', encoding='utf-8'))
    pg.set_input_files('#fileOpen', old)
    pg.wait_for_timeout(300)
    check('files: a file saved without guides still opens, with none', pg.evaluate("evoDraw.S.guides.h.length + evoDraw.S.guides.v.length") == 0 and pg.evaluate("document.getElementById('hint').textContent").startswith('Dibuka'),
          pg.evaluate("document.getElementById('hint').textContent"))

    check('guides: no console or page errors', not errors, errors[:5])
    ctx.close()


def run_guides_shot(browser):
    """guides.png: 1440x900 at device scale 2, with guides and an object snapped to one."""
    ctx, pg, errors = new_doc(browser, dpr=2)
    pg.evaluate("evoDraw.S.guides = {h: [150, 330], v: [210]}; evoDraw.S.origin = {x: 0, y: 0}")
    add_box(pg, 210, 100, 200, 110, '#4d8bff')
    set_view(pg, 1.2, 330, 250)
    pg.evaluate("evoDraw.S.guides = {h: [150, 330], v: [210]}; paper.view.update();")
    pg.evaluate("document.getElementById('stage').dispatchEvent(new Event('pointerleave'))")
    pg.wait_for_timeout(200)
    pg.screenshot(path=GUIDES_SHOT)
    check('guides.png written at 1440x900, device scale 2', png_size(GUIDES_SHOT) == (2880, 1800), png_size(GUIDES_SHOT))
    check('guides shot: no console or page errors', not errors, errors[:5])
    ctx.close()


def run_dpr(browser):
    """Device pixel ratios 1, 1.5 and 2: backing stores, ticks, hit testing and scrollbars; then a live ratio change."""
    for dpr in (1, 1.5, 2):
        ctx, pg, errors = new_doc(browser, dpr=dpr)
        add_box(pg, 120, 120, 100, 80, '#00aa00')
        pg.evaluate("evoDraw.select([]); paper.view.update();")
        pg.wait_for_timeout(80)
        sizes = pg.evaluate("""() => { const st = document.getElementById('stage').getBoundingClientRect(); const d = window.devicePixelRatio;
            return {d: d, stW: st.width, stH: st.height, main: [document.getElementById('main').width, document.getElementById('main').height],
                    ov: [document.getElementById('ov').width, document.getElementById('ov').height],
                    rulH: [document.getElementById('rulH').width, document.getElementById('rulH').height],
                    rulV: [document.getElementById('rulV').width, document.getElementById('rulV').height]}; }""")
        ok_sizes = (sizes['main'][0] == math.floor(sizes['stW'] * dpr) and sizes['main'][1] == math.floor(sizes['stH'] * dpr)
                    and sizes['ov'] == sizes['main'] and sizes['rulH'] == [math.floor(sizes['stW'] * dpr), math.floor(22 * dpr)]
                    and sizes['rulV'] == [math.floor(22 * dpr), math.floor(sizes['stH'] * dpr)])
        check('dpr %g: canvases are CSS size x device ratio' % dpr, abs(sizes['d'] - dpr) < 1e-9 and ok_sizes, sizes)
        ok, r = tick_check(pg, 'h')
        check('dpr %g: horizontal ticks exact' % dpr, ok, r)
        ok, r = tick_check(pg, 'v')
        check('dpr %g: vertical ticks exact' % dpr, ok, r)
        # Selection and hit testing use CSS pixels, so a click and a drag land where the pointer is.
        cx_, cy_ = proj_client(pg, 170, 160)
        click(pg, cx_, cy_)
        sel = pg.evaluate("evoDraw.sel().length")
        check('dpr %g: a click selects the object under the pointer' % dpr, sel == 1, sel)
        x0 = pg.evaluate("paper.project.activeLayer.lastChild.bounds.left")
        sdrag(pg, cx_, cy_, cx_ + 40, cy_ + 20)
        pg.wait_for_timeout(30)
        x1 = pg.evaluate("paper.project.activeLayer.lastChild.bounds.left")
        check('dpr %g: a drag moves the object by the pointer distance' % dpr, abs((x1 - x0) - 40 / pg.evaluate("paper.view.zoom")) < 0.3, (x0, x1))
        thumb = pg.evaluate("(() => { const r = document.querySelector('#sbH .sbthumb').getBoundingClientRect(); return r.width; })()")
        check('dpr %g: scrollbar thumb present' % dpr, thumb > 20, thumb)
        # A guide created on the top ruler stays where the pointer dropped it, at this ratio.
        drag_guide_ruler(pg, 'h', 500, 420)
        pg.wait_for_timeout(30)
        gy = pg.evaluate("evoDraw.S.guides.h[0]")
        gpix = guide_pixels(pg, 'h')
        check('dpr %g: guide is drawn crisp and dashed' % dpr, gpix and gpix['blue'] > 100 and gpix['trans'] >= 40, gpix)
        if dpr == 1:
            # Live change: the screen ratio moves from 1 to 2 while the page is open.
            cdp = ctx.new_cdp_session(pg)
            cdp.send('Emulation.setDeviceMetricsOverride', {'width': 1440, 'height': 900, 'deviceScaleFactor': 2, 'mobile': False})
            pg.wait_for_timeout(200)
            pg.evaluate("evoDraw.refresh()")   # the next redraw (any pointer move or zoom) picks up the new ratio
            pg.wait_for_timeout(100)
            live = pg.evaluate("""() => ({d: window.devicePixelRatio, main: document.getElementById('main').width,
                rul: document.getElementById('rulH').width, stW: document.getElementById('stage').getBoundingClientRect().width})""")
            check('dpr live: ratio 1 to 2 re-sizes the main canvas and rulers', live['d'] == 2 and live['main'] == math.floor(live['stW'] * 2) and live['rul'] == math.floor(live['stW'] * 2), live)
            ok, r = tick_check(pg, 'h')
            check('dpr live: ticks still exact at the new ratio', ok, r)
            cdp.send('Emulation.setDeviceMetricsOverride', {'width': 1440, 'height': 900, 'deviceScaleFactor': 1.5, 'mobile': False})
            pg.wait_for_timeout(200)
            pg.evaluate("evoDraw.refresh()")
            pg.wait_for_timeout(100)
            live2 = pg.evaluate("""() => ({d: window.devicePixelRatio, main: document.getElementById('main').width, stW: document.getElementById('stage').getBoundingClientRect().width})""")
            check('dpr live: ratio 2 to 1.5 re-sizes again', live2['d'] == 1.5 and live2['main'] == math.floor(live2['stW'] * 1.5), live2)
        check('dpr %g: no console or page errors' % dpr, not errors, errors[:5])
        ctx.close()



def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
        pg = ctx.new_page()
        errors = []
        pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
        pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
        pg.goto(HTML)
        pg.wait_for_timeout(500)
        # Start from an empty document so counts are predictable.
        pg.evaluate("localStorage.clear()")
        pg.reload()
        pg.wait_for_timeout(500)

        # 1. Rectangle and ellipse drawn with the mouse, then welded and undone.
        pg.click('#tools [data-tool=rect]')
        x1, y1 = pick_page_point(pg, 20, 20)
        x2, y2 = pick_page_point(pg, 70, 50)
        drag(pg, x1, y1, x2, y2)
        pg.click('#tools [data-tool=ellipse]')
        x1, y1 = pick_page_point(pg, 50, 30)
        x2, y2 = pick_page_point(pg, 95, 70)
        drag(pg, x1, y1, x2, y2)
        check('rect and ellipse created', item_count(pg) == 2, item_count(pg))

        pg.click('#tools [data-tool=select]')
        a = pick_page_point(pg, 5, 5)
        b = pick_page_point(pg, 110, 90)
        drag(pg, a[0], a[1], b[0], b[1])
        check('marquee selects both', len(pg.evaluate("evoDraw.sel()")) == 2)
        pg.click('#propbar button[data-act=weld]')
        check('weld leaves one path', item_count(pg) == 1, item_count(pg))
        pg.keyboard.press('Control+z')
        check('undo restores two shapes', item_count(pg) == 2, item_count(pg))

        # Toolbox: icon only (no visible text), SVG icons, names kept in title and aria-label.
        tb_info = pg.evaluate("[...document.querySelectorAll('#tools button')].map(b => ({text: b.textContent.trim(), svg: !!b.querySelector('svg'), t: b.title, a: b.getAttribute('aria-label')}))")
        check('toolbox: 13 icon buttons with no visible text',
              len(tb_info) == 13 and all(x['text'] == '' and x['svg'] for x in tb_info), tb_info[:2])
        check('toolbox: title and aria-label keep Indonesian name and key',
              all(x['t'] and x['t'] == x['a'] for x in tb_info), [x['t'] for x in tb_info][:3])
        tb_w = pg.evaluate("document.getElementById('tools').getBoundingClientRect().width")
        check('toolbox: desktop column about 44px wide', abs(tb_w - 44) < 2, tb_w)

        # Defaults: the rectangle is hollow with a black 1px outline.
        rect0 = pg.evaluate("(function(){var r=paper.project.getItems({data:{kind:'rect'}})[0];return [r.fillColor, r.strokeColor && r.strokeColor.toCSS(true), r.strokeWidth]})()")
        check('default shape: no fill, black 1px stroke', rect0[0] is None and rect0[1] == '#000000' and rect0[2] == 1, rect0)

        # Hollow shape: a click inside the unfilled rectangle (away from the ellipse) selects it.
        pg.click('#tools [data-tool=select]')
        click(pg, *pick_page_point(pg, 30, 25))
        hollow = pg.evaluate("evoDraw.sel().map(function(i){return i.data && i.data.kind})")
        check('click inside hollow rectangle selects it', hollow == ['rect'], hollow)

        # Palette: left click fills, right click outlines the selection.
        pg.click('#palette .sw[aria-label="Warna #ff0000"]')
        pg.click('#palette .sw[aria-label="Warna #0000ff"]', button='right')
        pal_fill = pg.evaluate("evoDraw.sel()[0].fillColor && evoDraw.sel()[0].fillColor.toCSS(true)")
        pal_stroke = pg.evaluate("evoDraw.sel()[0].strokeColor && evoDraw.sel()[0].strokeColor.toCSS(true)")
        check('palette left click fills, right click outlines', pal_fill == '#ff0000' and pal_stroke == '#0000ff', (pal_fill, pal_stroke))
        pg.evaluate("evoDraw.select([])")
        pg.click('#palette .sw[aria-label="Warna #00ff00"]')
        default_fill = pg.evaluate("evoDraw.S.defFill")
        check('palette click with nothing selected sets default fill', default_fill == '#00ff00', default_fill)
        pg.click('#palNone')
        check('no-colour box clears default fill', pg.evaluate("evoDraw.S.defFill") is None)
        palette_n = pg.evaluate("document.querySelectorAll('#palette .sw').length")
        check('palette has at least 50 colours', palette_n >= 50, palette_n)
        check('no palette at the bottom of the window', pg.evaluate("!document.querySelector('#bottom #palette')"))
        pal_box = pg.evaluate("(function(){var r=document.getElementById('pal').getBoundingClientRect();return [r.left,r.width,window.innerWidth]})()")
        check('palette is a strip on the right edge', pal_box[2] - pal_box[0] - pal_box[1] < 2 and pal_box[1] <= 40, pal_box)
        check('rulers drawn on desktop', pg.evaluate("(function(){var r=document.getElementById('rulH');return r.width>0 && r.height>0})()"))

        # 2. Pen path: three clicks then Enter.
        pg.click('#tools [data-tool=pen]')
        pts = [pick_page_point(pg, 20, 120), pick_page_point(pg, 60, 150), pick_page_point(pg, 100, 120)]
        for x, y in pts:
            click(pg, x, y)
        pg.keyboard.press('Enter')
        pen_ok = pg.evaluate("""() => paper.project.getItems({data: {kind: 'pen'}}).length""")
        check('pen path created', pen_ok == 1, pen_ok)

        # 3. Text: place, type, commit with Ctrl+Enter.
        pg.click('#tools [data-tool=text]')
        tx, ty = pick_page_point(pg, 20, 200)
        click(pg, tx, ty)
        pg.wait_for_timeout(100)
        pg.keyboard.type('Halo Evo')
        pg.keyboard.press('Control+Enter')
        pg.wait_for_timeout(100)
        text_content = pg.evaluate("paper.project.getItems({class: paper.PointText}).map(function(t){return t.content})")
        check('text created', 'Halo Evo' in text_content, text_content)

        # 4. Export SVG and check the overlay / page background are absent.
        svg_path = export_file(pg, 'SVG', 'page', 'out.svg')
        with open(svg_path, encoding='utf-8') as f:
            svg = f.read()
        check('svg export root has page viewBox', 'viewBox="0 0 794 1123"' in svg)
        check('svg export has no selection overlay colour', '#2d8cff' not in svg.lower())
        check('svg export has no page background rect', '<rect' not in svg or 'width="794"' not in svg)
        check('svg export contains shapes', svg.count('<path') >= 3, svg.count('<path'))
        check('svg export contains text', 'Halo Evo' in svg)

        # 4b. Free workspace: an object drawn off the page, export areas, Muat semua.
        pg.evaluate("evoDraw.select([])")
        check('initial fit leaves the page at most 70% of the canvas width',
              pg.evaluate("paper.view.zoom * 794 <= 0.7 * paper.view.viewSize.width + 1"), pg.evaluate("paper.view.zoom"))
        pg.click('#tools [data-tool=rect]')
        ox1, oy1 = pick_page_point(pg, -60, -40)
        ox2, oy2 = pick_page_point(pg, -20, -10)
        drag(pg, ox1, oy1, ox2, oy2)
        off = pg.evaluate("(function(){var r=paper.project.getItems({data:{kind:'rect'}}).filter(function(i){return i.bounds.left<0})[0];return r?[r.bounds.left,r.bounds.top,r.bounds.width]:null})()")
        # Chromium gives mouse events whole pixels, so the point can be off by up to one screen pixel (1/zoom units).
        px_tol = 1 / pg.evaluate("paper.view.zoom")
        check('object drawn off the page is kept', off is not None and abs(off[0] - (-60 * MM)) < px_tol, off)
        pg.click('#tools [data-tool=select]')

        all_path = export_file(pg, 'SVG', 'all', 'all.svg')
        with open(all_path, encoding='utf-8') as f:
            all_svg = f.read()
        vb_all = _re_vb(all_svg)
        check('"Semua gambar" export contains the off-page object', vb_all is not None and vb_all[0] < -50 and vb_all[1] < -30, vb_all)

        page_path = export_file(pg, 'SVG', 'page', 'page.svg')
        with open(page_path, encoding='utf-8') as f:
            page_svg = f.read()
        check('"Halaman" export viewBox is the page', 'viewBox="0 0 794 1123"' in page_svg)
        check('"Halaman" export has no selection colour or rulers', '#2d8cff' not in page_svg.lower() and '<rect' not in page_svg)

        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).filter(function(i){return i.bounds.left<0})[0]])")
        sel_path = export_file(pg, 'SVG', 'sel', 'sel.svg')
        with open(sel_path, encoding='utf-8') as f:
            sel_vb = _re_vb(f.read())
        check('"Seleksi" export is cropped to the selected object', sel_vb is not None and sel_vb[2] < 60 * MM and sel_vb[0] < -50, sel_vb)

        pg.evaluate("evoDraw.select([])")
        menu_pick(pg, 'View', 'Zoom to All')
        pg.wait_for_timeout(100)
        fa = pg.evaluate("(function(){var b=paper.view.bounds;var r=paper.project.getItems({data:{kind:'rect'}})[0].bounds;return b.contains(r)})()")
        check('Muat semua brings every object into view', fa)

        # Screenshot with shapes inside and outside the page.
        pg.wait_for_timeout(200)
        pg.screenshot(path=UI_SHOT)

        # 5. Precise N-gon and mm sizing.
        pg.evaluate("evoDraw.select([])")
        dock_show(pg, 'create')
        pg.select_option('#cKind', 'polygon')
        pg.fill('#cW', '40')
        pg.fill('#cH', '40')
        pg.fill('#cSides', '7')
        pg.click('#cMake')
        ngon = pg.evaluate("""() => { const i = evoDraw.sel()[0]; return i ? {sides: i.segments.length, w: i.bounds.width, kind: i.data.kind} : null; }""")
        check('7-gon has 7 sides', ngon and ngon['sides'] == 7 and ngon['kind'] == 'polygon', ngon)
        check('40 mm polygon bounding height is 40 mm', ngon and abs(pg.evaluate("evoDraw.sel()[0].bounds.height") - 40 * MM) < 0.6)

        pg.select_option('#cKind', 'rect')
        pg.fill('#cW', '50')
        pg.fill('#cH', '20')
        pg.click('#cMake')
        rw = pg.evaluate("evoDraw.sel()[0].bounds.width")
        check('50 mm rect is 188.98 px wide', abs(rw - 50 * MM) < 0.5, rw)

        # Comma decimals in the W field: 12,5 mm.
        pg.click('#tools [data-tool=select]')
        dock_show(pg, 'transform', 'size')
        pg.fill('#pW', '12,5')
        pg.press('#pW', 'Enter')
        pg.wait_for_timeout(100)
        rw2 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        check('comma decimal "12,5" mm sets width', abs(rw2 - 12.5 * MM) < 0.5, rw2)

        # Quick sides buttons change an existing polygon.
        pg.evaluate("evoDraw.select([])")
        dock_show(pg, 'create')
        pg.select_option('#cKind', 'polygon')
        pg.fill('#cW', '30'); pg.fill('#cH', '30'); pg.fill('#cSides', '5')
        pg.click('#cMake')
        dock_show(pg, 'props')
        pg.click('#sidesBtns button[data-n="8"]')
        sides8 = pg.evaluate("evoDraw.sel()[0].segments.length")
        check('quick button sets polygon to 8 sides', sides8 == 8, sides8)

        # Gradient fill on selection.
        pg.evaluate("""() => { const sel = document.querySelector('#boxFill select'); sel.value = 'linear'; sel.dispatchEvent(new Event('change')); }""")
        grad = pg.evaluate("evoDraw.sel()[0].fillColor && evoDraw.sel()[0].fillColor.type")
        check('linear gradient applied to fill', grad == 'gradient', grad)

        # Step-and-repeat duplicates.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        dock_show(pg, 'repeat')
        before = item_count(pg)
        pg.fill('#rpN', '3')
        pg.click('#rpGo')
        check('step-and-repeat adds 3 copies', item_count(pg) == before + 3, (before, item_count(pg)))
        pg.keyboard.press('Control+z')

        # Layer order keys: Shift+PageDown sends selection to back.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
        idx_before = pg.evaluate("evoDraw.sel()[0].index")
        pg.keyboard.press('Shift+PageDown')
        idx_after = pg.evaluate("evoDraw.sel()[0].index")
        check('Shift+PageDown sends object back', idx_after == 0 and idx_before != 0, (idx_before, idx_after))

        # 6. Raster trace.
        pg.evaluate("evoDraw.select([])")
        pg.evaluate("""() => new Promise(res => {
            const c = document.createElement('canvas'); c.width = 160; c.height = 160;
            const x = c.getContext('2d'); x.fillStyle = '#ffffff'; x.fillRect(0, 0, 160, 160);
            x.fillStyle = '#000000'; x.beginPath(); x.arc(80, 80, 55, 0, Math.PI * 2); x.fill();
            const r = new paper.Raster({source: c.toDataURL('image/png')});
            r.onLoad = () => { r.fitBounds(new paper.Rectangle(0, 0, 200, 200)); r.position = new paper.Point(400, 400); evoDraw.select([r]); res(true); };
        })""")
        dock_show(pg, 'trace')
        pg.click('#trGo')
        traced = pg.evaluate("({rasters: paper.project.getItems({class: paper.Raster}).length, paths: paper.project.getItems({class: paper.Path}).filter(function(p){return p.segments.length>3}).length})")
        check('trace replaces raster with vector paths', traced['rasters'] == 0 and traced['paths'] >= 1, traced)

        # 7. Convert vectors to bitmap at 150 DPI.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
        dock_show(pg, 'convert')
        pg.select_option('#dpiSel', '150')
        exp = round(pg.evaluate("evoDraw.sel()[0].bounds.width") * 150 / 96)
        pg.click('#bmGo')
        pg.wait_for_function("paper.project.getItems({class: paper.Raster}).length > 0", timeout=5000)
        pg.wait_for_timeout(200)
        bmp = pg.evaluate("paper.project.getItems({class: paper.Raster}).map(function(r){return r.width})")
        check('convert to bitmap at 150 DPI', any(abs(w - exp) <= 2 for w in bmp), (bmp, exp))

        # 7b. Color fields: HEX, then CMYK -> RGB.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'ellipse'}}).length ? paper.project.getItems({data:{kind:'ellipse'}})[0] : paper.project.getItems({data:{kind:'rect'}})[0]])")
        # Shapes start hollow (no fill), so switch the fill type to Solid first, then type the HEX.
        dock_show(pg, 'props')
        pg.evaluate("""() => { const sel = document.querySelector('#boxFill select'); sel.value = 'solid'; sel.dispatchEvent(new Event('change')); }""")
        pg.evaluate("""() => { const h = document.querySelector('#boxFill input[type=text]'); h.value = '#ff0000'; h.dispatchEvent(new Event('change')); }""")
        f1 = pg.evaluate("evoDraw.sel()[0].fillColor.toCSS(true)")
        check('HEX input sets solid fill', f1 == '#ff0000', f1)
        ins = pg.query_selector_all('#boxFill .crow input')
        ins[0].fill('0'); ins[1].fill('0'); ins[2].fill('255'); ins[2].press('Enter')
        f2 = pg.evaluate("evoDraw.sel()[0].fillColor.toCSS(true)")
        check('RGB input sets fill to #0000ff', f2 == '#0000ff', f2)
        cm = pg.query_selector_all('#boxFill .crow input')[3:7]
        cm[0].fill('100'); cm[1].fill('0'); cm[2].fill('0'); cm[3].fill('0'); cm[3].press('Enter')
        f3 = pg.evaluate("evoDraw.sel()[0].fillColor.toCSS(true)")
        check('CMYK 100,0,0,0 gives cyan #00ffff', f3 == '#00ffff', f3)

        # 7c. Transform: scale %, mirror, rotate copies, skew, apply-to-duplicate.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        dock_show(pg, 'transform', 'scale')
        w0 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        pg.fill('#scW', '200'); pg.fill('#scH', '100'); pg.click('#btnScale')
        w1 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        check('scale 200% doubles width', abs(w1 - 2 * w0) < 0.5, (w0, w1))
        pg.click('#btnMirH')
        check('mirror H keeps item count', pg.evaluate("evoDraw.sel().length") == 1)
        dock_show(pg, 'transform', 'rot')
        pg.fill('#rotCopies', '3'); pg.fill('#rotBy', '45'); pg.click('#btnRotate')
        check('rotate with 3 copies gives 3 new objects', pg.evaluate("evoDraw.sel().length") == 3)
        pg.keyboard.press('Control+z')
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        dock_show(pg, 'transform', 'skew')
        pg.fill('#skX', '10'); pg.click('#btnSkew')
        check('skew changes bounds', abs(pg.evaluate("evoDraw.sel()[0].bounds.width") - w1) > 0.1)
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        dock_show(pg, 'transform', 'scale')
        before_n = pg.evaluate("paper.project.getItems({class: paper.Path}).length")
        pg.check('#applyDup')
        pg.fill('#scW', '50'); pg.fill('#scH', '50'); pg.click('#btnScale')
        pg.uncheck('#applyDup')
        check('apply-to-duplicate adds one path', pg.evaluate("paper.project.getItems({class: paper.Path}).length") == before_n + 1)

        # 7d. Text: bold, italic, alignment, then edit it again.
        pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.PointText})[0]])")
        dock_show(pg, 'props')
        pg.click('#tBold'); pg.click('#tItalic'); pg.select_option('#pAlign', 'center')
        tstyle = pg.evaluate("(function(t){return [t.fontWeight, t.fontStyle, t.justification]})(evoDraw.sel()[0])")
        check('bold, italic, centre applied', tstyle == ['bold', 'italic', 'center'], tstyle)
        pg.evaluate("""() => { const t = evoDraw.sel()[0]; window.__tp = t.point; }""")
        pg.mouse.dblclick(*pick_page_point(pg, 25, 200))
        pg.wait_for_timeout(150)
        pg.keyboard.press('Control+a')
        pg.keyboard.type('Baris 1\nBaris 2')
        pg.keyboard.press('Control+Enter')
        multi = pg.evaluate("paper.project.getItems({class: paper.PointText}).map(function(t){return t.content})")
        check('multi-line text edited later', any('Baris 2' in c for c in multi), multi)

        # 7e. Text to curves (approximate: traced rendering of the text).
        pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.PointText})[0]])")
        dock_show(pg, 'props')
        tb = pg.evaluate("(function(){var b=evoDraw.sel()[0].bounds; return [b.width, b.height]})()")
        pg.click('#tToCurves')
        pg.wait_for_timeout(200)
        tc = pg.evaluate("(function(){var s=evoDraw.sel(); if(!s.length) return null; var b=s[0].bounds; return [b.width, b.height, s[0]._class]})()")
        check('text to curves leaves no PointText', pg.evaluate("paper.project.getItems({class: paper.PointText}).length") == 0)
        check('text to curves result matches text size (no box)', tc and abs(tc[0] - tb[0]) < 0.25 * tb[0] and abs(tc[1] - tb[1]) < 0.25 * tb[1], (tb, tc))

        # 7f. Save and reopen a .evodraw file.
        pg.evaluate("evoDraw.select([])")
        n_before = pg.evaluate("evoDraw.snapshot()")
        with pg.expect_download() as dl:
            pg.click('#stdbar button[data-act=save]')
        ev_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'doc.evodraw')
        dl.value.save_as(ev_path)
        pg.evaluate("evoDraw.restore(JSON.stringify({w:794,h:1123,a:0,j:'[]'}))")
        pg.set_input_files('#fileOpen', ev_path)
        pg.wait_for_timeout(400)
        n_after = pg.evaluate("evoDraw.snapshot()")
        import re as _re
        norm = lambda x: _re.sub(r'#\d+', '#', x)
        check('save and reopen restores identical document', norm(n_after) == norm(n_before), (len(n_before), len(n_after)))

        # 7g. Color trace preset with several colours.
        pg.evaluate("""() => new Promise(res => {
            const c = document.createElement('canvas'); c.width = 120; c.height = 120;
            const x = c.getContext('2d'); x.fillStyle = '#ff0000'; x.fillRect(0, 0, 60, 120);
            x.fillStyle = '#0000ff'; x.fillRect(60, 0, 60, 120);
            const r = new paper.Raster({source: c.toDataURL('image/png')});
            r.onLoad = () => { r.fitBounds(new paper.Rectangle(0, 0, 150, 150)); evoDraw.select([r]); res(true); };
        })""")
        dock_show(pg, 'trace')
        pg.select_option('#trPreset', 'color')
        pg.click('#trGo')
        colour_paths = pg.evaluate("paper.project.getItems({class: paper.Path}).filter(function(p){return p.fillColor}).map(function(p){return p.fillColor.toCSS(true)})")
        check('colour trace yields red and blue fills', '#ff0000' in colour_paths and '#0000ff' in colour_paths, colour_paths[:6])

        # 8. Undo everything, then a screenshot.
        pg.keyboard.press('Control+z')
        pg.evaluate("evoDraw.select([])")
        pg.wait_for_timeout(300)
        pg.screenshot(path=SHOT)

        real_errors = [e for e in errors]
        check('no console or page errors', not real_errors, real_errors[:5])
        run_menus(browser)
        run_scroll(browser)
        run_phone(browser)
        run_phone_menus(browser)
        run_rulers(browser)
        run_guides(browser)
        run_guides_shot(browser)
        run_dpr(browser)
        run_docks(browser)
        browser.close()

    failed = [r for r in results if not r[1]]
    print('\n%d passed, %d failed' % (len(results) - len(failed), len(failed)))
    return 1 if failed else 0


DOCK1_SHOT = os.path.join(ROOT, 'dock1.png')
DOCK2_SHOT = os.path.join(ROOT, 'dock2.png')


def make_rect(pg, x_mm, y_mm, w_mm, h_mm):
    """A rectangle with the same data as one drawn with the tool; it becomes the selection."""
    pg.evaluate("""([x, y, w, h]) => { const k = 96 / 25.4;
        const r = new paper.Path.Rectangle(new paper.Point(x * k, y * k), new paper.Size(w * k, h * k));
        r.strokeColor = '#000000'; r.data = {kind: 'rect', radius: 0}; evoDraw.select([r]); }""", [x_mm, y_mm, w_mm, h_mm])


def run_docks(browser):
    """Desktop dockers: default layout, each docker does one action, tabs and close, shortcuts, persistence, canvas width."""
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
    pg.goto(HTML)
    pg.wait_for_timeout(400)
    pg.evaluate("localStorage.clear()")
    pg.reload()
    pg.wait_for_timeout(400)

    def g(sel):
        return pg.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", sel)

    def open_keys():
        return pg.evaluate("[...new Set([...document.querySelectorAll('#side .dock.dkact')].map(e => e.getAttribute('data-dock')))].sort()")

    def count():
        return item_count(pg)

    def sel_bounds_mm():
        return pg.evaluate("(function(){ var b = evoDraw.sel()[0].bounds, k = 25.4 / 96; return [b.left * k, b.top * k, b.width * k, b.height * k]; })()")

    def close_all():
        for _ in range(20):
            if not pg.evaluate("document.querySelectorAll('#dkTabs button').length"):
                break
            pg.click('#side .dkact .dkx')   # the shown docker's X; the next tab then shows

    # 1. Default: no panel, the canvas takes the room, palette at the edge.
    check('dockers: none open by default', open_keys() == [] and not pg.evaluate("document.body.classList.contains('dock-open')"), open_keys())
    check('dockers: the column is hidden at start', not pg.is_visible('#side'))
    stg, pal, sbv = g('#stage'), g('#pal'), g('#sbV')
    check('dockers: canvas runs to the scrollbar, which sits against the palette',
          abs(stg[0] + stg[2] - sbv[0]) < 1 and abs(sbv[0] + sbv[2] - pal[0]) < 1, (stg, sbv, pal))
    check('dockers: with no docker the canvas reaches 44 px from the right', abs(stg[0] + stg[2] - (1440 - 44)) < 1, stg)
    menu_items = pg.evaluate("[...document.querySelectorAll('#menubar .mi[data-dock]')].map(b => b.getAttribute('aria-checked'))")
    check('dockers: Window > Dockers lists nine dockers, none ticked', len(menu_items) == 9 and all(v == 'false' for v in menu_items), menu_items)
    check('dockers: no new control says Delete or Hapus',
          pg.evaluate("[...document.querySelectorAll('#secAlign button, #menubar .mi[data-dock], #menubar .mi[data-dock-tx]')].every(b => !/Delete|Hapus/.test(b.textContent))"))
    pg.evaluate("evoDraw.select([])")
    make_rect(pg, 20, 20, 60, 40)
    pg.evaluate("evoDraw.select([])")
    pg.wait_for_timeout(150)
    pg.screenshot(path=DOCK1_SHOT)
    check('dock1.png written at 1440x900', png_size(DOCK1_SHOT) == (1440, 900), png_size(DOCK1_SHOT))

    # Rulers stay exact with a docker open and after it closes (ticks sit on their values, origin on the page corner).
    ok_h, _ = tick_check(pg, 'h')
    ok_v, _ = tick_check(pg, 'v')
    check('dockers: rulers are exact with the column open', ok_h and ok_v, (ok_h, ok_v))

    # 2. Transformations > Position: relative offset with two copies, then undo with Ctrl+Z (shortcut still reaches the canvas).
    make_rect(pg, 20, 20, 40, 20)
    dock_show(pg, 'transform', 'pos')
    side, stg, sbv, pal = g('#side'), g('#stage'), g('#sbV'), g('#pal')
    check('dockers: Transformations opens as a column between scrollbar and palette',
          open_keys() == ['transform'] and abs(sbv[0] + sbv[2] - side[0]) < 1 and abs(side[0] + side[2] - pal[0]) < 1 and abs(side[2] - 260) < 1,
          (side, sbv, pal))
    check('dockers: canvas stops at the scrollbar when a docker is open', abs(stg[0] + stg[2] - sbv[0]) < 1, (stg, sbv))
    rul = g('#rulH')
    check('dockers: ruler and scrollbar follow the narrower canvas', abs(rul[0] + rul[2] - (stg[0] + stg[2])) < 1 and abs(g('#sbH')[0] + g('#sbH')[2] - (stg[0] + stg[2])) < 1, (rul, stg))
    pg.check('#posRel')
    pg.fill('#pX', '5')
    pg.fill('#posCopies', '2')
    before = count()
    pg.click('#posApply')
    check('Position Apply with 2 copies adds two objects', count() == before + 2, (before, count()))
    lefts = pg.evaluate("evoDraw.sel().map(function(i){return i.bounds.left*25.4/96}).sort(function(a,b){return a-b})")
    check('copies step by the relative offset (5 mm each)', len(lefts) == 2 and abs(lefts[0] - 25) < 0.05 and abs(lefts[1] - 30) < 0.05, lefts)
    pg.uncheck('#posRel')
    pg.keyboard.press('Control+z')
    check('Ctrl+Z after Apply undoes the copies (focus is not kept in the docker)', count() == before, (before, count()))

    # Guides keep their ruler value on screen when the column opens (they are drawn from the same view).
    pg.evaluate("evoDraw.S.guides.h = [120 * 96 / 25.4]; evoDraw.refresh();")
    pg.wait_for_timeout(120)   # the overlay is drawn on the next frame
    def guide_row():
        return pg.evaluate("(function(){ var p = paper.view.projectToView(new paper.Point(0, evoDraw.S.guides.h[0])); return p.y; })()")
    gy0 = guide_row()
    px0 = guide_pixels(pg, 'h')['row']
    check('dockers: a guide is drawn where its ruler value is', abs(px0 - gy0) <= 1.5, (px0, gy0))
    dock_show(pg, 'objects')
    pg.wait_for_timeout(120)
    gy1 = guide_row()
    px1 = guide_pixels(pg, 'h')['row']
    check('dockers: the guide is still drawn on its ruler value with the column open', abs(px1 - gy1) <= 1.5 and abs(gy1 - gy0) < 1e-6, (px1, gy1, gy0))
    pg.evaluate("evoDraw.S.guides.h = []; evoDraw.refresh();")
    dock_show(pg, 'transform', 'pos')

    # 3. Shortcut check: after Apply the arrow keys nudge the selection, not the field.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    x0 = sel_bounds_mm()[0]
    pg.fill('#pX', '3')
    pg.click('#posApply')
    x1 = sel_bounds_mm()[0]
    check('Position Apply moves the object to X 3 mm', abs(x1 - 3) < 0.05, x1)
    nud = pg.evaluate("evoDraw.S.nudge")
    pg.keyboard.press('ArrowRight')
    x2 = sel_bounds_mm()[0]
    check('after Apply the arrow key nudges the object (docker does not keep the keys)', abs((x2 - x1) - nud * 25.4 / 96) < 0.02, (x1, x2, nud))

    # 4. Rotate: 90 degrees turns a 40 x 20 mm rectangle upright.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'transform', 'rot')
    pg.fill('#rotBy', '90')
    pg.click('#btnRotate')
    w_rot = sel_bounds_mm()[2]
    check('Rotate Apply turns the 40 x 20 mm object upright (20 mm wide)', abs(w_rot - 20) < 0.05, w_rot)

    # 5. Scale and Mirror: one copy at half size.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'transform', 'scale')
    w_before = sel_bounds_mm()[2]
    before = count()
    pg.fill('#scCopies', '1')
    pg.fill('#scW', '50')
    pg.fill('#scH', '50')
    pg.click('#btnScale')
    w_copy = sel_bounds_mm()[2]
    check('Scale with 1 copy adds one object at 50 %', count() == before + 1 and abs(w_copy - 0.5 * w_before) < 0.05, (w_before, w_copy))
    pg.fill('#scCopies', '0')
    pg.keyboard.press('Control+z')

    # 6. Size: W = 30 mm with Apply.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'transform', 'size')
    pg.fill('#pW', '30')
    pg.click('#szApply')
    check('Size Apply sets the width to 30 mm', abs(sel_bounds_mm()[2] - 30) < 0.05, sel_bounds_mm()[2])
    pg.keyboard.press('Control+z')

    # 7. Skew: a horizontal skew changes the width of the box.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'transform', 'skew')
    w_s0 = sel_bounds_mm()[2]
    pg.fill('#skX', '20')
    pg.click('#btnSkew')
    check('Skew Apply changes the box', abs(sel_bounds_mm()[2] - w_s0) > 0.5, (w_s0, sel_bounds_mm()[2]))
    pg.keyboard.press('Control+z')

    # 8. Step and Repeat: 2 copies.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'repeat')
    before = count()
    pg.fill('#rpN', '2')
    pg.click('#rpGo')
    check('Step and Repeat docker adds 2 copies', count() == before + 2, (before, count()))
    pg.keyboard.press('Control+z')

    # 9. Align and Distribute: two boxes end up with the same left edge.
    pg.evaluate("""() => { const k = 96 / 25.4;
        const a = new paper.Path.Rectangle(new paper.Point(60 * k, 80 * k), new paper.Size(20 * k, 10 * k));
        const b = new paper.Path.Rectangle(new paper.Point(90 * k, 90 * k), new paper.Size(15 * k, 10 * k));
        a.data = {kind: 'rect', radius: 0}; b.data = {kind: 'rect', radius: 0};
        evoDraw.select([a, b]); }""")
    dock_show(pg, 'align')
    pg.click('#secAlign button[data-act="alignL"]')
    lefts = pg.evaluate("evoDraw.sel().map(function(i){return Math.round(i.bounds.left*100)})")
    check('Align Left docker button puts both left edges together', len(set(lefts)) == 1, lefts)

    # 10. Object Manager: adds a layer.
    dock_show(pg, 'objects')
    layers_before = pg.evaluate("paper.project.layers.length")
    pg.click('#lAdd')
    check('Object Manager adds a layer', pg.evaluate("paper.project.layers.length") == layers_before + 1)

    # 11. Properties: fill, then outline width, both through the docker.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'props')
    pg.select_option('#boxFill select', 'solid')
    pg.fill('#boxFill input[type=text]', '#00ff00')
    pg.press('#boxFill input[type=text]', 'Enter')
    check('Properties: HEX fill applies', pg.evaluate("evoDraw.sel()[0].fillColor && evoDraw.sel()[0].fillColor.toCSS(true)") == '#00ff00',
          pg.evaluate("evoDraw.sel()[0].fillColor && evoDraw.sel()[0].fillColor.toCSS(true)"))
    pg.fill('#pStrokeW', '3')
    pg.press('#pStrokeW', 'Enter')
    check('Properties: outline width applies', pg.evaluate("evoDraw.sel()[0].strokeWidth") == 3, pg.evaluate("evoDraw.sel()[0].strokeWidth"))

    # 12. Create Object: a 25 x 15 mm rectangle in the middle of the page.
    dock_show(pg, 'create')
    pg.evaluate("evoDraw.select([])")
    pg.select_option('#cKind', 'rect')
    pg.fill('#cW', '25')
    pg.fill('#cH', '15')
    pg.click('#cMake')
    check('Create Object makes a 25 mm wide object', abs(sel_bounds_mm()[2] - 25) < 0.05, sel_bounds_mm())

    # 13. Trace Bitmap: a raster becomes vector paths.
    pg.evaluate("evoDraw.select([])")
    pg.evaluate("""() => new Promise(res => {
        const c = document.createElement('canvas'); c.width = 120; c.height = 120;
        const x = c.getContext('2d'); x.fillStyle = '#ffffff'; x.fillRect(0, 0, 120, 120);
        x.fillStyle = '#000000'; x.beginPath(); x.arc(60, 60, 45, 0, Math.PI * 2); x.fill();
        const r = new paper.Raster({source: c.toDataURL('image/png')});
        r.onLoad = () => { r.fitBounds(new paper.Rectangle(0, 0, 120, 120)); r.position = new paper.Point(300, 300); evoDraw.select([r]); res(true); };
    })""")
    dock_show(pg, 'trace')
    pg.click('#trGo')
    check('Trace Bitmap docker turns the raster into paths',
          pg.evaluate("paper.project.getItems({class: paper.Raster}).length") == 0 and pg.evaluate("paper.project.getItems({class: paper.Path}).filter(function(p){return p.segments.length > 3}).length") >= 1)

    # 14. Convert to Bitmap: the selected rectangle becomes a raster.
    pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
    dock_show(pg, 'convert')
    pg.click('#bmGo')
    pg.wait_for_function("paper.project.getItems({class: paper.Raster}).length > 0", timeout=5000)
    check('Convert to Bitmap docker adds a raster', pg.evaluate("paper.project.getItems({class: paper.Raster}).length") >= 1)

    # 15. Page Setup: landscape, then units in centimetres.
    dock_show(pg, 'page')
    pg.click('#pgLandscape')
    check('Page Setup: Mendatar makes the page landscape', pg.evaluate("evoDraw.S.pageW > evoDraw.S.pageH"))
    pg.click('#pgPortrait')
    pg.select_option('#pgUnit', 'cm')
    check('Page Setup: units change for the whole program', pg.evaluate("evoDraw.S.units") == 'cm' and pg.evaluate("document.getElementById('unitSel').value") == 'cm')
    pg.select_option('#pgUnit', 'mm')

    # 16. Tabs and close: several dockers are tabs in one column; closing the shown one shows another.
    close_all()
    check('dockers: closing every docker hides the column and widens the canvas',
          not pg.is_visible('#side') and abs(g('#stage')[0] + g('#stage')[2] - (1440 - 44)) < 1)
    ok_h, _ = tick_check(pg, 'h')
    ok_v, _ = tick_check(pg, 'v')
    check('dockers: rulers are exact again after the column closes', ok_h and ok_v, (ok_h, ok_v))
    dock_show(pg, 'objects')
    dock_show(pg, 'page')
    tabs = pg.evaluate("[...document.querySelectorAll('#dkTabs button')].map(b => b.textContent)")
    check('dockers: two open dockers are two tabs', tabs == ['Object Manager', 'Page Setup'], tabs)
    check('dockers: only the active tab is shown', pg.is_visible('#secPage') and not pg.is_visible('#secLayers'))
    pg.click('#dkTabs button:text-is("Object Manager")')
    check('dockers: clicking a tab shows that docker', pg.is_visible('#secLayers') and not pg.is_visible('#secPage'))
    pg.click('#secLayers > .dkh .dkx')
    check('dockers: the X closes the shown docker and the next tab is shown',
          open_keys() == ['page'] and pg.is_visible('#secPage') and pg.evaluate("document.querySelectorAll('#dkTabs button').length") == 1, open_keys())
    pg.click('#secPage > .dkh .dkx')
    check('dockers: closing the last docker hides the column', open_keys() == [] and not pg.is_visible('#side'))

    # 17. Shortcuts open dockers (Alt+F7 to Alt+F10 pick the Transformations sub-tab).
    pg.keyboard.press('Alt+F9')
    check('Alt+F9 opens Transformations on Scale and Mirror', open_keys() == ['transform'] and pg.is_visible('#btnMirH'))
    pg.keyboard.press('Alt+F10')
    check('Alt+F10 shows the Size sub-tab', pg.is_visible('#pW') and not pg.is_visible('#btnMirH'))
    before = count()
    pg.keyboard.press('Control+Shift+D')
    check('Ctrl+Shift+D opens Step and Repeat, and makes no copies', 'repeat' in open_keys() and count() == before, (before, count()))
    pg.keyboard.press('Alt+Enter')
    check('Alt+Enter opens Properties', 'props' in open_keys(), open_keys())
    pg.keyboard.press('Alt+F7')
    check('Alt+F7 shows the Position sub-tab', pg.is_visible('#posApply') and not pg.is_visible('#pW'))

    # 18. Window menu: checkmarks follow the dockers, and clicking an item toggles one.
    pg.click('#topbar .menu > .mtitle:text-is("Window")')
    pg.hover('#menubar .menu.open > .dd > .sub > .subt')
    check('Window > Dockers ticks an open docker', pg.get_attribute('#menubar .menu.open .sub.open .mi[data-dock="props"]', 'aria-checked') == 'true')
    pg.click('#menubar .menu.open .sub.open .mi[data-dock="props"]')
    check('Window > Dockers unticks it when clicked again', not pg.is_visible('#secFill') and pg.get_attribute('#topbar [data-dock="props"]', 'aria-checked') == 'false')

    # 19. Status bar: double-click the fill indicator opens Properties.
    pg.evaluate("evoDraw.select([])")
    pg.dblclick('#indFill')
    check('double-clicking the Fill indicator opens Properties', 'props' in open_keys(), open_keys())

    # 20. Canvas width change: the view centre stays, and a click on an object lands on it.
    pg.evaluate("evoDraw.select([])")
    close_all()
    c0 = pg.evaluate("[paper.view.center.x, paper.view.center.y]")
    dock_show(pg, 'transform', 'pos')
    c1 = pg.evaluate("[paper.view.center.x, paper.view.center.y]")
    check('opening a docker keeps the view centre', abs(c0[0] - c1[0]) < 1e-6 and abs(c0[1] - c1[1]) < 1e-6, (c0, c1))
    make_rect(pg, 150, 120, 30, 20)
    pg.evaluate("evoDraw.select([])")
    click(pg, *pick_page_point(pg, 165, 130))
    picked = pg.evaluate("evoDraw.sel().map(function(i){return i.data && i.data.kind})")
    check('after the canvas narrows, a click selects the object under the pointer', picked == ['rect'], picked)
    pg.keyboard.press('Escape')
    pg.evaluate("evoDraw.select([])")
    close_all()
    c2 = pg.evaluate("[paper.view.center.x, paper.view.center.y]")
    check('closing it keeps the view centre too', abs(c2[0] - c0[0]) < 1e-6 and abs(c2[1] - c0[1]) < 1e-6, (c0, c2))

    # 21. Persistence: open state, the active tab and the sub-tab survive a reload.
    dock_show(pg, 'objects')
    dock_show(pg, 'transform', 'size')
    pg.keyboard.press('Alt+F7')
    saved = pg.evaluate("localStorage.getItem('evodraw.dockers')")
    pg.reload()
    pg.wait_for_timeout(400)
    check('dockers: open dockers and the active tab are saved', saved is not None and '"transform"' in saved and '"objects"' in saved, saved)
    tabs = pg.evaluate("[...document.querySelectorAll('#dkTabs button')].map(b => b.textContent)")
    check('dockers: both are open again after a reload, Transformations shown', tabs == ['Object Manager', 'Transformations'] and open_keys() == ['transform'], (tabs, open_keys()))
    check('dockers: the active tab and the Position sub-tab are remembered',
          pg.is_visible('#posApply') and pg.evaluate("[...document.querySelectorAll('#txTabs button[aria-selected=true]')].map(b=>b.textContent)") == ['Position'])
    # Unreadable saved state is ignored, not an error.
    pg.evaluate("localStorage.setItem('evodraw.dockers', '{not json')")
    pg.reload()
    pg.wait_for_timeout(400)
    check('dockers: an unreadable saved state starts with none open', open_keys() == [] and not pg.is_visible('#side'), open_keys())

    # 22. Screenshot: Transformations and Object Manager open (as tabs).
    pg.evaluate("localStorage.clear()")
    pg.reload()
    pg.wait_for_timeout(400)
    make_rect(pg, 30, 30, 60, 40)
    pg.evaluate("evoDraw.select([])")
    dock_show(pg, 'objects')
    dock_show(pg, 'transform', 'pos')
    pg.click('#dkTabs button:text-is("Transformations")')
    pg.wait_for_timeout(150)
    pg.screenshot(path=DOCK2_SHOT)
    check('dock2.png written at 1440x900', png_size(DOCK2_SHOT) == (1440, 900), png_size(DOCK2_SHOT))

    check('dockers: no console or page errors', not errors, errors[:5])
    ctx.close()


if __name__ == '__main__':
    sys.exit(run())
