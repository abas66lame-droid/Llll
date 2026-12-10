#!/usr/bin/env python3
# «🎞 تجربة بفيديو»: بدون كاميرا، مقطع mp4 مسجّل يشتغل كأنه كاميرا، وشيل الموبايل بيه يطلع حالة شيل.
#   CHROME=/usr/bin/google-chrome python3 tests/test_video_file.py   (يحتاج ffmpeg و tests/out/handtake.y4m)
import asyncio, os, subprocess, sys, tempfile
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); HTML = 'file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))
ZL = {'id': 'zl', 'name': 'عارضة يسار', 'section': '', 'x': 0.08, 'y': 0.2, 'w': 0.38, 'h': 0.6}
async def main():
    mp4 = os.path.join(tempfile.mkdtemp(), 'clip.mp4')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', os.path.join(HERE, 'out', 'handtake.y4m'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', mp4], check=True)
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(HTML); await pg.wait_for_timeout(1500)
        await pg.evaluate("(z) => { S.zones = [z]; S.cfg.test = true; S.cfg.testSec = 10; S.cfg.ai = false; saveZones(); saveCfg(); window.loadMP = async () => {}; }", ZL)
        async with pg.expect_file_chooser() as fc: await pg.evaluate("pickVideoFile()")
        await (await fc.value).set_files(mp4)
        await pg.wait_for_timeout(15000); src = await pg.evaluate("S.src")
        await pg.wait_for_timeout(60000)
        ev = await pg.evaluate("S.events.map(e => [e.kind, e.status])"); lost = await pg.evaluate("!!document.querySelector('#modal') && /انقطع/.test(document.querySelector('#modal').innerText)")
        await b.close()
    ok = src == 'file' and any(k == 'removal' for k, _ in ev) and not lost and not errs
    print('PASS' if ok else 'FAIL', 'video file source', src, ev, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
