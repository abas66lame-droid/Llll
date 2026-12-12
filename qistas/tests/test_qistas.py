#!/usr/bin/env python3
# اختبار «قسطاس» كامل بلا قطع حقيقية: ميزان وهمي (fake_scale.py) + كاميرا من ملف فيديو + تلگرام وهمي.
# الدخول بالرمز، ربط الكاميرا، المعايرة، الشيل ← مقطع + صور + انتظار البيع ← تنبيه تلگرام بالفيديو، «انباعت»، مبيعات الكاشير،
# كلمة سر الكاميرا ما ترجع للهاتف، طلب من موقع غريب مرفوض، 5 رموز غلط = قفل. ويّا CHROME: صفحة الهاتف نفسها (آيفون).
import http.cookiejar, json, os, urllib.parse, shutil, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from fake_scale import FakeScale
PORT, SP_HTTP, SP_UDP, TGP = 18780, 18801, 47811, 18802
OK = []; BAD = []
def check(name, cond, info=''):
    (OK if cond else BAD).append(name); print(('✅ ' if cond else '❌ ') + name + (('  ' + str(info)) if info and not cond else ''), flush=True)

TG = []
class TGH(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); b = self.rfile.read(n)
        TG.append((self.path.rsplit('/', 1)[-1], len(b), b[:4000]))
        x = b'{"ok":true,"result":{}}'; self.send_response(200); self.send_header('Content-Length', str(len(x))); self.end_headers(); self.wfile.write(x)
threading.Thread(target=ThreadingHTTPServer(('127.0.0.1', TGP), TGH).serve_forever, daemon=True).start()
WH = []; WHP = 18803
class WHH(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); b = self.rfile.read(n)
        WH.append((dict(self.headers), b)); self.send_response(204); self.end_headers()
threading.Thread(target=ThreadingHTTPServer(('127.0.0.1', WHP), WHH).serve_forever, daemon=True).start()

tmp = tempfile.mkdtemp(prefix='qistas_'); vid = os.path.join(tmp, 'cam.mp4')
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=10', '-t', '40', '-c:v', 'libx264', '-g', '10', '-pix_fmt', 'yuv420p', vid], check=True)
json.dump({'port': PORT, 'pin': '123456', 'it_pin': '654321', 'site': 'فرع التجربة', 'open': '00:00', 'close': '00:00', 'tg_token': 'TEST', 'tg_chat': '1',
           'cameras': [{'id': 'c1', 'name': 'كاميرا تجربة', 'file': vid}], 'scales': ['127.0.0.1:%d' % SP_UDP]}, open(os.path.join(tmp, 'qistas.json'), 'w'))
sc = FakeScale(SP_HTTP, SP_UDP, packs=10, unit=41000, noise=80, drift=2.0)
env = dict(os.environ, QISTAS_CFG=os.path.join(tmp, 'qistas.json'), QISTAS_DATA=os.path.join(tmp, 'data'), QISTAS_TG_API='http://127.0.0.1:%d' % TGP, QISTAS_SALE_WAIT='8')
proc = subprocess.Popen([sys.executable, os.path.join(ROOT, 'qistas.py')], env=env, stdout=open(os.path.join(tmp, 'out.log'), 'w'), stderr=subprocess.STDOUT)
B = 'http://127.0.0.1:%d' % PORT
jar = http.cookiejar.CookieJar(); OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
def req(path, body=None, origin=B, op=OP, headers=None):
    h = dict(headers or {})
    if body is not None: h['Content-Type'] = 'application/json'; h['Origin'] = origin
    r = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), headers=h)
    try:
        with op.open(r, timeout=20) as x: return x.status, x.read(), dict(x.headers)
    except urllib.error.HTTPError as e: return e.code, e.read(), dict(e.headers)
def state(): return json.loads(req('/api/state')[1])
def ids(): return {e['id'] for e in state()['feed']}
def new_take(before, sec=15): return wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] == 'taken'), None), sec)
def wait(f, sec, step=0.5):
    end = time.time() + sec
    while time.time() < end:
        try:
            v = f()
            if v: return v
        except Exception: pass
        time.sleep(step)
    return None
