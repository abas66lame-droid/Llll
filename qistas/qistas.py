#!/usr/bin/env python3
# «قسطاس» — النظام الجديد (طلب المستخدم 2026-12-10: «نلغي القديم نهائياً ونبدي نسوي نظام html مبدئي يشتغل على الهاتف للتجربة،
# مربوط الميزان بالكاميرات ومربوطة بالحاسبات، وبالمستقبل للهواتف تجي الإشعارات»).
#
# برنامج واحد على حاسبة المحل (Python + ffmpeg، بلا مكتبات):
#   • يقرا قطع الميزان (ESP32 + HX711) بالشبكة، ويحسب «طلعت / رجعت» من الوزن (scale_core.py)
#   • يسجّل آخر 80 ثانية من كل كاميرا مربوطة بعلّاگة، ولحظة نقص الوزن يقص مقطع (5 ث قبل الإيد → 10 ث بعد) + صورة الإيد + صورة بعد
#   • العلبة اللي تطلع تنتظر بيعها (30 د افتراضي، بعد الدوام فوراً)، وإذا ما انباعت = إشعار (تلگرام هسة؛ إشعارات الهاتف بالمستقبل: notify())
#   • يقدّم صفحة للهاتف على نفس الواي فاي: http://<عنوان الحاسبة>:8780 ، والدخول برمز من 6 أرقام يطلع بشاشة البرنامج
#
# التشغيل: python qistas.py   (أو Qistas.exe). الإعدادات والبيانات يمّ البرنامج: qistas.json و qistas_data/ (لا ترفعهن، بيهن كلمات سر).
import base64, csv, hashlib, hmac, http.server, io, json, queue, os, re, secrets, shutil, socket, socketserver, subprocess, sys, threading, time, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
import scale_core, demo

FROZEN = getattr(sys, 'frozen', False)
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
BUNDLE = getattr(sys, '_MEIPASS', HERE)
CFG_FP = os.environ.get('QISTAS_CFG') or os.path.join(HERE, 'qistas.json')
DATA = os.environ.get('QISTAS_DATA') or os.path.join(HERE, 'qistas_data')
FFMPEG = next((p for p in (os.path.join(BUNDLE, 'ffmpeg.exe'), os.path.join(HERE, 'ffmpeg.exe')) if os.path.exists(p)), None) or shutil.which('ffmpeg') or 'ffmpeg'
TG_API = os.environ.get('QISTAS_TG_API') or 'https://api.telegram.org'
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LOCK = threading.RLock()

DEF = {'port': 8780, 'site': 'المحل', 'open': '09:00', 'close': '23:00', 'sale_wait_min': 30, 'tg_token': '', 'tg_chat': '',
       'cameras': [], 'scales': [], 'pin': '', 'sessions': [], 'api_keys': [], 'webhooks': [],
       'ntfy_url': 'https://ntfy.sh', 'ntfy_topic': '', 'daily_report': True, 'sales_dir': ''}

def log(m):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + str(m)
    print(line, flush=True)
    try:
        with open(os.path.join(DATA, 'qistas.log'), 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass

def migrate_old_names():
    """البرنامج كان اسمه «ميزان» (Mizan.exe): إعداداته وبياناته تنتقل بنفس مكانها لأسماء قسطاس."""
    for a, b in (('mizan.json', CFG_FP), ('mizan_data', DATA)):
        a = os.path.join(HERE, a)
        if os.path.exists(a) and not os.path.exists(b):
            try: os.replace(a, b)
            except OSError: pass
def load_cfg():
    c = scale_core.jread(CFG_FP, {}) or {}
    for k, v in DEF.items(): c.setdefault(k, json.loads(json.dumps(v)))
    if not re.fullmatch(r'\d{6}', str(c.get('pin') or '')): c['pin'] = '%06d' % secrets.randbelow(10 ** 6)
    while not re.fullmatch(r'\d{6}', str(c.get('it_pin') or '')) or c['it_pin'] == c['pin']: c['it_pin'] = '%06d' % secrets.randbelow(10 ** 6)   # رمز حساب IT (غير رمز المدير)
    return c
def save_cfg():
    with LOCK: scale_core.jwrite(CFG_FP, CFG)
CFG = {}

# ---------- الكاميرات (هكفيجن: جهاز التسجيل + رقم القناة، أو رابط RTSP كامل، أو ملف فيديو للتجربة) ----------
def cam_of(cid): return next((c for c in CFG.get('cameras', []) if c.get('id') == cid), None)
def cam_src(cid, stream=1):
    """(المدخل، ملف؟). stream 1 = البث الرئيسي (للمقاطع)، 2 = الخفيف (للصورة الصغيرة بالهاتف)."""
    c = cam_of(cid)
    if not c: return None
    if c.get('file'): return (c['file'], True)
    if c.get('rtsp'): return (c['rtsp'], False)
    if not c.get('host'): return None
    q = lambda x: urllib.parse.quote(str(x or ''), safe='')
    return ('rtsp://%s:%s@%s:%d/Streaming/Channels/%d%02d' % (q(c.get('user')), q(c.get('password')), c['host'], int(c.get('rtsp_port') or 554), int(c.get('channel') or 1), stream), False)
SNAP = {}
def snapshot(cid, fresh=False):
    """صورة وحدة من الكاميرا (البث الخفيف، 640). نخزنها ثانيتين حتى عدة هواتف ما تشغّل ffmpeg كل مرة."""
    s = SNAP.get(cid)
    if s and not fresh and time.time() - s[0] < 2: return s[1]
    src = cam_src(cid, 2) or cam_src(cid, 1)
    if not src: return None
    inp = ['-ss', str(int(time.time()) % 20), '-i', src[0]] if src[1] else ['-rtsp_transport', 'tcp', '-timeout', '8000000', '-i', src[0]]
    try:
        r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', *inp, '-an', '-frames:v', '1', '-vf', "scale='min(640,iw)':-2", '-q:v', '5', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'],
                           capture_output=True, timeout=12, creationflags=NOWIN)
        if r.returncode == 0 and r.stdout[:2] == b'\xff\xd8':
            SNAP[cid] = (time.time(), r.stdout); return r.stdout
    except Exception: pass
    return s[1] if s else None

# ---------- الإشعار (تلگرام هسة؛ إشعارات الهاتف المباشرة تنضاف هنا بالمستقبل) ----------
def tg_send(method, fields, files=(), token=None, chat=None):
    tok, chat = (token or CFG.get('tg_token') or '').strip(), (chat or CFG.get('tg_chat') or '').strip()
    if not tok or not chat: return False
    b = '----qistas%d' % int(time.time() * 1000); body = b''
    for k, v in dict(fields, chat_id=chat).items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode('utf-8')
    for k, name, data, ct in files:
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (b, k, name, ct)).encode('utf-8') + data + b'\r\n'
    body += ('--%s--\r\n' % b).encode()
    rq = urllib.request.Request('%s/bot%s/%s' % (TG_API, tok, method), data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + b})
    try:
        with urllib.request.urlopen(rq, timeout=60) as r: return bool(json.loads(r.read().decode('utf-8', 'replace')).get('ok'))
    except Exception: return False
def has_tg(): return bool(CFG.get('tg_token') and CFG.get('tg_chat'))
def has_notify(): return has_tg() or bool(CFG.get('ntfy_topic'))
def tg_notify(text, clip=None, photos=()):
    if clip and os.path.exists(clip) and os.path.getsize(clip) < 48 * 1024 * 1024:
        if tg_send('sendVideo', {'caption': text, 'supports_streaming': 'true'}, [('video', 'qistas.mp4', open(clip, 'rb').read(), 'video/mp4')]): return True
    for f in photos:
        if f and os.path.exists(f) and tg_send('sendPhoto', {'caption': text}, [('photo', 'qistas.jpg', open(f, 'rb').read(), 'image/jpeg')]): return True
    return tg_send('sendMessage', {'text': text})
