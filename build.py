#!/usr/bin/env python3
"""Inline app.css, Paper.js and app.js (plus optional imagetracer) into one dist/EvoDraw.html."""
import hashlib
import os
import re
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, 'src')
OUT_DIR = os.path.join(ROOT, 'dist')
OUT = os.path.join(OUT_DIR, 'EvoDraw.html')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def esc_js(code):
    # A literal closing script tag inside inlined JS would end the <script> early.
    return re.sub(r'</(script)', r'<\\/\1', code, flags=re.IGNORECASE)


def main():
    html = read(os.path.join(SRC, 'index.html'))
    css = read(os.path.join(SRC, 'app.css'))
    app = read(os.path.join(SRC, 'app.js'))
    paper = read(os.path.join(ROOT, 'node_modules', 'paper', 'dist', 'paper-core.min.js'))
    scripts = []
    tracer_path = os.path.join(ROOT, 'node_modules', 'imagetracerjs', 'imagetracer_v1.2.6.js')
    if os.path.exists(tracer_path):
        scripts.append(esc_js(read(tracer_path)))
    scripts.append(esc_js(paper))
    scripts.append(esc_js(app))

    html = html.replace('<link rel="stylesheet" href="app.css">', '<style>\n' + css + '\n</style>')
    html = html.replace('<script src="app.js"></script>',
                        ''.join('<script>\n' + s + '\n</script>\n' for s in scripts))
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(html)
    print('wrote', OUT, len(html), 'bytes')
    build_pwa(html)


def build_pwa(html):
    """public/ is what Cloudflare serves: installable, works offline."""
    pub = os.path.join(ROOT, 'public')
    shutil.copytree(os.path.join(SRC, 'pwa'), pub, dirs_exist_ok=True)
    head = ('<link rel="manifest" href="manifest.webmanifest">'
            '<link rel="icon" href="icon.svg">'
            '<link rel="apple-touch-icon" href="icon-180.png">'
            '<meta name="theme-color" content="#1e2026">\n</head>')
    page = html.replace('</head>', head, 1)
    i = page.rindex('</body>')
    page = page[:i] + "<script>if('serviceWorker' in navigator&&location.protocol.startsWith('http'))navigator.serviceWorker.register('sw.js')</script>\n" + page[i:]
    with open(os.path.join(pub, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(page)
    version = hashlib.sha256(page.encode()).hexdigest()[:10]
    with open(os.path.join(pub, 'sw.js'), 'w') as f:
        f.write(SW.replace('VERSION', version))


SW = """const C='evodraw-VERSION';
const F=['./','manifest.webmanifest','icon.svg','icon-180.png','icon-192.png','icon-512.png'];
self.addEventListener('install',e=>e.waitUntil(caches.open(C).then(c=>c.addAll(F)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{if(e.request.method!=='GET')return;
e.respondWith(fetch(e.request).then(r=>{if(r.ok){const cp=r.clone();caches.open(C).then(c=>c.put(e.request,cp))}return r}).catch(()=>caches.match(e.request)))});
"""


if __name__ == '__main__':
    main()
