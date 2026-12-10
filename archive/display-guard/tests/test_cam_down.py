#!/usr/bin/env python3
"""(2026-12-08) كاميرا تنفصل بالليل كانت تطلع بس رسالة صغيرة على الشاشة، ومحد يدري للصبح. هسة: بلا صورة 5 دقايق = رسالة تليكرام مرة وحدة،
ولما ترجع رسالة ثانية؛ وكاميرا ما وصلت منها صورة أبد بعد 5 دقايق هم. بالفحص المهلة 4 ث بدل 5 دقايق، وتليكرام وهمي.
CHROME=/usr/bin/google-chrome python3 tests/test_cam_down.py"""
import asyncio, json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8873; U = 'http://127.0.0.1:%d' % PORT
async def until(fn, sec=20, step=0.5):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False
async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    clip = os.path.join(HERE, 'out', 'gum.y4m'); cut = os.path.join(d, 'cut')   # ملف «cut» موجود = الكيبل مگطوع: ffmpeg يطلع ويفشل
    real = shutil.which('ffmpeg'); bn = os.path.join(d, 'bin'); os.makedirs(bn); w = os.path.join(bn, 'ffmpeg')
    open(w, 'w').write('''#!%s
import os, subprocess, sys, time
if os.path.exists(%r): sys.stderr.write('Connection refused\\n'); sys.exit(1)
p = subprocess.Popen([%r] + sys.argv[1:])
while p.poll() is None:
    if os.path.exists(%r) and %r in ' '.join(sys.argv): p.kill(); sys.exit(1)
    time.sleep(0.2)
sys.exit(p.returncode)
''' % (sys.executable, cut, real, cut, 'gum.y4m')); os.chmod(w, 0o755)
    env = dict(os.environ, PATH=bn + os.pathsep + os.environ.get('PATH', ''))
    json.dump({'port': PORT, 'fps': 6, 'auto_ai': False, 'wall': ['ok', 'dead'], 'cameras': [{'id': 'ok', 'name': 'الرف', 'file': clip},
               {'id': 'dead', 'name': 'الباب', 'rtsp': 'rtsp://127.0.0.1:9/none'}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    json.dump({'seeded': True, 'd': {'haris_cfg': json.dumps({'site': 'فحص', 'tgToken': '1:x', 'tgChat': '5'})}}, open(os.path.join(d, 'store.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    res = {}; msgs = []
    try:
        for _ in range(60):
            try: urllib.request.urlopen(U + '/cameras.json', timeout=2); break
            except Exception: time.sleep(0.5)
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path=os.environ.get('CHROME')); ctx = await b.new_context(viewport={'width': 1200, 'height': 700})
            await ctx.add_init_script("window.DOWN_TELL = 4; window.DOWN_POLL = 500;")
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            async def tg(route):
                req = route.request; body = req.post_data_buffer or b''
                msgs.append(body.decode('utf-8', 'ignore')); await route.fulfill(status=200, headers={'Access-Control-Allow-Origin': '*'}, content_type='application/json', body='{"ok":true,"result":[]}')   # تليكرام الحقيقي يرسل هالترويسة
            await ctx.route('**/api.telegram.org/**', tg)
            wall = await ctx.new_page(); errs = []; wall.on('pageerror', lambda e: errs.append(str(e)))
            await wall.goto(U + '/cameras')
            said = lambda k: any(k in m for m in msgs)
            res['never_connected_told'] = bool(await until(lambda: asyncio.sleep(0, said('«الباب» ما وصلت منها صورة')), 40))
            fr = lambda: next(f for f in wall.frames if f.url.endswith('#cam-ok'))
            res['ok_cam_runs'] = bool(await until(lambda: fr().evaluate("S.running && S.frames > 3"), 40))
            res['no_false_down'] = not said('«الرف» بلا صورة')
            open(cut, 'w').close()   # «فصلوا كيبل» الكاميرا الشغّالة
            res['went_down_told'] = bool(await until(lambda: asyncio.sleep(0, said('«الرف» بلا صورة')), 40))
            n_down = sum(1 for m in msgs if '«الرف» بلا صورة' in m); await asyncio.sleep(4)
            res['told_once'] = sum(1 for m in msgs if '«الرف» بلا صورة' in m) == n_down == 1
            os.remove(cut)   # رجعت
            res['back_told'] = bool(await until(lambda: asyncio.sleep(0, said('«الرف» رجعت تشتغل')), 40))
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    res['_msgs'] = [m[-200:] for m in msgs][:8]
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)
if __name__ == '__main__': asyncio.run(main())
