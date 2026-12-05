# -*- coding: utf-8 -*-
"""
«استراحة المراجعة» (طلب المستخدم: «أريدها توگف شوي وأنا بالتنبيهات حتى يخف الأداء»):
  1) بالاستراحة المحرك ما يحلل ولا صورة، وما يطلع ولا حدث، حتى لو انشالت العلكة بهالوقت
  2) بعد الرجوع النقص ينكشف (مقارنة بالمرجع القديم) ويصير تنبيه بعد المهلة
  3) الكاميرا ترجع وحدها إذا الجدار سكت 15 ثانية
  python3 tests/make_videos.py   ثم   CHROME=/usr/bin/google-chrome python3 tests/test_pause.py
"""
import asyncio, os, sys
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = 'file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))
CHROME = os.environ.get('CHROME')
ZONE = [{'id': 'g', 'name': 'علكة', 'section': '', 'x': .35, 'y': .35, 'w': .3, 'h': .3}]


async def main():
    args = ['--no-sandbox', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-file-for-fake-video-capture=' + os.path.join(HERE, 'out', 'gum.y4m')]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=args) if CHROME else await p.chromium.launch(args=args)
        pg = await (await b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)).new_page()
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(HTML); await pg.wait_for_timeout(600)
        await pg.evaluate("z => { S.zones = z; S.cfg.test = true; S.cfg.testSec = 10; saveZones(); saveCfg(); window.loadMP = async () => {}; window.loadPose = async () => {}; }", ZONE)
        await pg.click('text=تشغيل الكاميرا')
        # العلكة تنشال بالثانية 4-6 من الفيديو: الاستراحة تبدي قبلها (والمرجع مأخوذ) وتخلص بعدها
        await pg.wait_for_function("S.frames >= 2 && !!ENG.base", timeout=15000)
        f0 = await pg.evaluate("(() => { setHold(true); return S.frames; })()")
        for _ in range(4): await pg.wait_for_timeout(2000); await pg.evaluate("setHold(true)")   # الجدار يكرر الرسالة
        mid = await pg.evaluate("({ f: S.frames, ev: S.events.length, buf: CLIP.buf.length, held: document.body.classList.contains('held') })")
        res = {'paused': mid['f'] == f0 and mid['ev'] == 0 and mid['held']}
        n0 = mid['buf']; await pg.wait_for_timeout(1500); res['no_clip_frames'] = await pg.evaluate("CLIP.buf.length") == n0
        await pg.evaluate("setHold(false)")
        await pg.wait_for_timeout(22000)
        ev = await pg.evaluate("S.events.map(e => [e.kind, e.status])")
        res['found_after'] = [s for k, s in ev if k == 'removal'] == ['incident'] and not await pg.evaluate("HOLD.on || document.body.classList.contains('held')")
        # الجدار سكت (انسدّ أو علّگ): الكاميرا ترجع وحدها
        f1 = await pg.evaluate("(() => { setHold(true); return S.frames; })()")
        await pg.wait_for_timeout(21000)
        res['self_resume'] = await pg.evaluate("!HOLD.on && S.frames") > f1
        await b.close()
        ok = all(res.values()) and not errs
        print('PASS' if ok else 'FAIL', 'pause', res, ev, errs or '')
        sys.exit(0 if ok else 1)

asyncio.run(main())
