#!/usr/bin/env python3
# كاشف الإخفاء على فيديو حقيقي (tests/real، MNNIT CC BY 4.0) بنماذج MediaPipe الحقيقية (يحتاج إنترنت، ~9 دقايق):
# بدون رسم عارضة ولا أي تلميح. الدرجات قريبة من الحد فتتغيّر بين تشغيلة وتشغيلة (إنذار 1–2 من 5)، فالمطلوب الثابت:
# الكاشف «يشوف» 4 سرقات على الأقل من 5 (إنذار أو اشتباه غير مؤكد)، وينذر على وحدة على الأقل، وولا إنذار إخفاء على الـ5 العادية.
#   CHROME=/usr/bin/google-chrome python3 tests/test_conceal_real.py
import asyncio, os, sys
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); HTML = 'file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))
async def run(p, name):
    b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page()
    await pg.add_init_script("window.MP_CPU = true")   # بدون كرت شاشة ببيئة الاختبار: النماذج على المعالج
    await pg.goto(HTML); await pg.wait_for_timeout(1500)
    await pg.evaluate("() => { S.cfg.test = true; S.cfg.testSec = 10; S.cfg.ai = true; saveCfg(); }")
    async with pg.expect_file_chooser() as fc: await pg.evaluate("pickVideoFile()")
    await (await fc.value).set_files(os.path.join(HERE, 'real', name + '.mp4')); await pg.wait_for_timeout(46000)
    ev = await pg.evaluate("[MP.state, S.events.map(e => [e.kind, e.status])]"); await b.close(); return ev
async def main():
    res = {}
    async with async_playwright() as p:
        for name in ['theft%d' % i for i in range(1, 6)] + ['normal%d' % i for i in range(1, 6)]:
            st, ev = await run(p, name); res[name] = ev; print(' ', name, st, ev, flush=True)
            if st != 'ready': print('SKIP conceal real: MediaPipe ما انحمّل (إنترنت؟)'); sys.exit(0)
    alarm = lambda n: any(k == 'conceal' and s == 'incident' for k, s in res[n]); flag = lambda n: any(k == 'conceal' for k, s in res[n])
    hit = sum(alarm('theft%d' % i) for i in range(1, 6)); seen = sum(flag('theft%d' % i) for i in range(1, 6)); fa = sum(alarm('normal%d' % i) for i in range(1, 6))
    ok = hit >= 1 and seen >= 4 and fa == 0
    print('PASS' if ok else 'FAIL', 'conceal on real video: alarms %d/5 thefts, flagged %d/5, false alarms %d/5 normals' % (hit, seen, fa)); sys.exit(0 if ok else 1)
asyncio.run(main())
