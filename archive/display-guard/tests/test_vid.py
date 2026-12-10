# -*- coding: utf-8 -*-
"""
نموذج الفيديو المدرَّب (بلا ملف النموذج الكبير):
  1) الجسر: حساب الاحتمال من الخصائص بالرأس الحقيقي vid_head.json مع جلسة وهمية، ورفض حجم خاطئ.
  2) الصفحة: بعد «زيارة» فيها حركة يُستدعى النموذج مرة واحدة بـ8 لقطات 224×224؛ احتمال عالٍ ← تنبيه إخفاء، واطئ ← لا شيء.
  CHROME=/usr/bin/google-chrome python3 tests/test_vid.py
"""
import asyncio, importlib.util, json, math, os, sys
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS' if cond else 'FAIL'), name, info, flush=True)
try:
    import numpy as np
    spec = importlib.util.spec_from_file_location('mb', os.path.join(HERE, '..', 'bridge', 'mirsad_bridge.py')); mb = importlib.util.module_from_spec(spec); spec.loader.exec_module(mb)
    h = json.load(open(os.path.join(HERE, '..', 'bridge', 'vid_head.json'), encoding='utf-8')); f = np.array(h['mean'], np.float32) + np.array(h['scale'], np.float32) * np.sign(np.array(h['coef'], np.float32))
    class Fake:
        def run(self, _, feed): assert feed['pixel_values'].shape == (1, 8, 3, 224, 224); return [f[None]]
    mb.VID.update(sess=Fake(), head=h, np=np)
    p = mb.vid_judge(bytes(8 * 224 * 224 * 3)); want = 1 / (1 + math.exp(-(sum(abs(c) for c in h['coef']) + h['b'])))
    check('bridge: probability from features and the shipped head', abs(p - want) < 1e-3 and len(h['coef']) == 512, '%.4f' % p)
    import tempfile, base64, glob as _g
    mb.HERE = tempfile.mkdtemp(); vid = mb.vid_log('cam-7', p); rows = [json.loads(l) for fn in _g.glob(os.path.join(mb.HERE, '*', 'vid', '*.jsonl')) for l in open(fn, encoding='utf-8')]
    back = np.frombuffer(base64.b64decode(rows[0]['f']), dtype=np.float16) if rows else np.zeros(1)
    check('bridge: visit fingerprint saved for later on-site training', len(rows) == 1 and rows[0]['id'] == vid and vid.startswith('cam-7-') and back.shape == (512,) and float(np.abs(back - f).max()) < 0.01)
    try: mb.vid_judge(b'123'); bad = False
    except ValueError: bad = True
    check('bridge: wrong payload size rejected', bad)
except ImportError: print('SKIP bridge part (numpy not installed)')
async def page(score):
    async with async_playwright() as p:
        args = ['--no-sandbox', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-file-for-fake-video-capture=' + os.path.join(HERE, 'out', 'crowdtake.y4m')]
        b = await (p.chromium.launch(executable_path=os.environ['CHROME'], args=args) if os.environ.get('CHROME') else p.chromium.launch(args=args)); pg = await b.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.add_init_script("window.__v = []; window.VID_SCORE = async (px, a, b) => { window.__v.push([px.length, +(b - a).toFixed(1)]); return %s; };" % score)
        await pg.goto('file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))); await pg.wait_for_timeout(600)
        await pg.evaluate("() => { S.zones = []; S.cfg.test = true; S.cfg.testSec = 10; saveZones(); saveCfg(); window.loadMP = async () => {}; window.loadPose = async () => {}; }")
        await pg.click('text=تشغيل الكاميرا'); await pg.wait_for_timeout(40000)
        r = await pg.evaluate("({ calls: window.__v, ev: S.events.filter(e => e.kind === 'conceal').map(e => [e.status, e.vid, /نموذج الفيديو/.test(e.note)]) })"); await b.close(); return r, errs
hi, e1 = asyncio.run(page('0.9')); lo, e2 = asyncio.run(page('0.1'))
check('page: model called once per visit with 8 frames of 224x224', len(hi['calls']) >= 1 and all(c[0] == 8 * 224 * 224 * 3 for c in hi['calls']), hi['calls'])
check('page: high probability raises a concealment alarm', any(e[0] == 'incident' and e[1] == 0.9 and e[2] for e in hi['ev']) and not e1, hi['ev'])
check('page: low probability raises nothing', len(lo['calls']) >= 1 and not lo['ev'] and not e2, lo['ev'])
# زيارة طويلة (حركة لا تتوقف، كالمحل المزدحم): لا تُوزَّع 8 لقطات على 30 ثانية، بل نافذة 12 ثانية حول أكثر لحظة اشتباه؛ والزيارة القصيرة تُفحص كاملة كما قيست
async def windows():
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page()
        await pg.add_init_script("window.VID_SCORE = async () => 0.1;")
        await pg.goto('file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))); await pg.wait_for_timeout(600)
        r = await pg.evaluate("""() => { const out = []; VID.ok = true; VID.check = (a, b, cut) => out.push([a, b, !!cut]); const t = now();
          VID.span = { a: t - 31, b: t, hot: { t: t - 20, cp: 0.8 } }; VID.tick(); const cont = !!VID.span;
          VID.span = { a: t - 31, b: t }; VID.tick();
          VID.span = { a: t - 30, b: t - 18 }; VID.tick(); const ended = VID.span === null;
          return { t, out, cont, ended }; }"""); await b.close(); return r
w = asyncio.run(windows()); t = w['t']; o = w['out']
check('page: a long busy visit is checked with a 12 s window around the most suspicious moment', len(o) == 3 and o[0][2] and abs((o[0][1] - o[0][0]) - 12) < 0.01 and o[0][0] <= t - 20 <= o[0][1] and w['cont'], [[round(x[0] - t, 1), round(x[1] - t, 1), x[2]] for x in o])
check('page: without a suspicious moment the window is the last 12 s', len(o) == 3 and o[1][2] and abs(o[1][1] - t) < 0.01 and abs((o[1][1] - o[1][0]) - 12) < 0.01)
check('page: a visit that ends by itself is still checked whole', len(o) == 3 and not o[2][2] and abs((o[2][1] - o[2][0]) - 14) < 0.01 and w['ended'])
print('ALL PASS' if ok else 'FAILED'); sys.exit(0 if ok else 1)
