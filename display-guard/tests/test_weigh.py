#!/usr/bin/env python3
# وضع الوزن (قرار المستخدم 2026-12-10: «بدل نظام الكاميرا الذكية راح نعتمد الوزن وربطه بالكاميرا بحيث يلتقط لحظة نقص الوزن»;
# اختار: مقطع + صور، إنذار إذا ما انباعت، والكاميرا الذكية تنطفي بالكامل). ميزان وهمي (tests/fake_scale.py) + كاميرا من ملف + تلگرام وهمي:
#   1) بلا متصفح، Scales + Rec: كل «طلعت» وياها مقطع mp4 (5 ث قبل الإيد → 10 ث بعد) + صورة الإيد + صورة بعد؛ تنتظر البيع؛ ما انباعت = إنذار
#      بالمقطع؛ «✓ انباعت» قبل الوقت = ولا إنذار؛ مبيعات الكاشير برمز العلّاگة تغطيها؛ بعد الدوام = إنذار فوري؛ شيل ورجوع (لمسة) = ولا إنذار؛
#      تصحيحك لـ 0 يلغيه؛ المعايرة ما تنتظر بيع؛ التلگرام مقطوع = يعيد بعدين.
#   2) الجسر الحقيقي: الإنذار يوصل تلگرام وهمي كفيديو multipart، أول معايرة تشغّل وضع الوزن بالإعدادات المشتركة، زر الصفحة يطفّيه/يشغّله،
#      المقطع والصورة ينخدمون، صفحة الميزان تنفتح بلا أخطاء (إذا CHROME).
#   python3 tests/test_weigh.py   (CHROME=/usr/bin/google-chrome للصفحة)
import asyncio, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request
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
def video(fp, sec=60):   # ملف كاميرا بإطار مفتاحي كل ثانية (المقاطع -c copy تنقص عند المفاتيح)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=10', '-t', str(sec), '-g', '10', '-pix_fmt', 'yuv420p', fp], check=True)
def dur(fp):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', fp], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0

