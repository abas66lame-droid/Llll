#!/usr/bin/env python3
# معالج إعداد الجسر مع جهاز تسجيل وهمي: البحث يجد الجهاز، كلمة سر خاطئة تُرفض بالعربي، الصحيحة تعرض 3 كاميرات بصورها،
# والحفظ يكتب الكاميرات المختارة فقط في cameras.json — وكلمة السر لا تظهر في الصفحة أبداً.
#   CHROME=/usr/bin/google-chrome python3 tests/test_bridge_setup.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); CHROME = os.environ.get('CHROME')
NVR, BR = 8811, 8812


async def main():
    from playwright.async_api import async_playwright
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d)
    json.dump({'port': BR}, open(os.path.join(d, 'cameras.json'), 'w'))
    nvr = subprocess.Popen([sys.executable, os.path.join(HERE, 'fake_nvr.py'), str(NVR), 'mirsad_view', 'S3cret!'])
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    res = {}
    try:
        for _ in range(40):
            try: urllib.request.urlopen('http://127.0.0.1:%d/cameras' % BR, timeout=1); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch())
            pg = await b.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto('http://127.0.0.1:%d/setup' % BR)
            await pg.click('text=ابحث عن جهاز التسجيل'); await pg.wait_for_timeout(3800)
            res['found'] = await pg.inner_text('#devs')
            await pg.fill('#host', '127.0.0.1')
            # منفذ HTTP للجهاز الوهمي غير 80: نمرّره كما يفعل المستخدم المتقدم عبر الحقل المخفي http
            await pg.evaluate("(p) => { window.fetchOrig = window.fetch; window.fetch = (u, o) => { if(u === '/channels' && o && o.body) o.body.append('http', p); return window.fetchOrig(u, o); }; }", str(NVR))
            await pg.fill('#user', 'mirsad_view'); await pg.fill('#pw', 'wrong')
            await pg.click('text=اعرض الكاميرات'); await pg.wait_for_timeout(1500); res['bad'] = await pg.inner_text('#m2')
            await pg.fill('#pw', 'S3cret!'); await pg.click('text=اعرض الكاميرات'); await pg.wait_for_timeout(2500)
            res['good'] = await pg.inner_text('#m2')
            res['thumbs'] = await pg.evaluate("[...document.querySelectorAll('#cams img')].filter(i => i.naturalWidth > 0).length")
            await pg.click('label.cam:has([data-ch="1"]) img'); await pg.click('label.cam:has([data-ch="3"]) img'); res['counter'] = await pg.inner_text('#cnt'); await pg.fill('[data-nm="3"]', 'المدخل')
            await pg.fill('#addch', '7'); await pg.click('text=أضف القناة'); await pg.wait_for_timeout(1200)
            res['manual_thumb'] = await pg.evaluate("document.querySelector('[data-ch=\"7\"]').closest('.cam').querySelector('img').naturalWidth > 0")
            await pg.fill('[data-nm="7"]', 'مخزن')
            await pg.screenshot(path=os.environ.get('SHOT', '/dev/null'), full_page=True) if os.environ.get('SHOT') else None; await pg.click('text=حفظ وبدء المراقبة'); await pg.wait_for_timeout(5500); res['opened'] = pg.url.endswith('/cameras') and await pg.locator('#wall').count() == 1   # بعد الحفظ ينفتح جدار الكاميرات (هو الواجهة)
            html = await pg.content(); await pg.goto('http://127.0.0.1:%d/setup' % BR); html += await pg.content()
            res['pw_leak'] = 'S3cret!' in html
            await b.close()
        cfg = json.load(open(os.path.join(d, 'cameras.json'), encoding='utf-8'))
        res['saved'] = [(c['channel'], c['name']) for c in cfg['cameras']]
        ok = ('127.0.0.1' in res['found'] and 'غلط' in res['bad'] and 'لكيت 3' in res['good'] and res['thumbs'] == 3
              and res['saved'] == [(1, 'Shelf A'), (3, 'المدخل'), (7, 'مخزن')] and res['manual_thumb'] and res['opened'] and not res['pw_leak'] and cfg['nvr']['password'] == 'S3cret!' and not errs)
        print(('PASS' if ok else 'FAIL'), 'bridge setup wizard', res, errs)
    finally:
        br.terminate(); nvr.terminate()
    sys.exit(0 if ok else 1)

asyncio.run(main())