# 📱 إشعار الهاتف (طلب المستخدم 2026-12-11): صفحة قسطاس على http داخل المحل، والمتصفح ما يسمح بإشعارات «ويب» إلا على https،
# فالإشعار يروح لتطبيق ntfy المجاني على الهاتف: اسم قناة سرّي (ntfy_topic) ينحط بالتطبيق، وقسطاس يبعثله كل تنبيه ويّا الصورة.
def ntfy_send(text, photo=None, title='قسطاس', prio=4):
    topic = (CFG.get('ntfy_topic') or '').strip()
    if not topic: return False
    base = (CFG.get('ntfy_url') or DEF['ntfy_url']).rstrip('/'); click = 'http://%s:%d/' % (lan_ip(), int(CFG.get('port') or 8780))
    q = lambda v: '=?UTF-8?B?%s?=' % base64.b64encode(v.encode('utf-8')).decode()   # رؤوس HTTP ما تقبل عربي: RFC 2047
    try:
        if photo and os.path.exists(photo) and os.path.getsize(photo) < 2 * 1024 * 1024:
            rq = urllib.request.Request('%s/%s' % (base, topic), data=open(photo, 'rb').read(), method='PUT',
                                        headers={'X-Title': q(title), 'X-Message': q(text[:1500]), 'X-Priority': str(prio), 'X-Filename': 'qistas.jpg', 'X-Click': click})
            try:
                with urllib.request.urlopen(rq, timeout=30) as r:
                    if r.status < 300: return True
            except Exception: pass   # الصورة ما مشت (حجم أو سيرفر بلا مرفقات): نبعث النص وحده
        body = json.dumps({'topic': topic, 'title': title, 'message': text[:3500], 'priority': prio, 'click': click}, ensure_ascii=False).encode('utf-8')
        with urllib.request.urlopen(urllib.request.Request(base, data=body, headers={'Content-Type': 'application/json'}), timeout=30) as r: return r.status < 300
    except Exception: return False
def notify(text, clip=None, photos=()):
    """كل إشعار يمر من هنا: تلگرام و/أو تطبيق الهاتف (ntfy). يرجّع True إذا وصل لواحد منهم على الأقل."""
    a = tg_notify(text, clip, photos) if has_tg() else False
    b = ntfy_send(text, next((f for f in photos if f and os.path.exists(f)), None)) if CFG.get('ntfy_topic') else False
    return a or b
def shop_open():
    m = lambda x: (lambda h: int(h[0]) * 60 + int(h[1]))((str(x or '0:0') + ':0').split(':')[:2])
    try: o, c = m(CFG.get('open')), m(CFG.get('close'))
    except ValueError: return True
    if o == c: return True
    lt = time.localtime(); cur = lt.tm_hour * 60 + lt.tm_min
    return (o <= cur < c) if o < c else (cur >= o or cur < c)
def scale_alert(e, c, clip, img, img_a):
    if not has_notify(): return None   # ماكو تلگرام ولا تطبيق هاتف: التنبيه يبين بالصفحة بس
    cam = cam_of(c.get('cam') or '') or {}; n = (e.get('n') or 1) - (e.get('sold') or 0)
    what = 'نقص وزن %d غرام' % e['g'] if e.get('kind') == 'unsure' and e.get('g') else 'نقص وزن (ما متأكد كم علبة)' if e.get('kind') == 'unsure' else 'طلعت %d علبة' % n
    t = ('🌙 بعد الدوام: ' if e.get('shut') else '⚖️ ') + '%s من «%s»%s الساعة %s' % (what, c.get('name') or e['sid'], (' (كاميرا %s)' % cam.get('name')) if cam else '', time.strftime('%H:%M', time.localtime(e['t'])))
    t += ('' if e.get('shut') else ' وما انباعت خلال %d دقيقة' % max(1, round(S.SALE_WAIT / 60))) + ' — ' + (CFG.get('site') or '')
    if e.get('tg') == 'fail': t = '⏰ متأخرة (الإنترنت كان مقطوع): ' + t
    return notify(t, clip, (img, img_a))

# ---------- الدخول من الهاتف ----------
def hsh(tok): return hashlib.sha256(tok.encode()).hexdigest()
FAILS = {}
def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('10.255.255.255', 1)); ip = s.getsockname()[0]; s.close(); return ip   # ما يطلع شي للشبكة
    except OSError: return '127.0.0.1'

def page():
    for fp in (os.path.join(HERE, 'index.html'), os.path.join(BUNDLE, 'index.html')):
        if os.path.exists(fp): return open(fp, 'rb').read()
    return 'index.html ناقص'.encode()

ASSETS = {'/icon.svg': ('icon.svg', 'image/svg+xml'), '/icon-192.png': ('icon-192.png', 'image/png'),
          '/icon-512.png': ('icon-512.png', 'image/png'), '/apple-touch-icon.png': ('icon-180.png', 'image/png'),
          '/favicon.ico': ('qistas.ico', 'image/x-icon')}

def asset(name):
    for d in (HERE, BUNDLE):
        fp = os.path.join(d, 'assets', name)
        if os.path.exists(fp): return open(fp, 'rb').read()
    return None

def pub_cfg():
    return {'site': CFG.get('site'), 'open': CFG.get('open'), 'close': CFG.get('close'), 'sale_wait_min': CFG.get('sale_wait_min'),
            'tg': has_tg(), 'tg_chat': CFG.get('tg_chat') or '', 'scales': CFG.get('scales') or [],
            'ntfy_topic': CFG.get('ntfy_topic') or '', 'ntfy_url': CFG.get('ntfy_url') or DEF['ntfy_url'], 'daily_report': CFG.get('daily_report', True) is not False,
            'sales_dir': CFG.get('sales_dir') or '', 'inbox': dict(INBOX),
            'cameras': [{k: v for k, v in c.items() if k != 'password'} | {'has_password': bool(c.get('password'))} for c in CFG.get('cameras', [])],
            'api_keys': [{'id': k['id'], 'name': k.get('name') or '', 't': k.get('t'), 'last': k.get('last')} for k in CFG.get('api_keys') or []],
            'webhooks': [{'id': w['id'], 'url': w['url']} | WH_STAT.get(w['id'], {}) for w in CFG.get('webhooks') or []]}

# ---------- 🔌 الربط ببرامج ثانية (API): الكاشير، برنامج الكاميرات، أي نظام ----------
# (طلب المستخدم 2026-12-10 «خليه مربوط api حتى اربطه بنظام الكاشير وبالكاميرات»). الشرح الكامل: API.md
# الدخول بمفتاح (Authorization: Bearer qk_…) ينعمل من الهاتف ويبين مرة وحدة؛ نحفظ بصمته بس. والأحداث تنرسل لعناوين (webhook) موقّعة HMAC.
API_VER = 1
def local_iso(t): return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(t)) if t else None
def parse_t(v):
    """وقت البيع: ثواني أو ملي ثانية من 1970، أو نص مثل 2026-12-10 14:03:22 (بتوقيت الحاسبة)."""
    if v in (None, ''): return None
    if isinstance(v, (int, float)) or re.fullmatch(r'\d+(\.\d+)?', str(v).strip()):
        x = float(v)
        if 20000 < x < 80000: return time.mktime(time.gmtime(round((x - 25569) * 86400)))   # تاريخ إكسل (أيام من 1900) بتوقيت الحاسبة
        return x / 1000 if x > 1e11 else x
    t = str(v).strip().replace('T', ' ').rstrip('Z')[:19]
    for f in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M:%S', '%Y/%m/%d %H:%M', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d-%m-%Y %H:%M:%S', '%d-%m-%Y %H:%M'):
        try: return time.mktime(time.strptime(t, f))
        except ValueError: pass
    raise ValueError('وقت غير مفهوم: %s (اكتبه مثل 2026-12-10 14:03:22)' % str(v)[:40])
def parse_csv(txt):
    """CSV من برنامج الكاشير: السطر الأول أسماء الأعمدة (باركود، عدد، وقت، رقم الفاتورة)."""
    txt = txt.lstrip('﻿'); first = (txt.splitlines() or [''])[0]
    sep = ';' if ';' in first else '\t' if '\t' in first else ','
    return parse_rows(list(csv.reader(io.StringIO(txt), delimiter=sep)))
