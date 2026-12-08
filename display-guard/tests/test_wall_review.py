#!/usr/bin/env python3
# مراجعة الجدار (2026-12-08، نقد ذاتي بالليل): 4 أخطاء انلگت بقراءة كود الجدار، كل واحد صار له فحص هنا
#   1) تنبيه مفتوح ومقطعه يدور وحده والمستخدم راح: الكاميرات كانت تبقى بالاستراحة للأبد (المقطع كان يُحسب «المستخدم يراجع»)،
#      والصوت ساكت والقائمة واگفة. هسة: مقطع يدور مو مراجعة، وبعد مدة بلا لمسة (3 دقايق، هنا ?idle=6 ثواني) التنبيه ينسد وحده
#   2) جدار ثاني ينفتح: القديم يوگف بس كان يبقى ماسك «قفل الجدار» والجديد بلا حماية من التجميد. هسة الجديد ياخذه
#   3) حكم ✓/✗ يوصل للكاميرا وهي بعدها تتحمّل = كان يضيع (الكاميرا تبقى حمرة). هسة ينتظر لحد ما التنبيه ينقرا، وينطبّق مرة وحدة بس
#   4) جواب قديم من البرنامج بعد الحكم كان يرجّع أزرار ✓/✗ (والحكم ينعاد). هسة حكمك المحلي يبقى
#   CHROME=/usr/bin/google-chrome python3 tests/test_wall_review.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8859; U = 'http://127.0.0.1:%d' % PORT
def cams(): return json.load(urllib.request.urlopen(U + '/cameras.json', timeout=5))['cameras']
async def until(fn, sec=20, step=0.4):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False

EV = """(a) => { const [id, dt] = a; const e = { id, cam: CAM_ID, zone: S.zones[0].id, kind: 'removal', status: 'incident', t_start: now() - dt, box: { x: .2, y: .2, w: .1, h: .1 } };
  S.events.unshift(e); putEvent(e); }"""

async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    still = os.path.join(d, 'still.y4m')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', os.path.join(HERE, 'out', 'carrytake.y4m'), '-vf', 'select=eq(n\\,0),loop=239:1:0,setpts=N/12/TB', '-r', '12', '-frames:v', '240', still], check=True)
    json.dump({'port': PORT, 'fps': 6, 'cameras': [{'id': 'c%d' % i, 'name': 'كاميرا %d' % i, 'file': still} for i in range(2)]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, MIRSAD_CASES_TICK='1')); res = {}
    try:
        for _ in range(40):
            try: cams(); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1400, 'height': 850}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append(str(e)))
            await wall.goto(U + '/pick'); await wall.wait_for_selector('#g .c'); await wall.click('#all'); await wall.click('#go'); await wall.wait_for_url('**/cameras')
            await wall.goto(U + '/cameras?idle=6')
            fr = lambda i: next(f for f in wall.frames if f.url.endswith('#cam-c%d' % i))
            async def run2():
                if len([f for f in wall.frames if '#cam-' in f.url]) < 2: return False
                return all([await fr(i).evaluate("S.running && S.frames > 1 && S.zones.length > 0") for i in range(2)])
            res['cams_run'] = bool(await until(run2, 90, 1))

            # 3) حكم قبل ما الكاميرا يكون عندها التنبيه: 3 نسخ من نفس الحكم (الجدار يعيده) ← ينتظر وينطبّق مرة وحدة
            await fr(0).evaluate("() => { window._tc = 0; const o = teach; teach = function(){ window._tc++; return o.apply(this, arguments); }; }")
            for _ in range(3): await wall.evaluate("post('c0', {mirsad: 'teach', id: 't1', ok: false, why: 'none'})")
            await asyncio.sleep(1)
            res['teach_waits'] = await fr(0).evaluate("TEACH_WAIT.length === 1 && window._tc === 0")
            await fr(0).evaluate(EV, ['t1', 10])
            res['teach_applied_later'] = bool(await until(lambda: fr(0).evaluate("(S.events.find(e => e.id === 't1') || {}).truth === 'false'"), 8))
            await wall.evaluate("post('c0', {mirsad: 'teach', id: 't1', ok: false, why: 'none'})"); await asyncio.sleep(1)
            res['teach_once'] = await fr(0).evaluate("window._tc === 1")

            # 4) جواب قديم بعد الحكم ما يرجّع الأزرار
            await fr(1).evaluate(EV, ['s1', 20])
            res['s1_listed'] = bool(await until(lambda: wall.evaluate("CASES.some(c => c.id === 's1' && !c.truth)"), 15))
            stale = json.load(urllib.request.urlopen(U + '/cases?days=1', timeout=5))
            await wall.evaluate("judge('s1', true, '')")
            await wall.route('**/cases?*', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps(stale)))
            await wall.evaluate("cases()"); await asyncio.sleep(1)
            res['stale_keeps_judgment'] = await wall.evaluate("(CASES.find(c => c.id === 's1') || {}).truth === 'ok' && !document.querySelector('#cs button[data-id=\"s1\"]')")
            await wall.unroute('**/cases?*')

            # 1) تنبيه مفتوح ومقطعه يدور والمستخدم ما يلمس شي ← بعد المهلة ينسد والكاميرات ترجع
            await fr(0).evaluate(EV, ['v1', 30])
            await until(lambda: wall.evaluate("CASES.some(c => c.id === 'v1')"), 15)
            # الكاميرا تشغّل مقطع بنفسها (مثل مقطع تنبيه يدور): هذا مو «المستخدم يراجع»
            await fr(0).evaluate("""() => { const c = document.createElement('canvas'); c.width = 64; c.height = 48; const x = c.getContext('2d'); let k = 0;
              setInterval(() => { x.fillStyle = k++ % 2 ? '#f00' : '#00f'; x.fillRect(0, 0, 64, 48); }, 100);
              const v = document.createElement('video'); v.muted = true; v.srcObject = c.captureStream(10); document.body.appendChild(v); return v.play().then(() => 1); }""")
            await wall.evaluate("ACTW = Date.now(); view('v1')")
            res['alert_open_pauses'] = bool(await until(lambda: wall.evaluate("document.getElementById('vw').classList.contains('on') && document.body.classList.contains('paused')"), 5))
            t0 = time.time()
            res['idle_closes'] = bool(await until(lambda: wall.evaluate("!document.getElementById('vw').classList.contains('on') && !VIEW"), 20))
            res['_idle_s'] = round(time.time() - t0, 1)
            res['cams_resume'] = bool(await until(lambda: wall.evaluate("!document.body.classList.contains('paused') && !PAUSE"), 5))
            res['tile_not_held'] = bool(await until(lambda: fr(0).evaluate("!S.viewHold && !HOLD.on"), 8))

            # 2) جدار ثاني: القديم يوگف والجديد ياخذ القفل (ما يبقى ينتظره)
            w2 = await ctx.new_page(); w2.on('pageerror', lambda e: errs.append(str(e)))
            await w2.goto(U + '/cameras')
            res['new_wall_holds_lock'] = bool(await until(lambda: w2.evaluate("navigator.locks.query().then(q => q.held.filter(l => l.name === 'mirsad-wall').length === 1 && !q.pending.some(l => l.name === 'mirsad-wall'))"), 10))
            res['old_wall_stopped'] = bool(await until(lambda: wall.evaluate("STOP"), 15))
            res['no_js_errors'] = not [e for e in errs if 'AbortError' not in e and 'steal' not in e]; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

asyncio.run(main())
