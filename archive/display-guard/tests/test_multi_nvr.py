#!/usr/bin/env python3
# عدة أجهزة تسجيل بعناوين مختلفة على حاسبة وحدة: نربط الجهاز الأول (قناتين)، بعدها «أضف جهاز تسجيل ثاني» (قناتين ثانية)،
# والكاميرات الأولى تبقى بأسمائها (c1، c3) والجديدة تاخذ أسماء ما تتصادم، وكل كاميرا تسحب من جهازها هي، وكلمات السر ما تظهر.
#   CHROME=/usr/bin/google-chrome python3 tests/test_multi_nvr.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
A, B, BR = 8821, 8823, 8822
async def main():
    from playwright.async_api import async_playwright
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); json.dump({'port': BR}, open(os.path.join(d, 'cameras.json'), 'w'))
    na = subprocess.Popen([sys.executable, os.path.join(HERE, 'fake_nvr.py'), str(A), 'viewA', 'PassA!'], stderr=subprocess.DEVNULL)
    nb = subprocess.Popen([sys.executable, os.path.join(HERE, 'fake_nvr.py'), str(B), 'viewB', 'PassB!'], stderr=subprocess.DEVNULL)
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); res = {}
    try:
        for _ in range(40):
            try: urllib.request.urlopen('http://127.0.0.1:%d/cameras.json' % BR, timeout=1); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            async def connect(port, user, pw, chans):
                await pg.goto('http://127.0.0.1:%d/setup' % BR); await pg.evaluate("window.HTTP=%d" % port)
                await pg.fill('#host', '127.0.0.1'); await pg.fill('#user', user); await pg.fill('#pw', pw); await pg.click('text=اعرض الكاميرات'); await pg.wait_for_timeout(2000)
                for ch in chans: await pg.click('label.cam:has([data-ch="%d"]) img' % ch)
                await pg.click('text=حفظ وبدء المراقبة'); await pg.wait_for_timeout(1500); return await pg.inner_text('#m3')
            res['first'] = await connect(A, 'viewA', 'PassA!', [1, 3])
            await pg.goto('http://127.0.0.1:%d/setup' % BR); res['list1'] = await pg.inner_text('#nvrs')
            await pg.click('text=أضف جهاز تسجيل ثاني'); res['cleared'] = await pg.input_value('#host') == ''
            res['second'] = await connect(B, 'viewB', 'PassB!', [1, 2])
            await pg.goto('http://127.0.0.1:%d/setup' % BR); html = await pg.content(); res['list2'] = await pg.inner_text('#nvrs')
            res['pw_leak'] = 'PassA!' in html or 'PassB!' in html or 'PassA' in res['first'] + res['second']
            await b.close()
        cfg = json.load(open(os.path.join(d, 'cameras.json'), encoding='utf-8'))
        res['cams'] = sorted((c['id'], c['nvr']) for c in cfg['cameras'])
        L = json.load(urllib.request.urlopen('http://127.0.0.1:%d/cameras.json' % BR))['cameras']; res['live'] = sorted(c['id'] for c in L)
    finally:
        br.terminate(); na.terminate(); nb.terminate()
    ok = (res['cams'] == [('c1', '127.0.0.1:8821'), ('c3', '127.0.0.1:8821'), ('n0-1p8823-1', '127.0.0.1:8823'), ('n0-1p8823-2', '127.0.0.1:8823')]
          and res['live'] == ['c1', 'c3', 'n0-1p8823-1', 'n0-1p8823-2'] and '2 كاميرا من 1' in res['first'] and '4 كاميرا من 2' in res['second']
          and res['cleared'] and '8823' in res['list2'] and not res['pw_leak'] and not errs)
    print('PASS' if ok else 'FAIL', 'multi NVR', res, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
