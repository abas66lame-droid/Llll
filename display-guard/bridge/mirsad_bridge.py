#!/usr/bin/env python3
# جسر مِرصاد ↔ هكفيجن: يسحب البث الرئيسي (RTSP) من جهاز التسجيل NVR أو من الكاميرات عبر ffmpeg، ويقدّمه للصفحة على هذا الكمبيوتر
# كبث MJPEG (المتصفح لا يفتح RTSP). يعمل بمكتبة بايثون القياسية فقط + برنامج ffmpeg.
#
#   python3 mirsad_bridge.py cameras.json
#
# ثم افتح mirsad/haris من نفس الكمبيوتر واضغط «📡 كاميرا هكفيجن». الصفحة تتصل بـ http://127.0.0.1:8765
# (المتصفحات تسمح لصفحة https بالاتصال بـ localhost). الواجهة هي جدار الكاميرات (/cameras): كل كاميرا ببلاطة بداخلها مِرصاد (#cam-<id>) بعنوانها الخاص
#
# الأمان: الجسر يستمع على 127.0.0.1 فقط افتراضياً، وكلمات السر تبقى في cameras.json على هذا الكمبيوتر — لا تُرسَل ولا تُرفع أبداً.
import json, os, sys, time, threading, subprocess, shutil, urllib.parse, urllib.request, socket, uuid, re, webbrowser, collections, hashlib, select
import xml.etree.ElementTree as ET
import ipaddress


class LocalNoProxy(urllib.request.ProxyHandler):
    """(مراجعة 2026-12-08) بروكسي الويندوز (برامج VPN وقت قطع النت) كان يمر عليه حتى 127.0.0.1 وعنوان المسجّل 192.168…: الذكاء المحلي يبين
    «طافي» دائماً، ومعالج الإعداد والصور المصغّرة تفشل. العناوين المحلية والشبكة الداخلية تروح مباشرة؛ الإنترنت يبقى يمر بالبروكسي."""
    def proxy_open(self, req, proxy, type):
        h = (req.host or '').rsplit(':', 1)[0].strip('[]').lower() if not (req.host or '').startswith('[') else (req.host or '')[1:].split(']')[0]
        if h == 'localhost' or h.endswith('.localhost'): return None
        try:
            a = ipaddress.ip_address(h)
            if a.is_private or a.is_loopback or a.is_link_local: return None
        except ValueError: pass
        return super().proxy_open(req, proxy, type)
urllib.request.install_opener(urllib.request.build_opener(LocalNoProxy()))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: from winjob import own   # البرامج اللي يشغّلها مِرصاد تنسد وياه على ويندوز (فحص بناء exe يتأكد إنه موجود)
except ImportError: own = lambda p: p
try: import mirsad_count   # عدّاد الكراتين (ملف بجانب الجسر؛ داخل Mirsad.exe مع البرنامج)
except Exception: mirsad_count = None
try: import mirsad_scale   # ميزان العلّاگات (ESP32 + خلية وزن)
except Exception: mirsad_scale = None

# ملف exe واحد (PyInstaller): ffmpeg وصفحة مِرصاد داخل الحزمة
BUNDLE = getattr(sys, '_MEIPASS', None)
FFMPEG = os.path.join(BUNDLE, 'ffmpeg.exe') if BUNDLE and os.path.exists(os.path.join(BUNDLE, 'ffmpeg.exe')) else 'ffmpeg'


# ----- اكتشاف أجهزة هكفيجن بالشبكة (بروتوكول SADP الرسمي: بث متعدد على 239.255.255.250:37020) -----
def discover(timeout=3.0, port=37020, group='239.255.255.250'):
    probe = ('<?xml version="1.0" encoding="utf-8"?><Probe><Uuid>%s</Uuid><Types>inquiry</Types></Probe>' % str(uuid.uuid4()).upper()).encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    try: s.bind(('', 0))
    except OSError: pass
    s.settimeout(0.4); found = {}
    end = time.time() + timeout
    for _ in range(2):
        try: s.sendto(probe, (group, port))
        except OSError: pass
    while time.time() < end:
        try: data, addr = s.recvfrom(65535)
        except socket.timeout: continue
        except OSError: break
        try: x = ET.fromstring(data.decode('utf-8', 'replace').strip())
        except ET.ParseError: continue
        g = lambda tag: (x.findtext('.//' + tag) or '').strip()
        ip = g('IPv4Address') or addr[0]
        if not ip or ip in found: continue
        found[ip] = {'other_net': not same_net(ip), 'ip': ip, 'model': g('DeviceType') or g('DeviceDescription'), 'sn': g('DeviceSN'), 'http': int(g('HttpPort') or 80),
                     'channels': int(g('DigitalChannelNum') or 0) + int(g('AnalogChannelNum') or 0) or None, 'active': g('Activated') != 'false'}
    s.close(); return list(found.values())


# ----- خطة ب: إذا فشل SADP (شبكة مختلفة أو البث المتعدد ممنوع) نفحص الشبكة المحلية بحثاً عن أجهزة ترد على ISAPI -----
def local_prefixes():
    out = set()
    try:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.connect(('10.255.255.255', 1)); out.add(u.getsockname()[0].rsplit('.', 1)[0]); u.close()
    except OSError: pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith('127.'): out.add(ip.rsplit('.', 1)[0])
    except OSError: pass
    return sorted(out)


def probe_isapi(ip, port=80, timeout=0.6):
    """جهاز هكفيجن يرد على /ISAPI/System/deviceInfo بطلب مصادقة (401) أو بمعلوماته."""
    try:
        c = socket.create_connection((ip, port), timeout=timeout); c.close()
    except OSError: return None
    try:
        urllib.request.urlopen('http://%s:%d/ISAPI/System/deviceInfo' % (ip, port), timeout=1.5); return {'ip': ip, 'http': port, 'model': 'جهاز ISAPI'}
    except urllib.error.HTTPError as e:
        return {'ip': ip, 'http': port, 'model': 'جهاز هكفيجن (يطلب كلمة السر)'} if e.code == 401 else None
    except Exception: return None


def scan_subnet(prefixes=None, port=80, workers=64):
    ips = ['%s.%d' % (p, i) for p in (prefixes or local_prefixes()) for i in range(1, 255)]
    found, lock, it = [], threading.Lock(), iter(ips)
    def work():
        for ip in it:
            r = probe_isapi(ip, port)
            if r:
                with lock: found.append(r)
    ts = [threading.Thread(target=work, daemon=True) for _ in range(workers)]
    [t.start() for t in ts]; [t.join() for t in ts]
    return sorted(found, key=lambda d: [int(x) for x in d['ip'].split('.')])


# ----- ISAPI (هكفيجن): قائمة القنوات وصورة من كل كاميرا، بمصادقة Digest -----
def isapi(host, user, pw, path, http=80, timeout=6):
    url = 'http://%s:%d%s' % (host, http, path)
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm(); pm.add_password(None, url, user, pw)
    op = urllib.request.build_opener(LocalNoProxy(), urllib.request.HTTPDigestAuthHandler(pm), urllib.request.HTTPBasicAuthHandler(pm))
    with op.open(url, timeout=timeout) as r: return r.read()


def strip_ns(xml):
    return re.sub(r'\sxmlns(:\w+)?="[^"]+"', '', xml.decode('utf-8', 'replace'), count=0)


def list_channels(host, user, pw, http=80):
    """قنوات الـ NVR (الكاميرات الرقمية الموصولة به)، أو الكاميرا نفسها إن كان الجهاز كاميرا."""
    out = []
    try:
        x = ET.fromstring(strip_ns(isapi(host, user, pw, '/ISAPI/ContentMgmt/InputProxy/channels', http)))
        for c in x.findall('.//InputProxyChannel'):
            cid = c.findtext('id'); nm = (c.findtext('name') or '').strip()
            if cid and cid.isdigit(): out.append({'channel': int(cid), 'name': nm or 'كاميرا %s' % cid})
    except urllib.error.HTTPError as e:
        if e.code == 401: raise
    except (urllib.error.URLError, OSError): raise   # ما وصلنا للجهاز أصلاً (عنوان غلط أو شبكة ثانية)
    except Exception: pass
    if not out:   # كاميرا مباشرة أو NVR تناظري
        try:
            x = ET.fromstring(strip_ns(isapi(host, user, pw, '/ISAPI/System/Video/inputs/channels', http)))
            for c in x.findall('.//VideoInputChannel'):
                cid = c.findtext('id')
                if cid and cid.isdigit(): out.append({'channel': int(cid), 'name': (c.findtext('name') or '').strip() or 'كاميرا %s' % cid})
        except urllib.error.HTTPError as e:
            if e.code == 401: raise
        except Exception: pass
    return out


def snapshot(host, user, pw, ch, http=80):
    return isapi(host, user, pw, '/ISAPI/Streaming/channels/%d01/picture' % int(ch), http, timeout=8)

from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

SOI, EOI = b'\xff\xd8', b'\xff\xd9'
# «ذكاء الصفحة» المبني مع البرنامج (bridge/get_ai.py ينزّله ويفحص بصمته): نفس القائمة في ai_ref.json
MP_FILES = ('vision_bundle.mjs', 'wasm/vision_wasm_internal.js', 'wasm/vision_wasm_internal.wasm', 'wasm/vision_wasm_nosimd_internal.js', 'wasm/vision_wasm_nosimd_internal.wasm',
            'models/object_detector/efficientdet_lite0/float16/1/efficientdet_lite0.tflite', 'models/object_detector/efficientdet_lite2/float16/1/efficientdet_lite2.tflite',
            'models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task', 'models/image_embedder/mobilenet_v3_small/float32/1/mobilenet_v3_small.tflite',
            'models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task')
def mp_dir():
    for d in ([os.path.join(BUNDLE, 'mp')] if BUNDLE else []) + [os.path.join(HERE, 'mp'), os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mp')]:
        if os.path.isdir(d): return d
    return None



# ----- عدة أجهزة تسجيل بعناوين مختلفة: كل جهاز محفوظ بعنوانه وحسابه، وكل كاميرا تعرف جهازها -----
def nvr_key(host, http=80): return host if int(http or 80) == 80 else '%s:%d' % (host, int(http))
def migrate(cfg):
    """إعدادات قديمة (جهاز واحد): ننقلها لقائمة الأجهزة بدون ما تتغيّر أسماء الكاميرات أو عارضاتها."""
    n = cfg.get('nvr') or {}; N = cfg.setdefault('nvrs', {})
    if n.get('host'):
        k = nvr_key(n['host'], n.get('http_port', 80)); N.setdefault(k, n)
        for c in cfg.get('cameras', []):
            if c.get('channel') and not c.get('rtsp') and not c.get('file') and not c.get('nvr'): c['nvr'] = k
    return cfg
def cam_id(cfg, key, ch):
    """الجهاز الأول يبقى c<قناة> (مثل قبل). الأجهزة الثانية: n<آخر رقمين من العنوان>-<قناة>، حتى قناة 1 بجهازين ما تتصادم."""
    owner = {c['id']: c.get('nvr') for c in cfg.get('cameras', [])}
    first = next((c.get('nvr') for c in cfg.get('cameras', []) if c.get('nvr')), key)
    if key == first and owner.get('c%d' % ch) in (None, key): return 'c%d' % ch
    host, _, port = key.partition(':'); o = host.split('.')
    return 'n%s-%s%s-%d' % (o[-2] if len(o) > 1 else '0', o[-1], ('p' + port) if port else '', ch)
def local_ips():
    out = set()
    try:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.connect(('10.255.255.255', 1)); out.add(u.getsockname()[0]); u.close()
    except OSError: pass
    try: out.update(ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith('127.'))
    except OSError: pass
    return out
def same_net(ip):
    """هل الحاسبة عندها عنوان بنفس شبكة الجهاز (/24)؟ إذا لا، نقترح نضيف عنوان ثاني لنفس كارت الشبكة (بدون كيبل)."""
    if ip.startswith('127.') or ip == 'localhost': return True
    return any(l.rsplit('.', 1)[0] == ip.rsplit('.', 1)[0] for l in local_ips())


def rtsp_url(cfg, cam, stream=None):
    """رابط البث: إما مكتوب كاملاً في الكاميرا، أو يُبنى من بيانات الـ NVR ورقم القناة (101 رئيسي / 102 خفيف)."""
    if cam.get('rtsp'):
        return cam['rtsp']
    n = (cfg.get('nvrs') or {}).get(cam.get('nvr') or '') or cfg.get('nvr') or {}
    user, pw = urllib.parse.quote(n.get('user', ''), safe=''), urllib.parse.quote(n.get('password', ''), safe='')
    if stream is None: stream = 1  # 1 = البث الرئيسي (نفس صورة قسم المتابعة). البث الخفيف (2) ما ينستخدم
    return 'rtsp://%s:%s@%s:%d/Streaming/Channels/%d%02d' % (user, pw, n['host'], int(n.get('rtsp_port', 554)), int(cam['channel']), int(stream))


def safe(url):
    """الرابط بدون كلمة السر، للسجلات وواجهة الحالة."""
    try:
        p = urllib.parse.urlsplit(url)
        if p.password:
            return url.replace(':' + p.password + '@', ':***@')
    except Exception:
        pass
    return url


def hint(err):
    """ترجمة أخطاء ffmpeg الشائعة إلى جملة يفهمها المستخدم."""
    e = (err or '').lower()
    if not e: return ''
    if '401' in e or 'unauthorized' in e: return 'المستخدم أو كلمة السر غلط'
    if '404' in e or 'not found' in e: return 'رقم القناة غلط أو الكاميرا غير موجودة'
    if 'refused' in e or 'timed out' in e or 'timeout' in e or 'no route' in e or 'unreachable' in e: return 'ما وصلت لجهاز التسجيل: تأكد من العنوان وإن الكمبيوتر على نفس الشبكة'
    if 'ffmpeg' in e: return 'برنامج ffmpeg غير مثبّت'
    return 'انقطع البث، يعيد المحاولة'


# بث الجدار والمحرك: دائماً من البث الرئيسي للكاميرا (الخيار الخفيف انلغى بطلب المستخدم). وحصة كل كاميرا حسب عدد الكاميرات المشغّلة
# (طلب المستخدم: «إذا الحاسبة ما تتحمل أشغّل كاميرا أو كاميرتين حتى أحصل أعلى دقة وسلاسة ورصد»): كاميرا أو ثنتين = عرض 1920 وكل صور الكاميرا
# (fps=0) والمحرك يحلل على 1280؛ 3 إلى 4 = 1920 و20 صورة/ث؛ أكثر = 1280 و15 صورة/ث والتحليل على 960
def wall_ids(cfg):
    """الكاميرات اللي اختارها المستخدم للجدار (مفتاح wall). إعداد قديم بلا اختيار: القليلة (حتى 4) كلها، والكثيرة ولا وحدة لحد ما يختار."""
    ids = [c['id'] for c in cfg.get('cameras', [])]; w = cfg.get('wall')
    if isinstance(w, list): return [i for i in ids if i in w]
    return ids if len(ids) <= 4 else []
def tile_profile(n): return {'fps': 0, 'width': 1920} if n <= 2 else {'fps': 20, 'width': 1920} if n <= 4 else {'fps': 15, 'width': 1280}
PROG_LINE = re.compile(rb'^[a-z_0-9]+=')
HW_LINE = re.compile(rb'AVHWDeviceContext|Device creation failed|hwaccel|Failed setup for format')
STALL = 30   # ثوانٍ بلا أي صورة من ffmpeg وهو حيّ = بث متجمّد، يُعاد تشغيله
# كل كاميرا لها عنوان خاص بالمتصفح (k….localhost = نفس الحاسبة). (شكوى ميدانية 2026-12: «الكاميرات تفصل وتطفي وتتبدل بيناتها»)
# السبب مثبت بالتجربة: المتصفح يفتح 6 اتصالات بس لنفس العنوان، فمن 9 بثّات تشتغل 6 والباقي ينطفي. بعنوان لكل كاميرا تشتغل كلها،
# وكل كاميرا تاخذ عملية (نواة) خاصة بيها بالمتصفح
def cam_host(cid): return 'k%s.localhost' % hashlib.md5(cid.encode('utf-8')).hexdigest()[:10]


def jpegs(stream):
    """صور JPEG كاملة من مخرج ffmpeg. المخزن bytearray ينمدّ بمكانه: القديم (bytes += chunk) كان ينسخ الصورة كلها مع كل قطعة توصل،
    وأنبوب ويندوز ينطي قطع صغيرة (4 كيلو)، فصورة التكبير (3 ميغا) كانت تاخذ 99 ملي ثانية للصورة والقفل العام ماخوذ: كل الكاميرات تتأخر،
    ffmpeg ينحبس، وجهاز التسجيل يرمي بيانات (صورة مكسورة وفصلات). مقيوس: 99 → 5 ملي ثانية."""
    buf, pos = bytearray(), 0
    while True:
        chunk = stream.read1(1 << 20)   # ما هو متاح الآن (read كان ينتظر الحجم كاملاً: تأخير حتى صورة كاملة)
        if not chunk: return
        buf += chunk
        while True:
            a = buf.find(SOI)
            if a < 0: del buf[:-1]; pos = 0; break
            if a: del buf[:a]; pos = max(0, pos - a)
            b = buf.find(EOI, max(2, pos))
            if b < 0: pos = max(2, len(buf) - 1); break
            jpg = bytes(buf[:b + 2]); del buf[:b + 2]; pos = 0
            yield jpg
        if len(buf) > 16_000_000: buf.clear(); pos = 0


class Full:
    """بث «الحجم الكامل» لكاميرا وحدة لما تتكبّر بالجدار: صورة الكاميرا مثل ما هي (بلا تصغير وبكل صورها).
    يشتغل عند الطلب بس وينطفي بعد ما ينغلق التكبير، حتى ما تتحمّل الحاسبة ترميز 16 صورة كبيرة محد يشوفها"""
    def __init__(self, cam):
        self.cam, self.cv, self.lock = cam, threading.Condition(), threading.Lock()
        self.frame, self.n, self.users, self.proc, self.t0 = None, 0, 0, None, 0.0

    def running(self): return bool(self.proc and self.proc.poll() is None)

    def open(self):
        with self.lock: self.users += 1
        self.ensure()

    def ensure(self):
        with self.lock:
            if self.users > 0 and not self.running() and time.time() - self.t0 > 4 and self.cam.alive:
                self.t0 = time.time()
                try:
                    p = self.proc = own(subprocess.Popen(self.cam.cmd(full=True), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL))
                    threading.Thread(target=self.pump, args=(p,), daemon=True).start()
                except Exception: pass

    def pump(self, p):
        try:
            for jpg in jpegs(p.stdout):
                with self.cv:
                    self.frame, self.n = jpg, self.n + 1
                    self.cv.notify_all()
        except Exception: pass
        try: p.kill()
        except Exception: pass

    def close(self):
        with self.lock: self.users -= 1
        threading.Timer(8, self.reap).start()

    def reap(self, force=False):
        with self.lock:
            if (force or self.users <= 0) and self.proc:
                try: self.proc.kill()
                except Exception: pass
                self.proc = None


class Cam:
    def __init__(self, cfg, cam, delay=0.0):
        self.id, self.name, self.delay = cam['id'], cam.get('name', cam['id']), delay
        self.cfg, self.cam, self.is_file = cfg, cam, bool(cam.get('file'))
        # جودة وحدة فقط: البث الرئيسي للكاميرا (نفس صورة قسم المتابعة). مفاتيح الإصدارات القديمة (quality, stream, fps, width) ما تنقرا لكاميرات
        # جهاز التسجيل حتى ما يبقى أحد على الخفيف بالغلط. بلاطة الجدار والمحرك: عرض حتى 1280 و15 صورة/ث؛ والتكبير: حجم الكاميرا الكامل (Full)
        if self.is_file: self.fps, self.width = int(cam.get('fps', cfg.get('fps', 6))), int(cam.get('width', cfg.get('width', 1280)))
        else: d = tile_profile(len(wall_ids(cfg))); self.fps, self.width = int(cfg.get('tile_fps', d['fps'])), int(cfg.get('tile_width', d['width']))
        self.src = cam.get('file') or rtsp_url(cfg, cam, 1)
        self.prog, self.slow = collections.deque(maxlen=12), False
        self.frame, self.t, self.n, self.err, self.restarts = None, 0.0, 0, '', 0
        self.cv = threading.Condition()
        self.want = threading.Event()   # ملف اختبار: يبدأ من أوله عند أول اتصال (حتى تطابق التجربة ما صُوّر)
        if not self.is_file: self.want.set()
        self.light = False   # العرض من go2rtc (البث الأصلي بلا إعادة ترميز): بث التحليل يكفيه 8 صور/ث بنفس الحجم
        self.alive, self.proc, self.full = True, None, Full(self)
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self.alive = False; self.want.set()
        with self.cv: self.cv.notify_all()   # الاتصالات المفتوحة تنتقل فوراً للكاميرا الجديدة
        try: self.proc and self.proc.kill()
        except Exception: pass
        self.full.reap(True)

    def cmd(self, full=False):
        hw = str(self.cfg.get('hwaccel', 'auto'))
        # فكّ الترميز بكرت الشاشة إن وُجد (وإلا بالمعالج تلقائياً)، وبلا تكبير فوق حجم الكاميرا. (‎-fflags nobuffer جُرّب وأوقف الصور كلياً على ملف: لا يُضاف)
        # وسطور تقدّم كل ثانيتين على stderr (out_time_us) نعرف منها هل ffmpeg يلحّگ على الوقت الحقيقي (تحذير بالجدار فقط، بلا تبديل جودة)
        inp = (['-re', '-stream_loop', '-1', '-i', self.src] if self.is_file
               else [*(['-hwaccel', hw] if hw != 'none' else []), '-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', self.src])
        if full: out = ['-fps_mode', 'passthrough', '-q:v', '2']   # كل صورة من الكاميرا مرة وحدة، بحجمها الأصلي
        elif self.is_file: out = ['-vf', 'fps=%d,scale=%d:-2' % (self.fps, self.width), '-q:v', '3']
        elif self.light: out = ['-vf', "fps=8,scale='min(%d,iw)':-2" % self.width, '-q:v', '3']
        elif self.fps <= 0: out = ['-vf', "scale='min(%d,iw)':-2" % self.width, '-fps_mode', 'passthrough', '-q:v', '2']   # كاميرات قليلة: كل صور الكاميرا بسلاستها الأصلية
        else: out = ['-vf', "fps=%d,scale='min(%d,iw)':-2" % (self.fps, self.width), '-q:v', '3']
        return [FFMPEG, '-nostdin', '-loglevel', 'error', *([] if full or self.is_file else ['-progress', 'pipe:2', '-stats_period', '2']), *inp, '-an',
                *out, '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']

    def drain(self, p, tail):
        # ffmpeg يكتب أخطاء فكّ الترميز على stderr طوال أيام؛ إذا لم تُقرأ أولاً بأول يمتلئ الأنبوب (64KB) فيتجمّد ffmpeg والبث للأبد
        try:
            for line in iter(p.stderr.readline, b''):
                if line.startswith(b'out_time_us='):
                    v = line[12:].strip()
                    if v.isdigit(): self.prog.append((time.time(), int(v)))
                    continue
                if PROG_LINE.match(line) or HW_LINE.search(line): continue   # سطور التقدّم ومحاولات كرت الشاشة ليست أخطاء بث
                tail.append(line[:300])
        except Exception: pass

    def guard(self, p, t0):
        # ffmpeg حيّ لكن بلا صور (بث متجمّد): نقتله ليُعاد تشغيله تلقائياً
        slow = 0
        while self.alive and p.poll() is None:
            time.sleep(2)
            if time.time() - max(self.t, t0) > STALL:
                self.stalled = True
                try: p.kill()
                except Exception: pass
                return
            # وقت الفيديو الخارج يمشي أبطأ من الساعة (أقل من 80% على مدى ~20 ث، 3 فحوص متتالية) = الحاسبة/الشبكة ما تلحّگ: تحذير فقط، البث يبقى مثل ما هو
            if len(self.prog) >= 10:
                (ta, va), (tb, vb) = self.prog[0], self.prog[-1]
                slow = slow + 1 if (tb - ta >= 15 and 0 <= vb - va < 0.8e6 * (tb - ta)) else 0
                self.slow = slow >= 3

    def run(self):
        while self.alive:
            self.want.wait()
            if self.delay: time.sleep(self.delay); self.delay = 0   # الكاميرات تتصل بجهاز التسجيل وحدة ورا وحدة، مو كلها بنفس اللحظة
            if not self.alive: return
            try:
                t_run, n_run, self.stalled = time.time(), self.n, False
                p = self.proc = own(subprocess.Popen(self.cmd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE))
                if not self.alive: p.kill()   # stop() وصل أثناء إنشاء العملية: لا نترك ffmpeg يتيماً
                tail = collections.deque(maxlen=30); self.prog.clear(); self.slow = False
                threading.Thread(target=self.drain, args=(p, tail), daemon=True).start()
                threading.Thread(target=self.guard, args=(p, time.time()), daemon=True).start()
                for jpg in jpegs(p.stdout):
                    with self.cv:
                        self.frame, self.t, self.n, self.err = jpg, time.time(), self.n + 1, ''
                        self.cv.notify_all()
                try: p.wait(timeout=5)
                except Exception: p.kill()
                time.sleep(0.2)   # مهلة قصيرة ليكمل خيط القراءة آخر سطور الخطأ
                err = b''.join(tail).decode('utf-8', 'replace').strip().splitlines()
                self.err = (err[-1] if err else 'انقطع البث') [:200]
            except FileNotFoundError:
                self.err = 'ffmpeg غير مثبّت على هذا الكمبيوتر'
            except Exception as e:
                self.err = str(e)[:200]
            if not self.alive: return
            self.restarts += 1
            try: cam_log('[%s] فصلت بعد %d ث و%d صورة — %s — %s' % (self.id, time.time() - t_run, self.n - n_run, 'تجمّد البث %d ث بلا صورة' % STALL if getattr(self, 'stalled', False) else 'ffmpeg طلع', safe(self.err)))
            except Exception: pass
            print('[%s] %s — إعادة المحاولة بعد 5 ث' % (self.id, safe(self.err)), flush=True)
            time.sleep(5)

    def status(self):
        a = ALERT.get(self.id); a = {'st': a['st'], 'inc': a['inc'], 'pend': a['pend'], 'nag': a.get('nag', 0)} if a and time.time() - a['t'] < 240 else {'st': 'off', 'inc': 0, 'pend': 0, 'nag': 0}
        with WATCH_LOCK: w = WATCH.get(self.id)
        return {'alert': a, 'id': self.id, 'name': self.name, 'host': cam_host(self.id), 'fps': self.fps, 'width': self.width, 'quality': 'high', 'slow': self.slow, 'frames': self.n,
                'hb': round(time.time() - w) if w else None, 'full': self.full.running(),
                'age': round(time.time() - self.t, 1) if self.t else None, 'ok': bool(self.t and time.time() - self.t < 5), 'waiting': not self.want.is_set(),
                'error': safe(self.err), 'hint': hint(self.err), 'restarts': self.restarts, 'source': 'file' if self.is_file else safe(self.src),
                'view': 'g2r' if G2R['ok'] and time.time() - G2R['live'].get(self.id, 0) < 20 else 'mjpeg', 'light': self.light}


THUMB, THUMB_SEM = {}, threading.Semaphore(3)
def thumb(cfg, cam):
    """صورة مصغّرة لشاشة الاختيار: من البث إذا الكاميرا شغّالة، وإلا لقطة من جهاز التسجيل، وإلا صورة وحدة من البث الخفيف."""
    cid = cam['id']; c = CAMS.get(cid)
    if c and c.frame and time.time() - c.t < 5: return c.frame
    t = THUMB.get(cid)
    if t and time.time() - t[0] < 120: return t[1]
    jpg = None
    with THUMB_SEM:
        if not cam.get('file') and not cam.get('rtsp'):
            n = (cfg.get('nvrs') or {}).get(cam.get('nvr') or '') or cfg.get('nvr') or {}
            try: jpg = snapshot(n['host'], n['user'], n['password'], int(cam['channel']), int(n.get('http_port', 80)))
            except Exception: jpg = None
        if not jpg or jpg[:2] != SOI:
            try:
                inp = ['-i', cam['file']] if cam.get('file') else ['-rtsp_transport', 'tcp', '-timeout', '8000000', '-i', rtsp_url(cfg, cam, 2)]
                r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', *inp, '-an', '-frames:v', '1', '-vf', "scale='min(640,iw)':-2", '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], capture_output=True, timeout=12)
                jpg = r.stdout if r.stdout[:2] == SOI else None
            except Exception: jpg = None
    if jpg: THUMB[cid] = (time.time(), jpg)
    return jpg


CAMS = {}
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(HERE, 'cameras.json')
def json_read(path, default=None):
    """(مراجعة 2026-12-08) ملف تلف (الحاسبة انطفت وهو ينكتب) ما يوگف البرنامج: نقرا النسخة الاحتياطية «‎.bak»."""
    for f in (path, path + '.bak'):
        try:
            for k in range(6):   # ويندوز: لحظة الاستبدال (os.replace) أو برنامج حماية ماسك الملف = PermissionError مؤقت، مو تلف
                try:
                    with open(f, encoding='utf-8-sig') as h: return json.load(h)
                except PermissionError:
                    if k == 5: raise
                    time.sleep(0.05 * (k + 1))
        except FileNotFoundError: continue
        except Exception:
            try: cam_log('[حفظ] الملف %s تالف، استعملنا النسخة الاحتياطية' % os.path.basename(f)) if f == path else None
            except Exception: pass
    return default
def json_write(path, obj, indent=None, bak=True):
    """كتابة آمنة: ملف مؤقت + fsync ثم استبدال، والنسخة السليمة السابقة تبقى «‎.bak». يرمي استثناء إذا فشل (حتى نعيد المحاولة)."""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as h:
        h.write(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=indent)); h.flush(); os.fsync(h.fileno())
    if bak:
        try:
            with open(path, encoding='utf-8-sig') as h: json.load(h)
            shutil.copyfile(path, path + '.bak')
        except Exception: pass
    for i in range(5):   # ويندوز: برنامج حماية أو قراءة ثانية ماسكة الملف لحظة
        try: os.replace(tmp, path); return
        except PermissionError:
            if i == 4: raise
            time.sleep(0.2 * (i + 1))
def cfg_read(): return json_read(CFG_PATH, {})
def cfg_write(cfg): json_write(CFG_PATH, cfg, 2)


def load_cams(cfg):
    migrate(cfg)
    on = wall_ids(cfg)   # تشتغل الكاميرات المختارة للجدار فقط: غير المختارة ما تسحب بث ولا تاخذ من الحاسبة شي
    old = list(CAMS.values()); new = {cam['id']: Cam(cfg, cam, 0.3 * on.index(cam['id'])) for cam in cfg.get('cameras', []) if cam['id'] in on}
    THUMB.clear()
    CAMS.clear(); CAMS.update(new)
    for c in old: c.stop()   # بعد تسجيل الجديدة: الاتصالات المفتوحة (تبويبات الكاميرات) تلقاها فوراً وتكمل عليها


SETUP_CSS = r'''<style>
:root{--bg:#050d1f;--panel:#0b1a36;--panel2:#10244a;--line:#1d3563;--ink:#eaf2ff;--mut:#8fa6c8;--cyan:#35c8ff;--good:#45d39a;--bad:#ff7a7a;--gold:#d9b46a}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:radial-gradient(120% 600px at 50% 0%,#12336e 0%,#081733 60%,var(--bg) 100%) no-repeat,var(--bg);color:var(--ink);font:15px/1.7 "Segoe UI",Tahoma,sans-serif}
main{max-width:980px;margin:auto;padding:28px 18px 120px;display:flex;flex-direction:column;gap:18px}
.hd{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.logo{width:220px;height:auto;direction:ltr}
.hd .t{font-size:13px;color:var(--mut)}.hd .t b{display:block;font-size:20px;color:var(--ink)}
.steps{display:flex;gap:8px}.stp{flex:1;display:flex;align-items:center;gap:10px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 12px;color:var(--mut);font-size:14px}
.stp i{flex:none;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-style:normal;font-weight:700;background:var(--panel2);color:var(--mut)}
.stp.on{border-color:var(--cyan);color:var(--ink)}.stp.on i{background:var(--cyan);color:#06142e}.stp.ok i{background:var(--good);color:#06142e}
.card{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:18px;display:flex;flex-direction:column;gap:12px}
h2{margin:0;font-size:17px}.sub{margin:-6px 0 0;color:var(--mut);font-size:13px}
.row{display:flex;gap:10px;flex-wrap:wrap}.row>*{flex:1;min-width:200px}
label{display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--mut)}input{font:inherit;padding:11px 12px;border-radius:10px;border:1px solid var(--line);background:#081633;color:#fff;outline:none}input:focus{border-color:var(--cyan)}
button{font:inherit;padding:11px 16px;border-radius:11px;border:0;background:var(--cyan);color:#06142e;font-weight:700;cursor:pointer}button:hover{filter:brightness(1.08)}
.b2{background:var(--panel2);color:var(--ink);border:1px solid var(--line);font-weight:600}
.dev{display:flex;align-items:center;justify-content:space-between;gap:10px;text-align:right;width:100%}.dev small{color:var(--mut);font-weight:400}
.msg{border-radius:10px;padding:9px 12px;background:#0f3a2a;font-size:14px}.err{background:#4a1820}.small{font-size:13px;color:var(--mut)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}
.cam{position:relative;border-radius:14px;overflow:clip;border:2px solid var(--line);background:#000;cursor:pointer;display:block;transition:border-color .15s}
.cam.on{border-color:var(--cyan);box-shadow:0 0 0 3px #35c8ff33}.cam img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:#0a1530}
.cam .ov{position:absolute;inset:auto 0 0 0;padding:8px;background:linear-gradient(0deg,#000c,#0000);display:flex;flex-direction:column;gap:4px}
.cam .chip{position:absolute;top:8px;right:8px;background:#000a;color:#fff;font-size:12px;border-radius:99px;padding:1px 9px}
.cam .tick{position:absolute;top:8px;left:8px;width:26px;height:26px;border-radius:50%;border:2px solid #fff;background:#0006;display:grid;place-items:center;font-weight:700;color:#06142e}
.cam.on .tick{background:var(--cyan);border-color:var(--cyan)}.cam.on .tick::after{content:"✓"}
.cam input[type=checkbox]{position:absolute;opacity:0;pointer-events:none}.cam input[type=text]{padding:5px 8px;background:#0009;border-color:#ffffff33;font-size:14px}
.bar{position:fixed;inset:auto 0 0 0;background:#06122bee;border-top:1px solid var(--line);backdrop-filter:blur(6px)}.bar div{max-width:980px;margin:auto;padding:12px 18px;display:flex;align-items:center;justify-content:space-between;gap:12px}
a{color:var(--cyan)}
</style>'''
SETUP_LOGO = r'''<svg class="logo" viewBox="0 0 520 170" aria-label="مِرصاد"><path d="M28 26 L196 18 Q206 18 206 28 L192 146 Q191 154 182 154 L38 150 Q28 150 27 140 L18 36 Q17 27 28 26 Z" fill="none" stroke="#eaf2ff" stroke-width="10" stroke-linejoin="round"/><g fill="#b9d3f5"><rect x="46" y="46" width="38" height="30" rx="6"/><rect x="94" y="45" width="38" height="30" rx="6"/><rect x="142" y="44" width="38" height="30" rx="6"/><rect x="48" y="100" width="38" height="30" rx="6"/><rect x="96" y="100" width="38" height="30" rx="6"/><rect x="144" y="100" width="36" height="30" rx="6"/></g><rect x="10" y="84" width="208" height="8" rx="4" fill="#8be3ff"/><line x1="240" y1="26" x2="240" y2="146" stroke="#eaf2ff" stroke-opacity=".5" stroke-width="2"/><text x="262" y="84" font-family="Segoe UI,Tahoma,sans-serif" font-weight="700" font-size="58" fill="#eaf2ff" letter-spacing="2">MIRSAD</text><text x="262" y="146" font-family="Segoe UI,Tahoma,sans-serif" font-weight="700" font-size="50" fill="#eaf2ff">مِرصاد</text></svg>'''


def setup_page(msg=''):
    cfg = {}
    try: cfg = cfg_read()
    except Exception: pass
    n = cfg.get('nvr') or {}
    esc = lambda v: str(v).replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
    migrate(cfg); ck = nvr_key(n.get('host', ''), n.get('http_port', 80)) if n.get('host') else ''
    saved = json.dumps([{'channel': c.get('channel'), 'name': c.get('name')} for c in cfg.get('cameras', []) if c.get('channel') and c.get('nvr') == ck], ensure_ascii=False)
    nv = cfg.get('nvrs') or {}
    nvrs = '<br>'.join('📼 <span dir="ltr">%s</span> · %d كاميرا' % (esc(k), sum(1 for c in cfg.get('cameras', []) if c.get('nvr') == k)) for k in nv)
    html = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>مِرصاد · ربط الكاميرات</title>
