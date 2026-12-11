#!/usr/bin/env python3
# (طلب المستخدم 2026-12-11) الإضافات الثلاث: 📂 مجلد مبيعات الكاشير (CSV / إكسل / ويندوز عربي، بلا تكرار)،
# 📱 إشعار تطبيق الهاتف (ntfy وهمي: نص وصورة)، 📊 التقرير (الصفحة، الـAPI، الإرسال، والإرسال التلقائي وقت السدّة). ~2 د.
import base64, http.cookiejar, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from fake_scale import FakeScale
PORT, SP_HTTP, SP_UDP, NTP = 18790, 18811, 47821, 18812
OK, BAD = [], []
def check(name, cond, info=''):
    (OK if cond else BAD).append(name); print(('✅ ' if cond else '❌ ') + name + (('  ' + str(info)[:600]) if info and not cond else ''), flush=True)
NT = []
class NH(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _r(self):
        b = self.rfile.read(int(self.headers.get('Content-Length') or 0)); NT.append((self.command, self.path, dict(self.headers), b))
        x = b'{"id":"x"}'; self.send_response(200); self.send_header('Content-Length', str(len(x))); self.end_headers(); self.wfile.write(x)
    do_POST = do_PUT = _r
threading.Thread(target=ThreadingHTTPServer(('127.0.0.1', NTP), NH).serve_forever, daemon=True).start()
def nt_text(x):
    """نص الإشعار: JSON (نص بس) أو رأس X-Message مشفّر RFC 2047 (ويّا صورة)."""
    m, p, h, b = x
    if m == 'POST': return json.loads(b.decode('utf-8'))['message']
    v = h.get('X-Message') or ''; return base64.b64decode(v[10:-2]).decode('utf-8') if v.startswith('=?UTF-8?B?') else v
tmp = tempfile.mkdtemp(prefix='qistas_l_'); vid = os.path.join(tmp, 'cam.mp4'); sales = os.path.join(tmp, 'sales'); os.makedirs(sales)
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=10', '-t', '40', '-c:v', 'libx264', '-g', '10', '-pix_fmt', 'yuv420p', vid], check=True)
json.dump({'port': PORT, 'pin': '123456', 'site': 'فرع التجربة', 'open': '00:00', 'close': '00:00',
           'cameras': [{'id': 'c1', 'name': 'كاميرا تجربة', 'file': vid}], 'scales': ['127.0.0.1:%d' % SP_UDP]}, open(os.path.join(tmp, 'qistas.json'), 'w'))
sc = FakeScale(SP_HTTP, SP_UDP, packs=12, unit=41000, noise=80, drift=2.0)
env = dict(os.environ, QISTAS_CFG=os.path.join(tmp, 'qistas.json'), QISTAS_DATA=os.path.join(tmp, 'data'), QISTAS_SALE_WAIT='20', QISTAS_INBOX_S='1')
proc = subprocess.Popen([sys.executable, os.path.join(ROOT, 'qistas.py')], env=env, stdout=open(os.path.join(tmp, 'out.log'), 'w'), stderr=subprocess.STDOUT)
B = 'http://127.0.0.1:%d' % PORT
jar = http.cookiejar.CookieJar(); OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
def req(path, body=None, headers=None, op=OP):
    h = dict(headers or {})
    if body is not None: h['Content-Type'] = 'application/json'; h['Origin'] = B
    r = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), headers=h)
    try:
        with op.open(r, timeout=20) as x: return x.status, x.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
def J(path, body=None, **k): return json.loads(req(path, body, **k)[1])
def state(): return J('/api/state')
def wait(f, sec, step=0.4):
    end = time.time() + sec
    while time.time() < end:
        try:
            v = f()
            if v: return v
        except Exception: pass
        time.sleep(step)
    return None
def ev(eid): return next(e for e in state()['feed'] if e['id'] == eid)
def take(n):
    time.sleep(3); before = {e['id'] for e in state()['feed']}; sc.take(n)
    return wait(lambda: next((e for e in state()['feed'] if e['id'] not in before and e['kind'] == 'taken'), None), 15)
def put(name, data, mode='wb'):
    fp = os.path.join(sales, name)
    with open(fp, mode) as f: f.write(data)
    return fp
def xlsx(name, rows):
    ss = []; X = []
    for r, row in enumerate(rows):
        cs = ''
        for c, v in enumerate(row):
            ref = '%s%d' % (chr(65 + c), r + 1)
            if isinstance(v, tuple): cs += '<c r="%s"><v>%s</v></c>' % (ref, v[0])   # رقم خام مثل ما إكسل يحفظه
            else: ss.append(v); cs += '<c r="%s" t="s"><v>%d</v></c>' % (ref, len(ss) - 1)
        X.append('<row r="%d">%s</row>' % (r + 1, cs))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    fp = os.path.join(sales, name + '.part')
    with zipfile.ZipFile(fp, 'w') as z:
        z.writestr('xl/sharedStrings.xml', '<?xml version="1.0"?><sst %s>%s</sst>' % (ns, ''.join('<si><t>%s</t></si>' % x for x in ss)))
        z.writestr('xl/worksheets/sheet1.xml', '<?xml version="1.0"?><worksheet %s><sheetData>%s</sheetData></worksheet>' % (ns, ''.join(X)))
    os.replace(fp, os.path.join(sales, name))