def parse_rows(R):
    R = [r for r in R if r and any(str(x).strip() for x in r)]
    if len(R) < 2: return []
    H = [str(h).strip().lower() for h in R[0]]
    f = lambda rx: next((i for i, h in enumerate(H) if re.search(rx, h)), -1)
    ri = f(r'ref|receipt|invoice|bill|فاتورة|وصل|قائمة'); ci = next((i for i, h in enumerate(H) if i != ri and re.search(r'barcode|code|sku|item|باركود|رمز|كود', h)), -1)
    qi, ti = f(r'qty|quantity|count|كمية|الكمية|عدد'), f(r'time|date|وقت|الوقت|تاريخ|التاريخ')
    if ci < 0: raise ValueError('ما لگيت عمود الرمز (باركود) بالسطر الأول')
    g = lambda r, i: str(r[i]).strip() if 0 <= i < len(r) else ''
    return [{'code': g(r, ci), 'qty': g(r, qi) or 1, 't': g(r, ti) or None, 'ref': g(r, ri)} for r in R[1:] if g(r, ci)]
def parse_prod_csv(txt):
    """دفتر المنتجات CSV: باركود، اسم، وزن العلبة بالغرام (الوزن اختياري: قسطاس يتعلّمه). السطر الأول أسماء أعمدة أو بيانات."""
    txt = txt.lstrip('\ufeff'); first = (txt.splitlines() or [''])[0]
    sep = ';' if ';' in first else '\t' if '\t' in first else ','
    R = [r for r in csv.reader(io.StringIO(txt), delimiter=sep) if r and any(x.strip() for x in r)]
    if not R: return []
    H = [h.strip().lower() for h in R[0]]; f = lambda rx: next((i for i, h in enumerate(H) if re.search(rx, h)), -1)
    ci, ni, gi = f(r'barcode|code|sku|باركود|رمز|كود'), f(r'name|item|product|اسم|منتج|مادة'), f(r'gram|weight|g\b|وزن|غرام')
    if ci < 0: ci, ni, gi = 0, 1, 2   # بلا أسماء أعمدة: باركود، اسم، وزن
    else: R = R[1:]
    g = lambda r, i: r[i].strip() if 0 <= i < len(r) else ''
    out = []
    for r in R[:20000]:
        w = g(r, gi).replace('غ', '').replace('g', '').strip()
        try: w = float(w) if w else None
        except ValueError: w = None
        if g(r, ci): out.append({'code': g(r, ci), 'name': g(r, ni), 'g': w})
    return out
def xlsx_rows(fp):
    """أول ورقة من ملف إكسل (.xlsx) كصفوف نص، بلا مكتبات: الملف zip بيه XML."""
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(fp) as z:
        names = z.namelist(); ss = []
        if 'xl/sharedStrings.xml' in names:
            ss = [''.join(t.text or '' for t in si.iter(ns + 't')) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).iter(ns + 'si')]
        sheet = next((n for n in sorted(names) if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n)), None)
        if not sheet: raise ValueError('ملف الإكسل ما بيه ورقة')
        rows = []
        for row in ET.fromstring(z.read(sheet)).iter(ns + 'row'):
            r = []
            for c in row.iter(ns + 'c'):
                col = 0
                for ch in re.match(r'[A-Z]*', c.get('r') or '').group(0): col = col * 26 + ord(ch) - 64
                v = c.find(ns + 'v'); t = c.get('t')
                val = ss[int(v.text)] if t == 's' and v is not None else ''.join(x.text or '' for x in c.iter(ns + 't')) if t == 'inlineStr' else (v.text or '') if v is not None else ''
                if t in (None, 'n') and re.fullmatch(r'-?\d+(\.\d+)?[eE]\+?\d+|-?\d+(\.0+)?', val): val = '%d' % float(val)   # باركود محفوظ كرقم (6.22E+12)
                while len(r) < col - 1: r.append('')
                r.append(val)
            rows.append(r)
    return rows

# ---------- 📂 مجلد مبيعات الكاشير (طلب المستخدم 2026-12-11 «ربط الكاشير»، وبرنامج الكاشير بعده ما معروف) ----------
# أي برنامج كاشير يصدّر ملف مبيعات (CSV أو إكسل) لمجلد على حاسبة المحل: قسطاس يراقب المجلد ويقرا السطور الجديدة وحده.
# نتذكر لكل ملف كم سطر انقرا (sales_inbox.json) فالملف اللي يكبر ما تنحسب سطوره القديمة مرتين؛ ورقم الفاتورة (إذا موجود) يمنع التكرار بين الملفات.
INBOX = {'t': 0, 'file': '', 'lines': 0, 'covered': 0, 'err': '', 'total_lines': 0, 'total_covered': 0}
INBOX_EXT = ('.csv', '.txt', '.tsv', '.xlsx')
def inbox_scan():
    d = (CFG.get('sales_dir') or '').strip()
    if not d: return
    if not os.path.isdir(d): INBOX['err'] = 'المجلد مو موجود: %s' % d; return
    fp_st = os.path.join(DATA, 'sales_inbox.json'); st = scale_core.jread(fp_st, {}) or {}; ch = False; now = time.time(); seen = set()
    for name in sorted(os.listdir(d))[:1000]:
        fp = os.path.join(d, name)
        if not name.lower().endswith(INBOX_EXT) or name.startswith(('~$', '.')) or not os.path.isfile(fp): continue
        seen.add(name); x = os.stat(fp); old = st.get(name) or {}
        if old.get('size') == x.st_size and old.get('mtime') == x.st_mtime: continue
        if now - x.st_mtime < 2: continue   # الكاشير بعده يكتب بيه
        try:
            if x.st_size > 30 * 1024 * 1024: raise ValueError('الملف أكبر من 30 ميگا')
            if name.lower().endswith('.xlsx'): items = parse_rows(xlsx_rows(fp))
            else:
                raw = open(fp, 'rb').read()
                try: txt = raw.decode('utf-8-sig')
                except UnicodeDecodeError: txt = raw.decode('cp1256', 'replace')   # ويندوز عربي قديم
                items = parse_csv(txt)
            done = old.get('rows') or 0; new = items[done if len(items) >= done else 0:]; good = []
            for it in new:
                try: it['t'] = parse_t(it['t']) if it.get('t') else x.st_mtime   # بلا عمود وقت: وقت البيع = وقت آخر كتابة بالملف
                except ValueError: it['t'] = x.st_mtime
                if now - it['t'] < 2 * 86400: good.append(it)   # مبيعات قديمة ما تغطي علب اليوم
            cov = 0
            for i in range(0, len(good), 5000): cov += sum(r['covered'] for r in S.sales_detail(good[i:i + 5000]))
            st[name] = {'size': x.st_size, 'mtime': x.st_mtime, 'rows': len(items)}; ch = True
            if new:
                INBOX.update(t=now, file=name, lines=len(new), covered=cov, err='', total_lines=INBOX['total_lines'] + len(new), total_covered=INBOX['total_covered'] + cov)
                log('📂 %s: %d سطر جديد، انطابقت %d علبة' % (name, len(new), cov))
        except Exception as e:
            st[name] = {'size': x.st_size, 'mtime': x.st_mtime, 'rows': old.get('rows') or 0}; ch = True   # ما نعيد نفس الملف كل 10 ثواني؛ ينعاد لما يتغيّر
            INBOX.update(t=now, file=name, err='%s: %s' % (name, str(e)[:160])); log('📂 %s ما انقرا: %s' % (name, e))
    if any(k not in seen for k in st): st = {k: v for k, v in st.items() if k in seen}; ch = True
    if ch: scale_core.jwrite(fp_st, st)
def inbox_loop():
    while True:
        time.sleep(float(os.environ.get('QISTAS_INBOX_S') or 10))
        try: inbox_scan()
        except Exception as e: INBOX['err'] = str(e)[:160]

