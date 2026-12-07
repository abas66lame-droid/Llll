#!/usr/bin/env python3
# العدّاد بطريقة «نقص الرف + الإيد» من أوله لآخره (طلب المستخدم 2026-12-07: «العداد فاشل… يسويه خارق»؛ كان «بعده على الخط القديم» وعدّه صفر):
#   - إعداد قديم بلا «طريقة» ينقلب وحده لنقص الرف
#   - الجدار الحقيقي يشغّل محرك مرصاد على الكاميرا، والمحرك يشوف علبة تنشال، والعدّاد يحسبها خلال ثواني
#   - صفحة العدّاد: الرقم الكبير، صورة الكاميرا المباشرة ومربع أخضر على مكان العلبة اللي طلعت، و«+» يصحّح عدد العلب
#   CHROME=/usr/bin/google-chrome python3 tests/test_count_shelf.py   (يحتاج ffmpeg و tests/out/handtake.y4m)
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8859; U = 'http://127.0.0.1:%d' % PORT
ZL = {'id': 'zl', 'name': 'عارضة يسار', 'section': '', 'x': 0.08, 'y': 0.2, 'w': 0.38, 'h': 0.6}
def get(u): return json.load(urllib.request.urlopen(U + u, timeout=5))
def post(u, j):
    rq = urllib.request.Request(U + u, json.dumps(j).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(rq, timeout=10))
async def until(fn, sec=20, step=0.5):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False

async def main():
    d = tempfile.mkdtemp()
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    json.dump({'port': PORT, 'fps': 6, 'cameras': [{'id': 'sh', 'name': 'رف الإكسسوار', 'file': os.path.join(HERE, 'out', 'handtake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    os.makedirs(os.path.join(d, 'count'))   # إعداد من نسخة قديمة: خط، وبلا «طريقة»
    json.dump({'enabled': True, 'cam': 'sh', 'line': [0.05, 0.72, 0.95, 0.72], 'in_side': -1}, open(os.path.join(d, 'count', 'settings.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env=dict(os.environ, MIRSAD_CASES_TICK='1')); res = {}
    try:
        for _ in range(40):
            try: get('/count/state.json'); break
            except Exception: time.sleep(0.25)
        s = get('/count/state.json')
        res['old_setting_becomes_shelf'] = s['settings']['mode'] == 'shelf' and s['configured'] and not s['active']
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1300, 'height': 850}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            cp = await ctx.new_page(); cp.on('pageerror', lambda e: errs.append('count: ' + str(e)))
            await cp.goto(U + '/count'); await cp.wait_for_function("()=>!document.getElementById('shelfv').hidden", timeout=10000)
            res['warns_not_on_wall'] = await until(lambda: cp.evaluate("!document.getElementById('swarn').hidden"), 8)
            await cp.click('#saddw')   # «أضفها للجدار هسة»
            res['added_to_wall'] = bool(await until(lambda: asyncio.sleep(0, get('/count/state.json')['cams'][0]['wall']), 8)) \
                and bool(await until(lambda: cp.evaluate("document.getElementById('swarn').hidden"), 8))
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append('wall: ' + str(e)))
            await wall.goto(U + '/cameras')
            fr = lambda: next(f for f in wall.frames if f.url.endswith('#cam-sh'))
            res['cam_runs'] = bool(await until(lambda: fr().evaluate("S.running && S.frames > 1"), 90, 1))
            await fr().evaluate("(z) => { S.zones = [z]; S.cfg.test = true; S.cfg.testSec = 10; S.cfg.ai = false; saveZones(); saveCfg(); }", ZL)
            t0 = time.time()
            res['engine_take_counted'] = bool(await until(lambda: asyncio.sleep(0, (get('/count/state.json')['shelf'] or {}).get('out', 0) >= 1), 150, 1))
            res['_secs_to_count'] = round(time.time() - t0)
            sh = get('/count/state.json')['shelf']; res['_shelf'] = {k: v for k, v in sh.items() if k != 'items'}
            await cp.bring_to_front()
            res['page_number'] = bool(await until(lambda: cp.evaluate("+document.getElementById('sout').textContent >= 1"), 8))
            res['live_picture_with_box'] = bool(await until(lambda: cp.evaluate("""(() => { const i = document.getElementById('simg'), c = document.getElementById('scv'); if(!i.naturalWidth || !c.width) return false;
                const x = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let g = 0; for(let k = 0; k < x.length; k += 4) if(x[k+3] && x[k+1] > 180 && (x[k] < 120 || x[k] > 230) && x[k+2] < 170) g++; return g > 30; })()"""), 10))   # أخضر (طلعت) أو أصفر (تنتظر)
            n0 = await cp.evaluate("+document.getElementById('sout').textContent")
            await cp.evaluate("document.querySelectorAll('#stab tr')[0].querySelectorAll('[data-n]')[1].click()")   # «+» بأول علبة
            res['plus_fixes_count'] = bool(await until(lambda: cp.evaluate("+document.getElementById('sout').textContent === %d" % (n0 + 1)), 8))
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

asyncio.run(main())
