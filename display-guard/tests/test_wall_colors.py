#!/usr/bin/env python3
# جدار الكاميرات بالألوان + النسخة المحلية (مجلد «نسخة مرصاد»): كاميرا مفتوحة بمِرصاد = أخضر؛ تنبيه مفتوح = أحمر؛ الموظف يضغط «✓ صحيح» ← الحالة تنسكر وترجع خضراء.
#   CHROME=/usr/bin/google-chrome python3 tests/test_wall_colors.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8851
async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    json.dump({'port': PORT, 'fps': 4, 'cameras': [{'id': 't', 'name': 'كاميرا الاختبار', 'file': os.path.join(HERE, 'out', 'carrytake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); res = {}
    try:
        for _ in range(40):
            try: urllib.request.urlopen('http://127.0.0.1:%d/cameras.json' % PORT, timeout=1); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(); errs = []
            app = await ctx.new_page(); app.on('pageerror', lambda e: errs.append(str(e)))
            await app.goto('http://127.0.0.1:%d/app#cam-t' % PORT); await app.wait_for_timeout(6000)
            wall = await ctx.new_page(); await wall.goto('http://127.0.0.1:%d/cameras' % PORT)
            cls = lambda: wall.evaluate("document.getElementById('c_t').className")
            await wall.wait_for_timeout(4000); res['green'] = await cls()
            await app.evaluate("() => { const e = { id: 'w1', zone: S.zones[0].id, kind: 'removal', status: 'incident', t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 } }; S.events.unshift(e); putEvent(e); }")
            for _ in range(20):   # اللون يوصل خلال ثواني (نبضة كل 1.5 ث + تحديث الجدار كل 2.5 ث)
                await wall.wait_for_timeout(500); res['red'] = await cls()
                if 'a-red' in res['red']: break
            await wall.wait_for_timeout(5500); res['wall_case'] = 'تنبيه مفتوح' in await wall.inner_text('#cs')
            await app.evaluate("teach('w1', true)")
            for _ in range(20):
                await wall.wait_for_timeout(500); res['after_ok'] = await cls()
                if 'a-green' in res['after_ok']: break
            res['resolved'] = await app.evaluate("S.events.find(e => e.id === 'w1').resolution")
            await app.wait_for_timeout(1500); import glob; f = glob.glob(os.path.join(d, 'نسخة مرصاد', '*', 'case_w1.json'))
            res['backup'] = bool(f) and json.load(open(f[0], encoding='utf-8'))['resolution'] == 'theft'
            r = await app.evaluate("fetch('/backup?name=' + encodeURIComponent('../evil.json'), { method: 'POST', body: 'x' }).then(r => r.json())"); res['safe_name'] = not r['ok']
            # (شكوى ميدانية 2026-12) «ما أگدر أرجع لجدار الكاميرات بعد ما أدخل على المراقبة»: زر بالرأس يفتح الجدار بتبويبه والمراقبة تبقى شغّالة
            async with ctx.expect_page() as np: await app.click('text=جدار الكاميرات')
            w2 = await np.value; await w2.wait_for_load_state(); res['back_to_wall'] = w2.url.endswith('/cameras') and await w2.locator('#wall').count() == 1 and await app.evaluate('S.running')
            # زر جودة الصورة بالجدار: ينحفظ بالإعدادات والكاميرات ترجع تشتغل
            await wall.click('text=خفيفة'); await wall.wait_for_timeout(5000)
            res['quality_saved'] = json.load(open(os.path.join(d, 'cameras.json'), encoding='utf-8')).get('quality') == 'light'
            st = json.load(urllib.request.urlopen('http://127.0.0.1:%d/cameras.json' % PORT, timeout=3))['cameras'][0]; res['after_quality'] = [st['ok'], st['quality']]
            await b.close()
    finally: br.terminate()
    ok = 'a-green' in res['green'] and 'a-red' in res['red'] and 'a-green' in res['after_ok'] and res['resolved'] == 'theft' and res['backup'] and res['safe_name'] and res['wall_case'] and res['back_to_wall'] and res['quality_saved'] and res['after_quality'] == [True, 'light'] and not errs
    print('PASS' if ok else 'FAIL', 'wall colors', res, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
