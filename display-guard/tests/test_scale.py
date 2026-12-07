#!/usr/bin/env python3
# ميزان العلّاگة (طلب المستخدم 2026-12-07 «لازم نبدي نجرب الميزان»): قطعة وهمية (tests/fake_scale.py) بنفس كلام القطعة الحقيقية، ~2 دقيقة:
#   1) بلا متصفح، الحساب نفسه: يلكَه القطعة بالشبكة؛ «شيل علبة وحدة» يعلّمه وزن العلبة؛ شيل 2 = «طلعت 2»؛ شيل ورجوع بنفس الثواني = لمسة؛
#      رجوع = «رجعت 1»؛ علبة وزنها مو مضبوط = «❓ مو متأكد» وتصحيحك يحسم بدون ما يخرب وزن العلبة؛ الزحف البطيء ما يسوي حدث؛
#      «كم بيها هسة؟» يعطي العدد الحالي؛ صورة الكاميرا لحظة الإيد؛ القطعة تنطفي وترجع (العدّاد يبدي من صفر) وما يضيع شي؛ يتذكر بعد إعادة التشغيل
#   2) الجسر الحقيقي + الصفحة (إذا CHROME): زر الجدار، الكارت، المعايرة من الزر، «طلعت 1» بالصفحة، سؤال ❓ والجواب من الصفحة
#   CHROME=/usr/bin/google-chrome python3 tests/test_scale.py
import asyncio, json, os, shutil, subprocess, sys, tempfile, time, threading, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, os.path.join(ROOT, 'bridge')); sys.path.insert(0, HERE)
import mirsad_scale
from fake_scale import FakeScale
JPG = b'\xff\xd8\xff\xe0fake-camera-frame\xff\xd9'

def wait(fn, sec=20):
    for _ in range(int(sec / 0.1)):
        try:
            v = fn()
            if v: return v
        except Exception: pass
        time.sleep(0.1)
    return False

def core():
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8961, 47911); snaps = []
    def snap(cam): snaps.append(cam); return JPG
    S = mirsad_scale.Scales(d, snap=snap, hosts=lambda: ['127.0.0.1:47911'], tick=0.2)
    try:
        res['found_on_network'] = bool(wait(lambda: S.state()['scales'] and S.state()['scales'][0]['online'], 15))
        sid = S.state()['scales'][0]['id']; S.set({'id': sid, 'cam': 'as56', 'name': 'سماعات بيض'}); time.sleep(3)
        ev = lambda: S.state()['scales'][0]['events']
        S.set({'id': sid, 'calib': 1}); fs.take(1)
        res['calibrated_by_one_take'] = bool(wait(lambda: S.state()['scales'][0]['calibrated'], 10)) and abs(S.cfg[sid]['unit_d'] + 41000) < 2000
        fs.take(2); e = wait(lambda: next((x for x in ev() if not x.get('calib') and x['kind'] == 'taken'), None), 10)
        res['take_two'] = bool(e) and e['n'] == 2 and e['img'] and open(os.path.join(d, 'img', e['img']), 'rb').read() == JPG and 'as56' in snaps
        time.sleep(1); fs.take(1); time.sleep(4); fs.put(1)
        res['take_and_put_back_is_touch'] = bool(wait(lambda: sum(1 for x in ev() if x['kind'] == 'touch') == 2, 10))
        time.sleep(1); fs.put(1); res['return_one'] = bool(wait(lambda: any(x['kind'] == 'returned' and x['n'] == -1 for x in ev()), 10))
        time.sleep(1); u0 = S.cfg[sid]['unit_d']; fs.take(1.5)   # علبة أثقل (نوع ثاني): نص الطريق
        q = wait(lambda: next((x for x in ev() if x['kind'] == 'unsure'), None), 10)
        res['odd_weight_asks'] = bool(q) and S.state()['scales'][0]['ask'] == 1
        if q: S.fix({'eid': q['id'], 'n': 2})
        res['answer_settles_keeps_unit'] = S.state()['scales'][0]['ask'] == 0 and S.cfg[sid]['unit_d'] == u0
        n_ev = len(ev()); fs.drift = 300; time.sleep(8); fs.drift = 2   # زحف بطيء (حرارة): 0.06 علبة/ثانية
        res['slow_drift_no_event'] = len(ev()) == n_ev
        S.set({'id': sid, 'now': 6}); time.sleep(1); res['now_count'] = S.state()['scales'][0]['now'] == 6
        fs.take(1); wait(lambda: len(ev()) == n_ev + 1, 10); res['now_follows_take'] = S.state()['scales'][0]['now'] == 5
        st = S.state()['scales'][0]; res['day_total'] = st['taken'] == 1 + 2 + 2 + 1 and st['back'] == 1 and st['out'] == 5
        res['_events'] = [(x['kind'], x['n'], x['x']) for x in sorted(ev(), key=lambda x: x['t'])]
        fs.restart(); time.sleep(2); fs.take(1)
        res['device_restart_ok'] = bool(wait(lambda: S.state()['scales'][0]['taken'] == 7, 12))
        S2 = mirsad_scale.Scales(d, hosts=lambda: []); st2 = S2.state()['scales'][0]
        res['remembers_after_restart'] = st2['calibrated'] and st2['taken'] == 7 and st2['name'] == 'سماعات بيض'
    finally: fs.http.shutdown(); shutil.rmtree(d, ignore_errors=True)
    return res