# ---------- 📊 التقرير اليومي ----------
def day_range(day=None):
    day = day or time.strftime('%Y-%m-%d')
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', str(day)): raise ValueError('اليوم لازم مثل 2026-12-11')
    lt = time.strptime(day, '%Y-%m-%d'); t0 = time.mktime(lt)
    return day, t0, time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))
def report(day=None):
    day, t0, t1 = day_range(day)
    return S.report(t0, t1) | {'day': day, 'site': CFG.get('site') or ''}
def report_text(r, title):
    T = r['total']; L = ['📊 تقرير قسطاس — %s — %s' % (CFG.get('site') or '', title)]
    if not T['taken'] and not T['refill'] and not T['unsure']: return L[0] + '\nماكو حركة.'
    L.append('طلعت: %d علبة' % T['taken'])
    parts = [('✓ انباعت', T['sold']), ('↩ رجعت', T['back']), ('🚚 نقل', T['move']), ('🔧 صيانة', T['service'])]
    if any(n for _, n in parts): L.append(' · '.join('%s %d' % p for p in parts if p[1]))
    L.append('🚨 ناقصة بلا سبب: %d علبة' % T['missing'] if T['missing'] else '✅ ماكو علبة ناقصة بلا سبب')
    if T['unsure']: L.append('❓ نقص وزن ما معروف عدده: %d مرة' % T['unsure'])
    if T['waiting']: L.append('⏳ بعدها تنتظر البيع: %d' % T['waiting'])
    ex = [('📦 تعبئة', T['refill']), ('⚠️ مخالفات محتملة', T['viol']), ('🌙 بعد الدوام', T['night'])]
    if any(n for _, n in ex): L.append(' · '.join('%s %d' % p for p in ex if p[1]))
    sg = [g for g in r.get('sections') or [] if g['missing'] or g['unsure']][:5]
    if sg: L.append('حسب القسم: ' + '، '.join('«%s» ناقصة %d' % (g['name'] or 'بلا قسم', g['missing'] or g['unsure']) for g in sg))
    bad = [h for h in r['hooks'] if h['missing'] or h['unsure']][:5]
    if bad: L.append('أكثر العلّاگات نقص: ' + '، '.join('«%s» %d' % (h['name'], h['missing'] or h['unsure']) for h in bad))
    return '\n'.join(L)
def report_send():
    now = time.time()
    return notify(report_text(S.report(now - 86400, now) | {}, 'آخر 24 ساعة'))
def report_loop():
    """وقت ما المحل يسد: يندز ملخص آخر 24 ساعة للتلگرام وتطبيق الهاتف (مرة باليوم)."""
    while True:
        time.sleep(30)
        try:
            if CFG.get('daily_report', True) is False or not has_notify(): continue
            m = re.fullmatch(r'(\d+):(\d+)', str(CFG.get('close') or '23:00')); lt = time.localtime()
            if not m: continue
            ct = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, int(m.group(1)), int(m.group(2)), 0, 0, 0, -1)); key = time.strftime('%Y-%m-%d ') + m.group(0)
            if 0 <= time.time() - ct < 6 * 3600 and CFG.get('report_sent') != key and report_send():
                with LOCK: CFG['report_sent'] = key; save_cfg()
                log('📊 انبعث التقرير اليومي')
        except Exception as e: log('التقرير اليومي: %s' % e)

def ev_out(e):
    """حدث بشكل ثابت للبرامج الثانية."""
    c = (S.cfg.get(e['sid']) or {}) if S else {}; med = lambda f: '/api/v1/media/' + f if f else None
    left = max(0, (e.get('n') or 1) - (e.get('sold') or 0)) if e.get('sale') else None
    return {'id': e['id'], 'hook': e['sid'], 'hook_name': c.get('name') or e['sid'], 'code': c.get('code') or '', 'camera': c.get('cam') or '',
            'kind': e['kind'], 'n': e.get('n'), 'sale': e.get('sale'), 'left': left, 'why': e.get('why') or {}, 'by': e.get('by'), 'staff': e.get('staff'),
            'after_hours': bool(e.get('shut')), 't': e['t'], 'time': local_iso(e['t']), 'due': e.get('due'), 'alert_time': local_iso(e.get('alert_t')),
            'violation': e.get('viol'), 'violation_seen': bool(e.get('seen')),
            'img': med(e.get('img')), 'img_after': med(e.get('img_a')), 'clip': med(e.get('clip')), 'clip_ready': bool(e.get('clip_done'))}
def hook_out(x):
    return {k: x.get(k) for k in ('id', 'name', 'code', 'cam', 'online', 'calibrated', 'now', 'taken', 'back', 'out', 'fill', 'wait', 'alerts', 'staff', 'board', 'hook')} | {
        'sensor_ok': x.get('sensor'), 'product': x.get('prod') or None, 'box_grams': x.get('box_g'), 'load_grams': x.get('load_g'), 'grams_calibrated': x.get('gpr'), 'min_grams': x.get('min_g'), 'stand': x.get('stand') or None, 'section': x.get('sect') or None, 'product_check': bool(x.get('chk'))}
def flag_notify(e):
    if not has_notify(): return
    c = (S.cfg.get(e['sid']) or {}); img = S.p('img', e['img_a']) if e.get('img_a') else S.p('img', e['img']) if e.get('img') else None
    notify('⚠️ مخالفة محتملة: %s — «%s» الساعة %s. شوف المقطع بالهاتف — %s' % (
        scale_core.Scales.VIOL.get(e['viol'], e['viol']), c.get('name') or e['sid'], time.strftime('%H:%M', time.localtime(e['t'])), CFG.get('site') or ''), None, (img,))
def find_key(k):
    if not k: return None
    h = hsh(k)
    return next((x for x in CFG.get('api_keys') or [] if hmac.compare_digest(x.get('h', ''), h)), False)
def api_keys(j):
    """من الهاتف: مفتاح جديد (يبين مرة وحدة) أو حذف."""
    with LOCK:
        ks = CFG.setdefault('api_keys', [])
        if j.get('delete'): CFG['api_keys'] = [k for k in ks if k['id'] != str(j['delete'])]; save_cfg(); return {}
        if len(ks) >= 20: raise ValueError('20 مفتاح هو الحد: احذف واحد قديم')
        key = 'qk_' + secrets.token_urlsafe(32); kid = 'k%d' % (max([int(k['id'][1:]) for k in ks] or [0]) + 1)
        ks.append({'id': kid, 'name': str(j.get('name') or 'مفتاح').strip()[:40], 'h': hsh(key), 't': time.time(), 'last': None}); save_cfg()
    log('🔌 مفتاح ربط جديد: %s' % kid)
    return {'id': kid, 'key': key}

# الأحداث للعناوين (webhook): بالخلفية، كل فشل يتعاد (10 ث، 30 ث، دقيقة… لحد ساعة تقريباً)
WHQ = queue.Queue(maxsize=5000); WH_STAT = {}; WH_SEQ = [0]
WH_BACKOFF = (10, 30, 60, 120, 300, 600, 900, 1200)
def wh_emit(typ, e):
    if not CFG.get('webhooks'): return
    WH_SEQ[0] += 1
    body = json.dumps({'type': typ, 'seq': WH_SEQ[0], 'site': CFG.get('site') or '', 'at': time.time(), 'event': ev_out(e) if e else None}, ensure_ascii=False).encode('utf-8')
    for w in CFG.get('webhooks') or []:
        try: WHQ.put_nowait((0, 0, w['id'], typ, body))
        except queue.Full: WH_STAT.setdefault(w['id'], {})['err'] = 'الطابور مليان: أحداث ضاعت'
def wh_post(w, typ, body):
    sig = 'sha256=' + hmac.new(w['secret'].encode(), body, hashlib.sha256).hexdigest()
    rq = urllib.request.Request(w['url'], data=body, headers={'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'Qistas/%d' % API_VER,
                                                            'X-Qistas-Event': typ, 'X-Qistas-Signature': sig})
    with urllib.request.urlopen(rq, timeout=8) as r: return 200 <= r.status < 300