try:
    wait(lambda: req('/')[0] == 200, 15)
    check('الصفحة تنفتح', 'قسطاس'.encode() in req('/')[1])
    check('بلا دخول = 401', req('/api/state', op=urllib.request.build_opener())[0] == 401)
    no = urllib.request.build_opener(); ic = req('/icon-192.png', op=no); man = json.loads(req('/manifest.json', op=no)[1])
    check('الشعار يطلع بلا دخول (أيقونة الشاشة الرئيسية)', ic[0] == 200 and ic[1][:8] == b'\x89PNG\r\n\x1a\n' and req('/apple-touch-icon.png', op=no)[0] == 200 and len(man.get('icons', [])) == 2)
    check('رمز غلط مرفوض', req('/api/login', {'pin': '000000'})[0] == 403)
    check('دخول من موقع غريب مرفوض', req('/api/login', {'pin': '123456'}, origin='http://evil.example')[0] == 403)
    st, _, hd = req('/api/login', {'pin': '123456'})
    check('الرمز الصح يدخّل', st == 200 and 'HttpOnly' in hd.get('Set-Cookie', '') and 'SameSite=Strict' in hd.get('Set-Cookie', ''))
    cfg = json.load(open(os.path.join(tmp, 'qistas.json')))
    check('الجلسة محفوظة مشفّرة (مو الرمز نفسه)', cfg['sessions'] and all(len(x) == 64 for x in cfg['sessions']))
    s = wait(lambda: state()['scales'], 20)
    check('الميزان انلگى وحده', bool(s), state())
    sid = s[0]['id']
    # حساب IT: أقل وزن لكل عارضة (رمز ثاني؛ حساب المدير ما يگدر يغيّره)
    check('حساب المدير ما يگدر يغيّر «أقل وزن»', req('/api/it', {'board': sid, 'min_g': 50})[0] == 403 and state()['it'] is False)
    ITOP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    st, bd, _ = req('/api/login', {'pin': '654321'}, op=ITOP)
    check('رمز IT يدخّل كحساب IT', st == 200 and json.loads(bd).get('it') is True and json.loads(req('/api/state', op=ITOP)[1])['it'] is True)
    check('IT: أقل وزن للعارضة ينحفظ ويبين للكل', req('/api/it', {'board': sid, 'min_g': 50}, op=ITOP)[0] == 200 and state()['scales'][0]['min_g'] == 50, state()['scales'][0].get('min_g'))
    check('IT: وزن غلط أو عارضة مو موجودة = مرفوض', [req('/api/it', b, op=ITOP)[0] for b in ({'board': sid, 'min_g': 99999}, {'board': sid, 'min_g': 'abc'}, {'board': sid, 'min_g': -3}, {'board': 'zz', 'min_g': 5})] == [400] * 4)
    check('المدير ما يگدر يسمّي عارضة', req('/api/it', {'board': sid, 'stand': 'عارضة الشواحن'})[0] == 403)
    st, bd, _ = req('/api/it', {'board': sid, 'stand': '  عارضة   الشواحن '}, op=ITOP)
    check('IT: اللوحة صارت بعارضة باسم', st == 200 and state()['scales'][0]['stand'] == 'عارضة الشواحن', bd)
    check('IT: أقل وزن باسم العارضة', req('/api/it', {'stand': 'عارضة الشواحن', 'min_g': 40}, op=ITOP)[0] == 200 and state()['scales'][0]['min_g'] == 40)
    check('IT: عارضة أو لوحة مو موجودة = مرفوض', req('/api/it', {'stand': 'ماكو', 'min_g': 40}, op=ITOP)[0] == 400 and req('/api/it', {'board': 'zz', 'stand': 'x'}, op=ITOP)[0] == 400)
    check('المدير ما يگدر يحط قسم', req('/api/it', {'stand': 'عارضة الشواحن', 'section': 'الإكسسوارات'})[0] == 403)
    check('IT: العارضة صارت بقسم', req('/api/it', {'stand': 'عارضة الشواحن', 'section': ' قسم  الإكسسوارات '}, op=ITOP)[0] == 200 and state()['scales'][0]['sect'] == 'قسم الإكسسوارات', state()['scales'][0].get('sect'))
    check('IT: أقل وزن لقسم كامل', req('/api/it', {'section': 'قسم الإكسسوارات', 'min_g': 45}, op=ITOP)[0] == 200 and state()['scales'][0]['min_g'] == 45 and req('/api/it', {'section': 'ماكو', 'min_g': 45}, op=ITOP)[0] == 400)
    check('IT: لوحة لحالها تدخل قسم وتطلع منه', req('/api/it', {'board': sid, 'section': ''}, op=ITOP)[0] == 200 and state()['scales'][0]['sect'] == '' and req('/api/it', {'board': 'zz', 'section': 'x'}, op=ITOP)[0] == 400)
    check('IT: اللوحة تطلع من العارضة', req('/api/it', {'board': sid, 'stand': ''}, op=ITOP)[0] == 200 and state()['scales'][0]['stand'] == '')
    check('IT: «كل العارضات» ترجع تلقائي', req('/api/it', {'board': 'all', 'min_g': ''}, op=ITOP)[0] == 200 and state()['scales'][0]['min_g'] is None)
    req('/api/logout', {}, op=ITOP); cfg = json.load(open(os.path.join(tmp, 'qistas.json')))
    check('خروج IT يشيل جلسته، ورمز IT ما يطلع بالحالة', not cfg.get('it_sessions') and req('/api/state', op=ITOP)[0] == 401 and b'654321' not in req('/api/state')[1])
    check('ربط الكاميرا ورمز المنتج', req('/api/scale', {'id': sid, 'cam': 'c1', 'code': '111', 'name': 'شاحن تجربة'})[0] == 200)
    check('تعديل من موقع غريب مرفوض', req('/api/scale', {'id': sid, 'name': 'x'}, origin='http://evil.example')[0] == 403)
    ring = os.path.join(tmp, 'data', 'ring', 'c1')
    check('الكاميرا تسجّل (آخر 80 ث)', wait(lambda: len([f for f in os.listdir(ring) if f.endswith('.ts')]) >= 4, 25))
    time.sleep(3)
    req('/api/scale', {'id': sid, 'calib': 1}); sc.take(1)
    check('المعايرة بعلبة وحدة', wait(lambda: state()['scales'][0]['calibrated'], 15))
    time.sleep(3); before = ids(); sc.take(2)
    ev = new_take(before)
    check('شيل علبتين = «طلعت 2»', ev and ev['n'] == 2, ev)
    check('تنتظر البيع', ev and ev.get('sale') == 'wait', ev)
    eid = ev['id'] if ev else ''
    e2 = wait(lambda: next((e for e in state()['feed'] if e['id'] == eid and e.get('clip_done')), None), 40)
    check('مقطع الحدث انقص', e2 and e2.get('clip'), e2)
    check('صورة لحظة الإيد + صورة بعد', e2 and e2.get('img') and e2.get('img_a'), e2)
    if e2 and e2.get('clip'):
        cp = os.path.join(tmp, 'data', 'clip', e2['clip'])
        d = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', cp], capture_output=True, text=True).stdout or 0)
        check('طول المقطع 12–22 ث', 12 <= d <= 22, d)
        st, b, hd = req('/api/clip?f=' + e2['clip'], headers={'Range': 'bytes=0-99'})
        check('المقطع يدعم Range (آيفون)', st == 206 and len(b) == 100 and hd.get('Content-Range', '').startswith('bytes 0-99/'), (st, hd))
        check('المقطع بلا دخول مرفوض', req('/api/clip?f=' + e2['clip'], op=urllib.request.build_opener())[0] == 401)
    check('اسم ملف غريب مرفوض', req('/api/img?f=../qistas.json')[0] == 404)
    e3 = wait(lambda: next((e for e in state()['feed'] if e['id'] == eid and e.get('tg') == 'sent'), None), 30)
    check('ما انباعت = تنبيه', e3 and e3.get('sale') == 'alert', e3)
    vids = [x for x in TG if x[0] == 'sendVideo']
    check('التنبيه وصل تلگرام ويّا الفيديو', vids and vids[0][1] > 20000, [(m, n) for m, n, _ in TG])
    check('نص التنبيه يذكر العلّاگة', vids and 'شاحن تجربة'.encode() in vids[0][2])
    # انباعت بالزر
    time.sleep(2); before = ids(); sc.take(1)
    ev = new_take(before)
    check('«✓ انباعت» يغطيها', ev and req('/api/sold', {'eid': ev['id']})[0] == 200 and next(e for e in state()['feed'] if e['id'] == ev['id'])['sale'] == 'sold')
    # مبيعات الكاشير
    time.sleep(2); before = ids(); sc.take(1)
    ev = new_take(before)
    st, b, _ = req('/api/sales', {'items': [{'code': '111', 'qty': 1, 't': time.time()}]})
    check('مبيعات الكاشير تغطيها', ev and st == 200 and json.loads(b)['r'] == 1 and next(e for e in state()['feed'] if e['id'] == ev['id'])['sale'] == 'sold', b)
    n_tg = len(TG); time.sleep(12)
    check('المباعة ما تنبّه', len([x for x in TG[n_tg:] if x[0] != 'sendMessage' or b'TEST' in x[2]]) == 0, TG[n_tg:])
    # (طلب المستخدم 2026-12-10) بنفس المهلة: ينقلن، ينباعن، صيانة، يرجعن. كل علبة بسببها، والإنذار بس على الباقية (المهلة بالفحص 8 ث)
    time.sleep(2); before = ids(); sc.take(5); ev = new_take(before)
    check('شيل 5 = «طلعت 5» تنتظر', ev and ev['n'] == 5 and ev.get('sale') == 'wait', ev)
    eid5 = ev['id'] if ev else ''; n_tg = len(TG)
    E = lambda: next(e for e in state()['feed'] if e['id'] == eid5)
    req('/api/sold', {'eid': eid5, 'why': 'sold', 'qty': 1}); req('/api/sold', {'eid': eid5, 'why': 'move', 'qty': 1})
    check('سبب غلط مرفوض', req('/api/sold', {'eid': eid5, 'why': 'x', 'qty': 1})[0] == 400)
    check('عدد أكثر من الباقي مرفوض', req('/api/sold', {'eid': eid5, 'why': 'service', 'qty': 9})[0] == 400)
    req('/api/sold', {'eid': eid5, 'why': 'service', 'qty': 1})
    wait(lambda: E().get('tg') == 'sent', 25)
    msg = next((x for x in TG[n_tg:] if x[0] in ('sendVideo', 'sendPhoto', 'sendMessage') and 'مخالفة'.encode() not in x[2]), None)
    check('الإنذار على العلب الباقية بس (طلعت 2 من 5)', msg and 'طلعت 2 علبة'.encode() in msg[2], msg and msg[2][:400])
    time.sleep(16); sc.put(1)   # بعد 20 ث (مو «شالها ورجّعها»): علبة رجعت للعلّاگة
    check('علبة رجعت تنحسب «رجعت» وتنقص الباقية', wait(lambda: (E().get('why') or {}).get('back') == 1, 15), E())
    e5 = E()
    check('انباعت 1 + نقل 1 + صيانة 1 + رجعت 1، وباقية 1 بلا سبب', e5['why'] == {'back': 1, 'sold': 1, 'move': 1, 'service': 1} and e5['sale'] == 'alert' and e5['sold'] == 4, e5)
    # موظف يدوس «شيل للنقل» قبل ما يشيل
    check('وضع موظف: نقل', req('/api/staff', {'id': sid, 'why': 'move', 'min': 3})[0] == 200 and next(x for x in state()['scales'] if x['id'] == sid)['staff'][0] == 'move')
    time.sleep(2); before = ids(); sc.take(2); ev = new_take(before)
    check('شيل الموظف ما ينتظر بيع (نقل 2)', ev and ev.get('staff') == 'move' and ev['sale'] == 'sold' and ev['why'] == {'move': 2}, ev)
    req('/api/staff', {'id': sid, 'why': 'off'})
    check('إلغاء وضع الموظف', next(x for x in state()['scales'] if x['id'] == sid)['staff'] is None)
    # تعبئة علبة علبة بعد سرقة: ما تمسح السرقة
    time.sleep(2); before = ids(); sc.take(1); ev = new_take(before); eidT = ev['id'] if ev else ''
    time.sleep(22); sc.put(1)   # أول علبة ترجع بعد 20 ث: تبين «رجعت» وتغطي الطالعة…
    check('علبة رجعت وحدها تغطي الطالعة', wait(lambda: (next((e for e in state()['feed'] if e['id'] == eidT), {}).get('why') or {}).get('back') == 1, 15))
    for _ in range(2): time.sleep(4); sc.put(1)   # …بس وراها علبتين: هاي تعبئة، فالتغطية تنلغي
    time.sleep(6); eT = next((e for e in state()['feed'] if e['id'] == eidT), {})
    check('التعبئة (3 علب ورا بعض) ما تغطي علبة طالعة', eT.get('sale') in ('wait', 'alert') and not (eT.get('why') or {}).get('back') and not eT.get('sold'), eT)
    req('/api/sold', {'eid': eidT})
    # (اختبار المستخدم 2026-12-10 على نسخة ويندوز) 10 طلعت: 2 نقل، 2 بيع، 1 صيانة، 5 رجعن = ولا تنبيه
    req('/api/settings', {'sale_wait_min': 1})   # الرجوع يصير بمهلة البيع (دقيقة هنا بدل 8 ث)
    time.sleep(2); before = ids(); sc.take(10); ev = new_take(before); e10 = ev['id'] if ev else ''
    E10 = lambda: next(e for e in state()['feed'] if e['id'] == e10)
    check('شيل 10 = «طلعت 10»', ev and ev['n'] == 10, ev)
    for w, q in (('move', 2), ('sold', 2), ('service', 1)): req('/api/sold', {'eid': e10, 'why': w, 'qty': q})
    time.sleep(20); before = ids(); sc.put(5)
    r5 = wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] in ('returned', 'restock')), None), 15)
    check('5 رجعن سوا = «رجعت 5» مو تعبئة', r5 and r5['kind'] == 'returned' and r5['n'] == -5, r5)
    check('2 نقل + 2 بيع + 1 صيانة + 5 رجعت = ما باقي شي', E10()['sale'] == 'sold' and E10()['why'] == {'move': 2, 'sold': 2, 'service': 1, 'back': 5}, E10())
    time.sleep(22); before = ids(); sc.take(5); ev = new_take(before); e5b = ev['id'] if ev else ''   # بعد 20 ث: مو «رجّعها وشالها»
    check('شيل 5 = «طلعت 5»', ev and ev['n'] == 5, ev)
    time.sleep(21)
    for _ in range(5): sc.put(1); time.sleep(4)
    time.sleep(3); eb = next((e for e in state()['feed'] if e['id'] == e5b), {})
    check('5 رجعن وحدة ورا الثانية = «رجعت» مو تعبئة', eb.get('sale') == 'sold' and (eb.get('why') or {}).get('back') == 5, (eb, [(e['kind'], e['n'], e.get('x'), round(e['t'] - eb.get('t', 0), 1)) for e in state()['feed'][:8]]))
    time.sleep(22); before = ids(); sc.take(1); ev = new_take(before); e1 = ev['id'] if ev else ''
    time.sleep(21); before = ids(); sc.put(6)
    r6 = wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] in ('returned', 'restock')), None), 15)
    e1_ = next((e for e in state()['feed'] if e['id'] == e1), {})
    check('تعبئة أكثر من الطالعة (6 بعد سرقة 1) = تعبئة وما تمسح السرقة', r6 and r6['kind'] == 'restock' and e1_.get('sale') in ('wait', 'alert') and not e1_.get('sold'), (r6, e1_))
    check('تعبئة بلا زر = «⚠️ مخالفة محتملة»', r6 and r6.get('viol') == 'restock', r6)
    check('مخالفة: رسالة تلگرام للمدير', wait(lambda: any('مخالفة'.encode() in x[2] for x in TG[-5:]), 10), [x[0] for x in TG[-5:]])
    check('نقل بلا زر = مخالفة', E10().get('viol') == 'move', E10())
    check('«✓ شفتها» على المخالفة', req('/api/seen', {'eid': r6['id']})[0] == 200 and next(e for e in state()['feed'] if e['id'] == r6['id']).get('seen'))
    check('حدث عادي مو مخالفة', req('/api/seen', {'eid': e1})[0] == 400)
    check('زر «📦 راح أعبّي»', req('/api/staff', {'id': sid, 'why': 'restock', 'min': 3})[0] == 200)
    time.sleep(2); before = ids(); sc.put(1)
    r1 = wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] in ('returned', 'restock')), None), 15)
    e1_ = next((e for e in state()['feed'] if e['id'] == e1), {})
    check('بوضع التعبئة: حتى علبة وحدة = تعبئة، وما تغطي السرقة', r1 and r1['kind'] == 'restock' and not e1_.get('sold'), (r1, e1_))
    check('التعبئة بالزر مو مخالفة', r1 and not r1.get('viol'), r1)
    req('/api/staff', {'id': sid, 'why': 'off'}); check('«↩ رجعت» بالزر', req('/api/sold', {'eid': e1, 'why': 'back'})[0] == 200 and next(e for e in state()['feed'] if e['id'] == e1)['why'] == {'back': 1})
    # 🔌 الربط (API): مفتاح، مبيعات بالفاتورة، أحداث، webhook موقّع
    import hmac, hashlib
    no = urllib.request.build_opener()
    check('API بلا مفتاح = 401', req('/api/v1/ping', op=no)[0] == 401)
    check('شرح الـAPI عام', req('/api/v1/docs', op=no)[0] == 200 and 'Bearer'.encode() in req('/api/v1/docs', op=no)[1])
    st, b, _ = req('/api/keys', {'name': 'الكاشير'}); K = json.loads(b)['r']['key'] if st == 200 else ''
    check('مفتاح جديد من الهاتف', st == 200 and K.startswith('qk_'), b)
    cfg = json.load(open(os.path.join(tmp, 'qistas.json')))
    check('المفتاح محفوظ ببصمته بس', K and K not in json.dumps(cfg) and len(cfg['api_keys'][0]['h']) == 64)
    check('المفتاح ما يرجع للهاتف', K and K.encode() not in req('/api/state')[1])
    AK = {'Authorization': 'Bearer ' + K}
    def api(path, body=None, ct='application/json', raw=None):
        h = dict(AK); data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        if data is not None: h['Content-Type'] = ct
        r = urllib.request.Request(B + path, data=data, headers=h)
        try:
            with no.open(r, timeout=20) as x: return x.status, json.loads(x.read() or b'{}')
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')
    st, pg = api('/api/v1/ping')
    check('API: ping بالمفتاح', st == 200 and pg['site'] == 'فرع التجربة' and pg['sale_wait_s'] == 60, pg)
    check('API: مفتاح غلط = 401', req('/api/v1/ping', op=no, headers={'Authorization': 'Bearer qk_wrong'})[0] == 401)
    st, hk = api('/api/v1/hooks')
    check('API: العلّاگات بالباركود', st == 200 and any(h['id'] == sid and h['code'] == '111' for h in hk['hooks']), hk)
    st, wr = req('/api/webhooks', {'url': 'http://127.0.0.1:%d/hook' % WHP})[0:2]; W = json.loads(wr)['r'] if st == 200 else {}
    check('Webhook: عنوان جديد ويوصل (ping)', st == 200 and W.get('reached') and W.get('secret', '').startswith('qs_') and WH and WH[-1][0].get('X-Qistas-Event') == 'ping', wr)
    check('Webhook: السر ما يرجع للهاتف', W.get('secret') and W['secret'].encode() not in req('/api/state')[1])
    time.sleep(2); before = ids(); nwh = len(WH); sc.take(2); ev = new_take(before)
    got = wait(lambda: next((json.loads(b) for h, b in WH[nwh:] if json.loads(b)['type'] == 'event' and json.loads(b)['event']['id'] == ev['id']), None), 10)
    check('Webhook: الحدث الجديد يوصل فوراً', got and got['event']['n'] == 2 and got['event']['sale'] == 'wait' and got['event']['code'] == '111', got)
    h, b = next(((h, b) for h, b in WH[nwh:] if b'"event"' in b), ({}, b''))
    check('Webhook: موقّع HMAC صحيح', h.get('X-Qistas-Signature') == 'sha256=' + hmac.new(W['secret'].encode(), b, hashlib.sha256).hexdigest())
    st, sl = api('/api/v1/sales', {'items': [{'code': '111', 'qty': 1, 't': time.strftime('%Y-%m-%d %H:%M:%S'), 'ref': 'INV-1'}, {'code': '999', 'qty': 1, 'ref': 'INV-1'}]})
    check('API: مبيعات بالفاتورة تغطي علبة', st == 200 and sl['covered'] == 1 and sl['unknown_codes'] == ['999'] and ev['id'] in sl['results'][0].get('events', []), sl)
    st, sl2 = api('/api/v1/sales', {'items': [{'code': '111', 'qty': 1, 'ref': 'INV-1'}]})
    check('API: نفس الفاتورة مرتين ما تنحسب مرتين', st == 200 and sl2['covered'] == 0 and sl2['dup'] == 1, sl2)
    st, sl3 = api('/api/v1/sales', raw='رقم الفاتورة;باركود;الكمية\nINV-2;111;1\n'.encode('utf-8-sig'), ct='text/csv')
    check('API: CSV من الكاشير', st == 200 and sl3['covered'] == 1 and sl3['results'][0]['ref'] == 'INV-2', sl3)
    e_ = api('/api/v1/events/' + ev['id'])[1]
    check('API: الحدث صار «sold» ويّا السبب', e_.get('sale') == 'sold' and e_.get('why') == {'sold': 2} and e_.get('by') == 'الكاشير', e_)
    check('Webhook: «settled» لما كل العلب انحسبت', wait(lambda: any(json.loads(b)['type'] == 'settled' and json.loads(b)['event']['id'] == ev['id'] for h, b in WH[nwh:]), 5))
    check('API: وقت غلط مرفوض', api('/api/v1/sales', {'items': [{'code': '111', 't': 'باچر'}]})[0] == 400)
    time.sleep(2); before = ids(); sc.take(1); ev2 = new_take(before)
    st, pend = api('/api/v1/events?pending=1')
    check('API: العلب اللي تنتظر البيع', st == 200 and any(x['id'] == ev2['id'] and x['left'] == 1 for x in pend['events']), pend)
    st, rs = api('/api/v1/events/%s/reason' % ev2['id'], {'why': 'service'})
    check('API: سبب «صيانة» من برنامج ثاني', st == 200 and rs['sale'] == 'sold' and rs['why'] == {'service': 1}, rs)
    st, ne = api('/api/v1/events?since=%s' % (ev2['t'] - 0.001))
    check('API: since يرجّع الجديد بس', st == 200 and ne['events'] and ne['events'][0]['id'] == ev2['id'] and ne['next_since'] == ne['events'][-1]['t'], ne)
    st, hh = api('/api/v1/hooks/' + urllib.parse.quote(sid, safe=''), {'name': 'شاحن تجربة', 'code': '111', 'cam': 'c1'})
    check('API: تعديل علّاگة', st == 200 and hh['name'] == 'شاحن تجربة' and hh['cam'] == 'c1', hh)
    check('API: كاميرا مو موجودة مرفوضة', api('/api/v1/hooks/' + urllib.parse.quote(sid, safe=''), {'cam': 'zz'})[0] == 400)
    ev3 = wait(lambda: next((e for e in api('/api/v1/events?limit=50')[1]['events'] if e['clip']), None), 40)
    if ev3:
        r = urllib.request.Request(B + ev3['clip'], headers=AK | {'Range': 'bytes=0-9'})
        with no.open(r, timeout=20) as x: check('API: المقطع بالمفتاح (Range)', x.status == 206 and len(x.read()) == 10)
    else: check('API: المقطع بالمفتاح (Range)', False, 'ماكو حدث بمقطع')
    check('API: المقطع بلا مفتاح مرفوض', ev3 and req(ev3['clip'], op=no)[0] == 401)
    check('API: الكاميرات بلا كلمات سر', api('/api/v1/cameras')[0] == 200)
    st, vz = api('/api/v1/events?violations=1')
    check('API: المخالفات', st == 200 and vz['events'] and all(x['violation'] for x in vz['events']) and any(x['violation_seen'] for x in vz['events']), vz)
    req('/api/webhooks', {'delete': W.get('id')})
    check('حذف المفتاح يوقفه', req('/api/keys', {'delete': json.load(open(os.path.join(tmp, 'qistas.json')))['api_keys'][0]['id']})[0] == 200 and api('/api/v1/ping')[0] == 401)
    st, b, _ = req('/api/keys', {'name': 'الكاميرات'}); AK = {'Authorization': 'Bearer ' + json.loads(b)['r']['key']}
    # الكاميرات
    st, b, _ = req('/api/camera', {'name': 'كاميرا 2', 'host': '192.168.1.64', 'user': 'admin', 'password': 'S3cret!', 'channel': '3'})
    cams = state()['cfg']['cameras']
    check('إضافة كاميرا', st == 200 and len(cams) == 2, b)
    check('كلمة سر الكاميرا ما ترجع للهاتف', b'S3cret' not in req('/api/state')[1] and cams[1].get('has_password'))
    check('صورة الكاميرا', req('/api/cam.jpg?id=c1')[1][:2] == b'\xff\xd8')
    # مسجّل كامل: كاميرا لكل قناة، والقناة الموجودة (3) ما تتكرر، وإعادة الطلب ما تضيف شي
    st, b, _ = req('/api/camera', {'name': 'مسجّل المدخل', 'host': '192.168.1.64', 'user': 'admin', 'password': 'S3cret!', 'count': '4'})
    cams = state()['cfg']['cameras']; nv = [c for c in cams if c.get('host') == '192.168.1.64']
    check('إضافة مسجّل كامل (4 قنوات، القناة 3 موجودة)', st == 200 and json.loads(b)['r'].get('added') == 3 and sorted(c['channel'] for c in nv) == [1, 2, 3, 4] and all(c.get('has_password') for c in nv), b)
    st, b, _ = req('/api/camera', {'host': '192.168.1.64', 'user': 'admin', 'count': '4'})
    check('إعادة إضافة المسجّل ما تكرر', st == 200 and json.loads(b)['r'].get('added') == 0 and len(state()['cfg']['cameras']) == len(cams))
    check('مسجّل بلا عنوان أو بعدد كبير مرفوض', req('/api/camera', {'count': '4'})[0] == 400 and req('/api/camera', {'host': '10.0.0.9', 'count': '500'})[0] == 400)
    for c in nv:
        if c['channel'] != 3: req('/api/camera', {'id': c['id'], 'delete': True})
    with no.open(urllib.request.Request(B + '/api/v1/cameras', headers=AK), timeout=20) as x: cb = x.read()
    check('API: كلمة سر الكاميرا ما ترجع', b'S3cret' not in cb and b'192.168.1.64' in cb)
    with no.open(urllib.request.Request(B + '/api/v1/cameras/c1/snapshot.jpg', headers=AK), timeout=20) as x: check('API: صورة الكاميرا بالمفتاح', x.read()[:2] == b'\xff\xd8')
    check('التلگرام: رسالة تجربة', req('/api/test_tg', {})[0] == 200 and TG[-1][0] == 'sendMessage')
    check('الإعدادات: وقت غلط مرفوض', req('/api/settings', {'open': '25:00'})[0] == 400)
    check('الإعدادات: رمز البوت ما يرجع', b'TEST' not in req('/api/state')[1])
    # 🧪 وضع التجربة: ميزان وكاميرا وهميات داخل البرنامج
    check('وضع التجربة يشتغل', req('/api/demo', {'on': 1})[0] == 200 and state()['demo'])
    dm = wait(lambda: next((x for x in state()['scales'] if x['id'] == 'ms-DEMO00000001' and x['calibrated'] and x['cam'] == 'demo' and x['now'] == 20), None), 60)
    check('ميزان التجربة جاهز (معاير، كاميرته، 20 علبة)', dm, [(x['id'], x['calibrated'], x['cam'], x['now']) for x in state()['scales']])
    check('التجربة: الچنگال معاير بالغرام ومنتجه من الدفتر', dm and dm['gpr'] and dm['box_g'] == 120 and dm['prod'] == 'شاحن تجربة' and dm['load_g'] == 2400, dm and (dm['gpr'], dm['box_g'], dm['prod'], dm['load_g']))
    st, b, _ = req('/api/products', {'csv': 'باركود,اسم,وزن العلبة\n555,سماعة تجربة,182\n556,كيبل تجربة,'}); P = state()['products']
    check('دفتر المنتجات: رفع CSV (الوزن اختياري)', st == 200 and any(p['code'] == '555' and p['g'] == 182 for p in P) and any(p['code'] == '556' and p['g'] is None for p in P), b)
    with no.open(urllib.request.Request(B + '/api/v1/products', headers=AK), timeout=20) as x: pj = json.loads(x.read())
    check('API: دفتر المنتجات بالمفتاح', any(p['code'] == '555' and p['grams'] == 182 for p in pj['products']), pj)
    req('/api/scale', {'id': 'ms-DEMO00000001', 'code': 'DEMO-2'}); d2 = next(x for x in state()['scales'] if x['id'] == 'ms-DEMO00000001')
    req('/api/scale', {'id': 'ms-DEMO00000001', 'code': 'DEMO'}); d3 = next(x for x in state()['scales'] if x['id'] == 'ms-DEMO00000001')
    check('تبديل المنتج: وزن العلبة من الدفتر بلا معايرة', d2['box_g'] == 45 and d3['box_g'] == 120 and d3['now'] == 20, (d2['box_g'], d3['box_g'], d3['now']))
    before = ids(); check('«شيل علبة» من الهاتف', req('/api/demo_take', {'n': 1})[0] == 200)
    ev = wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] == 'taken' and e['sid'] == 'ms-DEMO00000001'), None), 15)
    check('التجربة: طلعت 1 وتنتظر البيع', ev and ev['n'] == 1 and ev.get('sale') == 'wait', ev)
    check('التجربة: مقطع الكاميرا الوهمية', wait(lambda: next((e for e in state()['feed'] if e['id'] == ev['id'] and e.get('clip')), None), 40))
    check('ما تگدر تشيل أكثر من 5', req('/api/demo_take', {'n': 9})[0] == 400)
    # صفحة الهاتف نفسها
    if os.environ.get('CHROME'):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch(executable_path=os.environ['CHROME'])
            ctx = br.new_context(**p.devices['iPhone 13']); pg = ctx.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.goto(B + '/'); pg.wait_for_selector('#pin', state='visible', timeout=10000)
            pg.fill('#pin', '123456'); pg.click('#go')
            pg.wait_for_selector('#t-scales .card h2', timeout=10000)
            check('الهاتف: كرت العلّاگة', 'شاحن تجربة' in pg.inner_text('#t-scales'))
            check('الهاتف: المنتج ووزن علبته وزر «غيّر المنتج»', 'العلبة 120 غرام' in pg.inner_text('#t-scales') and 'غيّر المنتج' in pg.inner_text('#t-scales'), pg.inner_text('#t-scales')[:300])
            pg.wait_for_selector('button[data-demo="1"]', timeout=5000); pg.click('button[data-demo="1"]'); pg.wait_for_selector('#toast', state='visible', timeout=3000)
            check('الهاتف: زر «شيل علبة» بالتجربة', 'شلت' in pg.inner_text('#toast'))
            pg.screenshot(path=os.path.join(tmp, 'phone_scales.png'))
            pg.click('nav button[data-t=feed]'); pg.wait_for_selector('#t-feed .card', timeout=10000)
            txt = pg.inner_text('#t-feed')
            check('الهاتف: التنبيه «ما انباعت»', 'ما انباعت' in txt and 'انباعت (الكاشير)' in txt, txt[:400])
            pg.click('#t-feed .card.alert details summary'); pg.wait_for_selector('#t-feed .card.alert video', timeout=5000)
            pg.screenshot(path=os.path.join(tmp, 'phone_feed.png'))
            pg.click('#t-feed .card[data-e="%s"] button[data-a=sold]' % eid); pg.wait_for_selector('#dlg:not(.hide)', timeout=5000)
            check('الهاتف: يسأل كم علبة انباعت (طلعت 2)', '2' in pg.input_value('#dlgi')); pg.click('#dlgok'); time.sleep(3)
            check('الهاتف: «✓ انباعت» من التنبيه', next(e for e in state()['feed'] if e['id'] == eid)['sale'] == 'sold')
            pg.click('nav button[data-t=cams]'); pg.wait_for_selector('#t-cams form', timeout=5000)
            check('الهاتف: صفحة الكاميرات', 'كاميرا 2' in pg.inner_text('#t-cams'))
            pg.click('nav button[data-t=set]'); pg.wait_for_selector('#t-set form', timeout=5000)
            check('الهاتف: الإعدادات', 'فرع التجربة' in pg.input_value('#t-set input[name=site]'))
            stx = pg.inner_text('#t-set')
            check('الهاتف: الإعدادات بيها ربط الكاشير (مجلد) وإشعارات الهاتف', 'مسار المجلد على حاسبة المحل' in stx and 'سوّي قناة سرّية' in stx and 'صوت واهتزاز' in stx, stx[-900:])
            pg.click('nav button[data-t=rep]'); pg.wait_for_selector('#t-rep .card .big', timeout=8000)
            rtx = pg.inner_text('#t-rep')
            check('الهاتف: تبويب التقرير (الأرقام، كل علّاگة، التقرير اليومي)', 'علبة طلعت' in rtx and 'ناقصة بلا سبب' in rtx and 'كل علّاگة' in rtx and 'دز التقرير هسه' in rtx, rtx[:500])
            pg.screenshot(path=os.path.join(tmp, 'phone_report.png'), full_page=True)
            pg.click('#t-rep button[data-d="-1"]'); pg.wait_for_function("document.querySelector('#t-rep').innerText.includes('ماكو علبة طلعت')", timeout=8000)
            check('الهاتف: التقرير ليوم قبل = فارغ', 'ماكو علبة طلعت' in pg.inner_text('#t-rep'))
            w = pg.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            check('الهاتف: بلا سحب عرضي', w); check('الهاتف: بلا أخطاء JS', not errs, errs)
            pg.click('nav button[data-t=set]'); pg.wait_for_selector('#t-set form', timeout=5000)
            check('الهاتف (المدير): يشوف إن «أقل وزن» لحساب IT وما عنده خاناته', 'حساب IT' in pg.inner_text('#t-set') and pg.locator('[data-itb]').count() == 0 and not pg.is_visible('#itb'))
            ctx2 = br.new_context(**p.devices['iPhone 13']); pi = ctx2.new_page(); pi.on('pageerror', lambda e: errs.append(str(e)))
            pi.goto(B + '/'); pi.wait_for_selector('#pin', state='visible', timeout=10000); pi.fill('#pin', '654321'); pi.click('#go')
            pi.wait_for_selector('#t-scales .card h2', timeout=10000); pi.click('nav button[data-t=set]'); pi.wait_for_selector('#itc [data-itb]', timeout=5000)
            bid = pi.get_attribute('#itc [data-its]', 'data-its'); pi.click('#itc [data-its="%s"]' % bid); pi.wait_for_selector('#dlgi', state='visible', timeout=3000)
            pi.fill('#dlgi', 'عارضة الشواحن'); pi.click('#dlgok'); pi.wait_for_selector('#itc [data-itb="s:عارضة الشواحن"]', timeout=5000)
            check('الهاتف (IT): سمّى عارضة وحط اللوحة بيها', 'عارضة «عارضة الشواحن»' in pi.inner_text('#itc') and any(x['board'] == bid and x['stand'] == 'عارضة الشواحن' for x in state()['scales']))
            pi.fill('#itc [data-itv="s:عارضة الشواحن"]', '30'); pi.click('#itc [data-itb="s:عارضة الشواحن"]')
            pi.wait_for_function("document.querySelector('#toast').innerText.includes('30')", timeout=5000)
            row = wait(lambda: next((x for x in state()['scales'] if x['board'] == bid and x['min_g'] == 30), None), 5)
            check('الهاتف (IT): شارة IT، وحفظ «أقل وزن 30 غرام» للعارضة', pi.is_visible('#itb') and bool(row) and pi.input_value('#itc [data-itv="s:عارضة الشواحن"]') == '30', row)
            pi.wait_for_selector('#toast', state='hidden', timeout=6000)
            pi.click('#itc [data-itq="s:عارضة الشواحن"]'); pi.wait_for_selector('#dlgi', state='visible', timeout=3000); pi.fill('#dlgi', 'الإكسسوارات'); pi.click('#dlgok')
            pi.wait_for_selector('#itc [data-itx="الإكسسوارات"]', timeout=5000)
            check('الهاتف (IT): حط العارضة بقسم', 'قسم «الإكسسوارات»' in pi.inner_text('#itc') and any(x['board'] == bid and x['sect'] == 'الإكسسوارات' for x in state()['scales']))
            pi.click('#itc [data-itx="الإكسسوارات"]'); pi.wait_for_selector('#dlgi', state='visible', timeout=3000); pi.fill('#dlgi', '35'); pi.click('#dlgok')
            check('الهاتف (IT): أقل وزن للقسم كله', bool(wait(lambda: next((x for x in state()['scales'] if x['board'] == bid and x['min_g'] == 35), None), 5)))
            pi.click('nav button[data-t=scales]'); pi.wait_for_selector('#t-scales .card h2', timeout=5000); check('الهاتف: اسم العارضة على كرت العلّاگة', 'عارضة الشواحن' in pi.inner_text('#t-scales'))
            n_all = pi.locator('#t-scales .card[data-sid]').count(); pi.click('#sectf button[data-q="الإكسسوارات"]'); pi.wait_for_timeout(400); n_q = pi.locator('#t-scales .card[data-sid]').count()
            check('الهاتف: فلتر القسم يبيّن علّاگات القسم بس', n_all == 2 and n_q == 1 and 'الإكسسوارات · عارضة الشواحن' in pi.inner_text('#t-scales'), (n_all, n_q))
            pi.click('#sectf button[data-q="*"]'); pi.click('nav button[data-t=rep]'); pi.wait_for_selector('#t-rep .card .big', timeout=8000)
            check('الهاتف: التقرير حسب القسم', 'حسب القسم' in pi.inner_text('#t-rep') and 'الإكسسوارات' in pi.inner_text('#t-rep'), pi.inner_text('#t-rep')[:400])
            pi.click('nav button[data-t=set]'); pi.wait_for_selector('#itc', timeout=5000)
            pi.screenshot(path=os.path.join(tmp, 'phone_it.png'), full_page=True)
            check('الهاتف (IT): بلا سحب عرضي ولا أخطاء', pi.evaluate('document.documentElement.scrollWidth <= innerWidth + 1') and not errs, errs)
            br.close()
        print('صور الهاتف:', tmp)
    check('وضع التجربة ينطفي ويشيل ميزانه وكاميرته', req('/api/demo', {'on': 0})[0] == 200 and not state()['demo'] and not any(x['id'] == 'ms-DEMO00000001' for x in state()['scales']) and not any(c['id'] == 'demo' for c in state()['cfg']['cameras']))
    # قفل بعد 5 غلط
    op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    codes = [req('/api/login', {'pin': '99999%d' % i}, op=op2)[0] for i in range(6)]
    check('5 رموز غلط = قفل 5 دقايق', codes[:5] == [403] * 5 and codes[5] == 429, codes)
    check('حتى الرمز الصح وقت القفل', req('/api/login', {'pin': '123456'}, op=op2)[0] == 429)
finally:
    proc.terminate(); proc.wait(5); sc.http.shutdown()
    print('\n'.join(open(os.path.join(tmp, 'out.log'), encoding='utf-8').read().splitlines()[-15:]))
print('\nالنتيجة: %d نجح، %d فشل' % (len(OK), len(BAD)))
if BAD: print('فشل:', BAD); sys.exit(1)
print('PASS')
