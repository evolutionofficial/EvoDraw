#!/usr/bin/env python3
"""Acceptance tests for Evo Draw (headless Chromium via Playwright, file:// URL).

Fails on any console error or page error. Writes shot.png in the project root.
"""
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
HTML = 'file://' + os.path.join(ROOT, 'dist', 'EvoDraw.html')
SHOT = os.path.join(ROOT, 'shot.png')
MOBILE_SHOT = os.path.join(ROOT, 'mobile.png')
UI_SHOT = os.path.join(ROOT, 'ui.png')
UI_MOBILE_SHOT = os.path.join(ROOT, 'ui-mobile.png')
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
    check('phone: canvas does not run under the palette strip', box('#stage')[0] + box('#stage')[2] <= pal[0] + 1, (box('#stage'), pal))
    pg.set_viewport_size({'width': 390, 'height': 700})
    pg.wait_for_timeout(300)
    pg.screenshot(path=UI_MOBILE_SHOT)
    pg.set_viewport_size({'width': 390, 'height': 844})
    pg.wait_for_timeout(200)
    check('phone: no console or page errors', not errors, errors[:5])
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
        pg.click('button[data-act=weld]')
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
        with pg.expect_download() as dl:
            pg.click('button[data-act=exportSvg]')
        svg_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'out.svg')
        dl.value.save_as(svg_path)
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
        check('object drawn off the page is kept', off is not None and abs(off[0] - (-60 * MM)) < 1, off)
        pg.click('#tools [data-tool=select]')

        pg.select_option('#exArea', 'all')
        with pg.expect_download() as dl:
            pg.click('button[data-act=exportSvg]')
        all_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'all.svg')
        dl.value.save_as(all_path)
        with open(all_path, encoding='utf-8') as f:
            all_svg = f.read()
        vb_all = _re_vb(all_svg)
        check('"Semua gambar" export contains the off-page object', vb_all is not None and vb_all[0] < -50 and vb_all[1] < -30, vb_all)

        pg.select_option('#exArea', 'page')
        with pg.expect_download() as dl:
            pg.click('button[data-act=exportSvg]')
        page_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'page.svg')
        dl.value.save_as(page_path)
        with open(page_path, encoding='utf-8') as f:
            page_svg = f.read()
        check('"Halaman" export viewBox is the page', 'viewBox="0 0 794 1123"' in page_svg)
        check('"Halaman" export has no selection colour or rulers', '#2d8cff' not in page_svg.lower() and '<rect' not in page_svg)

        pg.select_option('#exArea', 'sel')
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).filter(function(i){return i.bounds.left<0})[0]])")
        with pg.expect_download() as dl:
            pg.click('button[data-act=exportSvg]')
        sel_path = os.path.join(tempfile.mkdtemp(prefix='evo_'), 'sel.svg')
        dl.value.save_as(sel_path)
        with open(sel_path, encoding='utf-8') as f:
            sel_vb = _re_vb(f.read())
        check('"Seleksi" export is cropped to the selected object', sel_vb is not None and sel_vb[2] < 60 * MM and sel_vb[0] < -50, sel_vb)
        pg.select_option('#exArea', 'page')

        pg.evaluate("evoDraw.select([])")
        pg.click('button[data-act=fitAll]')
        pg.wait_for_timeout(100)
        fa = pg.evaluate("(function(){var b=paper.view.bounds;var r=paper.project.getItems({data:{kind:'rect'}})[0].bounds;return b.contains(r)})()")
        check('Muat semua brings every object into view', fa)

        # Screenshot with shapes inside and outside the page.
        pg.wait_for_timeout(200)
        pg.screenshot(path=UI_SHOT)

        # 5. Precise N-gon and mm sizing.
        pg.evaluate("evoDraw.select([])")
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
        pg.fill('#pW', '12,5')
        pg.press('#pW', 'Enter')
        pg.wait_for_timeout(100)
        rw2 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        check('comma decimal "12,5" mm sets width', abs(rw2 - 12.5 * MM) < 0.5, rw2)

        # Quick sides buttons change an existing polygon.
        pg.evaluate("evoDraw.select([])")
        pg.select_option('#cKind', 'polygon')
        pg.fill('#cW', '30'); pg.fill('#cH', '30'); pg.fill('#cSides', '5')
        pg.click('#cMake')
        pg.click('#sidesBtns button[data-n="8"]')
        sides8 = pg.evaluate("evoDraw.sel()[0].segments.length")
        check('quick button sets polygon to 8 sides', sides8 == 8, sides8)

        # Gradient fill on selection.
        pg.evaluate("""() => { const sel = document.querySelector('#boxFill select'); sel.value = 'linear'; sel.dispatchEvent(new Event('change')); }""")
        grad = pg.evaluate("evoDraw.sel()[0].fillColor && evoDraw.sel()[0].fillColor.type")
        check('linear gradient applied to fill', grad == 'gradient', grad)

        # Step-and-repeat duplicates.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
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
        pg.click('#trGo')
        traced = pg.evaluate("({rasters: paper.project.getItems({class: paper.Raster}).length, paths: paper.project.getItems({class: paper.Path}).filter(function(p){return p.segments.length>3}).length})")
        check('trace replaces raster with vector paths', traced['rasters'] == 0 and traced['paths'] >= 1, traced)

        # 7. Convert vectors to bitmap at 150 DPI.
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}}).pop()])")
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
        w0 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        pg.fill('#scW', '200'); pg.fill('#scH', '100'); pg.click('#btnScale')
        w1 = pg.evaluate("evoDraw.sel()[0].bounds.width")
        check('scale 200% doubles width', abs(w1 - 2 * w0) < 0.5, (w0, w1))
        pg.click('#btnMirH')
        check('mirror H keeps item count', pg.evaluate("evoDraw.sel().length") == 1)
        pg.fill('#rotCopies', '3'); pg.fill('#rotBy', '45'); pg.click('#btnRotate')
        check('rotate with 3 copies gives 3 new objects', pg.evaluate("evoDraw.sel().length") == 3)
        pg.keyboard.press('Control+z')
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        pg.fill('#skX', '10'); pg.click('#btnSkew')
        check('skew changes bounds', abs(pg.evaluate("evoDraw.sel()[0].bounds.width") - w1) > 0.1)
        pg.evaluate("evoDraw.select([paper.project.getItems({data:{kind:'rect'}})[0]])")
        before_n = pg.evaluate("paper.project.getItems({class: paper.Path}).length")
        pg.check('#applyDup')
        pg.fill('#scW', '50'); pg.fill('#scH', '50'); pg.click('#btnScale')
        pg.uncheck('#applyDup')
        check('apply-to-duplicate adds one path', pg.evaluate("paper.project.getItems({class: paper.Path}).length") == before_n + 1)

        # 7d. Text: bold, italic, alignment, then edit it again.
        pg.evaluate("evoDraw.select([paper.project.getItems({class: paper.PointText})[0]])")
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
            pg.click('button[data-act=save]')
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
        run_phone(browser)
        browser.close()

    failed = [r for r in results if not r[1]]
    print('\n%d passed, %d failed' % (len(results) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(run())