def wh_loop():
    later = []
    while True:
        try: item = WHQ.get(timeout=1)
        except queue.Empty: item = None
        now = time.time(); due = [x for x in later if x[0] <= now]; later = [x for x in later if x[0] > now]
        for t0, tries, wid, typ, body in ([item] if item else []) + due:
            w = next((x for x in CFG.get('webhooks') or [] if x['id'] == wid), None)
            if not w: continue
            try: ok, err = wh_post(w, typ, body), ''
            except Exception as x: ok, err = False, str(x)[:120]
            st = WH_STAT.setdefault(wid, {})
            if ok: st.update(ok=now, err='')
            else:
                st.update(err=err or 'الجواب مو 2xx', err_t=now)
                if tries < len(WH_BACKOFF): later.append((now + WH_BACKOFF[tries], tries + 1, wid, typ, body))
        later = later[-20000:]
def webhooks(j):
    """من الهاتف: عنوان جديد (السر يبين مرة وحدة)، حذف، أو تجربة."""
    with LOCK:
        ws = CFG.setdefault('webhooks', [])
        if j.get('delete'): CFG['webhooks'] = [w for w in ws if w['id'] != str(j['delete'])]; WH_STAT.pop(str(j['delete']), None); save_cfg(); return {}
        if j.get('test'):
            w = next((w for w in ws if w['id'] == str(j['test'])), None)
            if not w: raise ValueError('العنوان مو موجود')
        else:
            url = str(j.get('url') or '').strip()
            if not re.fullmatch(r'https?://[^\s/]+(/\S*)?', url) or len(url) > 300: raise ValueError('اكتب عنوان يبدي بـ http:// أو https://')
            if len(ws) >= 5: raise ValueError('5 عناوين هو الحد')
            w = {'id': 'w%d' % (max([int(x['id'][1:]) for x in ws] or [0]) + 1), 'url': url, 'secret': 'qs_' + secrets.token_urlsafe(24)}; ws.append(w); save_cfg()
    body = json.dumps({'type': 'ping', 'seq': 0, 'site': CFG.get('site') or '', 'at': time.time(), 'event': None}, ensure_ascii=False).encode('utf-8')
    try: ok = wh_post(w, 'ping', body); err = '' if ok else 'الجواب مو 2xx'
    except Exception as x: ok, err = False, str(x)[:120]
    WH_STAT.setdefault(w['id'], {}).update(ok=time.time(), err='') if ok else WH_STAT.setdefault(w['id'], {}).update(err=err, err_t=time.time())
    if j.get('test'):
        if not ok: raise ValueError('ما وصل: ' + err)
        return {'ok': True}
    return {'id': w['id'], 'secret': w['secret'], 'reached': ok, 'err': err}

API_HELP = {'name': 'Qistas API', 'version': API_VER, 'auth': 'Authorization: Bearer <مفتاح من الهاتف: الإعدادات ← الربط>', 'docs': 'API.md',
            'endpoints': ['GET /api/v1/ping', 'GET /api/v1/hooks', 'GET /api/v1/hooks/{id}', 'POST /api/v1/hooks/{id} {name, code, cam}',
                          'POST /api/v1/hooks/{id}/staff {why: move|service|off, min}', 'GET /api/v1/events?since=&limit=&hook=&pending=1', 'GET /api/v1/events/{id}',
                          'POST /api/v1/events/{id}/reason {why: sold|move|service|back, qty}', 'POST /api/v1/sales {items:[{code, qty, t, ref}]} أو CSV',
                          'GET /api/v1/events?violations=1', 'GET /api/v1/cameras', 'POST /api/v1/cameras {id?, name, host, user, password, channel, rtsp_port, rtsp, delete}',
                          'GET /api/v1/cameras/{id}/snapshot.jpg', 'GET /api/v1/media/{file}', 'GET /api/v1/report?day=YYYY-MM-DD']}