CODE = '6221234567890'
try:
    wait(lambda: req('/')[0] == 200, 15)
    check('الدخول', req('/api/login', {'pin': '123456'})[0] == 200)
    s = wait(lambda: state()['scales'], 20); sid = s[0]['id']
    req('/api/scale', {'id': sid, 'cam': 'c1', 'code': CODE, 'name': 'شاحن تجربة'})
    wait(lambda: len([f for f in os.listdir(os.path.join(tmp, 'data', 'ring', 'c1')) if f.endswith('.ts')]) >= 3, 25); time.sleep(3)
    req('/api/scale', {'id': sid, 'calib': 1}); sc.take(1)
    check('المعايرة', wait(lambda: state()['scales'][0]['calibrated'], 15))
    # ---- 📱 إشعار تطبيق الهاتف ----
    c = state()['cfg']
    check('بالبداية: ماكو قناة، والتقرير اليومي مفعّل', c['ntfy_topic'] == '' and c['daily_report'] is True and c['sales_dir'] == '')
    check('عنوان سيرفر غلط مرفوض', req('/api/settings', {'ntfy_url': 'ftp://x'})[0] == 400)
    check('اسم قناة غلط مرفوض', req('/api/settings', {'ntfy_topic': 'قناة'})[0] == 400 and req('/api/settings', {'ntfy_topic': 'ab'})[0] == 400)
    check('جرّب إشعار بلا قناة = خطأ واضح', req('/api/test_ntfy', {})[0] == 400)
    req('/api/settings', {'ntfy_url': 'http://127.0.0.1:%d' % NTP})
    topic = J('/api/ntfy_new', {})['r']
    check('قناة سرّية عشوائية', topic.startswith('qistas-') and len(topic) >= 20 and state()['cfg']['ntfy_topic'] == topic and J('/api/ntfy_new', {})['r'] != topic)
    topic = state()['cfg']['ntfy_topic']
    check('جرّب إشعار: يوصل للقناة بنص عربي', req('/api/test_ntfy', {})[0] == 200 and NT and NT[-1][0] == 'POST' and json.loads(NT[-1][3])['topic'] == topic and 'قسطاس مربوط' in nt_text(NT[-1]), NT[-1:])
    # ---- 📂 مجلد مبيعات الكاشير ----
    check('مجلد مو موجود مرفوض', req('/api/settings', {'sales_dir': os.path.join(tmp, 'nope')})[0] == 400)
    check('حفظ مجلد المبيعات', req('/api/settings', {'sales_dir': sales})[0] == 200 and state()['cfg']['sales_dir'] == sales)
    e = take(2); check('طلعت 2 وتنتظر البيع', e and e['n'] == 2 and e['sale'] == 'wait', e)
    put('day.csv', ('barcode,qty,invoice\n%s,1,INV1\n' % CODE).encode())
    check('CSV بالمجلد: علبة وحدة انباعت وحدها (الكاشير)', wait(lambda: ev(e['id']).get('sold') == 1 and ev(e['id']).get('by') == 'الكاشير', 12), ev(e['id']))
    ib = state()['cfg']['inbox']; check('حالة المجلد تبين بالهاتف', ib['file'] == 'day.csv' and ib['lines'] == 1 and ib['covered'] == 1 and not ib['err'], ib)
    put('day.csv', ('%s,1,INV2\n' % CODE).encode(), 'ab')
    check('سطر جديد بنفس الملف: العلبة الثانية انباعت', wait(lambda: ev(e['id'])['sale'] == 'sold', 12), ev(e['id']))
    e = take(1); time.sleep(1); os.utime(os.path.join(sales, 'day.csv'))   # نفس الملف انحفظ مرة ثانية بلا سطر جديد
    time.sleep(6); check('نفس الملف بلا سطر جديد: ما تنحسب مبيعاته مرتين', ev(e['id'])['sale'] == 'wait' and not ev(e['id']).get('sold'), ev(e['id']))
    xlsx('sales.xlsx', [['Barcode', 'Qty'], [('6.22123456789E12',), ('1',)]])
    check('ملف إكسل (باركود محفوظ كرقم): انباعت', wait(lambda: ev(e['id'])['sale'] == 'sold', 12), (ev(e['id']), state()['cfg']['inbox']))
    e = take(1); put('arabic.csv', ('باركود;الكمية;رقم الفاتورة\n%s;1;ف9\n' % CODE).encode('cp1256'))
    check('ملف ويندوز عربي (cp1256) بأعمدة عربية: انباعت', wait(lambda: ev(e['id'])['sale'] == 'sold', 12), (ev(e['id']), state()['cfg']['inbox']))
    put('bad.csv', b'name,price\nx,5\n'); wait(lambda: state()['cfg']['inbox']['err'], 8)
    check('ملف بلا عمود باركود: خطأ واضح بالهاتف وما يوگف شي', 'bad.csv' in state()['cfg']['inbox']['err'], state()['cfg']['inbox'])
    os.remove(os.path.join(sales, 'bad.csv'))
    # ---- 🚨 تنبيه لتطبيق الهاتف ----
    n0 = len(NT); e = take(1)
    a = wait(lambda: ev(e['id'])['sale'] == 'alert' and ev(e['id']).get('tg') == 'sent' and ev(e['id']), 70, 1)
    msgs = [x for x in NT[n0:] if 'طلعت 1 علبة' in nt_text(x)]
    check('علبة ما انباعت: الإشعار وصل لتطبيق الهاتف', bool(a) and len(msgs) == 1, (ev(e['id']), [nt_text(x) for x in NT[n0:]]))
    check('الإشعار ويّاه صورة الكاميرا (JPEG) والقناة الصح', msgs and msgs[0][0] == 'PUT' and msgs[0][1] == '/' + topic and msgs[0][3][:2] == b'\xff\xd8' and 'وما انباعت' in nt_text(msgs[0]), msgs and (msgs[0][0], msgs[0][1], msgs[0][3][:4]))
    # ---- 📊 التقرير ----
    r = J('/api/report'); T = r['total']
    check('تقرير اليوم: 5 طلعت، 4 انباعت، 1 ناقصة (علبة المعايرة ما تنحسب)', T['taken'] == 5 and T['sold'] == 4 and T['missing'] == 1 and T['waiting'] == 0, T)
    check('التقرير لكل علّاگة', len(r['hooks']) == 1 and r['hooks'][0]['name'] == 'شاحن تجربة' and r['hooks'][0]['missing'] == 1 and r['hooks'][0]['code'] == CODE, r['hooks'])
    check('يوم بلا حركة = أصفار، ويوم غلط مرفوض', J('/api/report?day=2020-01-01')['total']['taken'] == 0 and req('/api/report?day=x')[0] == 400)
    check('التقرير بلا دخول مرفوض', req('/api/report', op=urllib.request.build_opener())[0] == 401)
    key = J('/api/keys', {'name': 'تقرير'})['r']['key']; no = urllib.request.build_opener()
    v1 = J('/api/v1/report', headers={'Authorization': 'Bearer ' + key}, op=no)
    check('التقرير بالـAPI', v1['total']['taken'] == 5 and v1['day'] == time.strftime('%Y-%m-%d') and req('/api/v1/report', op=no)[0] == 401, v1)
    n0 = len(NT); st = req('/api/report_send', {})[0]; txt = nt_text(NT[-1]) if len(NT) > n0 else ''
    check('«دز التقرير هسه»: ملخص مفهوم', st == 200 and '📊' in txt and 'طلعت: 5 علبة' in txt and 'انباعت 4' in txt and 'ناقصة بلا سبب: 1' in txt and 'شاحن تجربة' in txt, txt)
    lt = time.localtime(time.time() - 60)
    if lt.tm_hour == 23 and lt.tm_min >= 58: check('التقرير التلقائي وقت السدّة (انتخطى: قرب نص الليل)', True)
    else:
        n0 = len(NT); req('/api/settings', {'close': time.strftime('%H:%M', lt), 'daily_report': False}); time.sleep(35)
        check('التقرير اليومي مطفّي: ما ينبعث', not any('📊' in nt_text(x) for x in NT[n0:]))
        req('/api/settings', {'daily_report': True})
        got = wait(lambda: [x for x in NT[n0:] if '📊' in nt_text(x)], 45, 1)
        time.sleep(35); cnt = len([x for x in NT[n0:] if '📊' in nt_text(x)])
        check('التقرير اليومي ينبعث وحده وقت السدّة، مرة وحدة بس', bool(got) and cnt == 1 and json.load(open(os.path.join(tmp, 'qistas.json'))).get('report_sent'), cnt)
    cfg = json.load(open(os.path.join(tmp, 'qistas.json')))
    check('الإعدادات انحفظت بالملف', cfg['ntfy_topic'] == topic and cfg['sales_dir'] == sales)
finally:
    proc.terminate(); sc.http.shutdown()
    if BAD: print(open(os.path.join(tmp, 'out.log')).read()[-3000:])
    shutil.rmtree(tmp, ignore_errors=True)
print('\nالنتيجة: %d نجح، %d فشل' % (len(OK), len(BAD)))
if BAD: print('فشل:', BAD); os._exit(1)
print('PASS'); os._exit(0)