def core():
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8971, 47921); cam = os.path.join(d, 'cam.mp4'); video(cam)
    alerts, op, tg_up = [], {'open': True}, {'ok': True}
    def alert(e, c, clip, img, img_a):
        alerts.append({'e': e, 'c': c, 'clip': clip, 'img': img, 'img_a': img_a, 'dur': dur(clip) if clip else 0}); return tg_up['ok']
    mirsad_scale.Scales.SALE_WAIT = 6
    rec = mirsad_scale.Rec(d, 'ffmpeg', lambda c: (cam, True))
    S = mirsad_scale.Scales(d, snap=lambda c: JPG, hosts=lambda: ['127.0.0.1:47921'], tick=0.2, rec=rec, alert=alert, is_open=lambda: op['open'])
    calib = []; S.on_calib = lambda: calib.append(1)
    try:
        wait(lambda: S.state()['scales'] and S.state()['scales'][0]['online'], 15)
        sid = S.state()['scales'][0]['id']; S.set({'id': sid, 'cam': 'as56', 'name': 'سماعات', 'code': '6291001'})
        res['recorder_runs_for_linked_camera'] = bool(wait(lambda: len(os.listdir(rec.dir('as56'))) >= 4, 20))
        ev = lambda: sorted(S.state()['scales'][0]['events'], key=lambda x: x['t']); E = lambda i: S.find(i)
        S.set({'id': sid, 'calib': 1}); fs.take(1); wait(lambda: S.state()['scales'][0]['calibrated'], 10)
        res['calibration_take_no_sale_wait'] = not ev()[-1].get('sale') and calib == [1]
        # 1) طلعت وما انباعت: إنذار بالمقطع
        time.sleep(1); fs.take(1); e1 = wait(lambda: next((x for x in ev() if x['kind'] == 'taken' and not x.get('calib')), None), 10)
        res['take_waits_for_sale'] = bool(e1) and e1.get('sale') == 'wait' and 5 <= e1['due'] - e1['t'] <= 7
        res['hand_and_after_photos'] = bool(e1) and bool(e1['img']) and bool(wait(lambda: E(e1['id']).get('img_a'), 5))
        a = wait(lambda: alerts and alerts[0], 40)
        res['not_sold_alerts'] = bool(a) and a['e']['id'] == e1['id'] and E(e1['id'])['sale'] == 'alert' and E(e1['id'])['tg'] == 'sent'
        res['alert_carries_clip'] = bool(a) and bool(a['clip']) and 13 <= a['dur'] <= 24 and bool(a['img']) and bool(a['img_a'])
        res['_clip_sec'] = a and round(a['dur'], 1)
        # 2) «✓ انباعت» قبل الوقت
        time.sleep(1); fs.take(1); e2 = wait(lambda: next((x for x in ev() if x['kind'] == 'taken' and x['id'] != e1['id'] and not x.get('calib')), None), 10)
        S.sold({'eid': e2['id']}); time.sleep(9)
        res['sold_button_no_alert'] = E(e2['id'])['sale'] == 'sold' and len(alerts) == 1
        # 3) مبيعات الكاشير برمز العلّاگة
        time.sleep(1); n0 = len(ev()); fs.take(2); wait(lambda: len(ev()) > n0, 10); e3 = ev()[-1]
        got = S.sales({'items': [{'code': '6291001', 'qty': 2, 't': time.time()}, {'code': 'other', 'qty': 5}]}); time.sleep(9)
        res['cashier_sales_cover_take'] = got == 2 and E(e3['id'])['sale'] == 'sold' and E(e3['id'])['by'] == 'الكاشير' and len(alerts) == 1
        # 4) شيل ورجوع بنفس الثواني = لمسة، ولا إنذار
        time.sleep(1); n0 = len(ev()); fs.take(1); time.sleep(3); fs.put(1); wait(lambda: len(ev()) >= n0 + 2, 10); time.sleep(9)
        res['touch_no_alert'] = all(x['kind'] == 'touch' for x in ev()[n0:]) and len(alerts) == 1
        # 5) تصحيح لـ 0 يلغي الانتظار
        time.sleep(1); n0 = len(ev()); fs.take(1); wait(lambda: len(ev()) > n0, 10); e5 = ev()[-1]; S.fix({'eid': e5['id'], 'n': 0}); time.sleep(9)
        res['fixed_to_zero_no_alert'] = not E(e5['id']).get('sale') and len(alerts) == 1
        # 6) بعد الدوام: فوري، والتلگرام مقطوع يعيد بعد دقيقة
        op['open'] = False; tg_up['ok'] = False; time.sleep(1); n0 = len(ev()); t0 = time.time(); fs.take(1); wait(lambda: len(ev()) > n0, 10); e6 = ev()[-1]
        a6 = wait(lambda: next((x for x in alerts if x['e']['id'] == e6['id']), None), 40)
        res['after_hours_alerts_at_once'] = bool(a6) and a6['e'].get('shut') and time.time() - t0 < 32 and E(e6['id'])['tg'] == 'fail'
        tg_up['ok'] = True; E(e6['id'])['tg_t'] = time.time() - 61
        res['offline_alert_retried'] = bool(wait(lambda: E(e6['id'])['tg'] == 'sent', 15))
        st = S.state()['scales'][0]; res['state_counts'] = st['alerts'] == 2 and st['wait'] == 0 and st['code'] == '6291001'
        S2 = mirsad_scale.Scales(d, hosts=lambda: []); res['remembered_after_restart'] = S2.find(e1['id'])['sale'] == 'alert' and S2.find(e1['id'])['clip']
    finally: fs.http.shutdown(); rec.want(set()); time.sleep(4); shutil.rmtree(d, ignore_errors=True)
    return res

class TG(http.server.BaseHTTPRequestHandler):
    got = []
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); b = self.rfile.read(n)
        TG.got.append({'path': self.path, 'ct': self.headers.get('Content-Type', ''), 'len': n, 'video': b'name="video"' in b, 'text': b.decode('utf-8', 'replace')[:4000]})
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b'{"ok":true,"result":{}}')
    def log_message(self, *a): pass