<style>
:root{--bg:#050d1f;--panel:#0b1a36;--panel2:#10244a;--line:#1d3563;--ink:#eaf2ff;--mut:#8fa6c8;--cyan:#35c8ff;--good:#45d39a;--bad:#ff7a7a;--gold:#d9b46a}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:radial-gradient(120% 600px at 50% 0%,#12336e 0%,#081733 60%,var(--bg) 100%) no-repeat,var(--bg);color:var(--ink);font:15px/1.7 "Segoe UI",Tahoma,sans-serif}
main{max-width:980px;margin:auto;padding:28px 18px 120px;display:flex;flex-direction:column;gap:18px}
.hd{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.logo{width:220px;height:auto;direction:ltr}
.hd .t{font-size:13px;color:var(--mut)}.hd .t b{display:block;font-size:20px;color:var(--ink)}
.steps{display:flex;gap:8px}.stp{flex:1;display:flex;align-items:center;gap:10px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 12px;color:var(--mut);font-size:14px}
.stp i{flex:none;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-style:normal;font-weight:700;background:var(--panel2);color:var(--mut)}
.stp.on{border-color:var(--cyan);color:var(--ink)}.stp.on i{background:var(--cyan);color:#06142e}.stp.ok i{background:var(--good);color:#06142e}
.card{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:18px;display:flex;flex-direction:column;gap:12px}
h2{margin:0;font-size:17px}.sub{margin:-6px 0 0;color:var(--mut);font-size:13px}
.row{display:flex;gap:10px;flex-wrap:wrap}.row>*{flex:1;min-width:200px}
label{display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--mut)}input{font:inherit;padding:11px 12px;border-radius:10px;border:1px solid var(--line);background:#081633;color:#fff;outline:none}input:focus{border-color:var(--cyan)}
button{font:inherit;padding:11px 16px;border-radius:11px;border:0;background:var(--cyan);color:#06142e;font-weight:700;cursor:pointer}button:hover{filter:brightness(1.08)}
.b2{background:var(--panel2);color:var(--ink);border:1px solid var(--line);font-weight:600}
.dev{display:flex;align-items:center;justify-content:space-between;gap:10px;text-align:right;width:100%}.dev small{color:var(--mut);font-weight:400}
.msg{border-radius:10px;padding:9px 12px;background:#0f3a2a;font-size:14px}.err{background:#4a1820}.small{font-size:13px;color:var(--mut)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}
.cam{position:relative;border-radius:14px;overflow:clip;border:2px solid var(--line);background:#000;cursor:pointer;display:block;transition:border-color .15s}
.cam.on{border-color:var(--cyan);box-shadow:0 0 0 3px #35c8ff33}.cam img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:#0a1530}
.cam .ov{position:absolute;inset:auto 0 0 0;padding:8px;background:linear-gradient(0deg,#000c,#0000);display:flex;flex-direction:column;gap:4px}
.cam .chip{position:absolute;top:8px;right:8px;background:#000a;color:#fff;font-size:12px;border-radius:99px;padding:1px 9px}
.cam .tick{position:absolute;top:8px;left:8px;width:26px;height:26px;border-radius:50%;border:2px solid #fff;background:#0006;display:grid;place-items:center;font-weight:700;color:#06142e}
.cam.on .tick{background:var(--cyan);border-color:var(--cyan)}.cam.on .tick::after{content:"✓"}
.cam input[type=checkbox]{position:absolute;opacity:0;pointer-events:none}.cam input[type=text]{padding:5px 8px;background:#0009;border-color:#ffffff33;font-size:14px}
.bar{position:fixed;inset:auto 0 0 0;background:#06122bee;border-top:1px solid var(--line);backdrop-filter:blur(6px)}.bar div{max-width:980px;margin:auto;padding:12px 18px;display:flex;align-items:center;justify-content:space-between;gap:12px}
a{color:var(--cyan)}
</style></head><body><main>
<div class="hd"><svg class="logo" viewBox="0 0 520 170" aria-label="مِرصاد"><path d="M28 26 L196 18 Q206 18 206 28 L192 146 Q191 154 182 154 L38 150 Q28 150 27 140 L18 36 Q17 27 28 26 Z" fill="none" stroke="#eaf2ff" stroke-width="10" stroke-linejoin="round"/><g fill="#b9d3f5"><rect x="46" y="46" width="38" height="30" rx="6"/><rect x="94" y="45" width="38" height="30" rx="6"/><rect x="142" y="44" width="38" height="30" rx="6"/><rect x="48" y="100" width="38" height="30" rx="6"/><rect x="96" y="100" width="38" height="30" rx="6"/><rect x="144" y="100" width="36" height="30" rx="6"/></g><rect x="10" y="84" width="208" height="8" rx="4" fill="#8be3ff"/><line x1="240" y1="26" x2="240" y2="146" stroke="#eaf2ff" stroke-opacity=".5" stroke-width="2"/><text x="262" y="84" font-family="Segoe UI,Tahoma,sans-serif" font-weight="700" font-size="58" fill="#eaf2ff" letter-spacing="2">MIRSAD</text><text x="262" y="146" font-family="Segoe UI,Tahoma,sans-serif" font-weight="700" font-size="50" fill="#eaf2ff">مِرصاد</text></svg><div class="t"><b>ربط كاميرات هكفيجن</b>ثلاث خطوات، وتبدي المراقبة · <a href="/help" target="_blank" title="دليل قسم تقنية المعلومات">؟ دليل قسم الـIT</a></div></div>__MSG__
<div class="steps"><div class="stp on" id="s1"><i>١</i>جهاز التسجيل</div><div class="stp" id="s2"><i>٢</i>الدخول</div><div class="stp" id="s3"><i>٣</i>اختيار الكاميرات</div></div>
<div class="card"><h2>جهاز التسجيل</h2><p class="sub">نبحث بالشبكة عن أجهزة هكفيجن، أو اكتب العنوان بإيدك.</p>
<button type="button" onclick="find()">🔍 ابحث عن جهاز التسجيل</button><div id="devs" style="display:flex;flex-direction:column;gap:6px"></div>
<label>عنوان الجهاز (IP)<input id="host" value="__HOST__" placeholder="192.168.1.64" dir="ltr" oninput="st(1)"></label></div>
<div class="card"><h2>الدخول</h2><p class="sub">حساب «مشاهدة فقط». كلمة السر تنحفظ على هذا الكمبيوتر بس.</p>
<div class="row"><label>المستخدم<input id="user" value="__USER__" placeholder="mirsad_view" dir="ltr"></label><label>كلمة السر<input id="pw" type="password" placeholder="__PWH__" dir="ltr"></label></div>
<button type="button" onclick="load()">اعرض الكاميرات</button><div id="m2"></div></div>
<div class="card"><h2>اختيار الكاميرات</h2><p class="sub">اضغط على صورة الكاميرا حتى تختارها، وغيّر اسمها إذا تحب.</p><div id="cams" class="grid"></div>
<div class="row" style="align-items:end"><label style="max-width:180px">قناة غير ظاهرة؟<input id="addch" type="number" min="1" placeholder="رقم القناة"></label><button type="button" class="b2" style="max-width:220px" onclick="addCh()">+ أضف القناة</button></div><div id="m3"></div></div>
<div class="card" id="nvrs" style="display:__NVRS_SHOW__"><h2>أجهزة التسجيل المربوطة</h2><div class="small">__NVRS__</div>
<button type="button" class="b2" onclick="another()">➕ أضف جهاز تسجيل ثاني</button></div>
<div class="card"><h2>🤖 الذكاء المحلي (اختياري)</h2><div id="ai" class="small">يفحص…</div><div id="aib"></div></div>
<div class="small"><a href="/cameras">▦ رجوع لجدار الكاميرات</a></div></main>
<div class="bar"><div><span style="display:flex;flex-direction:column;gap:2px"><span id="cnt" class="small">ما اخترت كاميرا بعد</span><label style="flex-direction:row;align-items:center;gap:6px;font-size:13px"><input type="checkbox" id="auto" checked style="width:16px;height:16px;padding:0"> شغّل مِرصاد وحده مع تشغيل الكمبيوتر</label></span><button type="button" onclick="save()">✅ حفظ وبدء المراقبة</button></div></div>
<script>
const $=id=>document.getElementById(id), SAVED=__SAVED__;
function st(n){ [1,2,3].forEach(k=>{ const e=$('s'+k); e.classList.toggle('on',k===n); e.classList.toggle('ok',k<n); }); }
function cnt(){ const n=document.querySelectorAll('[data-ch]:checked').length; $('cnt').textContent=n?('تم اختيار '+n+' كاميرا'):'ما اخترت كاميرا بعد'; }
function note(el,t,bad){ $(el).innerHTML=t?'<div class="msg'+(bad?' err':'')+'">'+t+'</div>':''; }
async function find(){ $('devs').innerHTML='<span class="small">يبحث… (3 ثواني)</span>';
  try{ const r=await (await fetch('/discover')).json(); const L=r.devices||[];
    $('devs').innerHTML=L.length?L.map(d=>'<button type="button" class="b2 dev" onclick="pick(\\''+d.ip+'\\','+(d.http||80)+','+(d.other_net?1:0)+')"><span>📼 '+(d.model||'جهاز هكفيجن')+(d.other_net?' <small style="color:var(--gold)">· شبكة ثانية</small>':'')+'</span><small dir="ltr">'+d.ip+(d.channels?' · '+d.channels+' ch':'')+'</small></button>').join(''):'<span class="small">ما لكيت أجهزة. اكتب العنوان يدوياً (قسم الـIT يعرفه).</span>';
    if(L.length===1){ $('host').value=L[0].ip; window.HTTP=L[0].http||80; st(2); } }catch(e){ $('devs').innerHTML='<span class="small">تعذّر البحث. اكتب العنوان يدوياً.</span>'; } }
function pick(ip,http,other){ $('host').value=ip; window.HTTP=http; st(2);
  note('m2', other ? '⚠️ هذا الجهاز على شبكة ثانية ('+ip.split('.').slice(0,3).join('.')+'.x). الحاسبة تكدر توصله بدون كيبل: <button type="button" class="b2" style="margin-top:6px" onclick="addip(\\''+ip+'\\')">🔗 خلّي الحاسبة توصل لهاي الشبكة</button><div class="small">ويندوز راح يسأل موافقة المدير (نعم).</div>' : ''); }
async function addip(ip){ note('m2','يضيف عنوان للحاسبة بنفس شبكة الجهاز… وافق على رسالة ويندوز');
  try{ const r=await (await fetch('/addip',{method:'POST',body:new URLSearchParams({ip})})).json(); note('m2', r.ok?'✅ صارت الحاسبة توصل للجهاز (عنوانها الجديد '+r.mine+'). كمّل بالمستخدم وكلمة السر.':'❌ '+r.error, !r.ok); }catch(e){ note('m2','❌ ما ضبط',1); } }
function another(){ $('host').value=''; $('user').value=''; $('pw').value=''; $('cams').innerHTML=''; note('m2',''); st(1); window.scrollTo(0,0); $('host').focus(); }
async function load(){ note('m2','يتصل بجهاز التسجيل…'); const b=new URLSearchParams({host:$('host').value,user:$('user').value,password:$('pw').value}); if(window.HTTP) b.append('http',window.HTTP);
  try{ const r=await (await fetch('/channels',{method:'POST',body:b})).json(); if(r.error) return note('m2','❌ '+r.error,1);
    const C=r.channels||[]; if(!C.length){ note('m2','⚠️ وصلت للجهاز بس ما رجّع قائمة الكاميرات (صلاحيات المستخدم). أضفها برقمها من الأسفل.',1); $('cams').innerHTML=''; SAVED.forEach(c=>$('cams').insertAdjacentHTML('beforeend',camCard(c.channel,c.name,true))); return; }
    note('m2','✅ لكيت '+C.length+' كاميرا'); st(3); const SV=r.saved||[]; SAVED.length=0; SV.forEach(c=>SAVED.push(c)); const on=new Set(SAVED.map(c=>c.channel)), nm={}; SAVED.forEach(c=>nm[c.channel]=c.name);
    $('cams').innerHTML=C.map(c=>camCard(c.channel,nm[c.channel]||c.name,on.has(c.channel))).join(''); SAVED.filter(c=>!C.some(x=>x.channel===c.channel)).forEach(c=>$('cams').insertAdjacentHTML('beforeend',camCard(c.channel,c.name,true))); cnt();
  }catch(e){ note('m2','❌ تعذّر الاتصال بالجسر',1); } }
function camCard(ch,name,on){ return '<label class="cam'+(on?' on':'')+'"><img loading="lazy" src="/thumb?ch='+ch+'&t='+Date.now()+'" alt=""><span class="chip">قناة '+ch+'</span><span class="tick"></span><input type="checkbox" data-ch="'+ch+'"'+(on?' checked':'')+' onchange="this.closest(&quot;.cam&quot;).classList.toggle(&quot;on&quot;,this.checked);cnt()"><span class="ov"><input type="text" data-nm="'+ch+'" value="'+String(name).replace(/"/g,'&quot;')+'" onclick="event.preventDefault();event.stopPropagation();this.focus()"></span></label>'; }
function addCh(){ const ch=parseInt($('addch').value); if(!ch) return; if(document.querySelector('[data-ch="'+ch+'"]')) return note('m3','القناة '+ch+' موجودة بالقائمة'); $('cams').insertAdjacentHTML('beforeend',camCard(ch,'كاميرا '+ch,true)); $('addch').value=''; note('m3',''); cnt(); }
async function aiCheck(){ let j={}; try{ j=await (await fetch('/ai/status',{cache:'no-store'})).json(); }catch(e){}
  const g=j.gpu||{}, p=j.pull||{}, A=$('ai'), B=$('aib');
  const weak=g.name && g.vram_gb<10;
  const gpu=g.name?('كرت الشاشة: '+g.name+' ('+g.vram_gb+' جيجا)'+(weak?' — <b style="color:var(--gold)">ضعيف للذكاء المحلي: الأفضل 12 جيجا أو أكثر</b>':' ✅')):'❌ ما لكيت كرت شاشة NVIDIA بهاي الحاسبة';
  const I=j.inst||{};
  if(!j.ollama && I.status && !I.done){ A.innerHTML=gpu+'<br>⏳ '+I.status+' '+I.pct+'%'; B.innerHTML='<div style="height:8px;background:#0a1530;border-radius:6px;overflow:hidden"><i style="display:block;height:100%;width:'+I.pct+'%;background:var(--cyan)"></i></div>'; setTimeout(aiCheck,2000); return; }
  if(!j.ollama && !g.name){ A.innerHTML=gpu+'<br>'+(I.error?'❌ '+I.error+'<br>':'')+'⚠️ <b>الذكاء المحلي يحتاج كرت شاشة قوي، وهاي الحاسبة ما بيها.</b><br>• <b>المطلوب:</b> كرت NVIDIA بذاكرة 12 جيجا أو أكثر (مثل RTX 5060 Ti 16GB)، ورام 16 جيجا أو أكثر.<br>• <b>بدون الكرت:</b> مِرصاد يشتغل كامل (7 ذكاءات مدمجة + Claude عبر الإنترنت)، بس الحكم على الحالات يكلّف شوية ويحتاج إنترنت.<br>• <b>ويّا الكرت:</b> الحكم يصير على الحاسبة نفسها: مجاني، وبدون إنترنت، والصور ما تطلع من الشركة.'; B.innerHTML=j.win?'<details class="small"><summary>أريد أنصّبه على كل حال</summary><button type="button" class="b2" onclick="aiInstall()">⬇️ نصّب Ollama</button></details>':''; return; }
  if(!j.ollama){ A.innerHTML=gpu+'<br>'+(I.error?'❌ '+I.error+'<br>':'')+'برنامج <b>Ollama</b> (مجاني، يشغّل الذكاء على هاي الحاسبة) مو منصّب.'; B.innerHTML=j.win?'<button type="button" onclick="aiInstall()">⬇️ نصّب Ollama هنا تلقائياً</button><div class="small">ينزل وينتصب وحده (تقريباً 1 جيجا). إذا ويندوز سأل موافقة اضغط نعم.</div>':'<a href="https://ollama.com/download" target="_blank"><button type="button" class="b2">⬇️ تنزيل Ollama</button></a>'; return; }
  if(p.model && !p.done){ A.innerHTML=gpu+'<br>⏳ دا ينزل <b dir="ltr">'+p.model+'</b>: '+p.pct+'% <span dir="ltr">'+(p.status||'')+'</span>'; B.innerHTML='<div style="height:8px;background:#0a1530;border-radius:6px;overflow:hidden"><i style="display:block;height:100%;width:'+p.pct+'%;background:var(--cyan)"></i></div>'; setTimeout(aiCheck,2000); return; }
  if(p.error){ A.innerHTML=gpu+'<br>❌ '+p.error; }
  else if(j.ok){ A.innerHTML=gpu+'<br>✅ الذكاء المحلي شغّال: <b dir="ltr">'+j.model+'</b>. كل حالة تنفحص بيه أول، مجاناً وبدون ما تطلع الصور.'; }
  else A.innerHTML=gpu+'<br>Ollama منصّب، بس ماكو نموذج يفهم الصور بعد.';
  if(!j.ok || (j.suggest && j.model!==j.suggest)) B.innerHTML='<button type="button" onclick="aiPull()">🤖 نزّل أقوى نموذج يناسب الكرت (<span dir="ltr">'+j.suggest+'</span>)</button><div class="small">ينزل مرة وحدة (عدة جيجات). خلّي الحاسبة على الإنترنت لحد ما يخلص.</div>'; else B.innerHTML=''; }
async function aiInstall(){ const r=await (await fetch('/ai/install',{method:'POST',body:''})).json(); if(!r.ok) return note('m3','❌ '+r.error,1); setTimeout(aiCheck,800); }
async function aiPull(){ const r=await (await fetch('/ai/pull',{method:'POST',body:''})).json(); if(!r.ok) return note('m3','❌ '+r.error,1); aiCheck(); }
aiCheck();
async function save(){ const b=new URLSearchParams(); document.querySelectorAll('[data-ch]').forEach(x=>{ if(x.checked){ b.append('ch',x.dataset.ch); b.append('name',document.querySelector('[data-nm="'+x.dataset.ch+'"]').value); } });
  if(!b.getAll('ch').length) return note('m3','أشّر على كاميرا وحدة على الأقل',1);
  b.append('json','1'); const r=await (await fetch('/setup',{method:'POST',body:b})).json(); if($('auto')) fetch('/autostart',{method:'POST',body:'on='+($('auto').checked?1:0)});
  note('m3','✅ تم: '+r.total+' كاميرا من '+r.nvrs+' جهاز تسجيل. ينفتح جدار الكاميرات وتبدي المراقبة بعد ثواني… (لجهاز ثاني: ارجع لهاي الصفحة واضغط «أضف جهاز تسجيل ثاني»)'); setTimeout(()=>location.href='/cameras',4000); }
</script></body></html>"""
    return (html.replace('__MSG__', '<div class="msg">%s</div>' % esc(msg) if msg else '').replace('__HOST__', esc(n.get('host', '')))
            .replace('__USER__', esc(n.get('user', ''))).replace('__PWH__', 'محفوظة (اتركها فارغة إذا لم تتغير)' if n.get('password') else '')
            .replace('__SAVED__', saved).replace('__NVRS__', nvrs).replace('__NVRS_SHOW__', 'flex' if nv else 'none')).encode()


# ----- ذكاء اصطناعي مفتوح المصدر على نفس الحاسبة (Ollama): يحكم على كل حالة محلياً، مجاناً وبدون ما تطلع الصور -----
# يشتغل إذا Ollama منصّب وبيه نموذج يفهم الصور (مثل qwen2.5vl أو gemma3 أو llava أو moondream). بدونه: الصفحة ترجع لـ Claude.
LOCAL_SYSTEM = """You review events from a camera watching product displays in an electronics store in Iraq.
A cheap detector noticed a change. From the frames, decide what really happened to the products.
Verdicts: taken (an item is gone and not visible elsewhere), moved (same item elsewhere or only shifted/rotated),
returned (scene after matches before), added (new item, nothing missing), rearranged (tidied, nothing missing),
concealed (a person put an item into a pocket, bag or clothing), no_change (lighting, reflection, shake, a person passing),
unclear (cannot tell). Taking an item can reveal another behind it; judge from the frames, not the detector's guess.
Reply ONLY with JSON: {"verdict": one of the verdicts, "item": short Arabic item name or "", "summary": one short Arabic sentence for a supervisor,
"confidence": number 0..1 (probability your verdict is right), "risk": "low"|"medium"|"high"}."""
LOCAL_VERDICTS = ['taken', 'moved', 'returned', 'added', 'rearranged', 'concealed', 'no_change', 'unclear']
VISION_HINTS = ('vl', 'qwen3.5', 'qwen3.6', 'gemma4', 'gemma3', 'llava', 'moondream', 'minicpm-v', 'llama3.2-vision', 'granite3.2-vision', 'bakllava')
# ترتيب التفضيل حسب البحث العميق (2026): الأكبر والأقوى أول إذا منصّب (يحتاج كرت 24 جيجا)، وبعده اللي يدخل بكرت 12–16 جيجا
PREFER = ('qwen3.5:27b', 'qwen3.5:35b', 'gemma4:31b', 'gemma4:26b', 'qwen3.5:9b', 'qwen3.5', 'gemma4:12b', 'gemma4', 'qwen3-vl:8b', 'qwen3-vl', 'gemma4:e4b', 'qwen2.5vl:7b', 'qwen2.5vl')
def ollama_url(): return (CFG.get('ollama') or 'http://127.0.0.1:11434').rstrip('/')
def local_model():
    """النموذج المطلوب بالإعدادات، وإلا أول نموذج «يشوف صور» منصّب."""
    try: tags = [m.get('name', '') for m in json.load(urllib.request.urlopen(ollama_url() + '/api/tags', timeout=2)).get('models', [])]
    except Exception: return None, []
    want = CFG.get('local_model')
    if want and want in tags: return want, tags
    v = [t for t in tags if any(h in t.lower() for h in VISION_HINTS)]
    for p in PREFER:
        hit = [t for t in v if t.lower() == p or t.lower().startswith(p + ':') or (':' not in p and p in t.lower())]
        if hit: return hit[0], tags
    return (v[0] if v else None), tags
JUDGE_T = {'t': 0.0}   # آخر حكم سرقة بالذكاء المحلي: العدّ الذكي ينتظره
def local_judge(body):
    model, _ = local_model()
    if not model: return None
    AI_BUSY['t'] = JUDGE_T['t'] = time.time()
    ctx = body.get('ctx') or {}; ims = (body.get('images') or [])[:4]
    labels = {'before': 'scene before the change (box marks the place)', 'after': 'scene after', 'compare': 'close-up: right = before, left = after', 'hand': 'moment a hand/person was at the display', 'dest': 'where the item may have moved'}
    seq = bool(ctx.get('seq'))   # اشتباه إخفاء: صورة «hand» شريط لقطات متتالية (التعليمات تُبنى هنا كما في خادم Claude)
    if seq: labels['hand'] = 'ONE image that is a strip of consecutive frames, numbered left to right, of the same person over about 6 seconds (a motion model suspected the person is hiding an item)'
    txt = 'Detector guess: %s. Zone: %s. Hand seen: %s. Note: %s\nImages in order: %s' % (ctx.get('guess', ''), ctx.get('zone', ''), ctx.get('hand', ''), str(ctx.get('note', ''))[:300], '; '.join('%d) %s' % (i + 1, labels.get(im.get('label'), im.get('label'))) for i, im in enumerate(ims)))
    if seq: txt += ('\nRead the strip as a time sequence. Answer concealed only if you see an item going into a pocket, bag or clothing; '
                    'for ordinary movement (holding, examining, putting back, walking) answer no_change.')
    schema = {'type': 'object', 'required': ['verdict', 'item', 'summary', 'confidence', 'risk'], 'properties': {'verdict': {'type': 'string', 'enum': LOCAL_VERDICTS}, 'item': {'type': 'string'}, 'summary': {'type': 'string'}, 'confidence': {'type': 'number'}, 'risk': {'type': 'string', 'enum': ['low', 'medium', 'high']}}}
    req = {'model': model, 'stream': False, 'think': False, 'format': schema, 'options': {'temperature': 0, 'num_predict': 400},   # بدون «تفكير»: أسرع بكثير
           'messages': [{'role': 'system', 'content': LOCAL_SYSTEM}, {'role': 'user', 'content': txt, 'images': [im.get('data', '') for im in ims]}]}
    r = urllib.request.Request(ollama_url() + '/api/chat', data=json.dumps(req).encode(), headers={'Content-Type': 'application/json'})
    out = json.load(urllib.request.urlopen(r, timeout=180)); c = (out.get('message') or {}).get('content') or '{}'
    m = re.search(r'\{.*\}', c, re.S); v = json.loads(m.group(0)) if m else {}
    # (تجربة حقيقية) النموذج الصغير يخلط حروفاً صينية/يابانية في الملخص العربي: نحذفها
    clean = lambda t, n: re.sub(r'\s+', ' ', re.sub(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+', '', str(t or ''))).strip()[:n]
    return {'verdict': v.get('verdict') if v.get('verdict') in LOCAL_VERDICTS else 'unclear', 'item': clean(v.get('item'), 60), 'summary': clean(v.get('summary'), 300),
            'confidence': max(0.0, min(1.0, float(v.get('confidence') or 0))), 'risk': v.get('risk') if v.get('risk') in ('low', 'medium', 'high') else 'medium', 'model': 'local:' + model}


# ----- سجل البث (mirsad_cams.log يمّ البرنامج): سبب كل فصلة لكل كاميرا + إذا الجسر نفسه تأخر. المستخدم يفتح «🩺» ويرسل النص. -----
T_START = time.time(); LAG = {'max': 0.0, 'n': 0}
def cam_log(msg):
    try:
        f = os.path.join(HERE, 'mirsad_cams.log')
        if os.path.exists(f) and os.path.getsize(f) > 600000:   # نخلي آخر 200KB
            b = open(f, 'rb').read()[-200000:]; open(f, 'wb').write(b[b.find(b'\n') + 1:])
        with open(f, 'a', encoding='utf-8') as fh: fh.write('%s  %s\n' % (time.strftime('%m-%d %H:%M:%S'), msg))
    except Exception: pass
def lag_loop():
    # إذا هذا الخيط نام نص ثانية وگعد بعد أكثر من ثانيتين، فالحاسبة أو الجسر مخنوگ (والبث راح يتأخر بنفس اللحظة)
    while True:
        t = time.time(); time.sleep(0.5); d = time.time() - t - 0.5
        if d > 1.5: LAG['n'] += 1; LAG['max'] = max(LAG['max'], d); cam_log('الجسر تأخر %.1f ث (الحاسبة مضغوطة)' % d)
LOAD = {'sys': None, 'ff': 0.0, 'bridge': 0.0, 'gpu': None, 'temp': None, 'vram': None, 'cores': os.cpu_count() or 1}
def _ft(x): return ((x.dwHighDateTime << 32) | x.dwLowDateTime) / 1e7
def sys_times():
    """(وقت الخمول، الوقت الكلي) لكل الأنوية بالثواني"""
    if os.name == 'nt':
        import ctypes; from ctypes import wintypes
        i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)): return None
        return _ft(i), _ft(k) + _ft(u)
    v = [int(x) for x in open('/proc/stat').readline().split()[1:9]]; hz = os.sysconf('SC_CLK_TCK')
    return (v[3] + v[4]) / hz, sum(v) / hz
def proc_cpu(p):
    """ثواني المعالج اللي أخذتها عملية ffmpeg لحد هسة"""
    if os.name == 'nt':
        import ctypes; from ctypes import wintypes
        c, e, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(p._handle)), ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)): return None
        return _ft(k) + _ft(u)
    v = open('/proc/%d/stat' % p.pid).read().rsplit(')', 1)[1].split()
    return (int(v[11]) + int(v[12])) / os.sysconf('SC_CLK_TCK')
def load_loop(every=5):
    last, lp, lt, seen, k = None, time.process_time(), time.time(), {}, 0
    while True:
        time.sleep(every); k += 1
        try:
            now = time.time(); dt = max(0.5, now - lt); n = LOAD['cores']; cur = sys_times()
            if cur and last and cur[1] > last[1]: LOAD['sys'] = round(100 * (1 - (cur[0] - last[0]) / (cur[1] - last[1])))
            last = cur; pt = time.process_time(); LOAD['bridge'] = round(100 * (pt - lp) / dt / n, 1); lp = pt
            tot, live = 0.0, {}
            for c in list(CAMS.values()):
                for q in (c.proc, c.full.proc):
                    if q is None or q.poll() is not None: continue
                    try: v = proc_cpu(q)
                    except Exception: v = None
                    if v is None: continue
                    live[q.pid] = v; tot += max(0.0, v - seen.get(q.pid, v))
            seen = live; LOAD['ff'] = round(100 * tot / dt / n, 1); lt = now
            if k % 6 == 1:   # كرت الشاشة كل نص دقيقة: الحمل والحرارة والذاكرة (حاسبة محمولة تسخن = تبطّئ نفسها)
                try:
                    o = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.strip().splitlines()
                    g = [int(x.strip()) for x in o[0].split(',')]; LOAD['gpu'], LOAD['temp'], LOAD['vram'] = g[0], g[1], round(100 * g[2] / max(1, g[3]))
                except Exception: LOAD['gpu'] = LOAD['temp'] = LOAD['vram'] = None
        except Exception: pass
def load_state():
    d = dict(LOAD); d['other'] = None if d['sys'] is None else max(0, round(d['sys'] - d['ff'] - d['bridge'])); d['drops'] = sum(c.restarts for c in CAMS.values()); d['lag'] = LAG['n']
    return d
def load_line():
    d = load_state()
    if d['sys'] is None: return 'حمل الحاسبة: بعده ينقاس'
    return 'حمل المعالج %d%% (البث %d%% · برنامج مرصاد %d%% · المتصفح والذكاء والباقي %d%%)%s' % (d['sys'], round(d['ff']), round(d['bridge']), d['other'],
        '' if d['gpu'] is None else ' | كرت الشاشة %d%%، حرارته %d°، ذاكرته %d%%' % (d['gpu'], d['temp'], d['vram']))
def health():
    """(2026-12-08) صحة النظام للتقرير اليومي: كم كاميرا شغّالة، الفصلات من التشغيل، القرص، الذكاء المحلي. بلا أسماء ملفات ولا عناوين."""
    cams = [c.status() for c in list(CAMS.values())]
    try: free = round(shutil.disk_usage(HERE).free / 1e9, 1)
    except OSError: free = None
    return {'cams': len(cams), 'ok': sum(1 for st in cams if st.get('ok')), 'down': [st.get('name') or st.get('id') for st in cams if not st.get('ok')][:9],
            'drops': sum(c.restarts for c in list(CAMS.values())), 'up_h': round((time.time() - T_START) / 3600, 1), 'disk_gb': free,
            'ai': AUTO.get('state') or '', 'lag': LAG['n'],
            'tz': round(time.localtime().tm_gmtoff / 3600, 2)}   # توقيت الحاسبة: «بعد الدوام» ينحسب منه (بغداد = 3)
def diag_text():
    L = ['تشخيص مِرصاد — %s — شغّال من %d دقيقة' % (time.strftime('%Y-%m-%d %H:%M:%S'), (time.time() - T_START) / 60), '']
    for c in list(CAMS.values()):
        st = c.status()
        L.append('%s | %s | %s | فصلات: %d | آخر صورة قبل %s ث | %dx عرض، %s صورة/ث%s%s' % (c.id, c.name, 'شغّالة' if st.get('ok') else 'ما متصلة', c.restarts, '—' if st.get('age') is None else round(st['age'], 1), c.width, c.fps or 'كل', ' | بطيئة' if c.slow else '', (' | ' + safe(c.err)) if c.err else ''))
    g = gpu_info(); m = local_model()[0]
    L += ['', 'الكاميرات الشغّالة: %d | تأخر الجسر: %d مرة (أطول شي %.1f ث)' % (len(CAMS), LAG['n'], LAG['max']),
          'كرت الشاشة: %s (%s غيغا) | الذكاء المحلي: %s | الحالات بالفهرس: %d%s' % (g.get('name') or 'ماكو', g.get('vram_gb'), m or 'ما جاهز', len(CASEF), '' if IDX['ready'] else ' (بعده يفهرس)'),
          'المعالج: %s نواة' % os.cpu_count(), load_line(), '', '— آخر أحداث البث —']
    try: L += open(os.path.join(HERE, 'mirsad_cams.log'), encoding='utf-8', errors='replace').read().splitlines()[-120:]
    except Exception: L.append('(ماكو أحداث مسجلة)')
    return '\n'.join(L)


# ----- تدريب نموذج الفيديو على كاميرات الشركة نفسها (طلب المستخدم 2026-12: «ندربه ببرنامجنا على الكاميرات والأماكن اللي أبثها») -----
# كل زيارة للعارضة تنحفظ «بصمتها» (vid_log). هنا نربط البصمات بتصحيح الموظف: حالة ✓ بنفس الكاميرا ونفس الوقت = «أخذ/سرقة»،
# حالة ✗ = «عادي» مؤكد، وزيارة بلا أي حالة = «عادي» على الأغلب. ندرّب الرأس الصغير فقط (512 رقماً) بادئين من الرأس الحالي وقريبين
# منه (بيانات قليلة ما تنسّيه اللي تعلّمه)، ونقيسه على أمثلة ما شافها (5 طيّات). ما يتبدل الرأس إلا إذا صار أدق من الحالي بفرق واضح؛
# القديم ينحفظ كنسخة. بدون صور وبدون إنترنت، ويشتغل بالليل وحده أو من زر «درّب هسة».
VT = {'lock': threading.Lock(), 'busy': False}; VT_PATH = os.path.join(HERE, 'vid_train.json'); VT_MIN = (20, 40)
def vt_state():
    try: return json.load(open(VT_PATH, encoding='utf-8'))
    except Exception: return {}
def vt_head_path():
    dirs = [d for d in (os.environ.get('MIRSAD_VID'), os.path.dirname(os.path.abspath(sys.executable)) if BUNDLE else None, HERE, BUNDLE) if d]
    return next((os.path.join(d, 'vid_head.json') for d in dirs if os.path.exists(os.path.join(d, 'vid_head.json'))), None)
def vt_data():
    """البصمات مع أوسامها: 1 = أخذ/سرقة مؤكدة، 0 = عادي. يرجّع (X, y, وزن, عدد الموجب المؤكد, السالب المؤكد, السالب المفترض)."""
    import base64, numpy as np
    d = os.path.join(HERE, 'نسخة مرصاد', 'vid'); fps = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not n.endswith('.jsonl'): continue
        for line in open(os.path.join(d, n), encoding='utf-8'):
            try:
                j = json.loads(line); f = np.frombuffer(base64.b64decode(j['f']), dtype=np.float16).astype(np.float32)
                if f.size == 512 and np.isfinite(f).all(): fps.append((j['id'], j.get('cam', ''), float(j['t']), float(j.get('w') or 30), f))
            except Exception: continue
    by = {}
    cases_refresh(old_every=0)
    for r in cases_scan(31): by.setdefault(r.get('cam') or '', []).append(r)
    TAKE = ('conceal', 'removal', 'night', 'weak'); X, y, wt = [], [], []; np_, nn_, nw_ = 0, 0, 0
    for vid, cam, t, w, f in fps:
        link = [r for r in by.get(cam, []) if r.get('vidId') == vid or t - w - 20 <= (r.get('t_start') or 0) <= t + 20]
        pos = any((r.get('kind') in TAKE and r.get('truth') and r['truth'] not in ('false', 'added', 'moved', 'swap')) or (r.get('kind') == 'missed' and r.get('truth') == 'removal') for r in link)
        neg = any(r.get('truth') == 'false' for r in link)
        if pos: X.append(f); y.append(1); wt.append(1.0); np_ += 1
        elif neg: X.append(f); y.append(0); wt.append(1.0); nn_ += 1
        elif not link: X.append(f); y.append(0); wt.append(0.5); nw_ += 1   # ما صار عليها أي تنبيه ولا «فات النظام»: عادي على الأغلب
    if nw_ > 10 * max(np_, 20):   # ما نخلي العادي الكثير يغرّگ الأمثلة القليلة: ناخذ منه عيّنة ثابتة
        keep = set(np.random.RandomState(0).choice([i for i, v in enumerate(wt) if v == 0.5], 10 * max(np_, 20), replace=False).tolist())
        idx = [i for i, v in enumerate(wt) if v != 0.5 or i in keep]; X, y, wt = [X[i] for i in idx], [y[i] for i in idx], [wt[i] for i in idx]
    return (np.array(X, np.float32).reshape(-1, 512), np.array(y, np.int32), np.array(wt, np.float32), np_, nn_, nw_)
def vt_auc(y, p):
    import numpy as np
    o = np.argsort(p, kind='mergesort'); r = np.empty(len(p)); r[o] = np.arange(1, len(p) + 1)
    for v in np.unique(p[np.r_[False, np.diff(np.sort(p)) == 0]]) if len(p) > 1 else []: m = p == v; r[m] = r[m].mean()   # تعادلات
    n1 = int(y.sum()); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else 0.5
def vt_fit(Z, y, wt, w0, b0, lam, iters=400, lr=0.3):
    import numpy as np
    cw = np.where(y == 1, len(y) / (2.0 * max(1, y.sum())), len(y) / (2.0 * max(1, (y == 0).sum()))) * wt; cw = cw / cw.sum()
    w, b = w0.copy(), float(b0)
    for _ in range(iters):
        g = (1.0 / (1.0 + np.exp(-np.clip(Z @ w + b, -30, 30))) - y) * cw
        w -= lr * (Z.T @ g + lam * (w - w0)); b -= lr * float(g.sum())
    return w, b
def vid_train(force=False):
    """يرجّع وصف اللي صار؛ يبدّل vid_head.json فقط إذا الرأس الجديد أدق على أمثلة ما شافها."""
    import numpy as np
    hp = vt_head_path(); st = {'t': time.time(), 'took': False}
    try:
        if not hp: raise FileNotFoundError('vid_head.json')
        h = json.load(open(hp, encoding='utf-8')); X, y, wt, npos, nneg, nweak = vt_data()
        st.update(pos=npos, neg=nneg, weak=nweak, need=list(VT_MIN))
        if npos < VT_MIN[0] or nneg + nweak < VT_MIN[1]:
            st['msg'] = 'يحتاج أمثلة أكثر: %d أخذ/سرقة مؤكدة من %d، و%d عادي من %d.' % (npos, VT_MIN[0], nneg + nweak, VT_MIN[1])
        else:
            mean, scale = np.array(h['mean'], np.float32), np.array(h['scale'], np.float32); Z = (X - mean) / scale
            w0, b0 = np.array(h['coef'], np.float32), float(h['b']); old = vt_auc(y, Z @ w0 + b0)
            perm = np.random.RandomState(0).permutation(len(y)); fold = np.empty(len(y), int)
            for c in (0, 1): ix = perm[y[perm] == c]; fold[ix] = np.arange(len(ix)) % 5   # 5 طيّات بنفس نسبة الصنفين
            best = None
            for lam in (0.3, 0.03, 0.003):
                oof = np.zeros(len(y), np.float32)
                for k in range(5):
                    tr = fold != k; w, b = vt_fit(Z[tr], y[tr], wt[tr], w0, b0, lam); oof[~tr] = Z[~tr] @ w + b
                a = vt_auc(y, oof)
                if not best or a > best[0]: best = (a, lam, oof)
            new, lam, oof = best; st.update(old_auc=round(old, 3), new_auc=round(new, 3))
            if new >= old + 0.02 and new >= 0.65:
                w, b = vt_fit(Z, y, wt, w0, b0, lam); pr = 1.0 / (1.0 + np.exp(-oof[y == 0]))
                th = float(min(0.97, max(0.3, np.quantile(pr, 0.95))))   # عتبة تخلي الإنذار الغلط على «العادي» حوالي 5%
                out = os.path.join(HERE, 'vid_head.json')
                if os.path.exists(out): shutil.copy(out, os.path.join(HERE, 'vid_head.prev.json'))
                elif hp: shutil.copy(hp, os.path.join(HERE, 'vid_head.prev.json'))
                nh = dict(h, coef=[float(v) for v in w], b=float(b), th=round(th, 3), trained_on='%s + كاميرات الشركة: %d أخذ / %d عادي (%s)' % (str(h.get('trained_on', ''))[:60], npos, nneg + nweak, time.strftime('%Y-%m-%d')),
                          held_out='5 طيّات على كاميرات الشركة: AUC %.3f (كان %.3f)' % (new, old))
                tmp = out + '.tmp'; json.dump(nh, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, out)
                with VID['lock']:
                    if VID.get('head') is not None: VID['head'] = nh   # يشتغل فوراً بدون إعادة تشغيل
                st.update(took=True, th=round(th, 3), msg='تدرّب على كاميراتك وصار أدق: قدرة التمييز %d%% ← %d%% (من %d أخذ و%d عادي).' % (round(old * 100), round(new * 100), npos, nneg + nweak))
            else: st['msg'] = 'تدرّب وما صار أدق من الحالي (قدرة التمييز %d%% مقابل %d%%)، فبقى النموذج الحالي. صحّح حالات أكثر.' % (round(new * 100), round(old * 100))
    except Exception as e: st['msg'] = 'التدريب ما اشتغل: %s' % (str(e)[:120] or type(e).__name__)
    try: tmp = VT_PATH + '.tmp'; json.dump(st, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, VT_PATH)
    except Exception: pass
    return st
def vt_run():
    with VT['lock']:
        if VT['busy']: return False
        VT['busy'] = True
    def go():
        try: vid_train()
        finally: VT['busy'] = False
    threading.Thread(target=go, daemon=True).start(); return True
def vt_loop():
    time.sleep(600)
    while True:   # مرة باليوم، بين 2 و5 الفجر إذا البرنامج شغّال، وإلا أول ما يمر يوم كامل
        try:
            last = vt_state().get('t', 0); hr = time.localtime().tm_hour
            if time.time() - last > 20 * 3600 and (2 <= hr < 5 or time.time() - last > 30 * 3600): vt_run()
        except Exception: pass
        time.sleep(1800)


# ----- «وظائف بالعربي» (توجيه الإدارة 2026-12): محرك واحد عام بدل برمجة كل وظيفة رقابية لوحدها؛ الجاهز أولاً؛ تجربة قبل الاعتماد؛
# نسبة خطأ لكل وظيفة؛ الصور ما تطلع برا الحاسبة؛ والنتيجة «اشتباه للمراجعة» مو اتهام. المشرف يكتب سؤالاً بالعربي جوابه نعم/لا
# (مثل «هل اكو كراتين بمكان العرض؟»)، والنموذج المحلي المفتوح يفحص لقطة وحدة من كل كاميرا مختارة كل كم دقيقة. «نعم» بثقة كافية =
# حالة بقائمة التنبيهات بيها ✓/✗، ومن الأحكام تنحسب دقة كل وظيفة. مو لكل إطار ولا سحابي (القاعدة الثابتة): لقطة كل فترة، محلياً.
RULES_PATH = os.path.join(HERE, 'rules.json'); RULES_LOCK = threading.Lock(); RULE_RUN = {'last': {}, 'sec': 0, 'err': '', 'n': 0, 'at': 0}; AI_BUSY = {'t': 0.0}
RULE_SYSTEM = """You inspect ONE still image from a fixed CCTV camera in an electronics store in Iraq. A supervisor asks a yes/no question in Arabic.
Answer only from what is clearly visible in this image. If the image does not show it clearly, answer unclear. Never identify or accuse a person.
Reply ONLY with JSON: {"answer": "yes"|"no"|"unclear", "confidence": number 0..1, "reason": one short Arabic sentence saying what you see}."""
ar_clean = lambda t, n: re.sub(r'\s+', ' ', re.sub(r'[぀-ヿ㐀-鿿가-힯]+', '', str(t or ''))).strip()[:n]
def rules_load():
    try: L = json.load(open(RULES_PATH, encoding='utf-8'))
    except Exception: L = []
    return [r for r in L if isinstance(r, dict) and r.get('id') and r.get('q')] if isinstance(L, list) else []
def rules_save(L):
    tmp = RULES_PATH + '.tmp'; json.dump(L, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(tmp, RULES_PATH)
def rule_clean(r, old=None):
    """وظيفة من الواجهة: نص فقط وحدود ثابتة. الجديدة تبدي «تجربة» دائماً (ما تنبّه إلا بعد الاعتماد)."""
    q = ar_clean(r.get('q'), 300); name = ar_clean(r.get('name'), 60) or q[:40]
    if not q: return None
    try: every = max(2, min(1440, int(r.get('every') or 10)))
    except Exception: every = 10
    cams = [str(c)[:40] for c in r.get('cams') or [] if re.fullmatch(r'[\w-]{1,40}', str(c))][:64]
    mode = r.get('mode') if old and r.get('mode') in ('trial', 'on', 'off') else (old or {}).get('mode', 'trial')
    return {'id': (old or {}).get('id') or 'r%d' % int(time.time() * 1000), 'name': name, 'q': q, 'every': every, 'cams': cams, 'mode': mode, 't': (old or {}).get('t') or int(time.time())}
def shrink(jpg, w=1280):
    """لقطة أصغر للنموذج (أسرع بكثير على المعالج). إذا ffmpeg ما اشتغل ترجع الأصلية."""
    try:
        r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', '-f', 'mjpeg', '-i', 'pipe:0', '-frames:v', '1', '-vf', "scale='min(%d,iw)':-2" % w, '-q:v', '4', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], input=jpg, capture_output=True, timeout=12)
        return r.stdout if r.returncode == 0 and r.stdout[:2] == b'\xff\xd8' else jpg
    except Exception: return jpg
def rule_ask(q, jpg):
    import base64
    model, _ = local_model()
    if not model: return None
    schema = {'type': 'object', 'required': ['answer', 'confidence', 'reason'], 'properties': {'answer': {'type': 'string', 'enum': ['yes', 'no', 'unclear']}, 'confidence': {'type': 'number'}, 'reason': {'type': 'string'}}}
    req = {'model': model, 'stream': False, 'think': False, 'format': schema, 'options': {'temperature': 0, 'num_predict': 200},
           'messages': [{'role': 'system', 'content': RULE_SYSTEM}, {'role': 'user', 'content': 'Question: ' + q, 'images': [base64.b64encode(jpg).decode()]}]}
    t0 = time.time(); r = urllib.request.Request(ollama_url() + '/api/chat', data=json.dumps(req).encode(), headers={'Content-Type': 'application/json'})
    out = json.load(urllib.request.urlopen(r, timeout=300)); c = (out.get('message') or {}).get('content') or '{}'
    m = re.search(r'\{.*\}', c, re.S); v = json.loads(m.group(0)) if m else {}
    return {'answer': v.get('answer') if v.get('answer') in ('yes', 'no', 'unclear') else 'unclear', 'confidence': max(0.0, min(1.0, float(v.get('confidence') or 0))),
            'reason': ar_clean(v.get('reason'), 300), 'model': 'local:' + model, 'sec': round(time.time() - t0, 1)}
# ----- العدّ الذكي للرف (طلب المستخدم 2026-12-07): الذكاء المحلي يعدّ كم علبة طلعت بحالة وحدة -----
# البحث العميق (2026-12): النماذج تتخيّل تغيير إذا انسألت عن الصورة كلها، وتصدق إذا انسألت عن نفس المكان كصورتين منفصلتين («قبل» و«بعد»).
# العلب معلّقة ورا بعض: بعد الشيل تبين اللي وراها بنفس الشكل، فنعطيه لحظة الإيد كمان (الإيد تطلع ماسكة العلب).
SHELF_SYSTEM = """You count small retail packages (earphones, chargers, cables in white or clear blister packs) hanging on peg hooks inside a glass showcase, seen by a fixed CCTV camera.
You get crops of the SAME spot at the SAME size: image 1 = BEFORE an employee opened the showcase, image 2 = AFTER. Sometimes image 3 shows the moment a hand was there.
Packages hang one behind another on the same hook: after the front package is taken, an identical one behind it can look almost the same, only slightly smaller or further back. Count that as one missing.
Glass reflections, lighting changes and small shifts are NOT missing packages.
missing = how many packages are gone from this spot in AFTER compared with BEFORE.
in_hand = how many packages the hand is carrying out in image 3 (-1 if there is no image 3 or the hand is not visible).
If you cannot tell, set unsure true. Reply ONLY with JSON: {"missing": integer 0..9, "in_hand": integer -1..9, "unsure": true or false, "confidence": number 0..1}"""
def ff_jpg(jpg, vf):
    try:
        r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', '-f', 'mjpeg', '-i', 'pipe:0', '-frames:v', '1', '-vf', vf, '-q:v', '3', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], input=jpg, capture_output=True, timeout=12)
        return r.stdout if r.returncode == 0 and r.stdout[:2] == b'\xff\xd8' else b''
    except Exception: return b''
def ollama_chat(req, timeout=180):
    """طلب للذكاء المحلي. نموذج ما يعرف «التفكير» (مثل Molmo2 المضغوط) ممكن يرفض حقل think: نعيد بدونه."""
    def go(q):
        r = urllib.request.Request(ollama_url() + '/api/chat', data=json.dumps(q).encode(), headers={'Content-Type': 'application/json'})
        return json.load(urllib.request.urlopen(r, timeout=timeout))
    try: return go(req)
    except urllib.error.HTTPError as e:
        try: why = e.read().decode('utf-8', 'replace')
        except Exception: why = ''
        if 'think' in req and 'think' in why.lower(): return go({k: v for k, v in req.items() if k != 'think'})
        raise RuntimeError(('الذكاء رفض: ' + why)[:200]) from None
# ----- تجربة نموذج ثاني للعدّ (طلب المستخدم 2026-12-07 «ضيفه خصوصا المضغوطة»): Molmo2 المضغوط -----
# البحث: Molmo2 (Ai2، رخصة Apache-2.0) من أحسن النماذج بالعدّ. النسخة المضغوطة (GGUF) مسوّيها شخص من المجتمع، وجزء الصور بيها يحتاج
# محرك llama.cpp معدّل (Ollama ما يعرف معماريتها)، وصاحبها كاتب إنها «تضعف لما تنضاف الصور». لذلك ما نعتمدها عمياني:
# ننزّلها، نمتحن عيونها بصورتين معروفة إجابتها، ونعدّ بيها حالاتك اللي إنت جاوبت عليها؛ تنعتمد فقط إذا صحّت أكثر من النموذج الحالي،
# وإلا تنمسح (حتى ما تاكل القرص) ونبقى على الحالي. زر «رجّع للحالي» يلغي الاعتماد بأي وقت.
SHELF_TRY = 'hf.co/reubk/Molmo2-4B-GGUF:Q4_K_M'
TRIAL = {'state': '', 'model': '', 'msg': '', 'new': [0, 0], 'cur': [0, 0], 'eyes': '', 'n': 0, 'of': 0, 't': 0}; TRIAL_LOCK, TRIAL_WAKE = threading.Lock(), threading.Event()
TRIAL_MIN = int(os.environ.get('MIRSAD_TRIAL_MIN') or 8)   # أقل عدد جوابات منك حتى تصير المقارنة عادلة
def count_dir(*a): return os.path.join(COUNTER.D if COUNTER else os.path.join(HERE, 'count'), *a)
def shelf_model():
    """النموذج اللي يعدّ العلب: المعتمد بالتجربة إذا بعده منصّب، وإلا نفس الذكاء المحلي العادي."""
    m, tags = local_model()
    try: want = (json.load(open(count_dir('shelf_model.json'), encoding='utf-8')) or {}).get('model')
    except Exception: want = None
    return (want if want and want in tags else m), m
def trial_view():
    v = dict(TRIAL)
    if v['state'] == 'pull': v['pct'] = PULL.get('pct', 0)
    try: v['using'] = (json.load(open(count_dir('shelf_model.json'), encoding='utf-8')) or {}).get('model') or ''
    except Exception: v['using'] = ''
    return v
def trial_set(**kw):
    TRIAL.update(kw, t=time.time())
    try: json.dump({k: TRIAL.get(k) for k in ('state', 'model', 'msg', 'new', 'cur', 'eyes', 'n', 'of', 't', 'ours')}, open(count_dir('shelf_trial.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception: pass
    if kw.get('msg'): cam_log('[عدّاد] تجربة %s: %s' % (TRIAL.get('model'), kw['msg']))
def eye_img(n):
    """صورة سودة بيها n مربعات بيض (امتحان العيون: الجواب معروف)"""
    boxes = ','.join('drawbox=x=%d:y=%d:w=70:h=70:color=white:t=fill' % (30 + (i % 3) * 140, 60 + (i // 3) * 170) for i in range(n))
    try:
        r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=448x448', '-frames:v', '1', '-vf', boxes, '-q:v', '3', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], capture_output=True, timeout=12)
        return r.stdout if r.stdout[:2] == b'\xff\xd8' else b''
    except Exception: return b''
def eye_test(model):
    import base64
    got = []
    for n in (2, 5):
        im = eye_img(n)
        if not im: return None, 'ffmpeg ما سوّى صورة الامتحان'
        try:
            out = ollama_chat({'model': model, 'stream': False, 'think': False, 'options': {'temperature': 0, 'num_predict': 30}, 'format': {'type': 'object', 'required': ['count'], 'properties': {'count': {'type': 'integer'}}},
                               'messages': [{'role': 'user', 'content': 'How many white squares are in this image? Reply ONLY with JSON {"count": integer}.', 'images': [base64.b64encode(im).decode()]}]}, timeout=180)
            m = re.search(r'-?\d+', (out.get('message') or {}).get('content') or ''); got.append(int(m.group(0)) if m else -1)
        except Exception as e: return False, str(e)[:160]
    return got == [2, 5], 'شاف %s والصحيح 2 و 5' % got
def shelf_trial(force=False, model=None):
    """تنزيل النموذج الثاني وامتحانه ومقارنته بالحالي على جواباتك. يرجّع True إذا اعتمده."""
    if not TRIAL_LOCK.acquire(blocking=False): return False
    try:
        model = model or CFG.get('shelf_try') or SHELF_TRY
        if TRIAL.get('model') != model: TRIAL.update(state='', new=[0, 0], cur=[0, 0], eyes='', n=0, of=0)
        TRIAL['model'] = model
        if not force and TRIAL.get('state') in ('won', 'lost', 'blind'): return False   # جرّبناه قبل: ما نعيد وحده
        if not COUNTER: return False
        cur, tags = local_model()
        if not cur: trial_set(state='wait', msg='الذكاء المحلي لازم يشتغل أول (زر 🧠 بالجدار)'); return False
        if model == cur: trial_set(state='err', msg='هذا نفس النموذج الحالي'); return False
        ours = list(TRIAL.get('ours') or []); mine = model not in tags or model in ours   # (مراجعة 2026-12-08) نمسح بس اللي نزّلته التجربة، مو نموذج كان منصّب قبل
        F = jread_safe(count_dir('shelf_fix.json'))
        kinds = getattr(COUNTER, 'SHELF_KINDS', ('removal', 'night', 'weak')); cam = COUNTER.S.get('cam')
        rows = sorted((r for r in cases_scan(40) if r.get('id') in F and r.get('kind') in kinds and (not cam or r.get('cam') == cam) and r.get('_fp') and os.path.exists(r['_fp'])), key=lambda r: -(r.get('t_start') or 0))[:30]
        if len(rows) < TRIAL_MIN: trial_set(state='few', n=len(rows), msg='يحتاج %d جوابات منك على «كم علبة طلعت؟» حتى نقارن بعدل، هسة %d' % (TRIAL_MIN, len(rows))); return False
        if model not in tags:
            try: free = shutil.disk_usage(os.path.expanduser('~')).free / 1e9
            except Exception: free = 99
            if free < float(os.environ.get('MIRSAD_TRIAL_DISK') or 6): trial_set(state='disk', msg='القرص بيه %.1f غيغا بس، والنموذج يحتاج ~4' % free); return False
            trial_set(state='pull', msg='دا ينزل (~3.6 غيغا)…'); pull_model(model)
            if PULL['error'] or model not in local_model()[1]: trial_set(state='err', msg='ما نزل: ' + (PULL['error'] or 'ما معروف')); return False
            trial_set(ours=sorted(set(ours + [model])))   # نتذكر إنه إحنا نزّلناه
        trial_set(state='eyes', msg='امتحان العيون…')
        ok, why = eye_test(model)
        if not ok:
            if mine: ollama_delete(model); TRIAL['ours'] = [x for x in ours if x != model]
            trial_set(state='blind', eyes=why, msg='ما يشوف الصور زين (%s)، فمسحناه وبقينا على %s' % (why, cur)); return False
        A = jread_safe(count_dir('shelf_ai.json')); new, old = [0, 0], [0, 0]
        trial_set(state='score', of=len(rows), n=0, eyes=why, msg='يعدّ حالاتك…')
        for i, r in enumerate(rows):
            try: v = shelf_ai_ask(r['_fp'], model)
            except Exception: v = None
            new[1] += 1; new[0] += int(bool(v) and mirsad_count.Counter.ai_n(v) == F[r['id']]); trial_set(n=i + 1, new=list(new))
        for r in rows:   # الحالي: حكمه المحفوظ، وإذا ماكو نسأله هسة على نفس الحالة
            v = A.get(r['id']) if (A.get(r['id']) or {}).get('model') in (None, 'local:' + cur) else None
            if not v:
                try: v = shelf_ai_ask(r['_fp'], cur)
                except Exception: v = None
            old[1] += 1; old[0] += int(bool(v) and mirsad_count.Counter.ai_n(v) == F[r['id']])
        res = 'الجديد صح %d من %d، والحالي صح %d من %d' % (new[0], new[1], old[0], old[1])
        if new[0] > old[0]:
            json.dump({'model': model, 'over': cur, 't': time.time(), 'new': new, 'cur': old}, open(count_dir('shelf_model.json'), 'w', encoding='utf-8'))
            trial_set(state='won', new=new, cur=old, msg=res + ': اعتمدناه للعدّ'); return True
        if mine: ollama_delete(model); TRIAL['ours'] = [x for x in ours if x != model]
        trial_set(state='lost', new=new, cur=old, msg=res + ': بقينا على الحالي ومسحناه'); return False
    except Exception as e: trial_set(state='err', msg='خطأ: %s' % str(e)[:120]); return False
    finally: TRIAL_LOCK.release()
def trial_undo():
    try: os.remove(count_dir('shelf_model.json'))
    except OSError: pass
    trial_set(state='lost' if TRIAL.get('state') == 'won' else TRIAL.get('state', ''), msg='رجعنا للنموذج الحالي باليد')
def trial_loop():
    """مطفية افتراضياً (المستخدم 2026-12-07: «التجربة فاشلة ومو واضحة وتعلق»): تشتغل بس إذا cameras.json بيه shelf_try باسم نموذج."""
    try: TRIAL.update(json.load(open(count_dir('shelf_trial.json'), encoding='utf-8')) or {})
    except Exception: pass
    if TRIAL.get('state') in ('pull', 'eyes', 'score'): TRIAL['state'] = ''   # البرنامج انسد بنص التجربة: تنعاد
    while True:
        TRIAL_WAKE.wait(float(os.environ.get('MIRSAD_TRIAL_TICK') or 600)); force = TRIAL_WAKE.is_set(); TRIAL_WAKE.clear()
        try:
            if not CFG.get('shelf_try') or not COUNTER or COUNTER.S.get('mode') != 'shelf' or not COUNTER.S.get('enabled'): continue
            shelf_trial(force=force)
        except Exception: pass
def jread_safe(fp):
    try: return json.load(open(fp, encoding='utf-8')) or {}
    except Exception: return {}
def ollama_delete(model):
    try: urllib.request.urlopen(urllib.request.Request(ollama_url() + '/api/delete', data=json.dumps({'model': model}).encode(), method='DELETE', headers={'Content-Type': 'application/json'}), timeout=30)
    except Exception: pass
def shelf_ai_ask(fp, model=None):
    import base64
    if not model: model, _ = shelf_model()
    if not model: return None
    e = json.load(open(fp, encoding='utf-8'))
    def raw(u):
        m = re.match(r'data:image/[\w.+-]+;base64,(.*)', u or '', re.S) if isinstance(u, str) else None
        return base64.b64decode(m.group(1)) if m else b''
    c = raw(e.get('img_c'))   # المقارنة المقرّبة: يمين = قبل، يسار = بعد، وفوگها شريط الكتابة 24 بكسل
    ims = [ff_jpg(c, 'crop=(iw-10)/2:ih-24:(iw-10)/2+10:24,scale=-2:448'), ff_jpg(c, 'crop=(iw-10)/2:ih-24:0:24,scale=-2:448')] if c else [raw(e.get('img_b')), raw(e.get('img_a'))]
    if not all(ims): raise ValueError('صور الحالة ناقصة')
    hand = raw(e.get('img_p'))
    if hand: ims.append(shrink(hand, 960))
    AI_BUSY['t'] = time.time()
    txt = 'Image 1: BEFORE (this spot before the showcase was opened). Image 2: AFTER (the same spot after it was closed).' + (' Image 3: the moment a hand was at the showcase.' if hand else ' There is no hand image, so in_hand = -1.')
    schema = {'type': 'object', 'required': ['missing', 'in_hand', 'unsure', 'confidence'], 'properties': {'missing': {'type': 'integer'}, 'in_hand': {'type': 'integer'}, 'unsure': {'type': 'boolean'}, 'confidence': {'type': 'number'}}}
    req = {'model': model, 'stream': False, 'think': False, 'format': schema, 'options': {'temperature': 0, 'num_predict': 150},
           'messages': [{'role': 'system', 'content': SHELF_SYSTEM}, {'role': 'user', 'content': txt, 'images': [base64.b64encode(b).decode() for b in ims]}]}
    t0 = time.time(); out = ollama_chat(req); m = re.search(r'\{.*\}', (out.get('message') or {}).get('content') or '{}', re.S); v = json.loads(m.group(0)) if m else {}
    num = lambda k, lo, d: max(lo, min(9, int(v.get(k)))) if isinstance(v.get(k), (int, float)) else d
    return {'missing': num('missing', 0, 0), 'in_hand': num('in_hand', -1, -1) if hand else -1, 'unsure': bool(v.get('unsure')) or 'missing' not in v,
            'confidence': max(0.0, min(1.0, float(v.get('confidence') or 0))), 'model': 'local:' + model, 'sec': round(time.time() - t0, 1)}
def case_write(e, fp=None):
    d = os.path.dirname(fp) if fp else os.path.join(HERE, 'نسخة مرصاد', time.strftime('%Y-%m-%d')); os.makedirs(d, exist_ok=True)
    e['saved_at'] = time.strftime('%Y-%m-%dT%H:%M:%S'); e['sig'] = '|'.join(str(e.get(k) or '') for k in ('status', 'truth', 'resolution'))
    f = fp or os.path.join(d, 'case_%s.json' % e['id']); json_write(f, e, bak=False); case_put(e, f)
def rule_open(rid, cid):
    """آخر حالة مفتوحة (بلا حكم وما انحلّت) لنفس الوظيفة ونفس الكاميرا بآخر 6 ساعات: ما نكرر التنبيه، نحدّث مدته."""
    L = [r for r in cases_scan() if r.get('rule') == rid and r.get('cam') == cid and not r.get('truth') and r.get('status') in ('incident', 'info') and not r.get('t_end') and (r.get('t_start') or 0) > time.time() - 6 * 3600]
    return max(L, key=lambda r: r.get('t_start') or 0) if L else None
def rule_result(r, cid, name, jpg, v):
    import base64
    old = rule_open(r['id'], cid); mins = lambda t: max(1, round((time.time() - t) / 60))
    if v['answer'] == 'yes' and v['confidence'] >= 0.6:
        if old:
            e = json.load(open(old['_fp'], encoding='utf-8')); e['t_last'] = time.time(); e['note'] = '%s (مستمرة من %d دقيقة)' % (e.get('note0') or '', mins(e['t_start'])); return case_write(e, old['_fp'])
        on = r.get('mode') == 'on'
        return case_write({'id': 'r%d' % int(time.time() * 1000), 'cam': cid, 'cam_name': name, 'zone_name': '', 'kind': 'rule', 'rule': r['id'], 'rule_name': r['name'], 'trial': not on,
                           'status': 'incident' if on else 'info', 't_start': time.time(), 'note': v['reason'], 'note0': v['reason'], 'q': r['q'], 'img_a': 'data:image/jpeg;base64,' + base64.b64encode(jpg).decode(),
                           'ai': {'verdict': 'yes', 'summary': v['reason'], 'confidence': v['confidence'], 'model': v['model']}})
    if v['answer'] == 'no' and v['confidence'] >= 0.6 and old:   # انحلّت وحدها: نسجل شگد بقت (المدة حتى المعالجة)
        e = json.load(open(old['_fp'], encoding='utf-8')); e['t_end'] = time.time(); e['status'] = 'resolved'; e['resolution'] = 'cleared'
        e['note'] = '%s — انحلّت بعد %d دقيقة.' % (e.get('note0') or '', mins(e['t_start'])); return case_write(e, old['_fp'])
def rules_loop():
    last = RULE_RUN['last']
    while True:
        time.sleep(float(os.environ.get('MIRSAD_RULES_TICK') or 15))
        try:
            L = [r for r in rules_load() if r.get('mode') in ('trial', 'on')]
            if time.time() - CLIP_HOLD['t'] < 12: continue   # المستخدم يراجع التنبيهات: الأسئلة تنتظر حتى تخف الحاسبة
            if not L or not CAMS or time.time() - AI_BUSY['t'] < 20: continue   # حكم الحالات (السرقة) أولى من الوظائف
            due = []
            for r in L:
                for cid, c in list(CAMS.items()):
                    if (r.get('cams') and cid not in r['cams']) or not c.frame or time.time() - c.t > 15: continue
                    t = last.get((r['id'], cid), 0)
                    if time.time() - t >= r.get('every', 10) * float(os.environ.get('MIRSAD_RULES_UNIT') or 60): due.append((t, r, cid, c))
            if not due: continue
            _, r, cid, c = min(due, key=lambda x: x[0])   # فحص واحد بكل دورة: الأقدم
            jpg = shrink(c.frame); v = rule_ask(r['q'], jpg)
            if v is None: RULE_RUN['err'] = 'الذكاء المحلي ما جاهز بعد (شوف زر 🧠)'; continue
            last[(r['id'], cid)] = time.time(); RULE_RUN.update(sec=v['sec'], err='', n=RULE_RUN['n'] + 1, at=time.time())
            RULE_RUN.setdefault('by', {})[r['id']] = {'t': time.time(), 'cam': c.name, 'answer': v['answer'], 'sec': v['sec']}
            with RULES_LOCK: rule_result(r, cid, c.name, jpg, v)
        except Exception as e:
            RULE_RUN['err'] = 'فحص الوظيفة فشل: %s' % type(e).__name__; time.sleep(30)
def rules_state():
    rows = cases_scan(); out = []
    for r in rules_load():
        mine = [x for x in rows if x.get('rule') == r['id']]
        out.append(r | {'ok': sum(1 for x in mine if x.get('truth') and x['truth'] != 'false'), 'bad': sum(1 for x in mine if x.get('truth') == 'false'), 'wait': sum(1 for x in mine if not x.get('truth')),
                        'last': (RULE_RUN.get('by') or {}).get(r['id'])})
    return {'rules': out, 'ai': bool(local_model()[0]), 'cams': [{'id': k, 'name': c.name} for k, c in CAMS.items()], 'sec': RULE_RUN['sec'], 'err': RULE_RUN['err']}


# ----- نموذج الفيديو المدرَّب (اختياري): «عين» فيديو جاهزة بصيغة ONNX تعمل على المعالج (بلا كرت شاشة) + رأس صغير تدرّب على مقاطع سرقة/عادي.
# Mirsad.exe يحمل كل شيء بداخله (numpy و onnxruntime و mirsad_video.onnx و vid_head.json): لا ملف ثانٍ ينسخه المستخدم. عند التشغيل من المصدر
# يُبنى الملف مرة بـ make_vid_model.py (أو يوضع في مجلد MIRSAD_VID). بدونه /vid/status يرجّع ok=false والصفحة تتجاهله.
VID = {'sess': None, 'head': None, 'err': '', 'lock': threading.Lock()}
def vid_load():
    if VID['sess'] or VID['err']: return VID['sess'] is not None
    try:
        import numpy as np, onnxruntime as ort
        # ملف بجانب البرنامج (إن وُجد) يسبق المدمج: هكذا يُستبدل الرأس بعد إعادة تدريبه على كاميرات المحل بلا بناء جديد
        dirs = [d for d in (os.environ.get('MIRSAD_VID'), os.path.dirname(os.path.abspath(sys.executable)) if BUNDLE else None, HERE, BUNDLE) if d]
        find = lambda n: next((os.path.join(d, n) for d in dirs if os.path.exists(os.path.join(d, n))), None)
        hp, mp = find('vid_head.json'), find('mirsad_video.onnx')
        if not hp or not mp: raise FileNotFoundError('mirsad_video.onnx' if not mp else 'vid_head.json')
        VID['head'] = json.load(open(hp, encoding='utf-8'))
        so = ort.SessionOptions(); so.intra_op_num_threads = 2   # لا نأخذ كل أنوية الحاسبة من الكاميرات
        VID['sess'] = ort.InferenceSession(mp, so, providers=['CPUExecutionProvider']); VID['np'] = np
        return True
    except Exception as e:
        VID['err'] = str(e)[:200]; return False
def vid_judge(raw):
    # raw: 8 لقطات RGB بحجم 224×224 (بايتات خام من الصفحة). يرجّع احتمال السرقة 0..1
    np = VID['np']; x = np.frombuffer(raw, dtype=np.uint8)
    if x.size != 8 * 224 * 224 * 3: raise ValueError('bad size')
    x = x.reshape(8, 224, 224, 3).astype(np.float32) / 255.0
    x = ((x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)).transpose(0, 3, 1, 2)[None]
    with VID['lock']: f = VID['sess'].run(None, {'pixel_values': x})[0][0]
    h = VID['head']; z = float(np.dot((f - np.array(h['mean'], np.float32)) / np.array(h['scale'], np.float32), np.array(h['coef'], np.float32)) + h['b'])
    VID['last'] = f
    return 1.0 / (1.0 + np.exp(-z))
def vid_log(cam, p, w=0, cut=0):
    # (قياس 2026-12 على 889 مقطعاً حقيقياً من كاميرات محلات) نموذج تدرّب على محل آخر يمسك 12% فقط، وعلى نفس الكاميرات 63%: التدريب على
    # كاميرات المحل نفسه هو الشرط. لذلك تُحفظ «بصمة» كل زيارة (512 رقماً، نحو 1.4KB، بلا صور) في نسخة مرصاد/vid/<اليوم>.jsonl،
    # وتُربط لاحقاً بتعليم الموظف (✓/✗/فات النظام) عبر رقم الزيارة لإعادة تدريب الرأس على كاميرات المحل. تُحذف الملفات الأقدم من 30 يوماً.
    import base64
    vid = '%s-%d' % (re.sub(r'[^\w-]', '', cam)[:40] or 'cam', int(time.time() * 1000))
    try:
        d = os.path.join(HERE, 'نسخة مرصاد', 'vid'); os.makedirs(d, exist_ok=True)
        with VID['lock']:
            with open(os.path.join(d, time.strftime('%Y-%m-%d') + '.jsonl'), 'a', encoding='utf-8') as fh:
                fh.write(json.dumps({'id': vid, 't': round(time.time(), 1), 'cam': cam[:40], 'p': round(float(p), 4), 'w': w, 'cut': cut, 'f': base64.b64encode(VID['last'].astype(VID['np'].float16).tobytes()).decode()}) + '\n')
        if not VID.get('pruned') or time.time() - VID['pruned'] > 86400:
            VID['pruned'] = time.time()
            for n in os.listdir(d):
                if n.endswith('.jsonl') and time.time() - os.path.getmtime(os.path.join(d, n)) > 30 * 86400: os.remove(os.path.join(d, n))
    except Exception: pass
    return vid


# ----- تنزيل الذكاء المحلي بضغطة: نعرف كرت الشاشة، ونختار أقوى نموذج يدخل بذاكرته، وننزّله عبر Ollama مع نسبة التقدّم -----
PULL = {'model': '', 'status': '', 'pct': 0, 'done': False, 'error': ''}
GPU_C = {'t': 0, 'v': None}
def gpu_info():
    """(مراجعة 2026-12-08) صفحة الحالة تسأل كل ثواني وكل سؤال كان يشغّل nvidia-smi (نص ثانية): نحفظ الجواب 10 دقايق."""
    if GPU_C['v'] and time.time() - GPU_C['t'] < 600: return GPU_C['v']
    GPU_C['v'] = _gpu_info(); GPU_C['t'] = time.time(); return GPU_C['v']
def _gpu_info():
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        if out: n, mem = out[0].rsplit(',', 1); return {'name': n.strip(), 'vram_gb': round(int(mem.strip()) / 1024, 1)}
    except Exception: pass
    return {'name': '', 'vram_gb': 0}
def pick_model(vram):
    """أقوى نموذج يفهم الصور ويدخل بذاكرة الكرت (أرقام تقريبية بضغط 4-بت، من البحث العميق)."""
    if vram >= 22: return 'qwen3.5:27b'
    if vram >= 10: return 'qwen3.5:9b'
    return 'qwen3.5:4b'   # كرت صغير أو بدون كرت: الأصغر اللي يشوف صور (تنزيله 3.3 غيغا؛ gemma4:e4b كان 9.6 غيغا وما يكمل على نت ضعيف)
INST, INST_LOCK = {'status': '', 'pct': 0, 'done': False, 'error': ''}, threading.Lock()
def fetch_resume(url, dst, hook=lambda have, total: None, tries=10, pause=3):
    """تنزيل ملف كبير على نت يقطع: كل انقطاع يكمل من نفس المكان (Range) بدل ما يبدي من الأول. يرجّع True إذا وصل الحجم الكامل
    (أو الخادم ما گال الحجم: المنادي يتأكد من سلامة الملف)، و False إذا بقى ناقص."""
    tag = dst + '.etag'
    for _ in range(tries):
        have = os.path.getsize(dst) if os.path.exists(dst) else 0
        hd = {'User-Agent': 'Mozilla/5.0'}
        if have:
            hd['Range'] = 'bytes=%d-' % have
            try: hd['If-Range'] = open(tag, encoding='utf-8').read().strip()   # (مراجعة 2026-12-08) نسخة جديدة طلعت بالنص: الخادم يرجّع الملف كامل بدل ما نلزگ نصّين
            except OSError: pass
            if not hd.get('If-Range'): hd.pop('If-Range', None)
        try: r = urllib.request.urlopen(urllib.request.Request(url, headers=hd), timeout=60)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have: return True   # الملف كامل أصلاً
            if 400 <= e.code < 500: return False     # الرابط نفسه مو موجود: لا فائدة من الإعادة
            time.sleep(pause); continue
        except Exception: time.sleep(pause); continue
        if have and r.status != 206: have = 0   # الخادم ما يدعم التكملة (أو الملف تغيّر): من الأول
        v = r.headers.get('ETag') or r.headers.get('Last-Modified') or ''
        if v and r.status in (200, 206):
            try: open(tag, 'w', encoding='utf-8').write(v)
            except OSError: pass
        n = r.headers.get('Content-Length'); total = have + int(n) if n and n.isdigit() else 0
        try:
            with open(dst, 'ab' if have else 'wb') as f:
                while True:
                    b = r.read(1 << 20)
                    if not b: break
                    f.write(b); have += len(b); hook(have, total)
        except Exception: pass
        if not total or have >= total: return True
        time.sleep(pause)
    return False
OLLAMA_ZIPS = ('https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip', 'https://ollama.com/download/ollama-windows-amd64.zip')
NEED_FREE = 12 * 2 ** 30   # مساحة فارغة لازمة للذكاء المحلي (البرنامج + أصغر نموذج)
def ollama_exe():
    """برنامج الذكاء اللي نزّله مِرصاد لمجلده (مجلد ollama يمّ البرنامج)."""
    root = os.path.join(HERE, 'ollama'); name = 'ollama.exe' if os.name == 'nt' else 'ollama'
    for d, _, fs in os.walk(root):
        if name in fs: return os.path.join(d, name)
        if d.count(os.sep) - root.count(os.sep) >= 2: break
    return None
def install_ollama():
    """برنامج الذكاء (Ollama) ينزل وحده لمجلد يمّ مِرصاد ويشتغل، بلا منصّب وبلا أي نافذة.
    (ميداني: منصّب OllamaSetup.exe نزل ناقص وطلّع نافذة «The setup files are corrupted») الآن ننزّل النسخة المضغوطة الرسمية بدل المنصّب:
    التنزيل يكمل من مكان الانقطاع، والملف المضغوط يفحص نفسه (CRC) وقت الفك؛ إذا ناقص أو متخرب ينحذف وتنعاد المحاولة لاحقاً بصمت."""
    if not INST_LOCK.acquire(blocking=False): return   # تنصيب واحد فقط بنفس الوقت (ملف واحد ما ينكتب مرتين)
    import zipfile
    try:
        INST.update(status='يحمّل برنامج الذكاء…', pct=0, done=False, error='')
        if shutil.disk_usage(HERE).free < NEED_FREE: INST['error'] = 'المساحة الفارغة بالقرص أقل من 12 غيغا: الذكاء المحلي يحتاج مساحة. المراقبة شغّالة طبيعي بدونه'; return
        zp, tmp, dst = os.path.join(HERE, 'ollama.zip.part'), os.path.join(HERE, 'ollama.new'), os.path.join(HERE, 'ollama'); ok = False
        def hook(have, total):
            INST['mb'] = [have >> 20, total >> 20]
            if total > 0: INST['pct'] = min(98, int(100 * have / total))
        for url in OLLAMA_ZIPS:
            if not fetch_resume(url, zp, hook): continue
            INST.update(status='يفك الملفات ويتأكد منها…', pct=99)
            try:
                shutil.rmtree(tmp, ignore_errors=True)
                with zipfile.ZipFile(zp) as z:
                    if not any(n.replace('\\', '/').lower().rsplit('/', 1)[-1] in ('ollama.exe', 'ollama') for n in z.namelist()): raise ValueError('no ollama')
                    z.extractall(tmp)   # كل ملف ينفحص (CRC): ملف متخرب يوگف هنا
                ok = True; break
            except (zipfile.BadZipFile, ValueError, EOFError):   # ملف متخرب فعلاً: ينمسح وينزل من جديد
                shutil.rmtree(tmp, ignore_errors=True)
                try: os.remove(zp)
                except OSError: pass
            except Exception:   # (مراجعة 2026-12-08) مضاد فايروسات ماسك ملف أو القرص امتلى: الملف الكامل يبقى (ما ننزّل 2 گيگا من جديد)
                shutil.rmtree(tmp, ignore_errors=True)
        if not ok: INST['error'] = 'ملف الذكاء ما نزل كامل (النت قطع). مِرصاد يعيد المحاولة وحده، والمراقبة شغّالة طبيعي'; return
        shutil.rmtree(dst, ignore_errors=True); os.replace(tmp, dst)
        try: os.remove(zp)
        except OSError: pass
        INST.update(status='يشغّل الذكاء…', pct=99)
        if start_ollama(): INST.update(status='انتصب ✓', pct=100)
        else: INST['error'] = 'برنامج الذكاء نزل بس ما اشتغل. مِرصاد يعيد المحاولة وحده، والمراقبة شغّالة طبيعي'
    except Exception as e: INST['error'] = 'ما انتصب: %s' % type(e).__name__
    finally: INST['done'] = True; INST_LOCK.release()


def ollama_up():
    try: urllib.request.urlopen(ollama_url() + '/api/tags', timeout=2); return True
    except Exception: return False
def pull_model(model):
    PULL.update(model=model, status='يبدي…', pct=0, done=False, error='')
    try:
        r = urllib.request.urlopen(urllib.request.Request(ollama_url() + '/api/pull', data=json.dumps({'model': model, 'stream': True}).encode(), headers={'Content-Type': 'application/json'}), timeout=7200)
        for line in r:
            try: j = json.loads(line)
            except Exception: continue
            if j.get('error'): PULL.update(error=j['error'][:200]); break
            if j.get('total'): PULL['pct'] = int(100 * (j.get('completed') or 0) / j['total'])
            PULL['status'] = j.get('status', '')[:80]
            if j.get('status') == 'success': PULL.update(pct=100); break
    except Exception as e: PULL['error'] = 'ما نزل: %s' % type(e).__name__
    PULL['done'] = True

AUTO, AUTO_WAKE = {'state': '', 'on': False, 'err': ''}, threading.Event()
def cfg_auto_ai(): return CFG.get('auto_ai', True) is not False
def ai_log(msg):
    """سجل صغير يمّ البرنامج (mirsad_ai.log): شنو صار بتنصيب الذكاء، حتى المستخدم يرسله إذا علّگ."""
    try:
        p = os.path.join(HERE, 'mirsad_ai.log')
        if os.path.exists(p) and os.path.getsize(p) > 2_000_000:   # (مراجعة 2026-12-08) ما يكبر بلا حد: نبقي آخر نصّه
            with open(p, 'rb') as f: f.seek(-1_000_000, 2); tail = f.read()
            with open(p, 'wb') as f: f.write(tail[tail.find(b'\n') + 1:])
        with open(p, 'a', encoding='utf-8') as f: f.write('%s  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception: pass
def ai_state(st, err=''):
    if AUTO['state'] != st or err: ai_log(st + (' | ' + err if err else ''))
    AUTO['state'] = st; AUTO['err'] = err
def find_ollama():
    c = [shutil.which('ollama')] + ([os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Ollama', 'ollama.exe')] if os.name == 'nt' else []) + [ollama_exe()]
    return next((x for x in c if x and os.path.exists(x)), None)
def start_ollama():
    """Ollama منصّب بس مو شغّال (بعد إعادة تشغيل الحاسبة مثلاً): نشغّله بالخلفية بدون نافذة."""
    exe = find_ollama()
    if not exe: return False
    try: subprocess.Popen([exe, 'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
    except Exception: return False
    t0 = time.time()
    while time.time() - t0 < 40 and not ollama_up(): time.sleep(2)
    return ollama_up()
def auto_ai(delay=int(os.environ.get('MIRSAD_AUTO_AI_DELAY', 25)), retry=int(os.environ.get('MIRSAD_AUTO_AI_RETRY', 600))):
    """(طلب المستخدم: «النموذج ما يتنصب تلقائي، أريده تلقائي بالكامل») كل ما البرنامج يشتغل: إذا الذكاء المحلي جاهز ما نسوي شي؛
    وإلا نشغّل Ollama، وإذا مو منصّب ننصّبه (ويندوز)، وننزّل النموذج اللي يناسب كرت الحاسبة. بلا إنترنت نعيد المحاولة كل 10 دقايق. والصفحة تلكاه وحدها."""
    AUTO['on'] = True
    try: _auto_ai(delay, retry)
    finally: AUTO['on'] = False   # (مراجعة 2026-12-08) لو وقف لأي سبب، «أعد المحاولة» يرجّع يشغّله
def _ai_watch(retry):
    """(مراجعة 2026-12-08) قبل كان أول ما يجهز يطلع ويخلص: إذا Ollama انطفى بعدين (تحديث، نقص ذاكرة) الذكاء يبقى طافي للأبد و«أعد المحاولة»
    ما تسوي شي. هسة يبقى يراقب كل 10 دقايق (أو هسة إذا انضغط الزر)، وإذا راح يرجّع يشغّله."""
    while True:
        AUTO_WAKE.wait(retry); AUTO_WAKE.clear()
        try:
            if ollama_up() and local_model()[0]: continue
            time.sleep(min(20, retry / 30))   # (مراجعة 2026-12-08) جواب واحد متأخر (الحاسبة مشغولة) مو «راح»: نتأكد مرة ثانية
            if ollama_up() and local_model()[0]: continue
        except Exception: pass
        ai_log('lost: Ollama or model gone'); return
def _auto_ai(delay, retry):
    time.sleep(delay)   # البث يشتغل أول
    while True:
        err = ''
        try:
            m, _ = local_model()
            if m: ai_state('ready'); ai_log('model ' + m); _ai_watch(retry); continue
            if not ollama_up():
                ai_state('start')
                if not start_ollama():
                    if os.name != 'nt' and not find_ollama(): ai_state('no_ollama'); return
                    # (مراجعة 2026-12-08) منصّب بس ما يجاوب (مضاد فايروسات، المنفذ مأخوذ، الحاسبة مشغولة): قبل كان ينزّله من جديد (گيگات) كل 10 دقايق
                    if find_ollama(): err = 'برنامج الذكاء منصّب بس ما يجاوب (ممكن مضاد الفايروسات حاجزه أو برنامج ثاني ماخذ مكانه). مِرصاد يعيد المحاولة وحده، والمراقبة شغّالة طبيعي'
                    else: ai_state('install'); install_ollama(); err = INST['error']
            if ollama_up():
                m, _ = local_model()
                if not m:
                    ai_state('pull'); want = CFG.get('local_model') or pick_model(gpu_info()['vram_gb']); ai_log('pull ' + want); pull_model(want); err = PULL['error']
                m, _ = local_model()
                if m: ai_state('ready'); ai_log('model ' + m); _ai_watch(retry); continue
            elif not err: err = 'برنامج الذكاء ما اشتغل'
        except Exception as e: err = 'خطأ: %s' % type(e).__name__
        ai_state('wait', err or 'ما اكتمل'); AUTO_WAKE.wait(retry); AUTO_WAKE.clear()


CASEF, CASES_LOCK, DAY_RE, SCAN_T, IDX = {}, threading.Lock(), re.compile(r'\d{4}-\d{2}-\d{2}$'), {}, {'ready': False}
CASE_KEYS = ('id', 'cam', 'cam_name', 'zone_name', 'kind', 'status', 'truth', 'resolution', 'resolved_by', 't_start', 'note', 'sig', 'rule', 'rule_name', 'trial', 't_end', 'vidId', 'box', 'fmem', 'p')
# فهرس الحالات بالذاكرة. (خلل ميداني 2026-12) القائمة كانت تقرا «أحدث مجلد» بالاسم ومجلد vid يجي قبل الأيام فتفرغ، وكانت تعيد قراءة
# كل الملفات بصورها كل 5 ثواني. و(خلل ميداني ثاني، نفس اليوم) قراءة ملفات الحالات الكبيرة داخل الجسر تاخذ وقت المعالجة من خيوط البث
# فالكاميرات تتأخر وتنعاد. لذلك: الطلبات ما تلمس القرص أبداً (تقرا الذاكرة فقط)؛ كل حالة ينكتب يمّها ملف صغير «‎.idx» (ملخص بلا صور)
# وصورة «‎.jpg»، فما ينقرا الملف الكبير إلا مرة وحدة بالعمر، وبالخلفية وبتمهّل (ملف ثم استراحة).
def case_put(e, f, mt=None, side=True):
    """يدخّل حالة مقروءة للفهرس، ويكتب ملفّيها الصغيرين. يرجّع السطر."""
    import base64
    if not isinstance(e, dict) or not e.get('id'): return None
    if mt is None:
        try: mt = os.stat(f).st_mtime_ns
        except OSError: return None
    ai = e.get('ai'); u = e.get('img_c') or e.get('img_a') or ''; m = re.match(r'data:(image/[\w.+-]+);base64,', u) if isinstance(u, str) else None
    clip = e.get('clip') if isinstance(e.get('clip'), dict) else {}
    row = {k: e.get(k) for k in CASE_KEYS} | {'img': ('/cases/img?id=%s&v=%d' % (urllib.parse.quote(str(e['id'])), mt // 1000000)) if m else '',
           'ai': {k: ai.get(k) for k in ('verdict', 'summary', 'confidence', 'model')} if isinstance(ai, dict) else None}
    row['sig'] = e.get('sig') or '|'.join(str(v or '') for v in (e.get('status'), e.get('truth'), e.get('resolution'), clip.get('path')))   # نفس توقيع الصفحة: ملف قديم بلا توقيع ما ينعاد إرساله
    if side:
        try:
            if m: open(f[:-5] + '.jpg', 'wb').write(base64.b64decode(u[m.end():]))
            tmp = f[:-5] + '.idx.tmp'; json.dump(row | {'mt': mt}, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, f[:-5] + '.idx')
        except Exception: pass
    row = row | {'_fp': f, '_mt': mt}
    with CASES_LOCK: CASEF[f] = row
    return row
REFRESH_LOCK = threading.Lock()
def cases_refresh(days=31, old_every=300, pause=0.03):
    with REFRESH_LOCK: return _cases_refresh(days, old_every, pause)   # (مراجعة 2026-12-08) التدريب الليلي والحلقة ما يقرون القرص بنفس الوقت
def _cases_refresh(days=31, old_every=300, pause=0.03):
    """يطابق الفهرس مع القرص: مجلد اليوم كل مرة، والأيام السابقة كل 5 دقايق. الملف الكبير ينقرا فقط إذا ماكو ملخص «‎.idx» مطابق."""
    root = os.path.join(HERE, 'نسخة مرصاد')
    try: dirs = sorted((x for x in os.listdir(root) if DAY_RE.match(x)), reverse=True)[:days]
    except OSError: dirs = []
    keep = set(os.path.join(root, x) for x in dirs)
    for n, day in enumerate(dirs):
        d = os.path.join(root, day)
        if n and time.time() - SCAN_T.get(d, 0) < old_every: continue
        SCAN_T[d] = time.time(); seen = set()
        try: names = os.listdir(d)
        except OSError: continue
        for fn in names:
            if fn.startswith('clip_') and fn.endswith(('.mp4', '.webm')) and not fn.endswith('.tmp.mp4'):
                k = fn[5:].rsplit('.', 1)[0]
                if fn.endswith('.mp4') or k not in CLIPF: CLIPF[k] = os.path.join(d, fn)
                continue
            if not (fn.startswith('case_') and fn.endswith('.json')): continue
            f = os.path.join(d, fn); seen.add(f)
            try: mt = os.stat(f).st_mtime_ns
            except OSError: continue
            if f in CASEF and CASEF[f]['_mt'] == mt: continue
            try:
                r = json.load(open(f[:-5] + '.idx', encoding='utf-8'))
                if r.get('mt') == mt and r.get('id') and 'fmem' in r:   # ملخص قديم بلا «fmem» (قبل 2026-12-08) = نعيد قراءته مرة
                    r.pop('mt', None)
                    with CASES_LOCK: CASEF[f] = r | {'_fp': f, '_mt': mt}
                    continue
            except Exception: pass
            try: case_put(json.load(open(f, encoding='utf-8')), f, mt)
            except Exception: pass
            if pause: time.sleep(pause)   # ما نخنگ خيوط البث
        with CASES_LOCK:
            for f in [f for f in CASEF if os.path.dirname(f) == d and f not in seen]: del CASEF[f]
    with CASES_LOCK:
        for f in [f for f in CASEF if os.path.dirname(f) not in keep]: del CASEF[f]
    IDX['ready'] = True
GONE = {'d': None}
def gone_ids():
    """(مراجعة 2026-12-08) حالات انمسحت من «نسخة مرصاد» (أو انتقلت لـ«مؤكدة»): {id: [اليوم, الكاميرا]}. الكاميرات تعيد إرسال كل حالة مفتوحة
    ما تلگاها عند الجسر، فبدون هالقائمة الحالة القديمة المنمسحة كانت ترجع تنكتب بمجلد اليوم (وتاخذ القرص) وتنمسح وترجع."""
    if GONE['d'] is None:
        d = json_read(os.path.join(HERE, 'نسخة مرصاد', 'gone.json'), {})
        GONE['d'] = d if isinstance(d, dict) else {}
    return GONE['d']
def archive_prune(now=None):
    """(مراجعة 2026-12-08) «نسخة مرصاد» ما كانت تنمسح أبد: كل حالة بصورها + مقطعها (~1 ميگا)، 9 كاميرات بوضع الاختبار = 10-30 گيگا بالشهر،
    والقرص يتعبّى وكلشي يوگف بصمت. هسة: الأيام الأقدم من keep_days (افتراضياً 90) تنمسح، وإذا القرص باقي بيه أقل من 5 گيگا تنمسح
    أقدم الأيام (مو آخر 14 يوم) لحد ما يصير 8. السرقات المؤكدة (حكمت عليها ✓) ما تنمسح: تنتقل لمجلد «مؤكدة» بنفس اليوم."""
    root = os.path.join(HERE, 'نسخة مرصاد'); now = now or time.time()
    try: days = sorted(x for x in os.listdir(root) if DAY_RE.match(x))
    except OSError: return []
    keep = max(14, int(CFG.get('keep_days') or 90)); today = time.strftime('%Y-%m-%d', time.localtime(now))
    age = lambda x: (time.mktime(time.strptime(today, '%Y-%m-%d')) - time.mktime(time.strptime(x, '%Y-%m-%d'))) / 86400
    free = lambda: shutil.disk_usage(root).free / 1e9
    gone = []
    for i, day in enumerate(days):
        # ساعة الحاسبة غلط (بطارية اللوحة خلصانة، أو انضبطت بالغلط لسنة جاية): كل الأيام تبين «قديمة» وكانت تنمسح كلها. هسة ما ينمسح يوم
        # إلا وبعده 14 يوم مسجّل على الأقل، فالساعة الغلط تحتاج أسبوعين قبل ما تلمس شي (والتقرير اليومي يبيّن التاريخ).
        if len(days) - 1 - i < 14: break
        try: low = free() < float(os.environ.get('MIRSAD_MIN_FREE_GB') or 5) or (gone and free() < 8)
        except OSError: low = False
        if not (age(day) > keep or (low and age(day) > 14)): continue
        d = os.path.join(root, day)
        try:
            for fn in os.listdir(d):   # نحفظ المؤكدة قبل المسح
                if not (fn.startswith('case_') and fn.endswith('.json')): continue
                try: r = json.load(open(os.path.join(d, fn[:-5] + '.idx'), encoding='utf-8'))
                except Exception:
                    try: r = json.load(open(os.path.join(d, fn), encoding='utf-8'))
                    except Exception: continue
                gone_ids()[fn[5:-5]] = [day, str(r.get('cam') or '')]
                if r.get('truth') and r.get('truth') != 'false' and r.get('resolution') != 'sold':   # علبة طلعت (بيع) مو دليل سرقة
                    dst = os.path.join(root, 'مؤكدة', day); os.makedirs(dst, exist_ok=True); cid = fn[5:-5]
                    for g in os.listdir(d):
                        if g.split('.', 1)[0] in ('case_' + cid, 'clip_' + cid): shutil.move(os.path.join(d, g), os.path.join(dst, g))
            shutil.rmtree(d, ignore_errors=True); gone.append(day)
        except OSError: continue
    if gone:
        dead = set(os.path.join(root, x) for x in gone)
        with CASES_LOCK:
            for f in [f for f in CASEF if os.path.dirname(f) in dead]: del CASEF[f]
        for k in [k for k, f in CLIPF.items() if os.path.dirname(f) in dead]: CLIPF.pop(k, None)
        for k in [k for k in SCAN_T if k in dead]: SCAN_T.pop(k, None)
        g = gone_ids()
        if len(g) > 60000:
            for k in sorted(g, key=lambda k: g[k][0])[:len(g) - 60000]: del g[k]
        try: json_write(os.path.join(root, 'gone.json'), g)
        except OSError: pass
        cam_log('[أرشيف] انمسحت أيام قديمة من «نسخة مرصاد»: %s (السرقات المؤكدة انحفظت بمجلد «مؤكدة»)' % ', '.join(gone))
    return gone
def cases_loop():
    tp = 0
    while True:
        if time.time() - tp > 3600:
            tp = time.time()
            try:
                with REFRESH_LOCK: archive_prune()
            except Exception: pass
        try: cases_refresh()
        except Exception: pass
        time.sleep(float(os.environ.get('MIRSAD_CASES_TICK') or 20))
def cases_scan(days=31):
    with CASES_LOCK:
        by = {}
        for r in CASEF.values():
            if r['id'] not in by or by[r['id']]['_mt'] < r['_mt']: by[r['id']] = r
        return list(by.values())
# مقاطع التنبيهات: (شكوى ميدانية 2026-12: «الفيديوهات بأغلب التنبيهات ما تشتغل وتحمّل، وإذا اشتغلت تعلّگ وطويلة، والبث يقطّع»).
# القديم: كل بلاطة تعيد رسم صور الحدث صورة صورة بالوقت الحقيقي وتسجلها VP9 بالمتصفح: مقطع 30 ث = 30 ث ترميز ثقيل لكل تنبيه (وبوضع الاختبار
# التنبيهات متواصلة)، والناتج webm بلا مدة ولا فهرس (يحمّل وما يتقدّم، وتليكرام ما يشغّله). الجديد: البلاطة ترسل صور الحدث مرة وحدة، و ffmpeg
# يطلع MP4 (H.264، faststart) بثانية أو ثنتين بخيطين فقط، مقطع واحد بكل مرة. المربع والنافذة المكبّرة مثل قبل.
CLIPF, CLIP_LOCK, CLIP_ID = {}, threading.Lock(), re.compile(r'[\w-]{1,60}')
def clip_frames(body):
    """صور الحدث: كل صورة مسبوقة بطولها (4 بايت)"""
    out, i = [], 0
    while i + 4 <= len(body) and len(out) < 700:
        n = int.from_bytes(body[i:i + 4], 'big'); i += 4
        if n <= 0 or i + n > len(body): break
        if body[i:i + 2] == SOI: out.append(body[i:i + n])
        i += n
    return out
def clip_make(cid, frames, fps=10, box=None, cut=0, day=None):
    """يرجّع مسار clip_<id>.mp4 أو None. box = (x, y, w, h) نسب من الصورة؛ cut = رقم أول صورة «بعد» الحدث (المربع يصير أحمر)."""
    if len(frames) < 4: return None
    d = os.path.join(HERE, 'نسخة مرصاد', day or time.strftime('%Y-%m-%d')); os.makedirs(d, exist_ok=True)
    out = os.path.join(d, 'clip_%s.mp4' % cid); tmp = out + '.tmp.mp4'
    vf, graph = ['scale=trunc(iw/2)*2:trunc(ih/2)*2'], ''
    if box:
        x, y, w, h = [max(0.0, min(1.0, float(v))) for v in box]; cx, cy = x + w / 2, y + h / 2
        sw, sh = min(1.0, max(w * 2, 0.12)), min(1.0, max(h * 2, 0.12)); sx, sy = max(0.0, min(1 - sw, cx - sw / 2)), max(0.0, min(1 - sh, cy - sh / 2))
        bx = "x=iw*%.4f:y=ih*%.4f:w=iw*%.4f:h=ih*%.4f:t=4" % (x, y, w, h)
        vf += ["drawbox=%s:color=0xf0a020:enable='lt(n,%d)'" % (bx, cut), "drawbox=%s:color=0xe53e3e:enable='gte(n,%d)'" % (bx, cut)]
        if sw < 0.7:   # نافذة مكبّرة للمكان بالزاوية البعيدة عنه
            ox = '16' if cx > 0.5 else 'W-w-16'; oy = '16' if cy > 0.5 else 'H-h-16'
            graph = ','.join(vf) + ",split[m][z];[z]crop=iw*%.4f:ih*%.4f:iw*%.4f:ih*%.4f,scale=trunc(iw*%.4f/2)*2:-2,drawbox=x=0:y=0:w=iw:h=ih:color=white:t=3[zz];[m][zz]overlay=%s:%s" % (sw, sh, sx, sy, 0.36 / sw, ox, oy)
    with CLIP_LOCK:   # مقطع واحد بكل مرة: عشرة تنبيهات سوا ما تاخذ المعالج من البث
        for enc in (['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '27'], ['-c:v', 'mpeg4', '-q:v', '6']):
            try:
                r = subprocess.run([FFMPEG, '-nostdin', '-loglevel', 'error', '-y', '-threads', '2', '-f', 'image2pipe', '-framerate', str(max(1, min(30, int(fps)))), '-c:v', 'mjpeg', '-i', 'pipe:0',
                                    *(['-filter_complex', graph] if graph else ['-vf', ','.join(vf)]), *enc, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-an', tmp],
                                   input=b''.join(frames), capture_output=True, timeout=120, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if r.returncode == 0 and os.path.getsize(tmp) > 1000: os.replace(tmp, out); CLIPF[cid] = out; return out
            except Exception: pass
        try: os.remove(tmp)
        except OSError: pass
    return None
# (طلب المستخدم 2026-12: «خليه يصنع لكل حالة فيديو، بس لما أدخل على قائمة التنبيهات أو التفاصيل يتوقف عن إنشاء المقاطع»)
# الجدار يدگ «hold» كل كم ثانية وهو بالقائمة أو بنافذة تنبيه؛ المقاطع اللي توصل بهالوقت تنحفظ صورها على القرص وتنتظر، وتنصنع أول ما يطلع.
# الحالة المفتوحة نفسها تنصنع فوراً (وإلا المستخدم يفتح تنبيه حتى يشوف مقطعه والمقطع واگف بسببه).
CLIP_HOLD = {'t': 0.0, 'now': '', 'wait': 0}
TEACH_Q, TEACH_LOCK = [], threading.Lock()
def clip_held(cid): return time.time() - CLIP_HOLD['t'] < 12 and CLIP_HOLD['now'] != cid
def clip_job(cid, body, fps, box, cut, day):
    """يصنع المقطع، وإذا المستخدم بالقائمة ينتظر (لحد 20 دقيقة) والصور على القرص مو بالذاكرة"""
    frames = clip_frames(body)
    if len(frames) < 4: return None
    if clip_held(cid):
        d = os.path.join(HERE, 'نسخة مرصاد', day or time.strftime('%Y-%m-%d')); os.makedirs(d, exist_ok=True); job = os.path.join(d, 'clip_%s.job' % cid)
        try:
            open(job, 'wb').write(body); frames = body = None; CLIP_HOLD['wait'] += 1; t0 = time.time()
            try:
                while clip_held(cid) and time.time() - t0 < 1200: time.sleep(0.5)
            finally: CLIP_HOLD['wait'] -= 1
            frames = clip_frames(open(job, 'rb').read())
        except OSError: return None
        finally:
            try: os.remove(job)
            except OSError: pass
    return clip_make(cid, frames, fps, box, cut, day)
def clip_path(cid):
    f = CLIPF.get(cid)
    return f if f and os.path.isfile(f) else None
def strip_img(v, depth=0):
    """نسخة من الحالة بلا صور: أي مفتاح يبدي بـ img، وأي نص طويل أو data: ينحذف (الملف يطلع برا الحاسبة بيد المستخدم، فلا صورة من المحل بيه)"""
    if isinstance(v, dict): return {k: strip_img(x, depth + 1) for k, x in v.items() if not str(k).startswith('img') and depth < 6}
    if isinstance(v, list): return [strip_img(x, depth + 1) for x in v[:400]] if depth < 6 else []
    if isinstance(v, str): return '' if v.startswith('data:') or len(v) > 1500 else v
    return v
def cases_export(days=31, limit=3000):
    rows = sorted(cases_scan(), key=lambda r: -(r.get('t_start') or 0)); t0 = time.time() - days * 86400; out = []
    for r in rows:
        if len(out) >= limit or (r.get('t_start') or 0) < t0: break
        try: e = json.load(open(r['_fp'], encoding='utf-8'))
        except Exception: continue
        e = strip_img(e)
        if isinstance(e.get('clip'), dict): e['clip'] = {'has': True}
        out.append(e); time.sleep(0.005)   # ملفات الحالات كبيرة (بيها صور): نتنفس بين ملف وملف حتى البث ما يتأثر
    g = gpu_info()
    return {'mirsad_export': 1, 'made': time.strftime('%Y-%m-%d %H:%M:%S'), 'days': days, 'images': False, 'count': len(out), 'stats_week': case_stats(rows, 7), 'model': local_model()[0] or '',
            'gpu': g, 'load': load_state(), 'vid_train': vt_state(), 'rules': rules_state().get('rules', []), 'learn': learn_state(), 'diag': diag_text(), 'cases': out}
def learn_state():
    """(شكوى: «صارلي أدرّبه 3 أيام وما أحس بفرق») شنو تعلّم مِرصاد فعلاً من ✓/✗: من التخزين المشترك (اللي تكتبه الكاميرات)، بلا صور."""
    def js(k, d):
        try: return json.loads(STORE['d'].get(k) or 'null') or d
        except Exception: return d
    L, now = js('haris_learn', {}), time.time(); app_file()
    st = {'company': os.path.basename(APP['fp'] or '') == 'mirsad.html', 'n': int(L.get('n') or 0), 'n_ai': int(L.get('nAi') or 0), 'mem_hits': int(L.get('memHits') or 0),
          'rows': len(js('haris_rows', [])), 'need': 30, 'fits': (L.get('fits') or [])[-5:], 'mem': len([m for m in js('haris_fmem', []) if isinstance(m, dict) and now - (m.get('t') or 0) < 30 * 86400])}
    cau = []
    for k, z in (L.get('zones') or {}).items():
        fp = [t for t in z.get('fp') or [] if now - t < 14 * 86400]; tp = [t for t in z.get('tp') or [] if now - t < 14 * 86400]
        if len(fp) >= 3 and len(fp) >= 3 * len(tp): cau.append(k.split(':')[0])
    names = {c['id']: c.get('name', c['id']) for c in CFG.get('cameras', []) if isinstance(c, dict) and 'id' in c}
    st['cautious'] = sorted({names.get(c, c) for c in cau})
    ign = pend = 0
    for k, v in STORE['d'].items():
        if not k.startswith('haris_zones'): continue
        try: Z = json.loads(v)
        except Exception: continue
        for z in Z if isinstance(Z, list) else []:
            for g in (z.get('ign') or []) if isinstance(z, dict) else []:
                if (g.get('n') or 0) >= 2: ign += 1
                else: pend += 1
    st['ign'], st['ign_wait'] = ign, pend
    return st
def case_row(r): return {k: v for k, v in r.items() if k[0] != '_'} | ({'clip': 1} if r.get('id') in CLIPF else {})
def cases_summary(days=1, limit=1500, rows=None):
    # القائمة = كل حالة مفتوحة (تنبيه أو ضمن المهلة) من أي يوم بآخر شهر + كل حالات آخر 24 ساعة. (كانت «اليوم» فقط: بلاطة حمراء
    # على تنبيه من البارحة وما إله أثر بالقائمة.)
    lim = time.time() - days * 86400
    out = [case_row(r) for r in (cases_scan() if rows is None else rows) if (r.get('t_start') or 0) >= lim or r.get('status') in ('incident', 'pending')]
    out.sort(key=lambda c: -(c.get('t_start') or 0)); return out[:limit]
def case_stats(rows, days=1):
    # مؤشر الصح والخطأ: من أحكام الموظف (✓ / ✗) على الحالات. اليوم (24 ساعة) وآخر أسبوع، ولكل كاميرا ولكل نوع (تقرير نسبة الخطأ لكل وظيفة).
    lim = time.time() - days * 86400; z = lambda: {'ok': 0, 'bad': 0}
    st = {'day': z() | {'wait': 0, 'miss': 0}, 'week': z(), 'cams': {}, 'kinds': {}}
    for r in rows:
        today = (r.get('t_start') or 0) >= lim; tr = r.get('truth')
        if r.get('kind') == 'missed':
            if today: st['day']['miss'] += 1
            continue
        if not tr:
            if today: st['day']['wait'] += 1
            continue
        k = 'bad' if tr == 'false' else 'ok'; st['week'][k] += 1
        st['kinds'].setdefault('🧩 ' + str(r.get('rule_name') or '') if r.get('kind') == 'rule' else r.get('kind') or '?', z())[k] += 1
        st['cams'].setdefault(r.get('cam_name') or r.get('cam') or '?', z())[k] += 1
        if today: st['day'][k] += 1
    return st
def case_img(cid):
    import base64
    for r in cases_scan():
        if r['id'] == cid:
            try: return ('image/jpeg', open(r['_fp'][:-5] + '.jpg', 'rb').read())
            except OSError: pass
            try:
                e = json.load(open(r['_fp'], encoding='utf-8')); u = e.get('img_c') or e.get('img_a') or ''
                m = re.match(r'data:(image/[\w.+-]+);base64,', u)
                return (m.group(1), base64.b64decode(u[m.end():])) if m else None
            except Exception: return None
    return None


def pick_page():
    # شاشة الاختيار: قبل الجدار المستخدم يختار الكاميرات من صورها المصغّرة، وعددها يحدد حصة كل وحدة (أقل = أدق وأسلس)
    return ("""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>مِرصاد · اختيار الكاميرات</title>
<style>*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#e8ecf5;font-family:"Segoe UI",Tahoma,Arial,sans-serif}
#top{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:10px;padding:10px 14px;background:#111a33;flex-wrap:wrap}#top b{font-size:17px}.sp{flex:1}
#go{background:#22c55e;color:#06142e;border:0;border-radius:10px;padding:10px 24px;font:inherit;font-size:16px;font-weight:700;cursor:pointer}#go:disabled{background:#33415f;color:#8391b0;cursor:default}
.lk{background:#1d2a4d;color:#e8ecf5;border:1px solid #2c3d6b;border-radius:8px;padding:6px 12px;font:inherit;font-size:13px;cursor:pointer;text-decoration:none}
#q{color:#9fb0d0;font-size:13.5px}#auto{color:#ffd166;font-size:13.5px}
#g{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px;padding:12px 14px 30px}
.c{position:relative;border:3px solid #2c3d6b;border-radius:10px;overflow:hidden;background:#000;cursor:pointer;aspect-ratio:16/9;user-select:none}
.c img{width:100%;height:100%;object-fit:cover;display:block;opacity:.5}.c.on{border-color:#22c55e}.c.on img{opacity:1}
.c b{position:absolute;bottom:0;right:0;left:0;background:#000a;padding:4px 8px;font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.c i{position:absolute;top:6px;right:6px;width:30px;height:30px;border-radius:50%;background:#000a;border:2px solid #fff8;display:flex;align-items:center;justify-content:center;font-style:normal;font-size:18px;color:transparent}
.c.on i{background:#22c55e;border-color:#22c55e;color:#06142e}
</style></head><body>
<div id="top"><b>اختَر الكاميرات اللي تراقبها</b><span id="q"></span><span id="auto"></span><span class="sp"></span>
<button class="lk" id="all">الكل</button><button class="lk" id="none">ولا وحدة</button><a class="lk" href="/setup">⚙ جهاز التسجيل</a><button id="go" disabled>اختَر كاميرا</button></div>
<div id="old" hidden style="padding:8px 14px;color:#ffd166;font-size:13px">ملف mirsad.html اللي يمّ البرنامج قديم وما راح ينستخدم. المراقبة تشتغل طبيعي؛ نزّل المجلد الجديد حتى يرجع «الحكم الذكي».</div>
<div id="g"></div>
<script>
let L=[], TM=null, N=0; const g=document.getElementById('g'), go=document.getElementById('go');
const E=t=>String(t||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function show(){ const n=L.filter(c=>c.on).length; go.disabled=!n; go.textContent=n?'▶ ابدأ المراقبة ('+n+')':'اختَر كاميرا';
  document.getElementById('q').textContent=!n?'كل ما قلّ العدد زادت الدقة والسلاسة':n<=2?'أعلى دقة وسلاسة':n<=4?'دقة عالية':'دقة أقل: الحاسبة تتقسّم على '+n+' كاميرا'; }
function stopAuto(){ if(TM){ clearInterval(TM); TM=null; } document.getElementById('auto').textContent=''; }
async function start(){ stopAuto(); go.disabled=true; go.textContent='… يشغّل';
  try{ const r=await fetch('/pick',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:L.filter(c=>c.on).map(c=>c.id)})}); if(r.ok){ location.href='/cameras'; return; } }catch(e){}
  alert('ما انحفظ الاختيار. تأكد أن برنامج مِرصاد شغّال.'); show(); }
function thumbs(){ const q=[...g.querySelectorAll('img')]; const next=()=>{ const im=q.shift(); if(!im) return; im.onload=next; im.onerror=()=>{ im.style.visibility='hidden'; next(); }; im.src=im.dataset.src; }; for(let i=0;i<3;i++) next(); }
async function load(){ let j; try{ j=await (await fetch('/pick.json',{cache:'no-store'})).json(); }catch(e){ g.textContent='برنامج مِرصاد مو شغّال على هاي الحاسبة.'; return; }
  L=j.cameras||[]; if(!L.length){ location.replace('/setup'); return; }
  if(j.old_page) document.getElementById('old').hidden=false;
  g.innerHTML=L.map((c,i)=>'<div class="c'+(c.on?' on':'')+'" data-i="'+i+'"><img alt="" data-src="/pick/thumb?id='+encodeURIComponent(c.id)+'"><i>✓</i><b>'+E(c.name)+'</b></div>').join(''); show(); thumbs();
  // تشغيل البرنامج وحده (بعد إعادة تشغيل الحاسبة مثلاً): يكمل بآخر اختيار بعد 15 ثانية إذا ما أحد لمس شي، حتى المراقبة ما تبقى واگفة
  if(/[?&]auto=1/.test(location.search) && j.chosen && L.some(c=>c.on)){ N=15; const a=document.getElementById('auto'); const f=()=>{ a.textContent='تبدي بآخر اختيار بعد '+N+' ث (اضغط أي كاميرا للتغيير)'; if(N--<=0) start(); }; f(); TM=setInterval(f,1000); } }
g.onclick=ev=>{ const el=ev.target.closest('.c'); if(!el) return; stopAuto(); const c=L[el.dataset.i]; c.on=!c.on; el.classList.toggle('on',c.on); show(); };
function setAll(v){ stopAuto(); L.forEach(c=>c.on=v); g.querySelectorAll('.c').forEach(el=>el.classList.toggle('on',v)); show(); }
document.getElementById('all').onclick=()=>setAll(true); document.getElementById('none').onclick=()=>setAll(false); go.onclick=start;
const hb=()=>fetch('/hb?wall=1',{cache:'no-store'}).catch(()=>{}); hb(); setInterval(hb,15000); load();
</script></body></html>""").encode()


def wall_page():
    # جدار الكاميرات: كل كاميرا مختارة بلاطة ثابتة بمكانها بيها الفيديو فقط، وبداخلها مِرصاد نفسه (البث + المحرك) بإطار له عنوانه الخاص.
    # لون إطار البلاطة هو اللي يحچي (أخضر طبيعي، أصفر ضمن المهلة، أحمر تنبيه)، وزر «التنبيهات» يعرض تنبيهات كل الكاميرات بقائمة وحدة بيها ✓ / ✗
    return ("""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>مِرصاد · جدار الكاميرات</title>
<style>*{box-sizing:border-box}html,body{height:100%;margin:0}body{background:#0b1020;color:#e8ecf5;font-family:"Segoe UI",Tahoma,Arial,sans-serif;display:flex;flex-direction:column;overflow:hidden}
#top{display:flex;align-items:center;gap:8px;padding:6px 10px;background:#111a33;flex:none;font-size:14px}#top b{font-size:15px}#top .sp{flex:1}#sum{color:#9fb0d0;font-size:13px}#lg{color:#9fb0d0;font-size:12.5px;white-space:nowrap}#ld{color:#9fb0d0;font-size:12.5px;white-space:nowrap;cursor:pointer;border:1px solid #2c3d6b;border-radius:99px;padding:1px 9px}#ld.hot{color:#06142e;background:#f5c518;border-color:#f5c518;font-weight:700}
#top button,#top a{background:#1d2a4d;color:#e8ecf5;border:1px solid #2c3d6b;border-radius:8px;padding:5px 11px;font:inherit;font-size:13px;cursor:pointer;text-decoration:none;white-space:nowrap}#top button.on{background:#22c55e;color:#06142e;border-color:#22c55e}#top button.amb{background:#f5c518;color:#06142e;border-color:#f5c518;font-weight:700}
#top .cn{background:#ef4444;color:#fff;border-radius:99px;padding:0 7px;margin-inline-start:4px;font-weight:700}
#main{flex:1;display:flex;min-height:0}#wall{flex:1;min-width:0;display:grid;gap:4px;padding:4px;background:#000}
.t{position:relative;border:4px solid #5b6577;border-radius:8px;overflow:hidden;background:#000;min-width:0;min-height:0}.t iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:#000}
.t b{position:absolute;bottom:4px;right:6px;background:#000a;color:#fff;font-size:12.5px;border-radius:6px;padding:1px 8px;pointer-events:none;max-width:90%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.t i{position:absolute;top:4px;right:6px;background:#000b;color:#ffd166;font-size:12px;font-style:normal;border-radius:6px;padding:1px 8px;pointer-events:none;max-width:92%}.t i:empty{display:none}
.t.a-green{border-color:#22c55e}.t.a-yellow{border-color:#f5c518}.t.a-red{border-color:#ef4444;animation:blink 1s infinite}@keyframes blink{50%{border-color:#7f1d1d}}
.t.zoom{position:fixed;inset:0;z-index:20;border-radius:0}.t.zoom b{font-size:15px}
#side{width:340px;flex:none;background:#111a33;overflow:auto;padding:8px;display:none}#side.on{display:block}#side h2{font-size:14px;margin:2px 0 8px}
.c{padding:8px 0;border-top:1px solid #24345c;font-size:13px}.c img{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:8px;display:block;cursor:zoom-in;background:#000}.c b{display:block;margin-top:5px;font-size:13.5px}.c small{color:#9fb0d0}
.bt{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.bt .why{flex-basis:100%;font-size:12px;color:#9fb0d0}.bt button{flex:1 1 30%;border:0;border-radius:8px;padding:7px 4px;font:inherit;font-size:13px;font-weight:700;cursor:pointer}.bt .y{background:#22c55e;color:#06142e}.bt .n{background:#7f1d1d;color:#fff}.bt .o{background:#1d2a4d;color:#e8ecf5;border:1px solid #2c3d6b;font-weight:400}.bt a{flex:1;border-radius:8px;padding:7px 4px;font-size:13px}
#vw{position:fixed;inset:0;z-index:40;background:#000d;display:none;align-items:center;justify-content:center;flex-direction:column;gap:10px;padding:14px}#vw.on{display:flex}#vw img,#vw video{max-width:100%;max-height:calc(100% - 110px);border-radius:10px}#vw video{background:#000}#vw p{margin:0;font-size:15px;text-align:center;white-space:pre-line}#vw .bt{width:min(560px,100%)}#vw .bt button{font-size:15px;padding:10px}
#empty{margin:auto;text-align:center;color:#9fb0d0;font-size:15px;line-height:2}#empty a{color:#7dd3fc}
#aib{position:fixed;top:44px;left:10px;z-index:45;width:min(420px,92vw);background:#111a33;border:1px solid #2c3d6b;border-radius:12px;padding:12px 14px;font-size:13.5px;line-height:1.7;display:none;box-shadow:0 10px 30px #000a}#aib.on{display:block}#aib p{margin:6px 0}#acb{position:fixed;top:44px;left:10px;z-index:45;width:min(440px,92vw);max-height:84vh;overflow:auto;background:#111a33;border:1px solid #2c3d6b;border-radius:12px;padding:12px 14px;font-size:13.5px;line-height:1.7;display:none;box-shadow:0 10px 30px #000a}#acb .lrn{background:#0b1430;border:1px solid #2c3d6b;border-radius:10px;padding:8px 10px;margin-bottom:10px}#acb .lrn p{margin:4px 0}#acb .lrn small{color:#9fb0d0}#acb .bad{color:#f5c518;font-weight:700}#acb.on{display:block}#rb{position:fixed;top:44px;left:10px;z-index:46;width:min(560px,94vw);max-height:86vh;overflow:auto;background:#111a33;border:1px solid #2c3d6b;border-radius:12px;padding:12px 14px;font-size:13.5px;line-height:1.7;display:none;box-shadow:0 10px 30px #000a}#rb.on{display:block}#rb p{margin:6px 0;color:#9fb0d0}#rb input,#rb textarea,#rb select{width:100%;background:#0b1020;color:#e8ecf5;border:1px solid #2c3d6b;border-radius:8px;padding:7px 9px;font:inherit;font-size:13.5px;margin:3px 0}#rb textarea{height:58px;resize:vertical}#rb .row{display:flex;gap:8px;align-items:center}#rb .row>*{flex:1}#rb .chips{display:flex;flex-wrap:wrap;gap:5px;margin:6px 0}#rb .chips button,#rl .rr button{background:#1d2a4d;color:#e8ecf5;border:1px solid #2c3d6b;border-radius:99px;padding:3px 10px;font:inherit;font-size:12.5px;cursor:pointer}#rl .rr{border-top:1px solid #24345c;padding:7px 0}#rl .rr b{display:block}#rl .rr small{color:#9fb0d0;display:block}#rl .rr .m{display:inline-block;border-radius:99px;padding:0 8px;font-size:12px;margin-inline-start:6px}#rl .m.trial{background:#f5c518;color:#06142e}#rl .m.on{background:#22c55e;color:#06142e}#rl .m.off{background:#33415f}#rt{margin:8px 0;padding:8px 10px;border-radius:8px;background:#0b1020;display:none}#rt.on{display:block}#rt .ra{display:flex;gap:10px;align-items:flex-start;padding:6px 0;border-top:1px solid #24345c}#rt .ra:first-child{border-top:0}#rt .ra img{width:150px;max-width:40%;border-radius:6px;flex:none}#rt .ra b{font-size:17px}#rt .a-yes{color:#fbbf24}#rt .a-no{color:#e8ecf5}#rt .a-unclear{color:#9fb0d0}#rt small{color:#9fb0d0}#rq{font-size:15px!important}#acb table{width:100%;border-collapse:collapse;margin:8px 0}#acb td,#acb th{padding:3px 6px;border-bottom:1px solid #24345c;text-align:start}#acb th{color:#9fb0d0;font-weight:400;font-size:12.5px}#acb p{margin:6px 0;color:#9fb0d0}.ag{color:#4ade80;font-weight:700}.ar{color:#f87171;font-weight:700}#acc small{color:#9fb0d0}#ch{color:#9fb0d0;font-size:12.5px;margin:0 0 6px}#pz{display:none;position:fixed;bottom:10px;left:50%;transform:translateX(-50%);z-index:40;background:#f5c518;color:#06142e;font-weight:700;padding:6px 14px;border-radius:999px;font-size:13px;box-shadow:0 2px 10px rgba(0,0,0,.5)}body.paused #pz{display:block}body.paused .t:not(.zoom){opacity:.6}
#fresh{width:100%;margin:0 0 8px;background:#f5c518;color:#06142e;border:0;border-radius:8px;padding:8px;font:inherit;font-weight:700;cursor:pointer}#more{width:100%;margin:10px 0;background:#1d2a4d;color:#e8ecf5;border:1px solid #2c3d6b;border-radius:8px;padding:8px;font:inherit;cursor:pointer}.c .ai{display:block;color:#c4b5fd;font-size:12.5px;margin-top:2px}
#qrb{display:none;width:min(720px,100%);background:#111a33;border:1px solid #2c3d6b;border-radius:10px;padding:8px 12px;font-size:14px}#vw.qr #qrb{display:block}#qrb small{color:#9fb0d0}#qrb .pg{height:6px;background:#24345c;border-radius:4px;margin:6px 0 2px;overflow:hidden}#qrb .pg i{display:block;height:100%;background:#22c55e}#qrb label{display:block;margin-top:6px;color:#fcd34d;cursor:pointer}#vw .bt button.sug{outline:3px solid #c4b5fd;outline-offset:2px}#vw .bt button.sug::after{content:" 🧠";font-weight:400}#vw .bt kbd{font:inherit;font-size:11px;opacity:.8;margin-inline-start:6px;border:1px solid currentColor;border-radius:4px;padding:0 4px}#top #qr{background:#f5c518;color:#06142e;border-color:#f5c518;font-weight:700}#top #qr .cn{background:#06142e;color:#f5c518}
</style></head><body>
<div id="top"><b>مِرصاد</b><span id="sum">…</span><span id="lg">🟢 طبيعي · 🟡 ضمن المهلة · 🔴 تنبيه</span><span id="ld" title="حمل الحاسبة">⚙ …</span><span class="sp"></span>
<button id="ai" title="حالة الذكاء المحلي (يتنصب وحده). اضغط للتفاصيل">🧠 …</button><button id="tst" title="وضع الاختبار السريع: التنبيه يطلع بعد 10 ثواني بدل المهلة الطويلة، حتى تصير حالات أكثر وتصححها. اضغط للتبديل">…</button><button id="acc" title="نسبة الصح والخطأ من تصحيحك للحالات (✓ / ✗) بآخر 24 ساعة. اضغط للتفاصيل لكل كاميرا ولكل نوع">✓ صح — · ✗ خطأ —</button><a href="/cases/export" download id="ex" title="ملف التصحيحات: كل الحالات وتصحيحك ✓/✗ وأرقام القرار، بدون أي صورة. نزّله وأرسله للتحليل">📤 ملف التصحيحات</a><a href="/scale" target="_blank" id="scl" title="ميزان العلّاگات: كم علبة طلعت من الوزن">⚖️ الميزان</a><a href="/count" target="_blank" id="cnt" title="عدّاد الكراتين: الأسئلة، العدّ اليومي، المقاطع، ودقة العدّ">📦 العدّاد</a><a href="/diag.txt" target="_blank" id="dg" title="تشخيص: سبب كل فصلة لكل كاميرا. افتحه وانسخ النص وأرسله">🩺</a><button id="rbtn" title="اكتب سؤال عن اللي تشوفه الكاميرا، جوابه نعم أو لا">🧩 اسأل الكاميرا</button><a href="/pick" id="pk">▦ اختيار الكاميرات</a><button id="qr" hidden title="مراجعة سريعة: تنبيه واحد بالشاشة، تضغط ✓ أو ✗ (أو الأرقام 1 و2 بالكيبورد) وينقلك وحده للي بعده">⚡ راجع بسرعة<span id="qn" class="cn"></span></button><button id="cb">🔔 التنبيهات<span id="cn" class="cn" hidden></span></button><button id="snd" title="صوت التنبيه">🔈 الصوت</button><button id="fs" title="ملء الشاشة">⛶</button><button id="pw" title="إيقاف المراقبة كلها">⏻</button></div>
<div id="main"><div id="wall"></div><aside id="side"><h2>🔔 تنبيهات كل الكاميرات</h2><div id="ch"></div><div id="cs">…</div></aside></div>
<div id="pz">⏸ المراقبة ماخذة استراحة وإنت تراجع التنبيهات · ترجع وحدها أول ما تسكّر القائمة</div>
<div id="vw"><div id="qrb"></div><video id="vv" controls muted playsinline loop preload="metadata" hidden></video><img id="vi" alt=""><p id="vt"></p><div class="bt" id="vb"></div></div>
<div id="aib"></div><div id="acb"></div><div id="rb"></div>
<script>
window.name='mirsad_wall';
const W=document.getElementById('wall'), PORT=location.port, T={}; let CAMS=[], CASES=[], ZOOM=null, STOP=false, AC=null, RED={}, BEEP=0, Q=0, VIEW=null, CWAIT=0, ACT=0, FROZ=null, WHYQ=null, PAUSE=false, ACTW=Date.now(), TREV=0;
const E=t=>String(t||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
// أول تشغيل بعد التحديث: اللي كان محفوظ بهذا المتصفح (العارضات المرسومة، الإعدادات، التعلّم) ينرفع للجسر مرة وحدة، وبعدها كل الكاميرات تشوفه
async function seed(){ try{ const j=await (await fetch('/store.json',{cache:'no-store'})).json(); if(j.seeded) return; const d={};
    for(let i=0;i<localStorage.length;i++){ const k=localStorage.key(i); if(/^(haris_|mirsad_)[\\w-]{0,80}$/.test(k)) d[k]=localStorage.getItem(k); }
    await fetch('/store',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({seed:d})}); }catch(e){} }
function url(c){ return 'http://'+c.host+':'+PORT+'/app?wall=1&r='+Date.now()+'#cam-'+c.id; }
// وضع الاختبار السريع (مهلة 10 ثواني) من الجدار: ينكتب بالإعدادات المشتركة فيوصل لكل الكاميرات فوراً. (طلب المستخدم: «رجّع النظام على الـ10 ثواني حتى تصير حالات أكثر ونصححها»)
// أول مرة يتفعّل وحده، وبعدها يبقى على اختيار المستخدم
let CFG={};
async function cfgLoad(){ try{ const j=await (await fetch('/store.json',{cache:'no-store'})).json(); try{ CFG=JSON.parse(j.d.haris_cfg||'{}')||{}; }catch(e){ CFG={}; } tstShow(); return j; }catch(e){ return null; } }
async function cfgSet(o,extra){ if(!await cfgLoad()) return; Object.assign(CFG,o); try{ await fetch('/store',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({src:'wall',set:Object.assign({haris_cfg:JSON.stringify(CFG)},extra||{})})}); }catch(e){} tstShow(); }
function tstShow(){ const b=document.getElementById('tst'), on=!!CFG.test; b.classList.toggle('amb',on); b.textContent=on?'⚡ اختبار: مهلة '+(CFG.testSec||10)+' ث':'⏱ المهلة '+(CFG.grace||20)+' د'; }
document.getElementById('tst').onclick=()=>cfgSet({test:!CFG.test,testSec:10});
// الذكاء المحلي يتنصب وحده بالخلفية: الزر دائماً يگول وين وصل، والضغط عليه يعرض التفاصيل والسبب إذا فشل، وزر «أعد المحاولة هسة»
let AI={};
async function aiShow(){ let j={}; try{ j=await (await fetch('/ai/status',{cache:'no-store'})).json(); }catch(e){ return; } AI=j; const p=j.pull||{}, i=j.inst||{}, b=document.getElementById('ai');
  const t=j.ok?'🧠 الذكاء شغّال':j.auto==='pull'?'🧠 ينزّل النموذج '+(p.pct||0)+'%':j.auto==='install'?'🧠 ينزّل برنامج الذكاء '+(i.pct||0)+'%':j.auto==='start'?'🧠 يشغّل الذكاء…':j.auto==='wait'?'🧠 الذكاء: فشل، يعيد':j.auto_on?'🧠 الذكاء يتجهّز…':'🧠 بدون ذكاء محلي';
  b.textContent=t; b.classList.toggle('on',!!j.ok); b.classList.toggle('amb',!j.ok&&j.auto==='wait'); if(document.getElementById('aib').classList.contains('on')) aiBox(); }
function aiBox(){ const j=AI, p=j.pull||{}, i=j.inst||{}, mb=i.mb||[0,0], L=[];
  if(j.ok) L.push('✅ النموذج شغّال ومدموج: '+E(j.model)+'. كل حالة جديدة تنسأل إله، وحكمه يطلع بقائمة التنبيهات «🧠».');
  else if(j.auto==='install') L.push('⬇ ينزّل برنامج الذكاء: '+(i.pct||0)+'% ('+mb[0]+' من '+(mb[1]||'؟')+' ميغا). '+E(i.status||''));
  else if(j.auto==='pull') L.push('⬇ ينزّل النموذج '+E(p.model||j.suggest)+': '+(p.pct||0)+'%. '+E(p.status||''));
  else if(j.auto==='start') L.push('يشغّل برنامج الذكاء…');
  else if(j.auto==='wait') L.push('⚠ ما اكتمل: '+E(j.err||'')+'<br>يعيد المحاولة وحده كل 10 دقايق.');
  else L.push(j.auto_on?'يتجهّز (يبدي بعد نص دقيقة من تشغيل البرنامج).':'الذكاء المحلي مو مفعّل بهذا التشغيل.');
  if(!j.ok) L.push('التنزيل كله حوالي 5 غيغا (برنامج 1.5 + نموذج 3.3) مرة وحدة، ويكمل من مكان الانقطاع. المراقبة شغّالة طبيعي بدونه.');
  L.push('كرت الشاشة: '+E((j.gpu||{}).name||'ماكو (يشتغل على المعالج، أبطأ)'));
  document.getElementById('aib').innerHTML='<b>🧠 الذكاء المحلي</b><p>'+L.join('</p><p>')+'</p><div class="bt">'+(j.ok?'':'<button class="y" id="air">↻ أعد المحاولة هسة</button>')+'<button class="o" id="aix">✕ إغلاق</button></div>'; }
document.getElementById('ai').onclick=()=>{ const b=document.getElementById('aib'); b.classList.toggle('on'); if(b.classList.contains('on')) aiBox(); };
document.getElementById('aib').onclick=async ev=>{ if(ev.target.id==='aix') document.getElementById('aib').classList.remove('on'); if(ev.target.id==='air'){ ev.target.disabled=true; try{ await fetch('/ai/retry',{method:'POST',body:''}); }catch(e){} setTimeout(aiShow,1500); } };
function fit(){ const n=W.querySelectorAll('.t').length; if(!n) return; const w=W.clientWidth, h=W.clientHeight; let best=1, bs=0;
  for(let c=1;c<=n;c++){ const tw=Math.min(w/c,(h/Math.ceil(n/c))*16/9); if(tw>bs+0.5){ bs=tw; best=c; } }
  W.style.gridTemplateColumns='repeat('+best+',1fr)'; W.style.gridTemplateRows='repeat('+Math.ceil(n/best)+',1fr)'; }
function post(id,m){ const t=T[id]; if(!t) return; try{ t.f.contentWindow.postMessage(m,'http://'+t.host+':'+PORT); }catch(e){} }
function zoom(id){ ZOOM=id&&T[id]?id:null; for(const k in T){ const on=k===ZOOM; if(T[k].el.classList.contains('zoom')!==on){ T[k].el.classList.toggle('zoom',on); post(k,{mirsad:'zoom',on}); } } }
function beep(){ try{ AC=AC||new (window.AudioContext||window.webkitAudioContext)(); [880,660,880].forEach((f,i)=>{ const o=AC.createOscillator(), g=AC.createGain(), t=AC.currentTime+i*.18; o.frequency.value=f; g.gain.setValueAtTime(.0001,t); g.gain.exponentialRampToValueAtTime(.25,t+.02); g.gain.exponentialRampToValueAtTime(.0001,t+.16); o.connect(g).connect(AC.destination); o.start(t); o.stop(t+.17); }); }catch(e){} }
function sndShow(){ const ok=AC&&AC.state==='running'; const b=document.getElementById('snd'); b.classList.toggle('on',!!ok); b.textContent=ok?'🔊 الصوت شغّال':'🔈 فعّل الصوت'; }
document.getElementById('snd').onclick=()=>{ beep(); if(AC&&AC.resume) AC.resume().then(sndShow); setTimeout(sndShow,300); };
let CB=0; async function cntBadge(){ if(Date.now()-CB<8000) return; CB=Date.now(); const a=document.getElementById('cnt'); if(!a) return;   // عدّاد الكراتين: كم سؤال ينتظرك
  try{ const j=await (await fetch('/count/badge.json',{cache:'no-store'})).json(); a.innerHTML='📦 العدّاد'+(j.n?'<span class="cn">'+j.n+'</span>':''); a.title=j.n?('العدّاد يسألك '+j.n+' سؤال: اضغط وجاوب'):j.on?'عدّاد الكراتين شغّال':'عدّاد الكراتين: اضغط واختار الكاميرا (ضغطة وحدة)'; }catch(e){} }
async function tick(){ if(STOP) return; let L; try{ const J=await (await fetch('/cameras.json',{cache:'no-store'})).json(); L=J.cameras||[]; loadShow(J.load); }catch(e){ document.getElementById('sum').textContent='⚠ برنامج مِرصاد مو شغّال على هاي الحاسبة'; return; }
  if(!L.length){ location.replace('/pick'); return; }   // ماكو كاميرات مختارة: نرجع لشاشة الاختيار
  CAMS=L; let ch=false; cntBadge();
  L.forEach(c=>{ let t=T[c.id];
    if(!t){ const el=document.createElement('div'); el.className='t a-off'; el.id='t_'+c.id; el.innerHTML='<iframe allow="autoplay; fullscreen; screen-wake-lock"></iframe><b></b><i></i>';
      t=T[c.id]={el,f:el.firstChild,host:c.host,t0:Date.now(),wait:300000}; W.appendChild(el); ch=true;
      Q=Math.max(Q,Date.now())+350; setTimeout(()=>{ if(T[c.id]===t){ t.t0=Date.now(); t.f.src=url(c); } },Q-Date.now()); }   // الكاميرات تنفتح وحدة ورا وحدة (كل ثلث ثانية) حتى ما تختنق الحاسبة بأول التشغيل
    const a=c.alert||{st:'off'}; t.el.className='t a-'+a.st+(ZOOM===c.id?' zoom':''); t.el.querySelector('b').textContent=c.name;
    t.el.querySelector('i').textContent=!c.ok?('● '+(c.hint||c.error||'يتصل بالكاميرا…')):c.slow?'⚠ الحاسبة ما تلحّگ: قلّل عدد الكاميرات':'';
    if(a.st==='red'&&!RED[c.id]) BEEP=0; RED[c.id]=a.st==='red';
    // البث شغّال بس مِرصاد داخل البلاطة ما ينبض (علّگ أو ما اشتغل): نعيد تحميل هاي البلاطة وحدها
    // (المهلة 5 دقايق وتتضاعف لحد 40 دقيقة: حاسبة بطيئة تحمّل كاميرات هواي ما ندخّلها بدوامة إعادة تحميل)
    if(c.ok && (c.hb==null||c.hb>120) && Date.now()-t.t0>t.wait){ t.t0=Date.now(); t.wait=Math.min(t.wait*2,2400000); t.f.src=url(c); } else if(c.hb!=null&&c.hb<60) t.wait=300000; });
  for(const k in T) if(!L.some(c=>c.id===k)){ T[k].el.remove(); delete T[k]; ch=true; if(ZOOM===k) ZOOM=null; }
  if(ch) fit(); const bad=L.filter(c=>!c.ok).length, red=L.filter(c=>(c.alert||{}).st==='red').length;
  if(red && !reviewing() && (!BEEP || (L.some(c=>(c.alert||{}).nag) && Date.now()-BEEP>30000))){ beep(); BEEP=Date.now(); }   // صوت عند كل تنبيه جديد، ويتكرر كل 30 ثانية لحد ما أحد يحسم التنبيه
  const mon=L.filter(c=>(c.alert||{}).st&&c.alert.st!=='off').length;   // «تراقب» = المحرك داخل بلاطتها شغّال وينبض
  document.getElementById('sum').textContent=L.length+' كاميرا · '+(mon===L.length?'كلها تراقب':mon+' تراقب')+(bad?' · ⚠ '+bad+' ما متصلة':'')+(red?' · 🔴 '+red+' تنبيه':''); }
function loadShow(d){ const el=document.getElementById('ld'); if(!el||!d||d.sys==null) return; const hot=d.sys>=85||(d.temp!=null&&d.temp>=85);
  el.className=hot?'hot':''; const short='⚙ '+d.sys+'%'+(d.temp!=null?' · '+d.temp+'°':'')+(d.drops?' · فصلات '+d.drops:'');
  el.title='حمل المعالج '+d.sys+'% = البث '+Math.round(d.ff)+'% + برنامج مرصاد '+Math.round(d.bridge)+'% + المتصفح والذكاء والباقي '+d.other+'%'+(d.gpu!=null?' | كرت الشاشة '+d.gpu+'%، حرارته '+d.temp+'°، ذاكرته '+d.vram+'%':'')+' | فصلات البث: '+d.drops+' | تأخر البرنامج: '+d.lag+' مرة';
  el.textContent=el._full?el.title:short; el.onclick=()=>{ el._full=!el._full; el.textContent=el._full?el.title:short; }; }
const KN={removal:'نقص',night:'نقص ليلي',weak:'نقص غير مؤكد',added:'إضافة',moved:'نقل',swap:'تبديل',tamper:'عبث بالكاميرا',conceal:'اشتباه إخفاء',blocked:'محجوب'};
const SN={incident:['🔴','تنبيه مفتوح'],pending:['🟡','ضمن المهلة'],returned:['🟢','رجعت'],sold:['🟢','انباعت'],moved:['🟢','انتقلت'],resolved:['⚪','انحسمت'],info:['⚪','معلومة']};
const tm=c=>{ const d=new Date(c.t_start*1000); return (d.toDateString()===new Date().toDateString()?'':d.toLocaleDateString('ar-IQ',{day:'numeric',month:'numeric'})+' ')+d.toLocaleTimeString('ar-IQ',{hour:'2-digit',minute:'2-digit'}); };
const ttl=c=>((SN[c.status]||['⚪'])[0])+' '+(c.kind==='rule'?'🧩 '+(c.rule_name||'وظيفة')+(c.trial?' (تجربة)':''):(KN[c.kind]||c.kind))+' · '+(c.cam_name||c.cam);
const sub=c=>(c.zone_name?c.zone_name+' · ':'')+tm(c)+' · '+((SN[c.status]||['',c.status])[1])+(c.truth?(c.truth==='false'?' · ✗ غلط':' · ✓ صحيح'):'');
// أزرار الحكم تطلع للحالة اللي ما انحكمت وكاميرتها شغّالة بالجدار (الحكم يتنفذ داخل كاميرتها ويتعلم منه النظام)
const AIV={yes:'نعم',taken:'أُخذت',moved:'نُقلت',returned:'رجعت',added:'أُضيفت',rearranged:'رُتّبت',concealed:'إخفاء',no_change:'لا تغيير حقيقي',unclear:'غير واضح'};
const aiv=c=>c.ai&&c.ai.verdict?'🧠 '+(AIV[c.ai.verdict]||c.ai.verdict)+(c.ai.confidence?' · '+Math.round(c.ai.confidence*100)+'%':'')+(c.ai.summary?' — '+c.ai.summary:''):'';
// (سؤال المستخدم: «لما أضغط خطأ وأختار سبب، يتصحح ويتدرب؟») ✗ يسأل «ليش؟» والسبب يوصل للكاميرا: «إعلان أو شاشة أو انعكاس» مرتين بنفس المكان
// = المكان ينتجاهل وحركته ما تعمي العارضة، «شي واقف قدّامها» ما ينحسب غلط على الكاميرا، والباقي ينكتب ويّا التعليم
const WHYL={staff:'شخص أو موظف',notprod:'إعلان أو شاشة أو انعكاس',light:'ظل أو ضوء',blocked:'شي واقف قدّامها',back:'القطعة رجعت',none:'ماكو شي صار'};
const btns=c=>(!c.truth&&(c.kind==='rule'||T[c.cam])?(WHYQ===c.id&&c.kind!=='rule'?'<span class="why">ليش غلط؟ (يتعلّم منه)</span>'+Object.entries(WHYL).map(([k,v])=>'<button class="n" data-ok="0" data-why="'+k+'" data-id="'+E(c.id)+'">'+v+'</button>').join('')+'<button class="o" data-ok="0" data-why="" data-id="'+E(c.id)+'">تخطّي</button>'
  :'<button class="y" data-ok="1" data-id="'+E(c.id)+'">✓ صحيح</button><button class="n" data-ok="0" data-id="'+E(c.id)+'">✗ غلط</button>'):'');
function askWhy(b){ if(b.dataset.ok!=='0'||b.dataset.why!==undefined||(CASES.find(x=>x.id===b.dataset.id)||{}).kind==='rule') return false; WHYQ=b.dataset.id; ACT=Date.now(); cases(); if(VIEW) view(VIEW); return true; }
let SHOW=150, ST=null;
// القائمة: كل حالة مفتوحة من أي يوم + كل حالات آخر 24 ساعة (الصور تنطلب وحدها وقت ما تبين)، والأقدم بزر «عرض الأقدم»
async function cases(){ if(STOP) return; let L=[], j; try{ j=await (await fetch('/cases?days=1&teach=1',{cache:'no-store'})).json(); L=j.cases||[]; }catch(e){ return; }
  (j.teach||[]).forEach(x=>{ if(T[x.cam]) teachPost(x.cam,{mirsad:'teach',id:x.id,ok:!!x.ok,why:x.why||'',sold:!!x.sold}); });   // جواب من صفحة العدّاد يوصل للكاميرا
  ST=j.stats||null; CWAIT=j.clips_wait||0; accShow();
  const nw=Date.now(); for(const [k,v] of JT) if(nw-v[1]>60000) JT.delete(k); L.forEach(c=>{ const x=JT.get(c.id); if(x&&!c.truth) c.truth=x[0]; });
  const o={incident:0,pending:1}; L.sort((a,b)=>((o[a.status]??2)-(o[b.status]??2))||b.t_start-a.t_start); CASES=L;
  // (شكوى ميدانية: «أضغط على الإشعارات ويبقى يرسل إشعارات وتنبيهات»): والمستخدم بالقائمة أو بتفاصيل تنبيه، القائمة تبقى مثل ما فتحها
  // (نفس الحالات ونفس الترتيب) وبلا صوت؛ الجديد ينحسب بسطر فوگ ويطلع بضغطة أو أول ما يطلع من القائمة. المراقبة نفسها ما توگف.
  let fresh=0; if(!holding()) FROZ=null; else if(!FROZ) FROZ=new Map(L.map((c,i)=>[c.id,i]));
  if(FROZ){ fresh=L.filter(c=>!FROZ.has(c.id)).length; L=L.filter(c=>FROZ.has(c.id)).sort((a,b)=>FROZ.get(a.id)-FROZ.get(b.id)); }
  const n=L.filter(c=>c.status==='incident').length, pn=L.filter(c=>c.status==='pending').length, wn=L.filter(c=>!c.truth).length, cn=document.getElementById('cn'); cn.hidden=!n; cn.textContent=n;
  document.getElementById('ch').textContent=(L.length?L.length+' حالة · 🔴 '+n+' تنبيه · 🟡 '+pn+' ضمن المهلة · '+wn+' ما مراجَعة':'')+(CWAIT?' · ⏸ '+CWAIT+' مقطع ينتظر تسكّر القائمة':'');
  const cs=document.getElementById('cs'), h=(fresh?'<button id="fresh">⏸ '+fresh+' تنبيه جديد ينتظر · اضغط حتى تشوفها</button>':'')+(L.length?L.slice(0,SHOW).map(c=>'<div class="c" data-id="'+E(c.id)+'">'+(c.img?'<img loading="lazy" src="'+E(c.img)+'" alt="">':'')+'<b>'+E(ttl(c))+'</b><small>'+E(sub(c))+'</small>'+(aiv(c)?'<span class="ai">'+E(aiv(c))+'</span>':'')+(btns(c)?'<div class="bt">'+btns(c)+'</div>':'')+'</div>').join('')+(L.length>SHOW?'<button id="more">عرض الأقدم ('+(L.length-SHOW)+')</button>':''):'ماكو تنبيهات.');
  if(cs._h!==h){ cs._h=h; cs.innerHTML=h; } const qn=qList().length; document.getElementById('qr').hidden=!qn; document.getElementById('qn').textContent=qn; if(VIEW) view(VIEW); else if(QR) qBar(null); }   // ما ننعيد رسم القائمة إلا إذا تغيّرت (حتى الضغطة ما تضيع)
// مؤشر الصح والخطأ يم زر الاختبار: من أحكامك (✓ / ✗) بآخر 24 ساعة، والتفاصيل لكل كاميرا ولكل نوع حالة
const pc=(a,b)=>a+b?Math.round(a*100/(a+b)):0;
function accShow(){ const d=(ST||{}).day||{ok:0,bad:0}, n=d.ok+d.bad;
  document.getElementById('acc').innerHTML=n?'<span class="ag">✓ صح '+pc(d.ok,d.bad)+'%</span> · <span class="ar">✗ خطأ '+(100-pc(d.ok,d.bad))+'%</span> <small>('+n+' حالة)</small>':'✓ صح — · ✗ خطأ —';
  if(document.getElementById('acb').classList.contains('on')) accBox(); }
function accBox(){ const s=ST||{}, d=s.day||{ok:0,bad:0}, w=s.week||{ok:0,bad:0};
  const row=(t,x)=>'<tr><td>'+E(t)+'</td><td class="ag">'+x.ok+'</td><td class="ar">'+x.bad+'</td><td>'+(x.ok+x.bad?pc(x.ok,x.bad)+'%':'—')+'</td></tr>';
  const tb=(o,nm)=>Object.keys(o||{}).sort((a,b)=>(o[b].ok+o[b].bad)-(o[a].ok+o[a].bad)).map(k=>row(nm&&nm[k]||k,o[k])).join('')||'<tr><td colspan="4">—</td></tr>';
  const h=learnHtml()+'<b>📊 دقة النظام من تصحيحك</b><table><tr><th></th><th>✓ صح</th><th>✗ خطأ</th><th>الدقة</th></tr>'+row('آخر 24 ساعة',d)+row('آخر أسبوع',w)+'<tr><th colspan="4">حسب الكاميرا (آخر أسبوع)</th></tr>'+tb(s.cams)+'<tr><th colspan="4">حسب نوع الحالة (آخر أسبوع)</th></tr>'+tb(s.kinds,KN)+'</table><p>⏳ حالات آخر 24 ساعة اللي بعدها ما مراجَعة: '+(d.wait||0)+(d.miss?' · 🚩 فاتت النظام: '+d.miss:'')+'</p><p>النسبة تنحسب بس من الحالات اللي ضغطت عليها ✓ صحيح أو ✗ غلط.</p><p id="vtl">📚 تدريب نموذج الفيديو على كاميراتك: '+E(VTJ?(VTJ.busy?'يتدرب هسة…':(VTJ.msg||'بعده ما تدرّب. يحتاج '+VTJ.need[0]+' حالة أخذ مؤكدة (✓) و'+VTJ.need[1]+' عادي.')+(VTJ.t?' — '+new Date(VTJ.t*1000).toLocaleString('ar-IQ',{day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'}):'')):'…')+'</p><div class="bt"><button class="y" id="vtb">📚 درّب هسة</button><a class="o" id="exb" href="/cases/export" download style="text-decoration:none;display:inline-block;text-align:center">📤 ملف التصحيحات (بدون صور)</a><button class="o" id="acx">✕ إغلاق</button></div>', b=document.getElementById('acb'); if(b._h!==h){ b._h=h; b.innerHTML=h; } }
// «وظائف بالعربي»: المشرف يكتب سؤال جوابه نعم/لا، والذكاء المحلي يفحص لقطة من الكاميرات كل كم دقيقة. الجديدة «تجربة» حتى تعتمدها.
const RSUG=[['أرضية وسخة','هل على الأرضية أوساخ أو أوراق أو نفايات واضحة؟'],['كراتين بمكان العرض','هل توجد كراتين موضوعة في مكان العرض أو الممر؟'],['سلة نفايات ممتلئة','هل توجد سلة نفايات ممتلئة أو طافحة؟'],['أغراض شخصية','هل توجد أغراض شخصية (كوب، أكل، حقيبة) على طاولة العرض؟'],['رف فارغ','هل يوجد رف أو مكان عرض فارغ بشكل واضح؟'],['زبون بلا موظف','هل يوجد زبون واقف عند العرض وما يمّه أي موظف؟']];
let RJ=null;
const RM={trial:'يسجّل بس',on:'ينبّهك 🔔',off:'موقوف'}, RA={yes:'نعم',no:'لا',unclear:'ما واضح'};
function rList(){ const j=RJ||{rules:[]}, el=document.getElementById('rl'); if(!el) return;
  const h=(j.rules.length?'<b>🔁 أسئلة تنسأل وحدها كل شوية</b>'+j.rules.map(r=>'<div class="rr" data-id="'+E(r.id)+'"><b>'+E(r.q)+'<span class="m '+E(r.mode)+'">'+RM[r.mode]+'</span></b><small>'+(r.last?'آخر جواب: '+RA[r.last.answer]+' ('+E(r.last.cam)+')':'بعده ما انسأل')+(r.ok+r.bad?' · <span class="ag">صح '+r.ok+'</span> <span class="ar">غلط '+r.bad+'</span>':'')+(r.wait?' · ينتظر رأيك: '+r.wait:'')+'</small><div class="chips">'+(r.mode==='on'?'<button data-m="trial">🔕 بس سجّل بدون تنبيه</button>':r.mode==='off'?'<button data-m="trial">▶ شغّله</button>':'<button data-m="on">🔔 خلّيه ينبّهني</button>')+'<button data-d="1">🗑 حذف</button></div></div>').join(''):'')+(j.err?'<p>⚠ '+E(j.err)+'</p>':'')+(j.ai?'':'<p>⚠ الذكاء المحلي ما جاهز بعد (شوف زر 🧠). من يجهز تگدر تسأل.</p>');
  if(el._h!==h){ el._h=h; el.innerHTML=h; } }
async function rLoad(){ try{ RJ=await (await fetch('/rules.json',{cache:'no-store'})).json(); }catch(e){ return; } rList(); }
async function rPost(o){ try{ const j=await (await fetch('/rules',{method:'POST',body:JSON.stringify(o)})).json(); if(j.rules) RJ=j; rList(); return j; }catch(e){ return {ok:false}; } }
function rOpen(){ const b=document.getElementById('rb');
  b.innerHTML='<b>🧩 اسأل الكاميرا</b><p>اكتب أي سؤال عن اللي تشوفه الكاميرا، جوابه «نعم» أو «لا»، واضغط «اسأل». ما تحتاج تدرّب شي.</p><textarea id="rq" maxlength="300" placeholder="مثال: هل اكو كراتين بالممر؟"></textarea><div class="chips">'+RSUG.map((x,i)=>'<button data-s="'+i+'">'+E(x[0])+'</button>').join('')+'</div><div class="row"><select id="rc"><option value="">اسأل كل الكاميرات</option>'+CAMS.map(c=>'<option value="'+E(c.id)+'">'+E(c.name)+' فقط</option>').join('')+'</select></div><div class="bt"><button class="y" id="rtry">❓ اسأل</button><button class="o" id="rx">✕ إغلاق</button></div><div id="rt"></div><div id="rl"></div>';
  RASK=''; rLoad(); }
let RASK='', RBUSY=false;
async function rAsk(){ const g=id=>document.getElementById(id), out=g('rt'), q=g('rq').value.trim(), one=g('rc').value, L=CAMS.filter(c=>!one||c.id===one); out.classList.add('on');
  if(!q){ out.innerHTML='اكتب السؤال أول.'; return; } if(!L.length){ out.innerHTML='ماكو كاميرا شغّالة هسة.'; return; } if(RBUSY) return; RBUSY=true; g('rtry').disabled=true; let h='', ok=0;
  for(const c of L){ out.innerHTML=h+'<p>⏳ يسأل «'+E(c.name)+'»…</p>';
    let j={}; try{ j=await (await fetch('/rules/try',{method:'POST',body:JSON.stringify({q,cam:c.id})})).json(); }catch(e){ j={error:'ما وصل للبرنامج'}; }
    if(j.ok) ok++;
    h+='<div class="ra">'+(j.img?'<img alt="" src="'+j.img+'">':'')+'<div><small>'+E(c.name)+'</small><br>'+(j.ok?'الجواب: <b class="a-'+j.answer+'">'+RA[j.answer]+'</b><br><small>'+E(j.reason)+' ('+j.sec+' ث)</small>':'⚠ '+E(j.error||'فشل'))+'</div></div>'; }
  RBUSY=false; if(!g('rtry')) return; g('rtry').disabled=false; RASK=ok?q:'';
  out.innerHTML=h+(ok?'<div class="bt"><button class="y" id="rkeep">🔁 اسأل هذا السؤال وحدك كل 10 دقايق</button></div>':''); }
document.getElementById('rbtn').onclick=()=>{ const b=document.getElementById('rb'); b.classList.toggle('on'); if(b.classList.contains('on')) rOpen(); };
setInterval(()=>{ if(document.getElementById('rb').classList.contains('on')) rLoad(); },8000);
document.getElementById('rb').onkeydown=ev=>{ if(ev.target.id==='rq'&&ev.key==='Enter'&&!ev.shiftKey){ ev.preventDefault(); rAsk(); } };
document.getElementById('rb').onclick=async ev=>{ const t=ev.target, g=id=>document.getElementById(id);
  if(t.id==='rx'){ g('rb').classList.remove('on'); return; }
  if(t.dataset.s){ g('rq').value=RSUG[+t.dataset.s][1]; rAsk(); return; }
  if(t.id==='rtry'){ rAsk(); return; }
  if(t.id==='rkeep'){ if(!RASK) return; const c=g('rc').value, j=await rPost({op:'save',rule:{q:RASK,every:10,cams:c?[c]:[]}}); RASK='';
    t.parentNode.outerHTML=j.ok?'<p>تمام. السؤال صار ينسأل وحده. إذا الجواب «نعم» يطلع بقائمة 🔔، وأنت تضغط ✓ إذا صح أو ✗ إذا غلط. من تتأكد منه اضغط «🔔 خلّيه ينبّهني».</p>':'<p>⚠ '+E(j.error||'ما انحفظ')+'</p>'; return; }
  const rr=t.closest('.rr'), id=rr&&rr.dataset.id, r=id&&(RJ.rules||[]).find(x=>x.id===id);
  if(r&&t.dataset.m){ await rPost({op:'mode',id,mode:t.dataset.m}); return; }
  if(r&&t.dataset.d){ if(confirm('تحذف السؤال «'+r.q+'»؟')) await rPost({op:'del',id}); } };
let VTJ=null;
let LJ=null;
// «🎓 شنو تعلّم من تصحيحك»: أرقام حقيقية من الكاميرات، حتى المستخدم يعرف شنو تغيّر بدل ما يحس
function learnHtml(){ const j=LJ; if(!j) return ''; const f=(j.fits||[]).slice(-1)[0], pc=v=>Math.round(v*100)+'%';
  return '<div class="lrn"><b>🎓 شنو تعلّم من تصحيحك</b>'+(j.company?'':'<p class="bad">⚠️ ملف الشركة mirsad.html مو موجود يمّ البرنامج (أو قديم): نص التعلّم طافي. حط mirsad.html الجديد يمّ Mirsad.exe.</p>')
    +'<p>✍️ تصحيحات انحسبت: <b>'+j.n+'</b></p>'
    +'<p>🔁 تنبيهات غلط محفوظة حتى ما تتكرر: <b>'+j.mem+'</b> · ومنعت تكرار: <b>'+j.mem_hits+'</b> مرة<br><small>(تنحفظ لما تختار سبب «ظل أو ضوء» أو «ماكو شي صار»)</small></p>'
    +'<p>🚫 أماكن يتجاهلها (إعلان، شاشة، انعكاس): <b>'+j.ign+'</b>'+(j.ign_wait?' · تنتظر مرة ثانية: '+j.ign_wait:'')+'</p>'
    +'<p>🔉 كاميرات خفّت حساسيتها لأن أغلب تنبيهاتها غلط: '+(j.cautious.length?E(j.cautious.join('، ')):'ماكو')+'</p>'
    +'<p>🧮 التدريب اليومي: '+(f?(f.took?'انقبل ✅ ':'انرفض ❌ (ما صار أدق، فبقى القديم) ')+'الدقة '+pc(f.before)+' ← '+pc(f.after)+' على '+f.n+' حالة':'بعده ما صار. يحتاج '+j.need+' حالة مصحّحة بيها صح وغلط (عندك '+j.rows+')')+'</p></div>'; }
async function ljLoad(){ try{ LJ=await (await fetch('/learn.json',{cache:'no-store'})).json(); }catch(e){ return; } if(document.getElementById('acb').classList.contains('on')) accBox(); }
async function vtLoad(){ try{ VTJ=await (await fetch('/vid/train.json',{cache:'no-store'})).json(); }catch(e){ return; } if(document.getElementById('acb').classList.contains('on')) accBox(); }
document.getElementById('acc').onclick=()=>{ const b=document.getElementById('acb'); b.classList.toggle('on'); if(b.classList.contains('on')){ accBox(); vtLoad(); ljLoad(); } };
document.getElementById('acb').onclick=async ev=>{ if(ev.target.id==='acx') document.getElementById('acb').classList.remove('on');
  if(ev.target.id==='vtb'){ try{ await fetch('/vid/train',{method:'POST'}); }catch(e){} for(const ms of [300,2500,6000,15000]) setTimeout(vtLoad,ms); } };
// صنع المقاطع يتوقف والمستخدم يتصفح القائمة (آخر حركة بيها قبل أقل من دقيقة) أو فاتح تفاصيل تنبيه؛ التنبيه المفتوح نفسه مقطعه ينصنع فوراً
function holding(){ return document.getElementById('vw').classList.contains('on') || (document.getElementById('side').classList.contains('on') && Date.now()-ACT<60000); }
// (طلب المستخدم: «أريدها توگف شوي حتى يخف الأداء»): والمستخدم يراجع، كل الكاميرات تاخذ استراحة (لا تحليل ولا سحب بث) وترجع وحدها أول ما
// يسكّر القائمة، أو يكبّر كاميرا، أو يعوف الحاسبة 3 دقايق. الرسالة تتكرر كل 4 ثواني، والكاميرا ترجع وحدها إذا انقطعت عنها 15 ثانية
function reviewing(){ return holding() || Date.now()-TREV<4000; }
const IDLE=(+new URLSearchParams(location.search).get('idle')||180)*1000;   // ?idle=ث للاختبار
function pausing(){ return reviewing() && !STOP && Date.now()-ACTW<IDLE; }
function pauseSync(){ const p=pausing(); if(!p && !PAUSE) return; PAUSE=p; Object.keys(T).forEach(id=>post(id,{mirsad:'hold',on:p,live:id===ZOOM})); document.body.classList.toggle('paused',p); }
['pointermove','pointerdown','wheel','keydown','touchstart'].forEach(k=>addEventListener(k,()=>{ ACTW=Date.now(); },{passive:true,capture:true}));
// (مراجعة 2026-12-08) مقطع يدور بنفسه مو «المستخدم يراجع»: كان يخلّي الكاميرات بالاستراحة للأبد. وتنبيه مفتوح والمستخدم راح (3 دقايق بلا لمسة)
// ينسد وحده: ترجع الكاميرات والصوت والقائمة تتحدّث والمقاطع تنصنع
function idleClose(){ if(Date.now()-ACTW<IDLE) return; if(VIEW||QR||document.getElementById('vw').classList.contains('on')) qStop(); }
setInterval(()=>{ idleClose(); pauseSync(); },1000);
function hold(){ pauseSync(); if(!holding()) return; fetch('/clip/hold',{method:'POST',body:JSON.stringify({now:VIEW||''})}).catch(()=>{}); }
['pointermove','pointerdown','wheel','keydown','touchstart','scroll'].forEach(k=>document.getElementById('side').addEventListener(k,()=>{ const was=Date.now()-ACT>4000; ACT=Date.now(); if(was) hold(); },{passive:true,capture:true}));
setInterval(hold,4000);
function view(id){ const c=CASES.find(x=>x.id===id), v=document.getElementById('vw'), fresh=VIEW!==(c?id:null); VIEW=c?id:null; v.classList.toggle('on',!!c); if(c&&fresh){ hold(); if(!c.clip){ setTimeout(cases,2500); setTimeout(cases,6000); } } if(!c){ const q=document.getElementById('vv'); q.pause(); q.removeAttribute('src'); q.load(); q.dataset.u=''; q.hidden=true; document.getElementById('vi').hidden=false; return; }
  const im=document.getElementById('vi'), vv=document.getElementById('vv'), cu=c.clip?'/clip/'+encodeURIComponent(c.id)+'.mp4':'';
  if(vv.dataset.u!==cu){ vv.dataset.u=cu; vv.hidden=!cu; im.hidden=!!cu; if(cu){ vv.poster=c.img||''; vv.src=cu; vv.onerror=()=>{ vv.hidden=true; im.hidden=false; }; vv.play().catch(()=>{}); } else { vv.removeAttribute('src'); vv.load(); } }
  if(im.getAttribute('src')!==c.img) im.src=c.img||''; document.getElementById('vt').textContent=ttl(c)+' — '+sub(c)+(aiv(c)?'\\n'+aiv(c):'');
  const h=QR?btns(c)+(WHYQ===c.id?'':'<button class="o" data-skip="1">⏭ تخطّي</button><button class="o" data-x="1">✕ وقّف المراجعة</button>'):btns(c)+(T[c.cam]?'<button class="o" data-cam="'+E(c.cam)+'">🎥 الكاميرا</button>':'')+'<button class="o" data-x="1">✕ إغلاق</button>', b=document.getElementById('vb');
  if(b._h!==h){ b._h=h; b.innerHTML=h; if(QR){ const g=qSug(c); [...b.querySelectorAll('button')].forEach((x,i)=>{ if(i<9) x.insertAdjacentHTML('beforeend','<kbd>'+(i+1)+'</kbd>');
    if(g&&x.dataset.id&&(x.dataset.why===undefined?x.dataset.ok===g.ok:g.why&&x.dataset.why===g.why)) x.classList.add('sug'); }); } }
  if(QR) qBar(c); }
// ⚡ المراجعة السريعة (طلب المستخدم: «تصحيح أسهل وأقل ملل»): تنبيه واحد بالشاشة، زرّين كبار أو الأرقام 1 و2 بالكيبورد، وبعد الجواب
// ينتقل وحده للي بعده. الذكاء يأشّر على الجواب اللي يقترحه (🧠) بس القرار للمستخدم. هدف يومي صغير حتى يعرف متى يگدر يوگف،
// وخيار يطبّق نفس الجواب على حالات ثانية بنفس الكاميرا ونفس المكان ونفس النوع (مطفي افتراضياً، يختاره المستخدم بنفسه)
let QR=false, QSIM=false; const QSKIP=new Set(), QJ=new Map(), QGOAL=20;
function qList(){ const n=Date.now(); return CASES.filter(c=>!c.truth&&!(n-(QJ.get(c.id)||0)<90000)&&(c.kind==='rule'||T[c.cam])); }
function qSim(c){ return c.kind==='rule'?[]:qList().filter(x=>x.id!==c.id&&x.cam===c.cam&&x.kind===c.kind&&(x.zone_name||'')===(c.zone_name||'')); }
function qSug(c){ const v=c.ai&&c.ai.verdict; if(!v||!/^(removal|night|weak|conceal)$/.test(c.kind)) return null;
  return /^(taken|concealed|yes)$/.test(v)?{ok:'1'}:v==='no_change'?{ok:'0',why:'none'}:v==='returned'?{ok:'0',why:'back'}:null; }
function qBar(c){ const left=qList().length, d=(ST||{}).day||{}, done=(d.ok||0)+(d.bad||0), s=c?qSim(c):[], el=document.getElementById('qrb');
  const h='<b>⚡ مراجعة سريعة</b> · باقي '+left+' · صحّحت اليوم '+done+(done>=QGOAL?' · 🎉 وصلت هدف اليوم، تگدر توگف بأي وقت':' من هدف '+QGOAL)
    +'<div class="pg"><i style="width:'+Math.min(100,Math.round(done*100/QGOAL))+'%"></i></div><small>بالكيبورد: 1 = ✓ صحيح · 2 = ✗ غلط · وبعدها رقم السبب · Esc يوقف · 🧠 = اقتراح الذكاء</small>'
    +(s.length&&WHYQ!==(c&&c.id)?'<label><input type="checkbox" id="qsim"'+(QSIM?' checked':'')+'> طبّق جوابي هم على '+s.length+' حالة ثانية بنفس الكاميرا ونفس المكان</label>':'');
  if(el._h!==h){ el._h=h; el.innerHTML=h; } }
document.getElementById('qrb').onchange=ev=>{ if(ev.target.id==='qsim') QSIM=ev.target.checked; };
function qGo(){ const c=qList().find(x=>!QSKIP.has(x.id)); WHYQ=null; QSIM=false; ACT=Date.now();
  if(c){ QR=true; document.getElementById('vw').classList.add('qr'); view(c.id); return; }
  view(null); const v=document.getElementById('vw'), vb=document.getElementById('vb'); v.classList.add('on','qr'); document.getElementById('vi').hidden=true;
  document.getElementById('vt').textContent=QSKIP.size?'✓ خلّصت. بقت '+QSKIP.size+' حالة تخطّيتها.':'🎉 خلّصت! ماكو تنبيهات تنتظر تصحيحك هسة.';
  vb._h=''; vb.innerHTML=(QSKIP.size?'<button class="o" data-again="1">↻ ارجع للي تخطّيتها<kbd>1</kbd></button>':'')+'<button class="y" data-x="1">✓ تمام<kbd>'+(QSKIP.size?2:1)+'</kbd></button>'; qBar(null); }
function qStop(){ QR=false; QSIM=false; QSKIP.clear(); document.getElementById('vw').classList.remove('qr'); view(null); }
document.getElementById('qr').onclick=()=>{ QSKIP.clear(); qGo(); };
// (مراجعة 2026-12-08) الكاميرا بعدها تتحمّل (أول التشغيل، أو انعادت) = الرسالة تضيع والكاميرا تبقى حمرة: نعيدها 3 مرات، والكاميرا تتجاهل المكرر
function teachPost(cam,m){ if(T[cam]) post(cam,m); [3000,10000,30000].forEach(ms=>setTimeout(()=>{ if(T[cam]&&!STOP) post(cam,m); },ms)); }
const JT=new Map();   // حكمك المحلي: جواب قديم من البرنامج (طلع قبل ما يوصله الحكم) ما يرجّع أزرار ✓/✗
function judge(id,ok,why){ WHYQ=null; const c=CASES.find(x=>x.id===id); if(!c) return; JT.set(id,[ok?'ok':'false',Date.now()]); if(c.kind!=='rule'&&T[c.cam]) teachPost(c.cam,{mirsad:'teach',id,ok:!!ok,why:why||''});   // الكاميرا تتعلّم منه
  fetch('/cases/judge',{method:'POST',body:JSON.stringify({id,ok:!!ok,why:why||''})}).then(cases,()=>{});   /* والبرنامج يحفظه هو نفسه، حتى ما يرجع التنبيه */ c.truth=ok?'ok':'false'; document.getElementById('cs')._h=''; setTimeout(cases,1200); setTimeout(cases,4000); }
document.getElementById('cs').onclick=ev=>{ if(ev.target.id==='fresh'){ FROZ=null; ACT=Date.now(); const q=cases(); FROZ=null; return q; } if(ev.target.id==='more'){ SHOW+=150; cases(); return; } const b=ev.target.closest('button[data-id]'); if(b){ if(askWhy(b)) return; judge(b.dataset.id,b.dataset.ok==='1',b.dataset.why); b.parentNode.remove(); return; } const c=ev.target.closest('.c'); if(c) view(c.dataset.id); };
document.getElementById('vw').onclick=ev=>{ const b=ev.target.closest('button'); if(!b){ if(ev.target.id==='vw') qStop(); return; }
  if(b.dataset.id){ if(askWhy(b)) return; const id=b.dataset.id, ok=b.dataset.ok==='1', why=b.dataset.why, c=CASES.find(x=>x.id===id), sim=QR&&QSIM&&c?qSim(c):[];
    judge(id,ok,why); if(!QR){ view(null); return; } QJ.set(id,Date.now()); sim.forEach(x=>{ judge(x.id,ok,why); QJ.set(x.id,Date.now()); }); qGo(); }
  else if(b.dataset.skip){ QSKIP.add(VIEW); qGo(); } else if(b.dataset.again){ QSKIP.clear(); qGo(); } else if(b.dataset.cam){ view(null); zoom(b.dataset.cam); } else qStop(); };
document.getElementById('cb').onclick=()=>{ document.getElementById('side').classList.toggle('on'); ACT=Date.now(); hold(); fit(); cases(); };
document.getElementById('fs').onclick=()=>{ document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen&&document.documentElement.requestFullscreen(); };
function halt(msg){ STOP=true; ZOOM=null; for(const k in T){ T[k].el.remove(); delete T[k]; } W.style.gridTemplateColumns=W.style.gridTemplateRows=''; W.innerHTML='<div id="empty">'+msg+'</div>'; document.getElementById('sum').textContent='متوقفة'; }
document.getElementById('pw').onclick=async()=>{ if(STOP){ location.reload(); return; } if(!confirm('إيقاف مراقبة كل الكاميرات؟')) return; halt('⏻ المراقبة متوقفة.<br>اضغط ⏻ مرة ثانية حتى ترجع تشتغل.'); try{ await fetch('/hb?wall=stop',{method:'POST',body:''}); }catch(e){} };
// جدار واحد فقط يشتغل: إذا انفتح الجدار بتبويب ثاني، الأحدث ياخذ المراقبة والقديم يوگف (وإلا تنراقب كل كاميرا مرتين وتتكرر التنبيهات)
const ME=Math.random(), BC='BroadcastChannel' in window?new BroadcastChannel('mirsad_wall'):null;
if(BC){ BC.onmessage=ev=>{ if(ev.data&&ev.data.take&&ev.data.me!==ME&&!STOP) halt('انفتح جدار الكاميرات بتبويب ثاني والمراقبة انتقلت إله.<br><a href="/cameras">↻ رجّع المراقبة لهذا التبويب</a>'); }; BC.postMessage({take:1,me:ME}); }
// رسائل من الكاميرات: طلب تكبير/رجوع، ورسائل مشتركة بين الكاميرات (ردود تليكرام) نوزعها على البقية
window.addEventListener('message',ev=>{ if(!/^http:\\/\\/[a-z0-9-]+\\.localhost(:\\d+)?$/.test(ev.origin)) return; const id=Object.keys(T).find(k=>T[k].f.contentWindow===ev.source), m=ev.data||{}; if(!id) return;
  if(m.mirsad==='review'){ TREV=ACTW=Date.now(); return; }
  if(m.mirsad==='zoom') zoom(m.on?id:null); else if(m.mirsadBC) for(const k in T) if(k!==id) post(k,m); });
window.addEventListener('keydown',ev=>{ if(ev.key==='Escape'){ if(VIEW||QR) qStop(); else zoom(null); return; }
  const tg=ev.target||{}; if(QR&&/^[1-9]$/.test(ev.key)&&!/^(TEXTAREA|SELECT)$/.test(tg.tagName||'')&&!(tg.tagName==='INPUT'&&tg.type!=='checkbox')){ const x=document.querySelectorAll('#vb button')[+ev.key-1]; if(x){ ev.preventDefault(); x.click(); } } }); window.addEventListener('resize',fit);
const hb=()=>{ if(!STOP) fetch('/hb?wall=1',{cache:'no-store'}).catch(()=>{}); };
const wl=()=>{ try{ navigator.wakeLock&&document.visibilityState==='visible'&&navigator.wakeLock.request('screen').catch(()=>{}); }catch(e){} }; document.addEventListener('visibilitychange',wl); wl();
// (مراجعة 2026-12-08) الجدار ورا تبويب ثاني أو مصغّر: كروم «يجمّد» الصفحات المخفية أو يشيلها من الذاكرة (موفّر الذاكرة) فتوگف المراقبة
// لحد ما الحارس يفتحها من جديد (3 دقايق). الصفحة اللي ماسكة قفل (Web Lock) كروم ما يجمّدها ولا يشيلها، فنمسك واحد طول ما الجدار مفتوح.
try{ navigator.locks&&navigator.locks.request('mirsad-wall',{steal:true},()=>new Promise(()=>{})).catch(()=>{}); }catch(e){}   // (مراجعة 2026-12-08) الأحدث ياخذه (القديم يوگف وكان يبقى ماسكه والجدار الشغّال بلا حماية)
(async()=>{ await seed(); const j0=await cfgLoad(); if(j0&&!j0.d.mirsad_test10) await cfgSet({test:true,testSec:10},{mirsad_test10:'1'}); setInterval(cfgLoad,20000); aiShow(); setInterval(aiShow,10000); hb(); setInterval(hb,15000); await tick(); setInterval(tick,2500); cases(); setInterval(cases,5000); sndShow(); })();
</script></body></html>""").encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def head(self, code, ctype, extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Access-Control-Allow-Origin', '*')       # الصفحة (https أو ملف) ترسم الصورة على canvas
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def do_OPTIONS(self):
        self.head(204, 'text/plain', {'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': 'GET'})

    def do_POST(self):
        o = self.headers.get('Origin', '')
        if o and not LOCAL_ORIGIN.fullmatch(o):   # لا تقبل حفظ الإعدادات من مواقع أخرى (عناوين الكاميرات k….localhost هي نفس الحاسبة)
            self.head(403, 'text/plain'); return
        cl = (self.headers.get('Content-Length') or '0').strip()
        if not cl.isdecimal() or int(cl) > 260 * 2 ** 20:   # (مراجعة 2026-12-08) طول سالب = يقرا لحد ما ينقطع الاتصال (خيط معلّك)، وجسم ضخم يملّي الذاكرة
            self.head(413, 'text/plain'); return
        route = urllib.parse.urlsplit(self.path).path.strip('/')
        if route == 'vid/judge':   # نموذج الفيديو المدرَّب: 8 لقطات خام من الصفحة -> احتمال السرقة
            raw = self.rfile.read(int(self.headers.get('Content-Length', 0) or 0))
            if not vid_load(): return self.jsend({'ok': False, 'error': VID['err']})
            try:
                p = float(vid_judge(raw)); q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query); cam = (q.get('cam') or [''])[0]
                num = lambda k: int((q.get(k) or ['0'])[0][:9]) if (q.get(k) or ['0'])[0][:9].isdecimal() else 0
                return self.jsend({'ok': True, 'p': round(p, 4), 'id': vid_log(cam, p, min(120, num('w')), 1 if num('cut') else 0)})
            except Exception as e: return self.jsend({'ok': False, 'error': str(e)[:120]})
        if route == 'g2r/set':   # تشغيل/إطفاء العرض بلا إعادة ترميز
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 4096 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: on = bool(json.loads(self.rfile.read(n).decode('utf-8') or '{}').get('on'))
            except Exception: return self.plain(400)
            with open(os.path.join(HERE, 'g2r_on.json'), 'w') as fh: json.dump({'on': on}, fh)
            cam_log('العرض بلا إعادة ترميز (go2rtc): %s باليد' % ('تشغّل' if on else 'انطفى')); return self.plain(200, {'ok': True, 'on': on})
        if route in ('scale/set', 'scale/fix', 'scale/sold', 'scale/sales', 'scale/mode'):
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n < 0 or n > (4 * 1024 * 1024 if route == 'scale/sales' else 16 * 1024) or not self.local_host() or not self.own_page(): self.rfile.read(max(0, n)); return self.plain(403)
            try: j = json.loads(self.rfile.read(n).decode('utf-8') or '{}')
            except Exception: return self.plain(400)
            if not isinstance(j, dict): return self.plain(400)   # (مراجعة 2026-12-08) جسم «[]» كان يطيّح الطلب
            if not SCALES: return self.plain(503, {'error': 'الميزان ما اشتغل'})
            if route == 'scale/mode': return self.plain(200, {'ok': True, 'r': weight_mode(bool(j.get('weight')), True)})
            try: return self.plain(200, {'ok': True, 'r': {'scale/set': SCALES.set, 'scale/fix': SCALES.fix, 'scale/sold': SCALES.sold, 'scale/sales': SCALES.sales}[route](j)})
            except (ValueError, TypeError) as e: return self.plain(400, {'error': str(e)})
        if route.startswith('count/'):
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 64 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: j = json.loads(self.rfile.read(n).decode('utf-8') or '{}')
            except Exception: return self.plain(400)
            if not isinstance(j, dict): return self.plain(400)   # (مراجعة 2026-12-08) جسم «[]» كان يطيّح الطلب
            if not COUNTER: return self.plain(503, {'error': 'العدّاد ما اشتغل'})
            try:
                C, r = COUNTER, route[6:]
                if r == 'settings': return self.plain(200, {'ok': True, 'settings': C.set(j)})
                if r == 'answer': return self.plain(200, {'ok': True, 'a': C.q_answer(j)})
                if r == 'shelf_n': return self.plain(200, {'ok': True, 'n': C.shelf_n(j)})
                if r == 'trial':   # «🧪 جرّب Molmo2 هسة» أو «رجّع للحالي»
                    if j.get('undo'): trial_undo()
                    else: TRIAL_WAKE.set()
                    return self.plain(200, {'ok': True, 'trial': trial_view()})
                if r == 'manual': return self.plain(200, {'ok': True, 'r': C.set_manual(j)})
                if r == 'rollback': return self.plain(200, {'ok': True, 'models': C.rollback(j.get('v', 0))})
                if r == 'train': return self.plain(200, {'ok': True, 'r': C.maybe_train(force=True)})
                if r == 'soak': return self.plain(200, {'ok': True, 'soak': C.soak_start(float(j.get('hours', 24)), COUNTER.wall)})
            except (ValueError, TypeError) as e: return self.plain(400, {'error': str(e)})
            except Exception as e: return self.plain(500, {'error': str(e)[:200]})   # الصفحة لازم تاخذ جواب دائماً (كانت تعلّگ)
            return self.plain(404)
        if route == 'vid/train':   # «درّب هسة» من الجدار
            self.rfile.read(int(self.headers.get('Content-Length', 0) or 0))
            if not self.local_host(): return self.plain(403)
            return self.jsend({'ok': vt_run()})
        if route in ('rules', 'rules/try', 'cases/judge'):   # وظائف بالعربي: حفظ/حذف/اعتماد، تجربة فورية، والحكم ✓/✗ على حالة وظيفة
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 64 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: j = json.loads(self.rfile.read(n).decode('utf-8'))
            except Exception: return self.plain(400)
            if not isinstance(j, dict): return self.plain(400)   # (مراجعة 2026-12-08) جسم «[]» كان يطيّح الطلب
            if route == 'rules/try':   # «جرّب هسة»: السؤال على لقطة الكاميرا الحالية، بدون حفظ ولا تنبيه (بيئة التجربة قبل الاعتماد)
                c = CAMS.get(str(j.get('cam') or '')); q = ar_clean(j.get('q'), 300)
                if not c or not c.frame or not q: return self.jsend({'ok': False, 'error': 'الكاميرا ما بيها صورة هسة' if q else 'اكتب السؤال'})
                import base64
                try: jpg = shrink(c.frame); v = rule_ask(q, jpg)
                except Exception as e: return self.jsend({'ok': False, 'error': 'الفحص فشل: %s' % type(e).__name__})
                return self.jsend({'ok': True, 'img': 'data:image/jpeg;base64,' + base64.b64encode(jpg).decode()} | v) if v else self.jsend({'ok': False, 'error': 'الذكاء المحلي ما جاهز بعد (شوف زر 🧠)'})
            if route == 'cases/judge':
                # (مراجعة 2026-12-08) جواب من صفحة العدّاد كان يغيّر الحالة بالبرنامج بس، والكاميرا بالجدار ما تدري: حالة «تنتظر» تتحول تنبيه أحمر
                # بعد المهلة. هسة الجواب ينحط بطابور والجدار يوصله للكاميرا (نفس «تعليم» زر ✓/✗ بالجدار)
                if j.get('relay'):
                    row = next((r for r in cases_scan() if r['id'] == str(j.get('id') or '')), None)
                    if row and row.get('kind') != 'rule':
                        with TEACH_LOCK: TEACH_Q.append({'id': row['id'], 'cam': row.get('cam'), 'ok': bool(j.get('ok')), 'why': str(j.get('why') or '')[:20], 'sold': bool(j.get('sold')), 't': time.time()}); del TEACH_Q[:-500]
                # حكم ✓/✗ من الجدار ينحفظ هنا بالبرنامج نفسه، مو بس داخل الكاميرا. (خلل ميداني 2026-12-07: «أكمّلهن وأرجعلهن يطلعن نفسهن القديمات»):
                # الكاميرا كانت تتجاهل الحكم إذا التنبيه مو بذاكرتها (ذاكرة المتصفح انمسحت أو تبدّل عنوانها)، فالحكم يضيع والتنبيه يرجع
                with RULES_LOCK:
                    row = next((r for r in cases_scan() if r['id'] == str(j.get('id') or '')), None)
                    if not row or not os.path.isfile(row['_fp']): return self.jsend({'ok': False})
                    e = json.load(open(row['_fp'], encoding='utf-8')); ok = bool(j.get('ok')); why = str(j.get('why') or '')[:20]
                    if e.get('kind') == 'rule':
                        e['truth'] = 'rule' if ok else 'false'
                        if e.get('status') in ('incident', 'info'): e['status'] = 'resolved'; e['resolution'] = 'confirmed' if ok else 'false'; e['t_end'] = e.get('t_end') or time.time()
                    else:
                        e['truth'] = (e.get('kind') or 'removal') if ok else 'false'; e['wall_judged'] = time.time()
                        if why: e['why'] = why
                        # (مراجعة 2026-12-08) «طلعت» من صفحة العدّاد (sold) = علبة طلعت من الرف (بيع عادةً)، مو «سرقة مؤكدة»: كان كل شيل محسوب
                        # ينعد سرقة بالتقرير اليومي وينحفظ للأبد بمجلد «مؤكدة»
                        flip = e.get('status') == 'resolved' and ((ok and e.get('resolution') == 'false') or (not ok and e.get('resolution') in ('theft', 'sold')))   # رجعت بكلامك (✗ ثم «+»، أو ✓ ثم ✗)
                        if e.get('status') in ('incident', 'pending') or flip: e['status'] = 'resolved'; e['resolution'] = ('sold' if j.get('sold') else 'theft') if ok else 'false'; e['t_end'] = e.get('t_end') or time.time()
                    case_write(e, row['_fp'])
                return self.jsend({'ok': True})
            with RULES_LOCK:
                L = rules_load(); op = j.get('op'); rid = str(j.get('id') or (j.get('rule') or {}).get('id') or ''); old = next((r for r in L if r['id'] == rid), None)
                if op == 'del': L = [r for r in L if r['id'] != rid]
                elif op == 'mode' and old and j.get('mode') in ('trial', 'on', 'off'): old['mode'] = j['mode']
                elif op == 'save' and len(L) < 60 + bool(old):
                    r = rule_clean(j.get('rule') or {}, old)
                    if not r: return self.jsend({'ok': False, 'error': 'اكتب السؤال'})
                    L = [r if x['id'] == r['id'] else x for x in L] if old else L + [r]
                else: return self.jsend({'ok': False})
                rules_save(L)
            return self.jsend({'ok': True} | rules_state())
        if route == 'ai/retry':   # «أعد المحاولة هسة» من الجدار: ما ننتظر العشر دقايق
            self.rfile.read(int(self.headers.get('Content-Length', 0) or 0))
            if not AUTO['on'] and cfg_auto_ai(): AUTO['on'] = True; threading.Thread(target=auto_ai, args=(0,), daemon=True).start()
            AUTO_WAKE.set(); return self.jsend({'ok': True})
        if route == 'ai/install':   # تنصيب Ollama من داخل مِرصاد
            self.rfile.read(int(self.headers.get('Content-Length', 0) or 0))
            if os.name != 'nt': return self.jsend({'ok': False, 'error': 'التنصيب التلقائي لويندوز بس'})
            if ollama_up(): return self.jsend({'ok': True, 'already': True})
            if INST['status'] and not INST['done']: return self.jsend({'ok': True})
            threading.Thread(target=install_ollama, daemon=True).start(); return self.jsend({'ok': True})
        if route == 'ai/pull':   # تنزيل أقوى نموذج يناسب الكرت (أو اسم محدد)
            q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'))
            if not ollama_up(): return self.jsend({'ok': False, 'error': 'Ollama مو منصّب أو مو شغّال'})
            if PULL['model'] and not PULL['done']: return self.jsend({'ok': True, 'model': PULL['model']})
            m = (q.get('model') or [''])[0].strip() or pick_model(gpu_info()['vram_gb'])
            if not re.fullmatch(r'[\w.:/-]{2,80}', m): return self.jsend({'ok': False, 'error': 'اسم غلط'})
            threading.Thread(target=pull_model, args=(m,), daemon=True).start(); return self.jsend({'ok': True, 'model': m})
        if route == 'ai/judge':   # حكم محلي بنموذج مفتوح المصدر (نفس شكل طلب وجواب حكم Claude)
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 8 * 1024 * 1024: self.rfile.read(n); return self.jsend({'error': 'كبير'}, 413)
            try: v = local_judge(json.loads(self.rfile.read(n) or b'{}'))
            except Exception as e: return self.jsend({'error': 'الحكم المحلي فشل: %s' % type(e).__name__}, 502)
            return self.jsend(v) if v else self.jsend({'error': 'ماكو نموذج محلي'}, 503)
        if route == 'addip':   # جهاز على شبكة ثانية: نضيف للحاسبة عنوان بنفس شبكته على نفس الكارت (بدون كيبل). ويندوز يسأل موافقة المدير
            q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'))
            ip = (q.get('ip') or [''])[0]
            if not re.fullmatch(r'(\d{1,3}\.){3}\d{1,3}', ip) or os.name != 'nt': return self.jsend({'ok': False, 'error': 'هذا يشتغل على ويندوز بس'})
            net = ip.rsplit('.', 1)[0]; mine = None
            for last in (250, 249, 248, 247, 246, 245):
                cand = '%s.%d' % (net, last)
                if cand == ip: continue
                r = subprocess.run(['ping', '-n', '1', '-w', '400', cand], capture_output=True)
                if r.returncode != 0: mine = cand; break   # ما يرد = فارغ
            if not mine: return self.jsend({'ok': False, 'error': 'ما لكيت عنوان فارغ بهاي الشبكة'})
            ps = ("$i=(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1).ifIndex;"
                  "if(-not $i){$i=(Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object -First 1).ifIndex};"
                  "New-NetIPAddress -InterfaceIndex $i -IPAddress %s -PrefixLength 24 -SkipAsSource $true" % mine)
            subprocess.run(['powershell', '-NoProfile', '-Command', "Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile','-Command',\"%s\"" % ps.replace('"', '`"')], capture_output=True)
            ok = subprocess.run(['ping', '-n', '1', '-w', '800', ip], capture_output=True).returncode == 0
            return self.jsend({'ok': ok, 'mine': mine, 'error': '' if ok else 'انضاف العنوان بس الجهاز بعده ما يرد. تأكد إنه على نفس السويچ'})
        if route == 'clip/hold':   # الجدار: المستخدم بقائمة التنبيهات أو بتفاصيل تنبيه → صنع المقاطع ينتظر (والتنبيه المفتوح ينصنع فوراً)
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 4096 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: now_id = str(json.loads(self.rfile.read(n).decode('utf-8') or '{}').get('now') or '')
            except Exception: now_id = ''
            CLIP_HOLD['t'] = time.time(); CLIP_HOLD['now'] = now_id if CLIP_ID.fullmatch(now_id) else ''
            return self.jsend({'ok': True, 'wait': CLIP_HOLD['wait']})
        if route == 'clip':   # البلاطة ترسل صور الحدث، والجسر يطلع MP4 خفيف (بدل تسجيل المتصفح الثقيل)
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 200 * 1024 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            body = self.rfile.read(n); q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query); cid = (q.get('id') or [''])[0]
            if not CLIP_ID.fullmatch(cid): return self.jsend({'ok': False})
            try: box = [float(v) for v in (q.get('box') or [''])[0].split(',')]; box = box if len(box) == 4 else None
            except Exception: box = None
            num = lambda k, d: int((q.get(k) or [str(d)])[0][:9]) if (q.get(k) or [str(d)])[0][:9].isdecimal() else d
            old = [r['_fp'] for r in cases_scan() if r['id'] == cid]
            f = clip_job(cid, body, num('fps', 10), box, num('cut', 0), os.path.basename(os.path.dirname(old[0])) if old else None)
            return self.jsend({'ok': bool(f), 'kb': round(os.path.getsize(f) / 1024) if f else 0, 'url': '/clip/%s.mp4' % cid})
        if route == 'backup':   # نسخة محلية: كل حالة (بصورها) وكل مقطع ينحفظ بمجلد «نسخة مرصاد» يمّ البرنامج
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 60 * 1024 * 1024: self.rfile.read(n); return self.jsend({'ok': False})
            body = self.rfile.read(n); name = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('name') or [''])[0]
            if not re.fullmatch(r'[\w-]{1,80}\.(json|webm|mp4)', name): return self.jsend({'ok': False})
            gm = re.match(r'(case|clip)_([\w-]+)\.', name)
            if gm and gm.group(2) in gone_ids(): return self.jsend({'ok': True, 'gone': True})   # انمسحت بالتنظيف: ما ترجع
            day = time.strftime('%Y-%m-%d'); d = os.path.join(HERE, 'نسخة مرصاد', day)
            if name.startswith('case_') and name.endswith('.json'):   # حالة انفتحت بيوم سابق تنحدّث بمكانها (ما تتكرر بمجلدين)
                old = [r['_fp'] for r in cases_scan() if r['id'] == name[5:-5] and os.path.isfile(r['_fp'])]
                if old: d = os.path.dirname(old[0]); day = os.path.basename(d)
            os.makedirs(d, exist_ok=True)
            if name.startswith('case_') and name.endswith('.json') and old:   # الكاميرا ما تمسح حكم الجدار إذا هي ما وصلها
                row = next((r for r in cases_scan() if r['_fp'] == old[0]), None)
                if row and row.get('truth'):
                    try:
                        e = json.loads(body.decode('utf-8'))
                        if not e.get('truth'):
                            o = json.load(open(old[0], encoding='utf-8'))
                            for k in ('truth', 'why', 'status', 'resolution', 't_end', 'wall_judged'):
                                if o.get(k) is not None: e[k] = o[k]
                            body = json.dumps(e, ensure_ascii=False).encode('utf-8')
                    except Exception: pass
            tmp = os.path.join(d, name + '.tmp'); open(tmp, 'wb').write(body); os.replace(tmp, os.path.join(d, name))
            if name.startswith('case_') and name.endswith('.json'):
                try: case_put(json.loads(body.decode('utf-8')), os.path.join(d, name))
                except Exception: pass
            return self.jsend({'ok': True, 'dir': os.path.join('نسخة مرصاد', day)})
        if route == 'hb':   # إيقاف باليد: كاميرا وحدة، أو المراقبة كلها من زر ⏻ بالجدار (الحارس ما يرجّع الجدار)
            self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)); q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if (q.get('wall') or [''])[0] == 'stop': WALLHB['stop'] = True; ALERT.clear(); return self.jsend({'ok': True})
            return self.jsend({'ok': hb((q.get('cam') or [''])[0], stop=True)})
        if route == 'store':   # التخزين المشترك بين إطارات الكاميرات (كل إطار بعنوانه، وتخزين المتصفح مفصول لكل عنوان)
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 40 * 1024 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: j = json.loads(self.rfile.read(n).decode('utf-8'))
            except Exception: return self.plain(400)
            if not isinstance(j, dict): return self.plain(400)   # (مراجعة 2026-12-08) جسم «[]» كان يطيّح الطلب
            if isinstance(j.get('seed'), dict): return self.plain(200, {'ok': store_seed(j['seed']), 'v': STORE['v']})
            return self.plain(200, {'ok': True, 'v': store_put(str(j.get('src') or '')[:40], j.get('set') if isinstance(j.get('set'), dict) else {})})
        if route == 'pick':   # اختيار كاميرات الجدار: ينحفظ ويشتغل فوراً (المختارة فقط تسحب بث)
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 1024 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try:
                ids = json.loads(self.rfile.read(n).decode('utf-8')).get('ids'); cfg = migrate(cfg_read())
                assert isinstance(ids, list)
            except Exception: return self.plain(400)
            cfg['wall'] = [c['id'] for c in cfg.get('cameras', []) if c['id'] in ids]
            if [c.id for c in CAMS.values()] != cfg['wall'] or not isinstance(CFG.get('wall'), list):   # نفس الاختيار = ما نعيد تشغيل البث
                cfg_write(cfg); load_cams(cfg); CFG.clear(); CFG.update(cfg)
            WALLHB['t'] = time.time(); WALLHB['stop'] = False
            return self.plain(200, {'ok': True, 'n': len(cfg['wall'])})
        if route == 'autostart':   # يفتح مِرصاد وحده كل ما تشتغل الحاسبة (بسجل ويندوز)
            body = self.rfile.read(int(self.headers.get('Content-Length', 0) or 0))
            q = urllib.parse.parse_qs(body.decode('utf-8', 'replace')) if body else {}
            ok = False
            if os.name == 'nt':
                try: ok = autostart_set((q.get('on') or ['1'])[0] != '0')
                except Exception as e: cam_log('[تشغيل] التشغيل التلقائي ما انحفظ: %s' % e)
            return self.jsend({'ok': ok})
        if route == 'channels':   # حفظ عنوان الجهاز والمستخدم وكلمة السر، ثم جلب قائمة الكاميرات منه
            q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'), keep_blank_values=True)
            old = {}
            try: old = cfg_read()
            except Exception: pass
            on = old.get('nvr') or {}
            host, user = (q.get('host') or [''])[0].strip(), (q.get('user') or [''])[0].strip()
            pw = (q.get('password') or [''])[0] or on.get('password', '')
            http = int((q.get('http') or [on.get('http_port', 80)])[0] or 80)
            try:
                chs = list_channels(host, user, pw, http)
            except urllib.error.HTTPError as e:
                return self.jsend({'error': 'المستخدم أو كلمة السر غلط' if e.code == 401 else 'رفض الجهاز الطلب (%d)' % e.code})
            except Exception:
                return self.jsend({'error': 'ما وصلت لجهاز التسجيل: تأكد من العنوان'})
            migrate(old); k = nvr_key(host, http)
            old['nvr'] = {'host': host, 'rtsp_port': (old['nvrs'].get(k) or on).get('rtsp_port', 554), 'http_port': http, 'user': user, 'password': pw}
            old['nvrs'][k] = old['nvr']
            old.setdefault('cameras', [])
            cfg_write(old)
            saved = [{'channel': c['channel'], 'name': c.get('name')} for c in old['cameras'] if c.get('nvr') == k]
            return self.jsend({'channels': chs, 'saved': saved})
        if route != 'setup':
            self.head(404, 'text/plain'); return
        q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'), keep_blank_values=True)
        old = {}
        try: old = cfg_read()
        except Exception: pass
        migrate(old)
        pw = (q.get('password') or [''])[0] or (old.get('nvr') or {}).get('password', '')
        cfg = {k: v for k, v in old.items() if k not in ('nvr', 'cameras')}
        on = old.get('nvr') or {}
        cfg['nvr'] = {'host': (q.get('host') or [on.get('host', '')])[0].strip(), 'rtsp_port': on.get('rtsp_port', 554), 'http_port': on.get('http_port', 80), 'user': (q.get('user') or [on.get('user', '')])[0].strip(), 'password': pw}
        k = nvr_key(cfg['nvr']['host'], cfg['nvr']['http_port']); cfg.setdefault('nvrs', {})[k] = cfg['nvr']
        keep = [c for c in old.get('cameras', []) if c.get('nvr') != k]   # كاميرات الأجهزة الثانية تبقى مثل ما هي
        base = dict(cfg, cameras=old.get('cameras', []))
        cams = [{'id': cam_id(base, k, int(ch)), 'name': nm.strip() or 'كاميرا %d' % int(ch), 'channel': int(ch), 'nvr': k} for nm, ch in zip(q.get('name', []), q.get('ch', [])) if ch.strip().isdecimal() and len(ch.strip()) < 5]
        cfg['cameras'] = keep + cams
        was, had = set(wall_ids(old)), {c['id'] for c in old.get('cameras', [])}
        cfg['wall'] = [c['id'] for c in cfg['cameras'] if c['id'] in was or c['id'] not in had]
        cfg_write(cfg)
        load_cams(cfg); CFG.clear(); CFG.update(cfg)
        if 'json' in q: return self.jsend({'ok': True, 'first': cams[0]['id'] if cams else '', 'total': len(cfg['cameras']), 'nvrs': len(cfg['nvrs'])})
        self.head(200, 'text/html; charset=utf-8'); self.wfile.write(setup_page('✅ تم الحفظ. انتظر 10 ثواني ثم افتح «حالة الكاميرات» أو «فتح مِرصاد».'))

    def g2r_ws(self, name):
        # ممر WebSocket من المتصفح لـ go2rtc: الجسر يتأكد إن الطلب من هالحاسبة ويضيف كلمة السر (المتصفح ما يعرفها)
        import base64
        if name not in G2R['names'].values() or not self.headers.get('Sec-WebSocket-Key'): return self.plain(404)
        try:
            up = socket.create_connection(('127.0.0.1', G2R['port']), timeout=10)
            up.sendall(('GET /api/ws?src=%s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
                        'Sec-WebSocket-Version: 13\r\nAuthorization: Basic %s\r\n\r\n' % (name, G2R['port'], self.headers['Sec-WebSocket-Key'].strip(),
                        base64.b64encode(('mirsad:' + G2R['pw']).encode()).decode())).encode())
            resp = b''
            while b'\r\n\r\n' not in resp:
                ch = up.recv(4096)
                if not ch: raise OSError('go2rtc سكّر')
                resp += ch
        except Exception as e: return self.plain(502, {'error': str(e)[:100]})
        self.close_connection = True; self.connection.sendall(resp)
        if not resp.startswith(b'HTTP/1.1 101'): up.close(); return
        up.settimeout(None); self.connection.settimeout(None)
        def c2u():
            try:
                while True:
                    b = self.rfile.read1(65536)
                    if not b: break
                    up.sendall(b)
            except Exception: pass
            try: up.shutdown(socket.SHUT_RDWR)
            except Exception: pass
        threading.Thread(target=c2u, daemon=True).start()
        try:
            while True:
                b = up.recv(65536)
                if not b: break
                self.connection.sendall(b)
        except Exception: pass
        try: up.close()
        except Exception: pass

    def count_get(self, r, qs):
        if r in ('', '/'):
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(count_page()); return
        if not COUNTER: return self.plain(503, {'error': 'العدّاد ما اشتغل'})
        C = COUNTER; arg = lambda k: (qs.get(k) or [''])[0]
        def send_file(fp, ctype, hdr=None):
            if not os.path.exists(fp): return self.plain(404)
            b = open(fp, 'rb').read(); self.send_response(200); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(b)))
            for k, v in (hdr or {}).items(): self.send_header(k, v)
            self.send_header('Cache-Control', 'no-store'); self.end_headers()
            try: self.wfile.write(b)
            except OSError: pass
        if r == 'state.json': return self.plain(200, C.state() | {'cams': [{'id': c['id'], 'name': c.get('name', c['id']), 'ch': c.get('channel'), 'wall': c['id'] in (CFG.get('wall') or [])} for c in CFG.get('cameras', [])]})
        if r == 'badge.json':   # خفيف لزر الجدار: كم سؤال ينتظرك
            if C.S.get('mode') == 'shelf':   # نقص الرف: أسئلة «كم علبة طلعت؟» اللي الذكاء ما تأكد منها
                sh = C.shelf_report(mirsad_count.DAY(time.time())) if C.S.get('enabled') else {}; return self.plain(200, {'on': bool(C.S.get('enabled')), 'n': sh.get('ask', 0)})
            q = C.q_next(); return self.plain(200, {'on': C.active(), 'n': min(q['open'], q['left'])})
        if r == 'live.bmp':   # الصورة الحية للعدّاد (العملية تكتبها بس لما هالصفحة مفتوحة)
            open(C.p('want_live'), 'w').close(); fp = C.p('live.bmp')
            try: t = '%.3f' % os.path.getmtime(fp)
            except OSError: t = '0'
            return send_file(fp, 'image/bmp', {'X-T': t})   # وقت الصورة: الصفحة تقدّم المربعات لنفس اللحظة
        if r == 'live.json': open(C.p('want_live'), 'w').close(); return self.plain(200, mirsad_count.jread(C.p('live.json'), {}))
        if r == 'q/next.json': return self.plain(200, C.q_next())
        if r == 'q/img':
            q = arg('qid'); return send_file(C.p('review', q + '.jpg'), 'image/jpeg') if re.fullmatch(r'[qa]\d+(_\d+)?', q) else self.plain(404)
        if r == 'events.json': return self.plain(200, {'events': C.events(arg('day') or None)[-500:]})
        if r == 'days.json': return self.plain(200, C.days())
        if r == 'clip':
            i = arg('id'); return send_file(C.p('clips', i + '.mp4'), 'video/mp4') if re.fullmatch(r'e\d+_\d+', i) else self.plain(404)
        if r == 'log.txt':
            b = '\n'.join([l for l in open(os.path.join(HERE, 'mirsad_cams.log'), encoding='utf-8', errors='replace').read().splitlines()][-300:]).encode('utf-8') if os.path.exists(os.path.join(HERE, 'mirsad_cams.log')) else b''
            self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b); return
        return self.plain(404)

    def creds(self):
        cfg = {}
        try: cfg = cfg_read()
        except Exception: pass
        return cfg.get('nvr') or {}

    def local_host(self):   # طلب من متصفح هذه الحاسبة لعنوان محلي فقط (لا موقع خارجي ولا اسم مربوط على 127.0.0.1)
        o = self.headers.get('Origin', '')
        return bool(LOCAL_HOST.fullmatch((self.headers.get('Host') or '').lower())) and (not o or bool(LOCAL_ORIGIN.fullmatch(o)))

    def own_page(self):   # (مراجعة 2026-12-08) طلب GET يغيّر شي: لازم من صفحات مِرصاد نفسها. local_host() ما يكفي لأن <img> من موقع غريب
        # ما يرسل Origin، بس المتصفح يگول Sec-Fetch-Site: cross-site (برامج بايثون والفحوص ما ترسله = مسموح)
        o = self.headers.get('Origin', '')
        if o: return bool(LOCAL_ORIGIN.fullmatch(o))
        return (self.headers.get('Sec-Fetch-Site') or 'none') in ('none', 'same-origin', 'same-site')

    def plain(self, code, obj=None):   # رد بلا ترويسات CORS: يقراه نفس العنوان فقط (التخزين المشترك بيه رموز تليكرام والجلسة)
        body = json.dumps(obj, ensure_ascii=False).encode() if obj is not None else b''
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)

    def jsend(self, obj, code=200):
        self.head(code, 'application/json; charset=utf-8'); self.wfile.write(json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        sp = urllib.parse.urlsplit(self.path); path = sp.path.strip('/'); qs = urllib.parse.parse_qs(sp.query)
        if path == 'store.json':
            if not self.local_host(): return self.plain(403)
            with STORE_CV: return self.plain(200, {'store': 1, 'v': STORE['v'], 'seeded': STORE['seeded'], 'd': dict(STORE['d'])})
        if path == 'g2r.json':   # هل هالكاميرا تنعرض من go2rtc؟
            if not self.local_host(): return self.plain(403)
            cid = (qs.get('id') or [''])[0]; return self.plain(200, {'ok': bool(G2R['ok'] and cid in G2R['names']), 'name': G2R['names'].get(cid)})
        if path == 'g2r/state.json':
            if not self.local_host(): return self.plain(403)
            return self.plain(200, {'on': g2r_on(), 'bin': bool(g2r_bin()), 'ok': G2R['ok'], 'err': G2R['err'], 'restarts': G2R['restarts'],
                                    'live': sorted(k for k, t in G2R['live'].items() if time.time() - t < 20)})
        if path == 'g2r/live':   # العارض يگول «أعرض من go2rtc هسة»
            if not self.local_host(): return self.plain(403)
            cid = (qs.get('id') or [''])[0]
            if cid in G2R['names']: G2R['live'][cid] = time.time()
            return self.plain(200, {'ok': True})
        if path == 'g2r/video-rtc.js':
            for fp in [os.path.join(HERE, 'g2r', 'video-rtc.js')] + ([os.path.join(BUNDLE, 'g2r', 'video-rtc.js')] if BUNDLE else []):
                if os.path.exists(fp):
                    b = open(fp, 'rb').read(); self.send_response(200); self.send_header('Content-Type', 'text/javascript; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b); return
            return self.plain(404)
        if path == 'g2r/ws':
            if not self.local_host() or not G2R['ok']: return self.plain(403)
            return self.g2r_ws((qs.get('src') or [''])[0])
        if path == 'count' or path.startswith('count/'):
            if not self.local_host(): return self.plain(403)
            return self.count_get(path[6:], qs)
        if path == 'scale' or path.startswith('scale/'):   # ميزان العلّاگات
            if not self.local_host(): return self.plain(403)
            if path == 'scale': self.head(200, 'text/html; charset=utf-8'); self.wfile.write(bundled('scale.html')); return
            if not SCALES: return self.plain(503, {'error': 'الميزان ما اشتغل'})
            if path == 'scale/state.json': return self.plain(200, SCALES.state() | {'weight': weight_mode(), 'tg': bool(tg_cfg()[0]), 'cams': [{'id': c['id'], 'name': c.get('name', c['id']), 'wall': c['id'] in (CFG.get('wall') or [])} for c in CFG.get('cameras', [])]})
            if path == 'scale/img':
                f = (qs.get('f') or [''])[0]
                if not re.fullmatch(r'e\d+(_a)?\.jpg', f) or not os.path.exists(SCALES.p('img', f)): return self.plain(404)
                self.head(200, 'image/jpeg'); self.wfile.write(open(SCALES.p('img', f), 'rb').read()); return
            if path == 'scale/clip':   # مقطع الحدث (من 5 ث قبل الإيد لحد 10 ث بعد النقص)
                f = (qs.get('f') or [''])[0]
                if not re.fullmatch(r'e\d+\.mp4', f) or not os.path.exists(SCALES.p('clip', f)): return self.plain(404)
                self.head(200, 'video/mp4'); self.wfile.write(open(SCALES.p('clip', f), 'rb').read()); return
            return self.plain(404)
        if path == 'store/wait':   # انتظار طويل: يرجع فوراً أول ما إطار ثاني يغيّر شي
            if not self.local_host(): return self.plain(403)
            v = (qs.get('v') or ['0'])[0]; v = int(v[:16]) if v[:16].isdecimal() else 0; src = (qs.get('src') or [''])[0][:40]
            with STORE_CV:
                STORE_CV.wait_for(lambda: STORE['v'] > v, timeout=25)
                return self.plain(200, {'v': STORE['v'], 'ch': store_changes(v, src)})
        if path in ('hb', 'discover', 'thumb') or (path == 'cases' and (qs.get('teach') or [''])[0] == '1'):
            # (مراجعة 2026-12-08) أي موقع يفتحه المتصفح كان يگدر يرسل نبضة «أخضر» برقم كبير ويسكّت إنذار الجدار لحد ما البرنامج ينعاد،
            # أو ياخذ تعليمات صفحة العدّاد قبل الجدار، أو يشغّل فحص الشبكة ويدخل على المسجّل بلا توقف
            if not self.own_page(): return self.plain(403)
        if path == 'hb' and qs.get('wall'):   # نبضة جدار الكاميرات: طول ما هو مفتوح الحارس مرتاح
            WALLHB['t'] = time.time(); WALLHB['stop'] = False; return self.jsend({'ok': True})
        if path == 'hb':   # نبضة كاميرا (الإيقاف بطلب POST من نفس الحاسبة بس)
            n = lambda k: int(((qs.get(k) or ['0'])[0] or '0')[:4]) if ((qs.get(k) or ['0'])[0] or '0')[:4].isdecimal() else 0
            sq = (qs.get('seq') or ['0'])[0]
            return self.jsend({'ok': hb((qs.get('cam') or [''])[0], st=(qs.get('st') or [''])[0], inc=n('inc'), pend=n('pend'), seq=int(sq[:16]) if sq[:16].isdecimal() else 0, nag=n('nag'))})
        if path == 'discover':
            d = discover()
            if not d: d = scan_subnet()   # خطة ب
            return self.jsend({'devices': d})
        if path == 'thumb':   # صورة مصغّرة من قناة، بالبيانات المحفوظة (كلمة السر لا تمر بالمتصفح)
            n = self.creds()
            try:
                jpg = snapshot(n['host'], n['user'], n['password'], int(qs.get('ch', ['1'])[0]), int(n.get('http_port', 80)))
                self.head(200, 'image/jpeg'); self.wfile.write(jpg)
            except Exception:
                self.head(502, 'text/plain')
            return
        if path == 'setup':
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(setup_page()); return
        if path == 'pick':
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(pick_page()); return
        if path in ('pick.json', 'pick/thumb'):
            cfg = {}
            try: cfg = migrate(cfg_read())
            except Exception: pass
            if path == 'pick.json':
                on = wall_ids(cfg); app_file()
                return self.jsend({'cameras': [{'id': c['id'], 'name': c.get('name', c['id']), 'on': c['id'] in on} for c in cfg.get('cameras', [])], 'chosen': isinstance(cfg.get('wall'), list), 'old_page': APP['old']})
            cam = next((c for c in cfg.get('cameras', []) if c['id'] == (qs.get('id') or [''])[0]), None); jpg = thumb(cfg, cam) if cam else None
            if not jpg: self.head(502, 'text/plain'); return
            self.head(200, 'image/jpeg'); self.wfile.write(jpg); return
        if path == 'mp/ok.json':   # هل «ذكاء الصفحة» (MediaPipe ونماذجه) موجود مع البرنامج؟ إذا نعم الصفحة تحمّله من هنا ولا تحتاج إنترنت
            d = mp_dir(); miss = [f for f in MP_FILES if not (d and os.path.isfile(os.path.join(d, *f.split('/'))))]
            return self.jsend({'ok': not miss, 'missing': miss})
        if path.startswith('mp/'):
            d = mp_dir(); rel = path[3:]
            if not d or rel not in MP_FILES: self.head(404, 'text/plain'); return   # قائمة ثابتة: لا يُقرأ أي ملف آخر من القرص
            fp = os.path.join(d, *rel.split('/'))
            if not os.path.isfile(fp): self.head(404, 'text/plain'); return
            ct = 'text/javascript' if rel.endswith(('.mjs', '.js')) else 'application/wasm' if rel.endswith('.wasm') else 'application/octet-stream'
            self.send_response(200); self.send_header('Content-Type', ct); self.send_header('Content-Length', str(os.path.getsize(fp)))
            self.send_header('Access-Control-Allow-Origin', '*'); self.send_header('Cache-Control', 'public, max-age=604800'); self.end_headers()
            with open(fp, 'rb') as f: shutil.copyfileobj(f, self.wfile)
            return
        if path == 'help':   # دليل قسم تقنية المعلومات
            for fp in [os.path.join(HERE, 'help.html')] + ([os.path.join(BUNDLE, 'help.html')] if BUNDLE else []):
                if os.path.exists(fp):
                    self.head(200, 'text/html; charset=utf-8'); self.wfile.write(open(fp, 'rb').read()); return
        if path == 'view':   # عارض البث: صورة الكاميرا فقط بصفحة لحالها (شرحها عند VIEW_HTML)
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(VIEW_HTML.encode('utf-8')); return
        if path == 'app':   # مِرصاد نفسه من نفس الكمبيوتر (mirsad.html أو haris.html بجانب الجسر)
            fp = app_file()
            if fp:   # الصفحة تنعرض داخل إطار بجدار الكاميرات المحلي فقط، مو بأي موقع ثاني
                self.head(200, 'text/html; charset=utf-8', {'Content-Security-Policy': "frame-ancestors 'self' http://127.0.0.1:* http://localhost:*"}); self.wfile.write(open(fp, 'rb').read()); return
            self.head(404, 'text/plain; charset=utf-8'); self.wfile.write('ضع mirsad.html بجانب الجسر'.encode()); return
        if path == 'vid/status':   # هل نموذج الفيديو المدرَّب جاهز على هذه الحاسبة؟
            ok = vid_load(); return self.jsend({'ok': ok, 'th': (VID['head'] or {}).get('th', 0.5) if ok else None, 'error': VID['err']})
        if path == 'health.json':
            if not self.local_host(): return self.plain(403)
            return self.plain(200, health())
        if path == 'diag.txt':
            b = diag_text().encode('utf-8'); self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.send_header('Cache-Control', 'no-store'); self.end_headers()
            try: self.wfile.write(b)
            except OSError: pass
            return
        if path == 'rules.json': return self.jsend(rules_state())
        if path == 'learn.json': return self.jsend(learn_state())
        if path == 'vid/train.json': return self.jsend(vt_state() | {'busy': VT['busy'], 'need': list(VT_MIN)})
        if path == 'ai/status':
            m, tags = local_model(); g = gpu_info()
            return self.jsend({'ok': bool(m), 'model': m or '', 'installed': tags[:20], 'ollama': ollama_up(), 'gpu': g, 'suggest': pick_model(g['vram_gb']), 'pull': PULL, 'inst': INST, 'win': os.name == 'nt', 'auto': AUTO['state'], 'auto_on': AUTO['on'], 'err': AUTO['err']})
        if path == 'cases':   # كل حالات كل الكاميرات (من النسخة المحلية): للجدار والتقرير اليومي
            days = max(1, min(31, int((qs.get('days') or ['1'])[0][:4] or 1) if (qs.get('days') or ['1'])[0][:4].isdecimal() else 1))
            rows = cases_scan(); teach = []
            if (qs.get('teach') or [''])[0] == '1':   # الجدار ياخذ تعليمات صفحة العدّاد ويوصلها للكاميرات
                with TEACH_LOCK: teach = [x for x in TEACH_Q if time.time() - x['t'] < 86400]; TEACH_Q.clear()
            return self.jsend({'cases': cases_summary(days, rows=rows), 'stats': case_stats(rows, days), 'total': len(rows), 'clips_wait': CLIP_HOLD['wait'], 'teach': teach})
        if path == 'cases/export':   # «📤 ملف التصحيحات»: تنزيل من نفس الحاسبة فقط، بلا ترويسات CORS (موقع خارجي ما يگدر يقراه)
            if not self.local_host(): return self.plain(403)
            body = json.dumps(cases_export(), ensure_ascii=False).encode('utf-8')
            self.send_response(200); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(body)))
            self.send_header('Content-Disposition', 'attachment; filename="mirsad-tashih-%s.json"' % time.strftime('%Y-%m-%d-%H%M')); self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body); return
        if path == 'cases/have':   # شنو محفوظ من حالات هذي الكاميرا: الإطار يعيد إرسال اللي ما وصل
            cam = (qs.get('cam') or [''])[0]; have = {k: '*' for k, v in list(gone_ids().items()) if v[1] == cam}   # '*' = انمسحت، لا تعيدها
            have.update({r['id']: r.get('sig') or '' for r in cases_scan() if (r.get('cam') or '') == cam}); return self.jsend({'ready': IDX['ready'], 'have': have})
        if path.startswith('clip/'):
            cid = path[5:].rsplit('.', 1)[0]; f = clip_path(cid) if CLIP_ID.fullmatch(cid) else None
            if not f: return self.plain(404)
            size = os.path.getsize(f); a0, b0 = 0, size - 1; m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', '') or '')
            if m and (m.group(1) or m.group(2)):
                if m.group(1): a0 = int(m.group(1)); b0 = min(size - 1, int(m.group(2))) if m.group(2) else size - 1
                else: a0 = max(0, size - int(m.group(2)))
                if a0 > b0 or a0 >= size: self.send_response(416); self.send_header('Content-Range', 'bytes */%d' % size); self.end_headers(); return
            self.send_response(206 if m and (m.group(1) or m.group(2)) else 200); self.send_header('Content-Type', 'video/mp4' if f.endswith('.mp4') else 'video/webm')
            self.send_header('Accept-Ranges', 'bytes'); self.send_header('Content-Length', str(b0 - a0 + 1)); self.send_header('Cache-Control', 'private, max-age=3600')
            if m and (m.group(1) or m.group(2)): self.send_header('Content-Range', 'bytes %d-%d/%d' % (a0, b0, size))
            self.end_headers()
            try:
                with open(f, 'rb') as fh: fh.seek(a0); self.wfile.write(fh.read(b0 - a0 + 1))
            except OSError: pass
            return
        if path == 'cases/img':
            im = case_img((qs.get('id') or [''])[0])
            if not im: return self.plain(404)
            self.send_response(200); self.send_header('Content-Type', im[0]); self.send_header('Content-Length', str(len(im[1]))); self.send_header('Cache-Control', 'max-age=86400'); self.end_headers()
            try: self.wfile.write(im[1])
            except OSError: pass
            return
        if path == 'cameras' and 'text/html' in (self.headers.get('Accept') or ''):
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(wall_page()); return
        if path in ('', 'cameras', 'cameras.json'):
            body = json.dumps({'mirsad_bridge': 1, 'cameras': [c.status() for c in CAMS.values()], 'load': load_state()}, ensure_ascii=False).encode()
            self.head(200, 'application/json; charset=utf-8'); self.wfile.write(body); return
        parts = path.split('/')
        if len(parts) == 2 and parts[0] == 'cam':
            cid, ext = os.path.splitext(parts[1])
            c = CAMS.get(cid)
            if not c:
                self.head(404, 'text/plain'); return
            if ext == '.jpg':
                if not c.frame:
                    self.head(503, 'text/plain'); return
                self.head(200, 'image/jpeg'); self.wfile.write(c.frame); return
            gone = lambda: bool(select.select([self.connection], [], [], 0)[0])   # المتصفح سدّ الاتصال (ماكو شي يرسله غير الإغلاق)
            if ext == '.mjpg' and qs.get('full'):   # الحجم الكامل عند التكبير: يشتغل هنا وينطفي لما ينسد الاتصال
                f = c.full; f.open(); last = f.n
                try:   # (مراجعة 2026-12-08) الرأس داخل try: لو المتصفح سدّ قبل ما نبدي، البث الكامل ينطفي وما يبقى شغّال للأبد
                    self.head(200, 'multipart/x-mixed-replace; boundary=mirsadframe')
                    while c.alive:
                        with f.cv:
                            f.cv.wait_for(lambda: f.n != last, timeout=4)
                            jpg, new = f.frame, f.n != last; last = f.n
                        if not new:
                            if gone(): break
                            f.ensure(); continue
                        self.wfile.write(b'--mirsadframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(jpg) + jpg + b'\r\n')
                except OSError: pass
                finally: f.close()
                return
            if ext == '.mjpg':
                c.want.set()
                self.head(200, 'multipart/x-mixed-replace; boundary=mirsadframe')
                last = c.n if c.frame is None else -1   # لا صورة بعد: ننتظر أول صورة
                try:
                    while True:
                        # الكاميرا أُعيد إنشاؤها (حفظ الإعدادات): نكمل على الجديدة بنفس الاتصال حتى ما تتجمّد البلاطة المفتوحة
                        if not c.alive:
                            c = CAMS.get(cid)
                            if not c: return
                            c.want.set(); last = -1
                        with c.cv:
                            c.cv.wait_for(lambda: (c.n != last and c.frame is not None) or not c.alive, timeout=10)
                            if c.n == last or c.frame is None:
                                jpg = None
                            else: jpg, last = c.frame, c.n
                        if jpg is None:
                            if gone(): return
                            continue
                        self.wfile.write(b'--mirsadframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(jpg) + jpg + b'\r\n')
                except OSError:
                    return
        self.head(404, 'text/plain')


def find_private():
    """نسخة الشركة (mirsad.html، فيها المفاتيح) لا تُبنى على GitHub العام. نبحث عنها تلقائياً في التنزيلات وسطح المكتب والمستندات
    (ملفاً مباشراً أو داخل zip «مرصاد…») وننسخ الأحدث بجانب البرنامج، فيعمل الحكم الذكي بلا خطوات يدوية."""
    import zipfile, glob
    dst = os.path.join(HERE, 'mirsad.html'); home = os.path.expanduser('~'); best = None
    for d in ('Downloads', 'Desktop', 'Documents', os.path.join('OneDrive', 'Desktop'), os.path.join('OneDrive', 'Documents')):
        root = os.path.join(home, d)
        if not os.path.isdir(root): continue
        for fp in glob.glob(os.path.join(root, '**', 'mirsad*.html'), recursive=True)[:50]:
            t = os.path.getmtime(fp)
            if not best or t > best[0]: best = (t, fp, None)
        for zp in glob.glob(os.path.join(root, '**', '*.zip'), recursive=True)[:200]:
            if os.path.getsize(zp) > 200_000_000: continue
            try:
                with zipfile.ZipFile(zp) as z:
                    for n in z.namelist():
                        if n.endswith('mirsad.html'):
                            t = os.path.getmtime(zp)
                            if not best or t > best[0]: best = (t, zp, n)
            except Exception: pass
    if not best: return False
    if os.path.exists(dst) and os.path.getmtime(dst) >= best[0]: return True
    try:
        if best[2]:
            with zipfile.ZipFile(best[1]) as z: open(dst, 'wb').write(z.read(best[2]))
        else:
            import shutil as sh; sh.copyfile(best[1], dst)
        print('نسخة الشركة: أُخذت من', best[1], flush=True); return True
    except Exception: return False


# ----- الحارس: مِرصاد ما يتوقف -----
# كل كاميرا (داخل بلاطتها بالجدار) ترسل «نبضة» كل 20 ثانية وبيها لونها، والجدار نفسه ينبض كل 15 ثانية. إذا الجدار سكت 3 دقايق الجسر يفتحه من جديد،
# وبعد إعادة تشغيل الحاسبة ينفتح الجدار وحده وكل الكاميرات وياه. وويندوز ما ينام طول ما البرنامج شغّال.
WATCH, WATCH_LOCK, T0, ALERT, CFG = {}, threading.Lock(), time.time(), {}, {}
WALLHB = {'t': time.time(), 'stop': False}
# (شكوى ميدانية: «البث يقطع بالثانية مرتين»): صفحة الكاميرا تحلل الصورة كل نص ثانية (أيدي، وضعية، محرك) على نفس الخيط اللي يرسم البث،
# فكل تحليل يوگف الصورة لحظة. الحل: الصورة تنعرض بصفحة صغيرة لحالها على عنوان ثاني (v….localhost = عملية متصفح ثانية) داخل البلاطة،
# فالتحليل مهما ثگل ما يوگفها. البلاطة تگولها: full (كبّر = الحجم الكامل) و hold (استراحة = آخر لقطة واگفة).
VIEW_HTML = r'''<!doctype html><html><head><meta charset="utf-8"><title>view</title>
<style>html,body{margin:0;height:100%;background:#000;overflow:hidden}img,canvas,#g{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}
#g video{object-fit:contain;background:#000}#g[hidden]{display:none}</style></head><body>
<img id="a" alt=""><img id="b" alt="" hidden><div id="g" hidden></div><canvas id="c" hidden></canvas>
<script>
const id=new URLSearchParams(location.search).get('id')||'', U='/cam/'+encodeURIComponent(id)+'.mjpg', a=document.getElementById('a'), b=document.getElementById('b'), c=document.getElementById('c');
let full=false, held=false;
const open=(im,u)=>{ im.src=u+(u.indexOf('?')<0?'?':'&')+'r='+Date.now(); }, shut=im=>{ im.removeAttribute('src'); im.src=''; };
// go2rtc: البث الأصلي نفسه بلا إعادة ترميز (المتصفح يفكّه بكرت الشاشة). إذا ما اشتغل خلال 12 ث أو وگف 8 ث نرجع للصور (MJPEG) ونجرب بعد 5 دقايق
const g=document.getElementById('g'); let G=null, gname=null, gnext=0;
const gon=()=>!!(G&&G.ok);
async function gstart(){ if(held||G) return; gnext=Date.now()+300000;
  try{ if(!gname){ const j=await (await fetch('/g2r.json?id='+encodeURIComponent(id))).json(); if(!j.ok) return; gname=j.name; }
    const {VideoRTC}=await import('/g2r/video-rtc.js'); if(!customElements.get('video-rtc')) customElements.define('video-rtc',VideoRTC);
    const el=document.createElement('video-rtc'); el.mode='mse'; el.media='video'; el.background=true; el.visibilityCheck=false; g.appendChild(el);
    el.src=location.origin+'/g2r/ws?src='+gname; G={el,t0:Date.now(),ok:false,ct:-1,tct:Date.now()}; }catch(e){ G=null; } }
function gstop(back){ if(!G) return; try{ G.el.remove(); }catch(e){} const was=G.ok; G=null; g.hidden=true; if(back&&!held){ open(a,U); if(full) open(b,U+'?full=1'); } return was; }
setInterval(()=>{ if(!G){ if(!held&&Date.now()>gnext) gstart(); return; } const v=G.el.video; if(!v) return; v.controls=false;
  if(v.currentTime!==G.ct){ G.ct=v.currentTime; G.tct=Date.now(); }
  const moving=v.readyState>=2&&Date.now()-G.tct<1500;
  if(!G.ok&&moving&&v.videoWidth){ G.ok=true; g.hidden=false; shut(a); shut(b); b.hidden=true; c.hidden=true; }
  else if(!G.ok&&Date.now()-G.t0>12000) gstop(false);
  else if(G.ok&&Date.now()-G.tct>8000) gstop(true); },250);
setInterval(()=>{ if(gon()&&!held) fetch('/g2r/live?id='+encodeURIComponent(id)).catch(()=>{}); },5000);
a.onerror=()=>setTimeout(()=>{ if(!held&&!gon()) open(a,U); },3000);
b.onerror=()=>setTimeout(()=>{ if(full&&!held&&!gon()) open(b,U+'?full=1'); },3000);
open(a,U); gstart();
// الحجم الكامل يطلع أول ما توصل أول صورة منه، ولوحة الاستراحة تنشال أول ما يرجع البث
setInterval(()=>{ b.hidden=!(full&&!held&&b.naturalWidth&&!gon()); if(!held&&!c.hidden&&(a.naturalWidth||gon())) c.hidden=true; },150);
addEventListener('message',ev=>{ if(ev.source!==parent||!/^http:\/\/k[a-z0-9]+\.localhost(:\d+)?$/.test(ev.origin)) return; const m=ev.data||{};
  if('full' in m && !!m.full!==full){ full=!!m.full; if(!gon()){ if(full){ if(!held) open(b,U+'?full=1'); } else { b.hidden=true; shut(b); } } }   // go2rtc هو أصلاً بالحجم الكامل
  if('hold' in m && !!m.hold!==held){ held=!!m.hold;
    if(held){ const v=gon()&&G.el.video, im=full&&b.naturalWidth?b:a, w=v?v.videoWidth:im.naturalWidth, h=v?v.videoHeight:im.naturalHeight;
      if(w){ c.width=w; c.height=h; c.getContext('2d').drawImage(v||im,0,0,w,h); c.hidden=false; } const wasG=gstop(false); shut(a); shut(b); b.hidden=true; if(wasG) gnext=0; }
    else { if(gnext===0||gname){ gnext=0; gstart(); } open(a,U); if(full) open(b,U+'?full=1'); } } });
// نبضة للبلاطة: العارض حي ويرسم (للاختبار والتشخيص)
let n=0, gap=0, last=performance.now(); const raf=()=>{ const t=performance.now(); gap=Math.max(gap,t-last); last=t; n++; requestAnimationFrame(raf); }; requestAnimationFrame(raf);
setInterval(()=>{ try{ const v=gon()&&G.el.video; parent.postMessage({mirsadView:1,w:v?v.videoWidth:a.naturalWidth,fw:v?v.videoWidth:b.naturalWidth,full:full&&(!!v||!b.hidden),held:held&&!c.hidden,gap:Math.round(gap),n:n,vw:innerWidth,vh:innerHeight,mode:v?'g2r':'mjpeg'},'*'); }catch(e){} gap=0; },1000);
</script></body></html>'''
UI_VER, UI_RE, APP = 11, re.compile(rb'<meta name="mirsad-ui" content="(\d+)"'), {'fp': '', 'old': False}
def ui_ver(fp):
    try:
        m = UI_RE.search(open(fp, 'rb').read(4096)); return int(m.group(1)) if m else 0
    except Exception: return -1
def app_file():
    """الصفحة اللي تنعرض داخل البلاطات: نسخة الشركة (mirsad.html) إذا كانت من إصدار هذا البرنامج، وإلا الصفحة المبنية داخل البرنامج نفسه.
    ملف شركة قديم ما ينعرض (واجهته قديمة وما تعرف الجدار)؛ بس نگول للمستخدم ينزّل المجلد الجديد حتى يرجع الحكم الذكي."""
    c = [os.path.join(HERE, f) for f in ('mirsad.html', 'haris.html')] + ([os.path.join(BUNDLE, 'haris.html')] if BUNDLE else [])
    c = [fp for fp in c if os.path.exists(fp)]; ok = [fp for fp in c if ui_ver(fp) >= UI_VER]
    APP['old'] = bool(c) and os.path.basename(c[0]) == 'mirsad.html' and (not ok or ok[0] != c[0])
    APP['fp'] = (ok or c or [''])[0]; return APP['fp']
LOCAL_ORIGIN = re.compile(r'http://(127\.0\.0\.1|localhost|[a-z0-9-]+\.localhost)(:\d+)?')
LOCAL_HOST = re.compile(r'(127\.0\.0\.1|localhost|[a-z0-9-]+\.localhost|\[::1\])(:\d+)?')
# ----- التخزين المشترك: إعدادات مِرصاد وعارضاته وتعلّمه تنحفظ هنا (store.json يمّ البرنامج) وتتوزع على كل إطارات الكاميرات -----
STORE, STORE_CV = {'v': 0, 'boot': 0, 'seeded': False, 'd': {}, 'kv': {}, 'ks': {}, 'dirty': False}, threading.Condition()
STORE_KEY, VOLATILE = re.compile(r'(haris_|mirsad_)[\w-]{0,80}'), ('mirsad_tg_lead',)
def store_path(): return os.path.join(HERE, 'store.json')
def store_load():
    try:
        j = json_read(store_path(), {})
        STORE['d'] = {k: v for k, v in (j.get('d') or {}).items() if STORE_KEY.fullmatch(k) and isinstance(v, str)}; STORE['seeded'] = bool(j.get('seeded'))
    except Exception: pass
    STORE['v'] = STORE['boot'] = int(time.time() * 1000)   # رقم نسخة يكبر دائماً حتى بعد إعادة تشغيل البرنامج
def store_ok(k, v): return isinstance(k, str) and bool(STORE_KEY.fullmatch(k)) and (v is None or (isinstance(v, str) and len(v) <= 8_000_000))
def store_put(src, sets):
    with STORE_CV:
        ch = False
        for k, v in sets.items():
            if not store_ok(k, v) or STORE['d'].get(k) == v: continue
            STORE['v'] += 1; ch = True
            if v is None: STORE['d'].pop(k, None)
            else: STORE['d'][k] = v
            STORE['kv'][k], STORE['ks'][k] = STORE['v'], src
            if k not in VOLATILE: STORE['dirty'] = True
        if ch: STORE_CV.notify_all()
        return STORE['v']
def store_seed(d):
    with STORE_CV:
        if STORE['seeded']: return False
        for k, v in d.items():
            if store_ok(k, v) and v is not None and k not in STORE['d']: STORE['d'][k] = v
        STORE['seeded'] = STORE['dirty'] = True; STORE['v'] += 1; STORE['boot'] = STORE['v']; STORE_CV.notify_all()
        return True
def store_changes(v, src):
    if v < STORE['boot']: return dict(STORE['d'])   # إطار من قبل إعادة التشغيل أو قبل التهيئة: ياخذ الكل
    return {k: STORE['d'].get(k) for k, kv in STORE['kv'].items() if kv > v and STORE['ks'].get(k) != src}
def store_saver():
    while True:
        time.sleep(3)
        with STORE_CV:
            if not STORE['dirty']: continue
            STORE['dirty'] = False; body = json.dumps({'seeded': STORE['seeded'], 'd': {k: v for k, v in STORE['d'].items() if k not in VOLATILE}}, ensure_ascii=False)
        try: json_write(store_path(), body)
        except Exception:   # (مراجعة 2026-12-08) قبل كان التغيير يضيع بصمت إذا الكتابة فشلت مرة؛ هسة نعيدها بالدورة الجاية
            with STORE_CV: STORE['dirty'] = True
def hb(cam, stop=False, st=None, inc=0, pend=0, seq=0, nag=0):
    if cam not in CAMS: return False
    if seq > (time.time() + 60) * 1000: return False   # (مراجعة 2026-12-08) نبضة «من المستقبل» كانت تخلّي كل النبضات الحقيقية «قديمة»
    old = ALERT.get(cam)   # نبضة قديمة توصل متأخرة ما تمسح لون أحدث منها
    if st in ('green', 'yellow', 'red') and not stop and not (seq and old and old.get('seq', 0) > seq): ALERT[cam] = {'st': st, 'inc': inc, 'pend': pend, 't': time.time(), 'seq': seq, 'nag': 1 if nag else 0}
    if stop: ALERT.pop(cam, None)
    with WATCH_LOCK:
        if stop: WATCH.pop(cam, None)
        else: WATCH[cam] = time.time()
    return True
def open_wall(port): webbrowser.open('http://127.0.0.1:%d/cameras' % port)
def watchdog(port, grace=int(os.environ.get('MIRSAD_WD_GRACE', 200))):
    # الجدار هو اللي يشغّل كل الكاميرات: إذا انسد أو علّگ (ما ينبض) والمراقبة مو موقّفة باليد (زر ⏻)، ينفتح من جديد وترجع كل الكاميرات وياه.
    # والبلاطة اللي تعلّگ وحدها يعيد تحميلها الجدار نفسه
    tick, start = int(os.environ.get('MIRSAD_WD_TICK', 30)), int(os.environ.get('MIRSAD_WD_START', 120)); prev = time.time()
    while True:
        time.sleep(tick)
        nw = time.time(); slept = nw - prev > 2 * tick + 5 or nw < prev; prev = nw
        if slept: WALLHB['t'] = nw; continue   # (مراجعة 2026-12-08) الحاسبة نامت أو الساعة قفزت: الجدار الحي ما لحگ ينبض، فكان ينفتح جدار ثاني
        if time.time() - T0 < start or not CAMS or WALLHB['stop']: continue   # ماكو كاميرات مختارة = شاشة الاختيار تنتظر المستخدم
        if time.time() - WALLHB['t'] > grace:
            print('الحارس: جدار الكاميرات مسدود أو واگف، أفتحه من جديد', flush=True)
            WALLHB['t'] = time.time()   # مهلة قبل المحاولة الجاية
            open_wall(port)
# ----- go2rtc (MIT، طلب المستخدم 2026-12-06): الجدار يعرض البث الرئيسي نفسه بلا إعادة ترميز (MSE بالمتصفح، فكّه بكرت الشاشة)،
# مثل Frigate. ما يوصله غير مِرصاد: يسمع على 127.0.0.1 بكلمة سر جديدة كل تشغيل، بلا خادم RTSP ولا WebRTC ولا exec، والمتصفح يوصله من
# خلال الجسر بس (/g2r/ws). الإعداد بالملف بلا أسرار (${MIRSAD_SRC_n})، الروابط بكلمات السر تنطى بمتغيرات البيئة.
# إذا ماكو go2rtc أو الكاميرا ما تشتغل بيه (مثلاً H.265 والمتصفح ما يدعمه) العارض يرجع وحده للطريقة القديمة (MJPEG).
G2R = {'proc': None, 'port': 0, 'pw': '', 'names': {}, 'err': '', 'ok': False, 'sig': None, 'live': {}, 'restarts': 0}
def g2r_bin():
    for fp in [os.environ.get('MIRSAD_GO2RTC') or ''] + ([os.path.join(BUNDLE, 'go2rtc.exe')] if BUNDLE else []) + [os.path.join(HERE, 'go2rtc.exe'), os.path.join(HERE, 'go2rtc')]:
        if fp and os.path.isfile(fp): return fp
    return None
def g2r_on():
    # تجريبي ومطفي افتراضياً لحد ما ينفحص على حاسبة المستخدم: يتشغّل من «📦 العدّاد ← 🩺 صحة البث» (g2r_on.json يمّ البرنامج) أو go2rtc: true
    if CFG.get('go2rtc') is False: return False
    try: return bool(json.load(open(os.path.join(HERE, 'g2r_on.json'))).get('on')) or CFG.get('go2rtc') is True
    except Exception: return CFG.get('go2rtc') is True
def g2r_name(cid): return 'c' + hashlib.md5(cid.encode('utf-8')).hexdigest()[:10]
def g2r_port(want):
    for p in range(want, want + 20):
        try:
            s = socket.socket(); s.bind(('127.0.0.1', p)); s.close(); return p
        except OSError: pass
    return want
def g2r_api(path, timeout=3):
    import base64
    rq = urllib.request.Request('http://127.0.0.1:%d%s' % (G2R['port'], path), headers={'Authorization': 'Basic ' + base64.b64encode(('mirsad:' + G2R['pw']).encode()).decode()})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=timeout) as r: return r.read()
def g2r_stop():
    p = G2R['proc']; G2R['ok'] = False; G2R['proc'] = None
    if p and p.poll() is None:
        try: p.kill(); p.wait(5)
        except Exception: pass
def g2r_start(cams):
    g2r_stop(); exe = g2r_bin()
    G2R['pw'] = uuid.uuid4().hex; G2R['port'] = g2r_port(int(CFG.get('g2r_port', 1984))); env = dict(os.environ, MIRSAD_G2R_PW=G2R['pw']); streams, names = {}, {}
    for i, c in enumerate(cams):
        n = g2r_name(c.id); names[c.id] = n
        if c.is_file: streams[n] = 'ffmpeg:%s#input=loopfile#video=copy' % os.path.abspath(c.src)
        else: env['MIRSAD_SRC_%d' % i] = c.src; streams[n] = '${MIRSAD_SRC_%d}' % i
    conf = {'app': {'modules': ['api', 'ws', 'mp4', 'rtsp', 'ffmpeg']}, 'log': {'level': 'warn', 'format': 'text'},
            'api': {'listen': '127.0.0.1:%d' % G2R['port'], 'username': 'mirsad', 'password': '${MIRSAD_G2R_PW}', 'local_auth': True},
            'rtsp': {'listen': ''}, 'ffmpeg': {'bin': FFMPEG, 'loopfile': '-re -stream_loop -1 -i {input}'}, 'streams': streams}
    fp = os.path.join(HERE, 'mirsad_go2rtc.yaml')
    with open(fp, 'w', encoding='utf-8') as fh: json.dump(conf, fh, ensure_ascii=False, indent=1)
    tail = collections.deque(maxlen=20)
    p = own(subprocess.Popen([exe, '-config', fp], cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
    threading.Thread(target=lambda: [tail.append(l[:300]) for l in iter(p.stdout.readline, b'')], daemon=True).start()
    G2R.update(proc=p, names=names, tail=tail)
    for _ in range(40):
        time.sleep(0.25)
        if p.poll() is not None: break
        try: g2r_api('/api'); G2R['ok'] = True; G2R['err'] = ''; return True
        except Exception: pass
    G2R['err'] = (b''.join(tail).decode('utf-8', 'replace').strip().splitlines() or ['go2rtc ما اشتغل'])[-1][:200]; g2r_stop(); return False
def g2r_loop():
    while True:
        try:
            cams = [c for c in list(CAMS.values())]
            want = g2r_on() and bool(g2r_bin()) and bool(cams)
            sig = tuple(sorted((c.id, c.src) for c in cams)) if want else None
            alive = bool(G2R['proc'] and G2R['proc'].poll() is None)
            if sig != G2R['sig'] or (want and not alive):
                if G2R['sig'] == sig and want: G2R['restarts'] += 1; cam_log('go2rtc وقف — %s — أعيد تشغيله' % G2R.get('err') or '')
                G2R['sig'] = sig
                if want: G2R['live'] = {}; ok = g2r_start(cams); (not ok) and cam_log('go2rtc ما اشتغل: %s (العرض يبقى بالطريقة القديمة)' % G2R['err'])
                else: g2r_stop()
            for c in cams:   # البلاطة اللي تعرض من go2rtc: بث التحليل يخف لـ 8 صور/ث (يرجع كامل إذا العرض رجع للقديم 20 ث)
                light = G2R['ok'] and time.time() - G2R['live'].get(c.id, 0) < 20 and not c.is_file
                if light != c.light:
                    c.light = light; cam_log('[%s] %s' % (c.id, 'العرض صار من البث الأصلي بلا إعادة ترميز (go2rtc)، والتحليل 8 صور/ث' if light else 'العرض رجع للطريقة القديمة، التحليل بكل الصور'))
                    try: c.proc and c.proc.kill()
                    except Exception: pass
        except Exception as e: G2R['err'] = str(e)[:200]
        time.sleep(3 if G2R['ok'] or not G2R['sig'] else 10)


# ----- عدّاد الكراتين (mirsad_count.py): كاميرا وحدة، التحليل بعملية منفصلة على البث الخفيف، ومقاطع بلا إعادة ترميز -----
COUNTER = None
def count_cam(cid, stream=2):
    cam = next((c for c in CFG.get('cameras', []) if c.get('id') == cid), None)
    if not cam: return None
    if cam.get('file'):
        return (cam['file'], cam['file'], True, 'none')
    try: return (rtsp_url(CFG, cam, stream), rtsp_url(CFG, cam, 1), False, str(CFG.get('hwaccel', 'auto')))
    except Exception: return None
def count_start():
    global COUNTER
    if not mirsad_count: return
    try:
        COUNTER = mirsad_count.Counter(HERE, FFMPEG, BUNDLE, count_cam, cam_log)
        COUNTER.wall = lambda: {c.id: (round(time.time() - c.t, 1) if c.t else None) for c in list(CAMS.values())}
        COUNTER.shelf_scales = lambda cam, day: SCALES.for_cam(cam, day) if SCALES else []
        COUNTER.shelf_src = lambda: cases_scan(2)   # طريقة «نقص الرف»: حالات محرك مرصاد لكاميرا العدّاد (من الذاكرة)
        COUNTER.shelf_ai = shelf_ai_ask   # العدّ الذكي: الذكاء المحلي يعدّ العلب بكل حالة
        COUNTER.trial = trial_view        # تجربة Molmo2 المضغوط (تنزيل + امتحان + مقارنة على جواباتك)
        COUNTER.shelf_yield = lambda: time.time() - JUDGE_T['t'] < 20 or time.time() - CLIP_HOLD['t'] < 12   # حكم السرقة ومراجعتك أولى
        threading.Thread(target=trial_loop, daemon=True).start()
    except Exception as e: print('العدّاد ما اشتغل: %s' % e, flush=True)
SCALES = None
def scale_snap(cid):
    """صورة الكاميرا المربوطة بالميزان لحظة الإيد: من البث إذا شغّال، وإلا لقطة جديدة (بلا الذاكرة المؤقتة مال شاشة الاختيار)"""
    c = CAMS.get(cid)
    if c and c.frame and time.time() - c.t < 3: return c.frame
    cam = next((x for x in CFG.get('cameras', []) if x.get('id') == cid), None)
    if not cam: return None
    THUMB.pop(cid, None); return thumb(CFG, cam)
def page_cfg():
    try: return json.loads(STORE['d'].get('haris_cfg') or '{}') or {}
    except Exception: return {}
def shop_open():
    """نفس «بعد الدوام» مال الصفحة: ساعات الدوام من إعداداتها (افتراضي 09:00–23:00)."""
    c = page_cfg(); m = lambda x: (lambda h: int(h[0]) * 60 + int(h[1]))((str(x or '0:0') + ':0').split(':')[:2])
    try: o, cl = m(c.get('open') or '09:00'), m(c.get('close') or '23:00')
    except ValueError: return True
    if o == cl: return True
    lt = time.localtime(); cur = lt.tm_hour * 60 + lt.tm_min
    return (o <= cur < cl) if o < cl else (cur >= o or cur < cl)
def tg_cfg():
    c = page_cfg(); return str(c.get('tgToken') or '').strip(), str(c.get('tgChat') or '').strip()
TG_API = os.environ.get('MIRSAD_TG_API') or 'https://api.telegram.org'
def tg_send(method, fields, files=()):
    """(2026-12-10) الجسر يدز للتلگرام بنفسه (إنذارات الميزان ما تنتظر صفحة كاميرا). files: [(الحقل، اسم، bytes، نوع)]. يرجّع True إذا Telegram قبلها."""
    tok, chat = tg_cfg()
    if not tok or not chat: return False
    b = '----mirsad%d' % int(time.time() * 1000); body = b''
    for k, v in dict(fields, chat_id=chat).items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode('utf-8')
    for k, name, data, ct in files:
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (b, k, name, ct)).encode('utf-8') + data + b'\r\n'
    body += ('--%s--\r\n' % b).encode()
    rq = urllib.request.Request('%s/bot%s/%s' % (TG_API, tok, method), data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + b})
    try:
        with urllib.request.urlopen(rq, timeout=60) as r: return bool(json.loads(r.read().decode('utf-8', 'replace')).get('ok'))
    except Exception: return False
def scale_alert(e, c, clip, img, img_a):
    """علبة طلعت من العلّاگة وما انباعت: رسالة تلگرام بالمقطع (أو الصور إذا ماكو مقطع)."""
    site = page_cfg().get('site') or 'الفرع'; n = e.get('n') or 1; left = n - (e.get('sold') or 0)
    cam = next((x.get('name') or x['id'] for x in CFG.get('cameras', []) if x.get('id') == c.get('cam')), '')
    txt = ('🌙 بعد الدوام: ' if e.get('shut') else '⚖️ ') + 'طلعت %d علبة من «%s»%s الساعة %s' % (left, c.get('name') or e['sid'], (' (كاميرا %s)' % cam) if cam else '', time.strftime('%H:%M', time.localtime(e['t'])))
    txt += ('' if e.get('shut') else ' وما انباعت خلال %d دقيقة' % max(1, round(mirsad_scale.Scales.SALE_WAIT / 60))) + ' — %s' % site
    if e.get('tg') == 'fail': txt = '⏰ متأخرة (الإنترنت كان مقطوع): ' + txt
    if clip and os.path.exists(clip) and os.path.getsize(clip) < 48 * 1024 * 1024:
        if tg_send('sendVideo', {'caption': txt, 'supports_streaming': 'true'}, [('video', 'mirsad.mp4', open(clip, 'rb').read(), 'video/mp4')]): return True
    for f in (img, img_a):
        if f and os.path.exists(f) and tg_send('sendPhoto', {'caption': txt}, [('photo', 'mirsad.jpg', open(f, 'rb').read(), 'image/jpeg')]): return True
    return tg_send('sendMessage', {'text': txt})
def weight_mode(on=None, by_user=False):
    """(قرار المستخدم 2026-12-10 «بدل الكاميرا الذكية نعتمد الوزن») وضع الوزن: الكاميرا الذكية تنطفي بالكامل (البلاطات تعرض وتسجّل بس، ما تحلل
    ولا تنذر) والإنذار من الميزان. ينشغل وحده أول ما ميزان يتعرّف على وزن العلبة، إلا إذا المستخدم طفّاه بيده."""
    c = page_cfg()
    if on is None: return bool(c.get('weightOnly'))
    if not by_user and c.get('weightSet'): return bool(c.get('weightOnly'))
    c['weightOnly'] = bool(on)
    if by_user: c['weightSet'] = True
    store_put('bridge', {'haris_cfg': json.dumps(c, ensure_ascii=False)}); cam_log('وضع الوزن: %s%s' % ('شغّال (الكاميرا الذكية طافية)' if on else 'طافي (الكاميرا الذكية تشتغل)', ' باليد' if by_user else ''))
    return bool(on)
def scale_start():
    global SCALES
    if not mirsad_scale: return
    def src(cam):
        cc = count_cam(cam, 1); return (cc[1], cc[2]) if cc else None   # البث الرئيسي (الصورة الكاملة) للمقاطع
    try:
        SCALES = mirsad_scale.Scales(os.path.join(HERE, 'scale'), snap=scale_snap, log=cam_log, hosts=lambda: CFG.get('scales') or [],
                                     rec=mirsad_scale.Rec(os.path.join(HERE, 'scale'), FFMPEG, src, cam_log), alert=scale_alert, is_open=shop_open)
        SCALES.on_calib = lambda: weight_mode(True)
    except Exception as e: print('الميزان ما اشتغل: %s' % e, flush=True)
def bundled(name):
    for fp in [os.path.join(HERE, name)] + ([os.path.join(BUNDLE, name)] if BUNDLE else []):
        if os.path.exists(fp): return open(fp, 'rb').read()
    return ('%s ناقص' % name).encode()
def count_page():
    for fp in [os.path.join(HERE, 'count.html')] + ([os.path.join(BUNDLE, 'count.html')] if BUNDLE else []):
        if os.path.exists(fp): return open(fp, 'rb').read()
    return 'count.html ناقص'.encode()


def keep_awake():
    if os.name != 'nt': return
    try:
        import ctypes   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: الحاسبة ما تنام (الشاشة تكدر تنطفي عادي)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    except Exception: pass


def no_quickedit():
    """(مراجعة 2026-12-08) ويندوز: ضغطة بالماوس على الشاشة السودة تشغّل «التحديد» وتوگف أي كتابة عليها، فكل خيط يطبع رسالة يوگف وياها
    (والبث يتجمّد لحد ما أحد يضغط Esc). نطفي التحديد السريع حتى ضغطة غلط ما توگف مِرصاد."""
    if os.name != 'nt': return
    try:
        import ctypes
        k = ctypes.windll.kernel32; h = k.GetStdHandle(-10); m = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(m)): k.SetConsoleMode(h, (m.value & ~0x0040) | 0x0080)
    except Exception: pass
class Srv(ThreadingHTTPServer):
    """(مراجعة 2026-12-08) ويندوز: بايثون يفتح المنفذ بـ SO_REUSEADDR، وبويندوز هذا يخلّي نسختين من مِرصاد تفتحن نفس المنفذ سوا
    (ضغطة مرتين، أو التشغيل التلقائي + فتح باليد): الكاميرات تنسحب مرتين وكل وحدة تكتب على نفس الملفات. هنا المنفذ لنسخة وحدة بس."""
    allow_reuse_address = os.name != 'nt'
    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def running_already(port):
    """مِرصاد ثاني شغّال على هالمنفذ؟ (يجاوب /health.json)"""
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # بلا بروكسي الويندوز (لو مضبوط، يلزم حتى 127.0.0.1)
        with op.open('http://127.0.0.1:%d/health.json' % port, timeout=3) as r:
            return 'cams' in json.loads(r.read().decode('utf-8'))
    except Exception: return False


RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
def autostart_set(on, exe=None, startup=None, reg=None):
    """التشغيل التلقائي مع ويندوز. (مراجعة 2026-12-08) كان ملف Mirsad.cmd بمجلد بدء التشغيل مكتوب UTF-8، وويندوز يقرا ملفات cmd بترميز
    قديم: إذا مسار البرنامج بيه حرف عربي (مجلد «مرصاد» أو اسم مستخدم عربي) ما يشتغل أبد وبلا أي رسالة.
    هسة بالسجل (Run) اللي يقبل أي حرف، والملف القديم ينشال حتى ما يشتغل مرتين."""
    if reg is None:
        import winreg as reg
    exe = exe or (sys.executable if BUNDLE else None)
    startup = startup or os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs\Startup')
    old = os.path.join(startup, 'Mirsad.cmd')
    k = reg.CreateKeyEx(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE)   # يفتحه، أو يسوّيه إذا ماكو (حساب ويندوز جديد ما بيه Run)
    try:
        if on:
            cmd = '"%s"' % exe if exe else '"%s" "%s" --open' % (sys.executable, os.path.abspath(__file__))
            reg.SetValueEx(k, 'Mirsad', 0, reg.REG_SZ, cmd)
        else:
            try: reg.DeleteValue(k, 'Mirsad')
            except OSError: pass
    finally: reg.CloseKey(k)
    try:
        if os.path.exists(old): os.remove(old)
    except OSError: pass
    return True


def autostart_refresh(exe=None, reg=None):
    """(مراجعة 2026-12-08) نسخة جديدة («Mirsad (1).exe») أو البرنامج انتقل لمجلد ثاني: التشغيل التلقائي كان يبقى يشغّل القديمة (أو ولا شي إذا
    انمسحت). كل تشغيل: إذا التشغيل التلقائي مفعّل ومسجّل على برنامج ثاني، نخليه على هذا."""
    if reg is None:
        import winreg as reg
    exe = exe or sys.executable; want = '"%s"' % exe
    try:
        k = reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ)
        try: cur = reg.QueryValueEx(k, 'Mirsad')[0]
        finally: reg.CloseKey(k)
    except OSError: return False   # ما مفعّل: ما نفعّله من نفسنا
    if cur == want: return False
    autostart_set(True, exe=exe, reg=reg); return True


def autostart_migrate(startup=None, reg=None):
    """نسخة قديمة سوّت Mirsad.cmd: ننقله للسجل مرة وحدة."""
    startup = startup or os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs\Startup')
    if os.path.exists(os.path.join(startup, 'Mirsad.cmd')):
        try: autostart_set(True, startup=startup, reg=reg); cam_log('[تشغيل] التشغيل التلقائي انتقل من ملف بدء التشغيل للسجل')
        except Exception as e: cam_log('[تشغيل] ما گدرت أنقل التشغيل التلقائي: %s' % e)


def clean_mei(age=3600):
    """(مراجعة 2026-12-08) البرنامج (ملف واحد) يفك نفسه بمجلد مؤقت _MEI… كل تشغيل (مئات الميگات)، وما ينمسح إلا إذا انسد طبيعي. كل انقطاع
    كهرباء أو تحديث ويندوز يخلّي واحد، والقرص يمتلي فينمسح أرشيف التنبيهات بداله. المجلد المستعمل ما يقبل تغيير اسمه، فما ينمسح."""
    me = getattr(sys, '_MEIPASS', None)
    if not me: return 0
    root, n = os.path.dirname(me), 0
    try: names = os.listdir(root)
    except OSError: return 0
    for nm in names:
        fp = os.path.join(root, nm)
        if not nm.startswith('_MEI') or os.path.normcase(fp) == os.path.normcase(me) or not os.path.isdir(fp): continue
        try:
            if time.time() - os.path.getmtime(fp) < age: continue
            tmp = fp + '_old'; os.rename(fp, tmp); shutil.rmtree(tmp, ignore_errors=True); n += 1
        except OSError: pass
    return n


def bad_home(here):
    """(مراجعة 2026-12-08) مكان البرنامج لازم يكون ثابت وينكتب بيه: من داخل الملف المضغوط (ويندوز يفكه بمجلد مؤقت ينمسح) كل الإعدادات
    والتنبيهات تروح، وبمجلد Program Files ما ينحفظ شي. يرجّع السبب بالعربي، أو فارغ إذا المكان زين."""
    low = here.replace('/', '\\').lower()
    if '\\temp\\' in low and ('temp1_' in low or '.zip' in low): return 'شغّلت مِرصاد من داخل الملف المضغوط. طلّع Mirsad.exe لمجلد ثابت (مثلاً مجلد «مرصاد» على سطح المكتب أو القرص D) وشغّله من هناك.'
    try:
        fp = os.path.join(here, '.mirsad_write_test'); open(fp, 'w').close(); os.remove(fp)
    except OSError: return 'مِرصاد ما يگدر يحفظ بهالمجلد (%s). انقله لمجلد عادي (مثلاً «مرصاد» على سطح المكتب أو القرص D) وشغّله من هناك.' % here
    return ''


def main():
    global CFG_PATH, HERE
    if '--count-worker' in sys.argv:   # عملية تحليل العدّاد (يشغّلها الجسر نفسه، منفصلة عن البث)
        mirsad_count.worker_main(sys.argv[sys.argv.index('--count-worker') + 1:]); return
    no_quickedit()
    if BUNDLE: HERE = os.path.dirname(os.path.abspath(sys.executable)); CFG_PATH = os.path.join(HERE, 'cameras.json')
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if args: CFG_PATH = os.path.abspath(args[0])
    if BUNDLE:
        try: os.chdir(HERE)   # من التشغيل التلقائي المجلد الحالي يكون System32
        except OSError: pass
        why = bad_home(HERE)
        if why:
            print(why, flush=True)
            if os.name == 'nt':
                try: import ctypes; ctypes.windll.user32.MessageBoxW(None, why, 'مِرصاد', 0x30)
                except Exception: pass
            return
    cfg = cfg_read() or {}
    port0 = int(cfg.get('port', 8765))
    if running_already(port0):   # مِرصاد مفتوح من قبل: نفتح جداره بس ونطلع، مو نسخة ثانية تسحب الكاميرات مرة ثانية
        print('مِرصاد شغّال من قبل — فتحت لك شاشته.', flush=True)
        if BUNDLE or '--open' in sys.argv: webbrowser.open('http://127.0.0.1:%d/cameras' % port0)
        return
    if BUNDLE and os.name == 'nt':
        autostart_migrate()
        try:
            if autostart_refresh(): cam_log('[تشغيل] التشغيل التلقائي صار على هالنسخة: %s' % sys.executable)
        except Exception: pass
        threading.Thread(target=clean_mei, daemon=True).start()
    if FFMPEG == 'ffmpeg' and not shutil.which('ffmpeg'):
        print('تنبيه: ffmpeg غير موجود. نزّله من ffmpeg.org وأضفه للـ PATH.', flush=True)
    load_cams(cfg); CFG.update(cfg)
    try: find_private()
    except Exception: pass
    host, port = cfg.get('listen', '127.0.0.1'), int(cfg.get('port', 8765))
    print('جسر مِرصاد يعمل: http://%s:%d — %d كاميرا. الإعداد: http://127.0.0.1:%d/setup' % (host, port, len(CAMS), port), flush=True)
    for c in CAMS.values():
        print('  %-10s %s' % (c.id, c.status()['source']), flush=True)
    # (مراجعة 2026-12-08) بعد ما مِرصاد ينسد (أو يتعطّل) ويندوز يبقى ماسك المنفذ شوية (اتصالات تخلص): ننتظر لحد 4 دقايق بدل ما نطلع،
    # وإذا بهالوقت اشتغلت نسخة ثانية نفتح شاشتها ونطلع
    srv, t_end, told = None, time.time() + float(os.environ.get('MIRSAD_BIND_WAIT', 240)), False
    while srv is None:
        try: srv = Srv((host, port), H)
        except OSError as e:
            if running_already(port):
                print('مِرصاد شغّال من قبل — فتحت لك شاشته.', flush=True)
                if BUNDLE or '--open' in sys.argv: webbrowser.open('http://127.0.0.1:%d/cameras' % port)
                return
            if time.time() > t_end:
                print('المنفذ %d مشغول (%s): برنامج ثاني ماسكه. سكّره (أو طفّي الحاسبة وشغّلها) وافتح مِرصاد مرة ثانية.' % (port, e), flush=True)
                if BUNDLE: time.sleep(15)   # حتى يلحق يقرا الرسالة قبل ما تتسكر الشاشة
                return
            if not told: told = True; print('المنفذ %d بعده محجوز من التشغيلة السابقة، أنتظره يفضى…' % port, flush=True)
            time.sleep(3)
    if host == '127.0.0.1':   # عناوين الكاميرات (k….localhost) المتصفح يجرّبها على ::1 أولاً: نسمع هناك هم حتى ما يتأخر الاتصال
        try:
            class S6(ThreadingHTTPServer): address_family = socket.AF_INET6
            threading.Thread(target=S6(('::1', port), H).serve_forever, daemon=True).start()
        except Exception: pass
    store_load(); threading.Thread(target=store_saver, daemon=True).start()
    count_start()
    scale_start()
    threading.Thread(target=g2r_loop, daemon=True).start()   # العرض بلا إعادة ترميز (إذا go2rtc موجود)
    keep_awake(); threading.Thread(target=watchdog, args=(port,), daemon=True).start()
    threading.Thread(target=cases_loop, daemon=True).start()   # فهرس الحالات بالخلفية (الطلبات ما تلمس القرص)
    threading.Thread(target=lag_loop, daemon=True).start()
    threading.Thread(target=load_loop, daemon=True).start()
    threading.Thread(target=vt_loop, daemon=True).start()   # تدريب نموذج الفيديو على كاميرات الشركة (مرة باليوم، وما يبدّل إلا إذا صار أدق)
    threading.Thread(target=rules_loop, daemon=True).start()   # وظائف بالعربي (ما تسوي شي إذا ماكو وظائف)
    if (BUNDLE or os.environ.get('MIRSAD_AUTO_AI')) and cfg_auto_ai(): threading.Thread(target=auto_ai, daemon=True).start()   # الذكاء المحلي يتنصب وحده
    if BUNDLE or '--open' in sys.argv:   # ملف exe: يفتح جدار الكاميرات وحده (هو الواجهة ومنه تشتغل كل الكاميرات)، وإذا ماكو كاميرات يفتح الإعداد
        threading.Timer(1.5, lambda: webbrowser.open('http://127.0.0.1:%d/%s' % (port, 'pick?auto=1' if cfg.get('cameras') else 'setup'))).start()
    srv.serve_forever()


if __name__ == '__main__':
    main()