class H(http.server.BaseHTTPRequestHandler):
    server_version = 'Qistas'
    def log_message(self, *a): pass
    def send(self, code, body=b'', ct='application/json; charset=utf-8', extra=()):
        if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        elif isinstance(body, str): body = body.encode('utf-8')
        try: self._send(code, body, ct, extra)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): pass   # الهاتف سدّ الصفحة قبل الجواب
    def _send(self, code, body, ct, extra):
        self.send_response(code); self.send_header('Content-Type', ct); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff'); self.send_header('X-Frame-Options', 'DENY')
        for k, v in extra: self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def authed(self):
        m = re.search(r'(?:^|;\s*)mz=([A-Za-z0-9_-]{20,80})', self.headers.get('Cookie') or '')
        return bool(m) and hsh(m.group(1)) in (CFG.get('sessions') or [])
    def is_it(self):   # دخل برمز IT؟ (حساب IT يسوي كل شي + يضبط «أقل وزن» لكل عارضة)
        m = re.search(r'(?:^|;\s*)mz=([A-Za-z0-9_-]{20,80})', self.headers.get('Cookie') or '')
        return bool(m) and hsh(m.group(1)) in (CFG.get('it_sessions') or [])
    def same_origin(self):
        o = self.headers.get('Origin')
        if not o: return (self.headers.get('Sec-Fetch-Site') or 'same-origin') in ('same-origin', 'none')
        return urllib.parse.urlsplit(o).netloc == (self.headers.get('Host') or '')
    def raw(self, limit):
        n = self.headers.get('Content-Length') or '0'
        if not n.isdecimal() or int(n) > limit: raise ValueError('الطلب كبير')
        return self.rfile.read(int(n))
    def body(self, limit=64 * 1024, data=None):
        j = json.loads((self.raw(limit) if data is None else data).decode('utf-8-sig') or '{}')
        if not isinstance(j, dict): raise ValueError('طلب غلط')
        return j
    def file(self, fp, ct):
        """ملف مع Range (آيفون ما يشغّل الفيديو بدونه)."""
        size = os.path.getsize(fp); rg = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if rg and (rg.group(1) or rg.group(2)):
            a = int(rg.group(1)) if rg.group(1) else max(0, size - int(rg.group(2))); b = min(size - 1, int(rg.group(2))) if rg.group(1) and rg.group(2) else size - 1
            if a >= size or a > b: return self.send(416, b'', extra=[('Content-Range', 'bytes */%d' % size)])
            with open(fp, 'rb') as f: f.seek(a); data = f.read(b - a + 1)
            return self.send(206, data, ct, [('Accept-Ranges', 'bytes'), ('Content-Range', 'bytes %d-%d/%d' % (a, b, size))])
        self.send(200, open(fp, 'rb').read(), ct, [('Accept-Ranges', 'bytes')])
    # ---------- /api/v1: للبرامج الثانية، بالمفتاح ----------
    def api(self, m, p, qs):
        ip = self.client_address[0]; f = FAILS.get(ip, [0, 0])
        if f[0] >= 5 and time.time() - f[1] < 300: return self.send(429, {'error': 'مفتاح غلط 5 مرات، انتظر 5 دقايق'})
        a = self.headers.get('Authorization') or ''
        k = find_key(a[7:].strip() if a[:7].lower() == 'bearer ' else (self.headers.get('X-Api-Key') or '').strip())
        if not k:
            if k is False: FAILS[ip] = [f[0] + 1 if time.time() - f[1] < 300 else 1, time.time()]
            return self.send(401, {'error': 'المفتاح غلط أو ناقص (Authorization: Bearer qk_…)'}, extra=[('WWW-Authenticate', 'Bearer')])
        FAILS.pop(ip, None)
        if not k.get('last') or time.time() - k['last'] > 60:
            with LOCK: k['last'] = time.time(); save_cfg()
        parts = [urllib.parse.unquote(x) for x in p[len('/api/v1'):].strip('/').split('/') if x]
        try:
            if m == 'GET': return self.api_get(parts, qs)
            ct = (self.headers.get('Content-Type') or '').lower()
            data = self.raw(8 * 1024 * 1024 if parts in (['sales'], ['products']) else 64 * 1024)
            if parts == ['sales'] and ('csv' in ct or 'text/plain' in ct):
                j = {'items': parse_csv(data.decode('utf-8-sig', 'replace'))}
            elif parts == ['products'] and ('csv' in ct or 'text/plain' in ct):
                j = {'items': parse_prod_csv(data.decode('utf-8-sig', 'replace'))}
            else: j = self.body(data=data)
            return self.api_post(parts, j)
        except (ValueError, TypeError, KeyError) as e: return self.send(400, {'error': str(e)})
    def api_get(self, parts, qs):
        q = lambda k, d=None: (qs.get(k) or [d])[0]
        if not parts: return self.send(200, API_HELP)
        if parts == ['ping']: return self.send(200, {'ok': True, 'name': 'Qistas', 'version': API_VER, 'site': CFG.get('site') or '', 'time': time.time(),
                                                     'local_time': local_iso(time.time()), 'shop_open': shop_open(), 'sale_wait_s': S.SALE_WAIT})
        if parts[0] == 'hooks' and len(parts) <= 2:
            H_ = [hook_out(x) for x in S.state()['scales']]
            if len(parts) == 1: return self.send(200, {'hooks': H_})
            h = next((x for x in H_ if x['id'] == parts[1]), None)
            return self.send(200, h) if h else self.send(404, {'error': 'العلّاگة مو موجودة'})
        if parts[0] == 'events' and len(parts) <= 2:
            with S.lock:
                if len(parts) == 2:
                    e = S.find(parts[1])
                    return self.send(200, ev_out(e)) if e else self.send(404, {'error': 'الحدث مو موجود'})
                since = float(q('since') or 0); lim = max(1, min(1000, int(q('limit') or 200))); hk = q('hook'); pend = q('pending') in ('1', 'true'); vio = q('violations') in ('1', 'true')
                E = [e for e in S.ev if e['t'] > since and e['kind'] != 'touch' and (not hk or e['sid'] == hk) and (not pend or e.get('sale') in ('wait', 'alert')) and (not vio or e.get('viol'))]
                out = [ev_out(e) for e in E[:lim]] if since else [ev_out(e) for e in E[-lim:]]
            return self.send(200, {'events': out, 'next_since': out[-1]['t'] if out else since})
        if parts == ['cameras']: return self.send(200, {'cameras': pub_cfg()['cameras']})
        if parts == ['report']: return self.send(200, report(q('day')))
        if parts == ['products']:
            with S.lock: return self.send(200, {'products': [{'code': p['code'], 'name': p['name'], 'grams': p['g']} for p in S.prod_list()]})
        if len(parts) == 3 and parts[0] == 'cameras' and parts[2] == 'snapshot.jpg':
            if not cam_of(parts[1]): return self.send(404, {'error': 'الكاميرا مو موجودة'})
            jpg = snapshot(parts[1])
            return self.send(200, jpg, 'image/jpeg') if jpg else self.send(503, {'error': 'ماكو صورة من الكاميرا هسة'})
        if len(parts) == 2 and parts[0] == 'media':
            f = parts[1]
            if re.fullmatch(r'e\d+(_a)?\.jpg', f): fp = S.p('img', f); ct = 'image/jpeg'
            elif re.fullmatch(r'e\d+\.mp4', f): fp = S.p('clip', f); ct = 'video/mp4'
            else: return self.send(404, {'error': 'مو موجود'})
            return self.file(fp, ct) if os.path.exists(fp) else self.send(404, {'error': 'مو موجود'})
        return self.send(404, {'error': 'مو موجود', 'help': '/api/v1'})
    def api_post(self, parts, j):
        if parts == ['sales']:
            items = j.get('items') if 'items' in j else [j] if 'code' in j else None
            if items is None: raise ValueError('ابعث {"items":[{"code":"…","qty":1}]} أو CSV')
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and 't' in it: it['t'] = parse_t(it['t'])
            R = S.sales_detail(items)
            return self.send(200, {'ok': True, 'lines': len(R), 'covered': sum(r['covered'] for r in R), 'dup': sum(1 for r in R if r.get('dup')),
                                   'unknown_codes': sorted({r['code'] for r in R if r.get('unknown_code')})[:100], 'results': R})
        if len(parts) == 3 and parts[0] == 'events' and parts[2] == 'reason':
            S.sold({'eid': parts[1], 'why': j.get('why') or 'sold', 'qty': j.get('qty')})
            with S.lock: return self.send(200, ev_out(S.find(parts[1])))
        if parts[0] == 'hooks' and len(parts) == 2:
            if parts[1] not in S.cfg: return self.send(404, {'error': 'العلّاگة مو موجودة'})
            if 'cam' in j and j['cam'] and not cam_of(str(j['cam'])): raise ValueError('الكاميرا مو موجودة')
            S.set({'id': parts[1]} | {k: j[k] for k in ('name', 'code', 'cam') if k in j})
            return self.send(200, next(hook_out(x) for x in S.state()['scales'] if x['id'] == parts[1]))
        if parts[0] == 'hooks' and len(parts) == 3 and parts[2] == 'staff':
            return self.send(200, {'ok': True, 'minutes': S.staff_mode({'id': parts[1], 'why': j.get('why'), 'min': j.get('min')})})
        if parts == ['cameras']:
            r = camera(j); return self.send(200, {'ok': True, 'id': r.get('id'), 'cameras': r['cameras']})
        if parts == ['products']:
            if 'items' not in j and 'delete' not in j: raise ValueError('ابعث {"items":[{"code":"…","name":"…","g":120}]} أو CSV')
            return self.send(200, {'ok': True, 'products': S.products(j)})
        return self.send(404, {'error': 'مو موجود', 'help': '/api/v1'})
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path); p, qs = u.path, urllib.parse.parse_qs(u.query)
        if p in ('/', '/index.html'): return self.send(200, page(), 'text/html; charset=utf-8')
        if p == '/manifest.json': return self.send(200, {'name': 'قسطاس', 'short_name': 'قسطاس', 'start_url': '/', 'display': 'standalone', 'dir': 'rtl', 'lang': 'ar', 'background_color': '#050d1f', 'theme_color': '#0b1a36',
                                                         'icons': [{'src': '/icon-192.png', 'sizes': '192x192', 'type': 'image/png'}, {'src': '/icon-512.png', 'sizes': '512x512', 'type': 'image/png'}]}, 'application/manifest+json')
        if p in ASSETS:   # الشعار: عام بلا دخول حتى تطلع أيقونة الشاشة الرئيسية
            data = asset(ASSETS[p][0])
            return self.send(200, data, ASSETS[p][1]) if data else self.send(404, {'error': 'مو موجود'})
        if not p.startswith('/api/'): return self.send(404, {'error': 'مو موجود'})
        if p == '/api/v1/docs':   # الشرح عام (ماكو بيه أسرار) حتى مبرمج الكاشير يقراه
            for d in (HERE, BUNDLE):
                fp = os.path.join(d, 'API.md')
                if os.path.exists(fp): return self.send(200, open(fp, 'rb').read(), 'text/plain; charset=utf-8')
            return self.send(404, {'error': 'API.md ناقص'})
        if p == '/api/v1' or p.startswith('/api/v1/'): return self.api('GET', p, qs)
        if not self.authed(): return self.send(401, {'error': 'سجّل دخول'})
        if p == '/api/state':
            st = S.state(); names = {x['id']: x['name'] for x in st['scales']}
            for x in st['scales']: x.pop('events', None)
            with S.lock: feed = [dict(e) for e in S.ev[-600:] if e.get('kind') in ('taken', 'returned', 'unsure', 'restock', 'newprod') or e.get('sale')]
            feed = sorted(feed, key=lambda e: -e['t'])[:80]
            for e in feed: e['name'] = names.get(e['sid'], e['sid'])
            return self.send(200, st | {'feed': feed, 'cfg': pub_cfg(), 'shop_open': shop_open(), 'ip': lan_ip(), 'port': CFG['port'], 'demo': bool(DEMO['b']), 'it': self.is_it()})
        if p == '/api/report':
            try: return self.send(200, report((qs.get('day') or [None])[0]))
            except ValueError as e: return self.send(400, {'error': str(e)})
        if p == '/api/cam.jpg':
            jpg = snapshot((qs.get('id') or [''])[0])
            return self.send(200, jpg, 'image/jpeg') if jpg else self.send(404, {'error': 'ماكو صورة من الكاميرا'})
        if p in ('/api/img', '/api/clip'):
            f = (qs.get('f') or [''])[0]; img = p == '/api/img'
            if not re.fullmatch(r'e\d+(_a)?\.jpg' if img else r'e\d+\.mp4', f): return self.send(404)
            fp = S.p('img' if img else 'clip', f)
            return self.file(fp, 'image/jpeg' if img else 'video/mp4') if os.path.exists(fp) else self.send(404)
        return self.send(404, {'error': 'مو موجود'})
    def do_POST(self):
        p = urllib.parse.urlsplit(self.path).path
        if not self.same_origin(): return self.send(403, {'error': 'مرفوض'})
        if p == '/api/v1' or p.startswith('/api/v1/'): return self.api('POST', p, {})
        try: j = self.body(4 * 1024 * 1024 if p in ('/api/sales', '/api/products') else 64 * 1024)
        except Exception as e: return self.send(400, {'error': str(e)})
        if p == '/api/login':
            ip = self.client_address[0]; f = FAILS.get(ip, [0, 0])
            if f[0] >= 5 and time.time() - f[1] < 300: return self.send(429, {'error': 'غلطت 5 مرات، انتظر 5 دقايق'})
            pin = str(j.get('pin') or '').encode(); ok = secrets.compare_digest(pin, str(CFG['pin']).encode()); it = secrets.compare_digest(pin, str(CFG['it_pin']).encode())
            if not (ok or it):
                FAILS[ip] = [f[0] + 1 if time.time() - f[1] < 300 else 1, time.time()]; return self.send(403, {'error': 'الرمز غلط'})
            FAILS.pop(ip, None); tok = secrets.token_urlsafe(32)
            with LOCK:
                CFG['sessions'] = (CFG.get('sessions') or [])[-49:] + [hsh(tok)]
                if it: CFG['it_sessions'] = (CFG.get('it_sessions') or [])[-19:] + [hsh(tok)]
                save_cfg()
            log('دخول جديد من %s%s' % (ip, ' (حساب IT)' if it else ''))
            return self.send(200, {'ok': True, 'it': it}, extra=[('Set-Cookie', 'mz=%s; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict' % tok)])
        if not self.authed(): return self.send(401, {'error': 'سجّل دخول'})
        try:
            if p == '/api/it':   # أقل وزن لكل عارضة: حساب IT بس
                if not self.is_it(): return self.send(403, {'error': 'هذا لحساب IT بس. ادخل برمز IT المكتوب بشاشة حاسبة المحل'})
                r = S.set_min(j) if 'min_g' in j else S.set_sect(j) if 'section' in j else S.set_stand(j) if 'stand' in j else S.set_min(j)
            elif p == '/api/scale': r = S.set(j)
            elif p == '/api/fix': r = S.fix(j)
            elif p == '/api/sold': r = S.sold(j)
            elif p == '/api/staff': r = S.staff_mode(j)
            elif p == '/api/sales': r = S.sales(j)
            elif p == '/api/settings': r = settings(j)
            elif p == '/api/keys': r = api_keys(j)
            elif p == '/api/seen': r = S.seen(j)
            elif p == '/api/products': r = S.products({'items': parse_prod_csv(j['csv'])} if j.get('csv') else j)
            elif p == '/api/webhooks': r = webhooks(j)
            elif p == '/api/camera': r = camera(j)
            elif p == '/api/demo': r = demo_on() if j.get('on') else demo_off()
            elif p == '/api/demo_take':
                if not DEMO['b']: raise ValueError('وضع التجربة مطفي')
                n = int(j.get('n') or 1)
                if not -5 <= n <= 5 or not n: raise ValueError('من 1 لـ 5')
                DEMO['b'].take(n); r = int(DEMO['b'].packs - n)
            elif p == '/api/test_tg':
                r = tg_send('sendMessage', {'text': '✅ قسطاس مربوط بالتلگرام (%s)' % (CFG.get('site') or '')})
                if not r: raise ValueError('ما وصلت. تأكد من رمز البوت ورقم المحادثة، وإن الحاسبة بيها إنترنت')
            elif p == '/api/test_ntfy':
                r = ntfy_send('✅ قسطاس مربوط بتطبيق الهاتف (%s)' % (CFG.get('site') or ''), prio=3)
                if not r: raise ValueError('ما وصلت. تأكد من اسم القناة، وإن الحاسبة بيها إنترنت')
            elif p == '/api/ntfy_new':
                with LOCK: CFG['ntfy_topic'] = r = 'qistas-' + secrets.token_urlsafe(12).replace('_', 'x').replace('-', 'y'); save_cfg()
            elif p == '/api/report_send':
                if not has_notify(): raise ValueError('اربط التلگرام أو تطبيق الهاتف أول')
                r = report_send()
                if not r: raise ValueError('ما وصل. تأكد من الإنترنت')
            elif p == '/api/inbox_scan': inbox_scan(); r = dict(INBOX)
            elif p == '/api/logout':
                m = re.search(r'(?:^|;\s*)mz=([A-Za-z0-9_-]+)', self.headers.get('Cookie') or '')
                with LOCK:
                    for k in ('sessions', 'it_sessions'): CFG[k] = [x for x in CFG.get(k) or [] if not m or x != hsh(m.group(1))]
                    save_cfg()
                return self.send(200, {'ok': True}, extra=[('Set-Cookie', 'mz=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict')])
            else: return self.send(404, {'error': 'مو موجود'})
        except (ValueError, TypeError, KeyError) as e: return self.send(400, {'error': str(e)})
        return self.send(200, {'ok': True, 'r': r})