def bridge():
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8973, 47923); PORT = 8972; U = 'http://127.0.0.1:%d' % PORT
    tg = http.server.ThreadingHTTPServer(('127.0.0.1', 8974), TG); threading.Thread(target=tg.serve_forever, daemon=True).start()
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'mirsad_scale.py', 'scale.html', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    cam = os.path.join(d, 'cam.mp4'); video(cam)
    json.dump({'port': PORT, 'auto_ai': False, 'scales': ['127.0.0.1:47923'], 'wall': [], 'cameras': [{'id': 'as56', 'name': 'AS 5+6', 'file': cam}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    json.dump({'seeded': True, 'd': {'haris_cfg': json.dumps({'site': 'فرع التجربة', 'tgToken': '123:abc', 'tgChat': '42', 'open': '00:00', 'close': '23:59'})}}, open(os.path.join(d, 'store.json'), 'w'))
    env = dict(os.environ, MIRSAD_SALE_WAIT='6', MIRSAD_TG_API='http://127.0.0.1:8974')
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    J = lambda p: json.load(urllib.request.urlopen(U + p, timeout=5))
    def post(p, j): return json.load(urllib.request.urlopen(urllib.request.Request(U + p, data=json.dumps(j).encode(), headers={'Content-Type': 'application/json'}), timeout=5))
    cfg = lambda: json.loads(J('/store.json')['d'].get('haris_cfg') or '{}')
    try:
        res['bridge_up'] = bool(wait(lambda: J('/scale/state.json')['scales'][0]['online'], 30))
        st = J('/scale/state.json'); sid = st['scales'][0]['id']
        res['state_has_mode_and_tg'] = st['weight'] is False and st['tg'] is True and st['sale_wait'] == 6
        post('/scale/set', {'id': sid, 'cam': 'as56', 'name': 'سماعات بيض'}); time.sleep(5)
        post('/scale/set', {'id': sid, 'calib': 1}); fs.take(1)
        res['first_calibration_turns_weight_mode_on'] = bool(wait(lambda: cfg().get('weightOnly') is True and J('/scale/state.json')['weight'], 15)) and cfg().get('tgToken') == '123:abc'
        time.sleep(1); fs.take(1)
        m = wait(lambda: next((g for g in TG.got if 'sendVideo' in g['path']), None), 50)
        res['telegram_gets_video'] = bool(m) and m['video'] and 'multipart/form-data' in m['ct'] and m['len'] > 20000 and '/bot123:abc/' in m['path']
        res['telegram_text'] = bool(m) and 'سماعات بيض' in m['text'] and 'ما انباعت' in m['text'] and 'فرع التجربة' in m['text'] and 'AS 5+6' in m['text'] and '"42"' not in m['text'] and 'name="chat_id"' in m['text']
        e = next(x for x in J('/scale/state.json')['scales'][0]['events'] if x['kind'] == 'taken' and not x.get('calib'))
        res['clip_served'] = urllib.request.urlopen(U + '/scale/clip?f=' + e['clip'], timeout=5).headers['Content-Type'] == 'video/mp4'
        res['after_photo_served'] = urllib.request.urlopen(U + '/scale/img?f=' + e['img_a'], timeout=5).read() [:2] == b'\xff\xd8'
        post('/scale/mode', {'weight': False}); res['page_button_turns_it_off'] = cfg().get('weightOnly') is False and cfg().get('weightSet') is True
        time.sleep(1); post('/scale/set', {'id': sid, 'calib': 1}); fs.take(1); time.sleep(4)
        res['user_choice_kept_after_recalibration'] = cfg().get('weightOnly') is False
        post('/scale/mode', {'weight': True}); res['page_button_turns_it_on'] = cfg().get('weightOnly') is True
        try: urllib.request.urlopen(urllib.request.Request(U + '/scale/mode', data=b'{"weight":false}', headers={'Content-Type': 'application/json', 'Origin': 'http://evil.example'}), timeout=5); res['foreign_site_refused'] = False
        except urllib.error.HTTPError as x: res['foreign_site_refused'] = x.code == 403 and cfg().get('weightOnly') is True
        if os.environ.get('CHROME'): res.update(asyncio.run(page(U)))
    finally:
        br.terminate(); fs.http.shutdown(); tg.shutdown(); time.sleep(1); shutil.rmtree(d, ignore_errors=True)
    return res

async def page(U):
    from playwright.async_api import async_playwright
    res = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ['CHROME']); errs = []
        pg = await b.new_page(viewport={'width': 1100, 'height': 900}); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(U + '/scale'); await asyncio.sleep(3)
        res['page_mode_card'] = await pg.evaluate("/وضع الوزن شغّال/.test(document.querySelector('#mode').textContent)")
        res['page_shows_alert_and_clip'] = await pg.evaluate("/ما انباعت/.test(document.body.textContent) && !!document.querySelector('.ev video')")
        res['page_no_errors'] = not errs; res['_errs'] = errs[:3]
        await b.close()
    return res

def wall_engine_off():
    """صفحة الكاميرا نفسها بوضع الوزن: نفس فيديو «شيل باليد» اللي ينذر عادةً، بوضع الوزن ما يطلع ولا حدث."""
    if not os.environ.get('CHROME'): return {}
    r = subprocess.run([sys.executable, os.path.join(HERE, 'run_scenarios.py'), 'weightonly'], capture_output=True, text=True, env=dict(os.environ))
    return {'camera_engine_off_in_weight_mode': '1/1 passed' in r.stdout}

if __name__ == '__main__':
    R = {}; R.update(core()); R.update(bridge()); R.update(wall_engine_off())
    bad = [k for k, v in R.items() if not k.startswith('_') and not v]
    for k, v in R.items(): print(('  ' if k.startswith('_') else ('PASS ' if v else 'FAIL ')) + k, '' if v in (True, False) else v)
    print('%d/%d passed' % (sum(1 for k, v in R.items() if not k.startswith('_') and v), sum(1 for k in R if not k.startswith('_'))))
    sys.exit(1 if bad else 0)
