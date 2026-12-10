#!/usr/bin/env python3
# (مراجعة 2026-12-08) جدار الكاميرات مخفي ورا تبويب ثاني (صفحة العدّاد، الميزان، أي موقع): كروم يبطّئ الصفحات المخفية
# (مؤقّتات مرة بالثانية أو بالدقيقة، وممكن «يجمّدها» أو يشيلها من الذاكرة). لازم المحرك يبقى يحلل ويطلع التنبيه وهو مخفي،
# والجدار ماسك قفل (Web Lock) حتى كروم ما يجمّده ولا يشيله.
# ملاحظة: بلاي رايت يخلّي كل صفحاته «ظاهرة» (ما نگدر نخلّي التبويب مخفي هنا)، فالفحص: التبويب الثاني بالواجهة وبلا أعلام بلاي رايت
# اللي تمنع التبطيء، والتحليل يبقى بنفس السرعة والتنبيه يطلع، والقفل ممسوك. «_hidden» للمعلومة بس.
#   CHROME=/usr/bin/google-chrome python3 tests/test_wall_hidden.py   (يحتاج ffmpeg و tests/out/handtake.y4m)
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8871; U = 'http://127.0.0.1:%d' % PORT
ZL = {'id': 'zl', 'name': 'عارضة يسار', 'section': '', 'x': 0.08, 'y': 0.2, 'w': 0.38, 'h': 0.6}


async def until(fn, sec=20, step=0.5):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False


async def main():
    if not os.environ.get('DISPLAY'):   # التبويب يصير «مخفي» بس بمتصفح بشاشة (حتى لو وهمية)
        if not shutil.which('xvfb-run'): print('SKIP: يحتاج شاشة أو xvfb-run'); return
        os.execvp('xvfb-run', ['xvfb-run', '-a', sys.executable] + sys.argv)
    d = tempfile.mkdtemp()
    shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    json.dump({'port': PORT, 'fps': 6, 'auto_ai': False, 'wall': ['sh'], 'cameras': [{'id': 'sh', 'name': 'رف', 'file': os.path.join(HERE, 'out', 'handtake.y4m')}]},
              open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    res = {}
    try:
        for _ in range(40):
            try: urllib.request.urlopen(U + '/cameras.json', timeout=2); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME'], headless=False, ignore_default_args=['--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding']) if os.environ.get('CHROME') else p.chromium.launch(headless=False, ignore_default_args=['--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding']))   # بلا أعلام بلاي رايت اللي تمنع كروم يبطّئ الصفحات المخفية
            ctx = await b.new_context(viewport={'width': 1300, 'height': 850}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append('wall: ' + str(e)))
            await wall.goto(U + '/cameras')
            fr = lambda: next(f for f in wall.frames if f.url.endswith('#cam-sh'))
            res['cam_runs'] = bool(await until(lambda: fr().evaluate("S.running && S.frames > 1"), 90, 1))
            await fr().evaluate("(z) => { S.zones = [z]; S.cfg.test = true; S.cfg.testSec = 10; S.cfg.ai = false; saveZones(); saveCfg(); }", ZL)
            res['wall_holds_lock'] = bool(await until(lambda: wall.evaluate("navigator.locks.query().then(q => q.held.some(l => l.name === 'mirsad-wall'))"), 10))
            f0 = await fr().evaluate("S.frames"); t0 = time.time(); await asyncio.sleep(10)
            fps0 = (await fr().evaluate("S.frames") - f0) / (time.time() - t0); res['_fps_visible'] = round(fps0, 2)
            # تبويب ثاني يصير بالواجهة: الجدار مخفي
            async with ctx.expect_page() as pi:   # تبويب جديد بنفس الشباك (مثل زر «📦 العدّاد»): الجدار يصير تبويب مخفي
                await wall.evaluate("window.open('/count', '_blank')")
            other = await pi.value; await other.bring_to_front()
            res['_hidden'] = await until(lambda: wall.evaluate("document.visibilityState === 'hidden'"), 10)
            f0 = await fr().evaluate("S.frames"); t0 = time.time(); await asyncio.sleep(10)
            fps = (await fr().evaluate("S.frames") - f0) / (time.time() - t0)
            res['_fps_hidden'] = round(fps, 2); res['analyses_while_hidden'] = fps >= 0.7 * fps0   # نفس سرعة التحليل تقريباً، مو مرة بالثانية أو بالدقيقة
            res['alert_while_hidden'] = bool(await until(lambda: fr().evaluate("S.events.some(e => ['removal', 'weak'].includes(e.kind))"), 150, 1))
            res['_events'] = await fr().evaluate("S.events.map(e => [e.kind, e.status])")
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

if __name__ == '__main__': asyncio.run(main())