def settings(j):
    with LOCK:
        for k in ('site', 'tg_chat'):
            if k in j: CFG[k] = str(j[k]).strip()[:80]
        if j.get('tg_token'): CFG['tg_token'] = str(j['tg_token']).strip()[:120]   # فارغ = يبقى القديم (الصفحة ما تعرض الرمز)
        if j.get('tg_clear'): CFG['tg_token'] = ''
        for k in ('open', 'close'):
            if k in j:
                if not re.fullmatch(r'([01]?\d|2[0-3]):[0-5]\d', str(j[k])): raise ValueError('الوقت لازم مثل 09:00')
                CFG[k] = str(j[k])
        if 'sale_wait_min' in j:
            v = int(j['sale_wait_min'])
            if not 1 <= v <= 720: raise ValueError('وقت انتظار البيع من 1 لـ 720 دقيقة')
            CFG['sale_wait_min'] = v; S.SALE_WAIT = v * 60
        if 'ntfy_topic' in j:
            v = str(j['ntfy_topic']).strip()
            if v and not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', v): raise ValueError('اسم القناة: حروف إنگليزية وأرقام بس، من 6 لـ 64')
            CFG['ntfy_topic'] = v
        if 'ntfy_url' in j:
            v = str(j['ntfy_url']).strip() or DEF['ntfy_url']
            if not re.fullmatch(r'https?://[^\s/]+(/[^\s]*)?', v): raise ValueError('عنوان سيرفر الإشعارات لازم يبدي بـ https://')
            CFG['ntfy_url'] = v[:200]
        if 'daily_report' in j: CFG['daily_report'] = j['daily_report'] not in (False, 0, '0', '', 'off', None)
        if 'sales_dir' in j:
            v = str(j['sales_dir']).strip().strip('"')[:300]
            if v and not os.path.isdir(v): raise ValueError('المجلد مو موجود على حاسبة المحل: %s' % v)
            CFG['sales_dir'] = v; INBOX.update(err='')
        if 'scales' in j: CFG['scales'] = [str(x).strip()[:40] for x in (j['scales'] or []) if re.fullmatch(r'[\w.\-:]{3,40}', str(x).strip())][:50]
        save_cfg()
    return pub_cfg()