async def page():
    from playwright.async_api import async_playwright
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8963, 47913); PORT = 8962; U = 'http://127.0.0.1:%d' % PORT
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'mirsad_scale.py', 'scale.html', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shot = os.path.join(d, 'cam.mp4'); subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=5', '-t', '3', '-pix_fmt', 'yuv420p', shot], check=True)
    json.dump({'port': PORT, 'auto_ai': False, 'scales': ['127.0.0.1:47913'], 'wall': [], 'cameras': [{'id': 'as56', 'name': 'AS 5+6', 'file': shot}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); errs = []
            pg = await b.new_page(viewport={'width': 1100, 'height': 900}); pg.on('pageerror', lambda e: errs.append(str(e)))
            async def until(js, sec=20):
                for _ in range(sec * 4):
                    try:
                        if await pg.evaluate(js): return True
                    except Exception: pass
                    await asyncio.sleep(0.25)
                return False
            for _ in range(40):
                try: urllib.request.urlopen(U + '/scale/state.json', timeout=2); break
                except Exception: await asyncio.sleep(0.25)
            res['wall_button'] = '⚖️ الميزان' in urllib.request.urlopen(urllib.request.Request(U + '/cameras', headers={'Accept': 'text/html'}), timeout=5).read().decode('utf-8')
            await pg.goto(U + '/scale')
            res['card_online'] = await until("!!document.querySelector('.dot.on')")
            await pg.select_option('[data-cam]', 'as56'); await asyncio.sleep(1.5)
            await pg.click('[data-calib]'); res['calib_prompt'] = await until("/هسة شيل علبة وحدة/.test(document.body.textContent)", 5)
            await asyncio.to_thread(fs.take, 1)
            res['calibrated_on_page'] = await until("!document.querySelector('.warn')", 10)
            await asyncio.sleep(1); await asyncio.to_thread(fs.take, 1)
            res['taken_shows'] = await until("document.querySelector('.vout').textContent === '2'", 10)
            res['event_has_camera_photo'] = await until("[...document.querySelectorAll('.ev img')].some(i => i.naturalWidth > 0)", 10)
            await asyncio.sleep(1); await asyncio.to_thread(fs.take, 1.5)
            res['question_shows'] = await until("!!document.querySelector('.q')", 10)
            res['_page_events'] = await pg.evaluate("[...document.querySelectorAll('.ev')].map(e => e.textContent.slice(0, 60))")
            await pg.evaluate("(() => { const b = document.querySelector('.q [data-n=\"2\"]'); if (b) b.click(); })()")
            res['answer_counts'] = await until("!document.querySelector('.q') && document.querySelector('.vout').textContent === '4'", 10)
            os.makedirs(os.path.join(HERE, 'out'), exist_ok=True); await pg.screenshot(path=os.path.join(HERE, 'out', 'scale_page.png'), full_page=True)
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); fs.http.shutdown(); shutil.rmtree(d, ignore_errors=True)
    return res

res = core()
if os.environ.get('CHROME'): res.update(asyncio.run(page()))
print(json.dumps(res, ensure_ascii=False, indent=1))
bad = [k for k, v in res.items() if not k.startswith('_') and not v]
print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)