def camera(j):
    with LOCK:
        cams = CFG.setdefault('cameras', []); cid = str(j.get('id') or '').strip()
        if j.get('delete'):
            CFG['cameras'] = [c for c in cams if c.get('id') != cid]; save_cfg(); S.rec_sync(); return pub_cfg()
        c = cam_of(cid) if cid else None
        n = int(str(j.get('count') or '1').strip() or 1) if not c else 1
        if n > 1:   # مسجّل كامل: كاميرا لكل قناة (1..n) بنفس العنوان والمستخدم وكلمة السر؛ القناة الموجودة ما تتكرر
            host = str(j.get('host') or '').strip()[:200]
            if not host: raise ValueError('اكتب عنوان جهاز التسجيل (IP)')
            if n > 64: raise ValueError('أكثر شي 64 قناة للمسجّل الواحد')
            base = str(j.get('name') or '').strip()[:150] or 'مسجّل %s' % host; nid = max([int(x['id'][1:]) for x in cams if re.fullmatch(r'c\d+', x.get('id', ''))] or [0]); added = 0
            have = {int(x.get('channel') or 1) for x in cams if x.get('host') == host}
            for ch in range(1, n + 1):
                if ch in have: continue
                nid += 1; added += 1; x = {'id': 'c%d' % nid, 'name': '%s • قناة %d' % (base, ch), 'host': host, 'user': str(j.get('user') or '').strip()[:200], 'channel': ch}
                if j.get('password'): x['password'] = str(j['password'])[:120]
                if str(j.get('rtsp_port') or '').strip(): x['rtsp_port'] = int(j['rtsp_port'])
                cams.append(x)
            save_cfg(); S.rec_sync(); return pub_cfg() | {'added': added}
        if not c:
            c = {'id': 'c%d' % (max([int(x['id'][1:]) for x in cams if re.fullmatch(r'c\d+', x.get('id', ''))] or [0]) + 1)}; cams.append(c)
        for k in ('name', 'host', 'user', 'rtsp'):
            if k in j: c[k] = str(j[k]).strip()[:200]
        if j.get('password'): c['password'] = str(j['password'])[:120]   # فارغ = تبقى القديمة
        for k in ('channel', 'rtsp_port'):
            if k in j and str(j[k]).strip(): c[k] = int(j[k])
        if not (c.get('host') or c.get('rtsp') or c.get('file')): cams.remove(c); raise ValueError('اكتب عنوان جهاز التسجيل (IP) أو رابط RTSP')
        c.setdefault('name', 'كاميرا %s' % c['id'][1:]); SNAP.pop(c['id'], None); save_cfg(); S.rec_sync()
    return pub_cfg() | {'id': c['id']}

# ---------- 🧪 وضع التجربة: ميزان وكاميرا وهميات داخل البرنامج، حتى تجرّب من الهاتف بلا قطع ----------
DEMO = {'b': None}
def demo_on():
    with LOCK:
        if DEMO['b']: return
        DEMO['b'] = b = demo.Board(packs=20); CFG['demo'] = True; save_cfg()
    S.SALE_WAIT = 60   # بالتجربة: دقيقة بدل نص ساعة، حتى تشوف التنبيه بسرعة
    log('🧪 وضع التجربة اشتغل')
    def setup():
        vid = demo.make_video(FFMPEG, os.path.join(DATA, 'demo.mp4'))
        if vid:
            with LOCK:
                CFG['cameras'] = [c for c in CFG.get('cameras', []) if c.get('id') != 'demo'] + [{'id': 'demo', 'name': '🧪 كاميرا تجربة', 'file': vid}]; save_cfg()
        end = time.time() + 30
        while time.time() < end and DEMO['b'] is b and demo.DEV not in S.cfg: time.sleep(0.5)
        if DEMO['b'] is not b or demo.DEV not in S.cfg: return
        c = S.cfg[demo.DEV]
        # المستخدم ربط علّاگة التجربة بكاميرا حقيقية (تجربة «نص حقيقية»): تبقى عليها بعد إعادة التشغيل
        keep = c.get('cam') if c.get('cam') not in (None, '', 'demo') and any(x.get('id') == c.get('cam') for x in CFG.get('cameras', [])) else None
        S.set({'id': demo.DEV, 'name': c['name'] if c.get('unit_d') else 'علّاگة تجربة (شاحن)', 'cam': keep or ('demo' if vid else ''), 'code': c.get('code') or 'DEMO'})
        with S.lock:
            if not c.get('unit_d'): c['unit_d'] = -demo.UNIT; c['samples'] = [-demo.UNIT]; S.det[demo.DEV].unit_d = -demo.UNIT
            if not c.get('gpr'): c['gpr'] = 120.0 / -demo.UNIT   # التجربة: الچنگال معاير بالغرام (علبة الشاحن 120 غرام)
        if 'DEMO' not in S.prods: S.products({'items': [{'code': 'DEMO', 'name': 'شاحن تجربة', 'g': 120}, {'code': 'DEMO-2', 'name': 'كيبل تجربة', 'g': 45}]})
        end = time.time() + 15
        while time.time() < end and S.det[demo.DEV].level is None: time.sleep(0.5)
        try: S.set({'id': demo.DEV, 'now': int(b.packs)})
        except Exception: pass
    threading.Thread(target=setup, daemon=True).start()
def demo_off():
    with LOCK:
        b, DEMO['b'] = DEMO['b'], None; CFG['demo'] = False
        CFG['cameras'] = [c for c in CFG.get('cameras', []) if c.get('id') != 'demo']; save_cfg()
    if b: b.stop()
    with S.lock:
        for k in [k for k in S.cfg if S.parent(k) == demo.DEV]: S.cfg.pop(k, None); S.det.pop(k, None)
        S.dev.pop(demo.DEV, None)
    S.SALE_WAIT = int(os.environ.get('QISTAS_SALE_WAIT') or int(CFG.get('sale_wait_min') or 30) * 60); S.save(); S.rec_sync()
    log('🧪 وضع التجربة انطفى')

class Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True; allow_reuse_address = not sys.platform.startswith('win')

S = None
def main():
    global CFG, S
    for st in (sys.stdout, sys.stderr):   # ويندوز: الطباعة بالعربي لملف أو نافذة قديمة كانت توگّف البرنامج
        try: st.reconfigure(encoding='utf-8', errors='replace')
        except Exception: pass
    migrate_old_names(); os.makedirs(DATA, exist_ok=True); CFG = load_cfg(); save_cfg()
    scale_core.Scales.SALE_WAIT = int(os.environ.get('QISTAS_SALE_WAIT') or int(CFG.get('sale_wait_min') or 30) * 60)
    scale_core.Scales.CLIP_PRE, scale_core.Scales.CLIP_POST = 5, 10
    rec = scale_core.Rec(DATA, FFMPEG, lambda cid: cam_src(cid, 1), log)
    S = scale_core.Scales(DATA, snap=lambda cid: snapshot(cid, fresh=True), log=log, hosts=lambda: (CFG.get('scales') or []) + ([DEMO['b'].addr] if DEMO['b'] else []), rec=rec, alert=scale_alert, is_open=shop_open)
    S.emit = wh_emit; S.on_flag = flag_notify; threading.Thread(target=wh_loop, daemon=True).start()
    threading.Thread(target=inbox_loop, daemon=True).start(); threading.Thread(target=report_loop, daemon=True).start()
    if CFG.get('demo'): demo_on()
    port = int(os.environ.get('QISTAS_PORT') or CFG.get('port') or 8780)
    try: srv = Srv(('0.0.0.0', port), H)
    except OSError as e: log('المنفذ %d مشغول (قسطاس شغّال من قبل؟): %s' % (port, e)); sys.exit(1)
    ip = lan_ip()
    print('\n' + '=' * 56 + '\n  قسطاس شغّال\n  افتح على الهاتف (نفس الواي فاي):  http://%s:%d\n  رمز الدخول:  %s\n  رمز حساب IT:  %s\n' % (ip, port, CFG['pin'], CFG['it_pin']) + '=' * 56 + '\n', flush=True)
    log('قسطاس اشتغل على المنفذ %d' % port)
    srv.serve_forever()

if __name__ == '__main__':
    main()
