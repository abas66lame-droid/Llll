#!/usr/bin/env python3
# جسر مِرصاد ↔ هكفيجن: يسحب البث الخفيف (RTSP) من جهاز التسجيل NVR أو من الكاميرات عبر ffmpeg، ويقدّمه للصفحة على هذا الكمبيوتر
# كبث MJPEG (المتصفح لا يفتح RTSP). يعمل بمكتبة بايثون القياسية فقط + برنامج ffmpeg.
#
#   python3 mirsad_bridge.py cameras.json
#
# ثم افتح mirsad/haris من نفس الكمبيوتر واضغط «📡 كاميرا هكفيجن». الصفحة تتصل بـ http://127.0.0.1:8765
# (المتصفحات تسمح لصفحة https بالاتصال بـ localhost). كل كاميرا تُفتح في تبويب خاص بها: #cam-<id>
#
# الأمان: الجسر يستمع على 127.0.0.1 فقط افتراضياً، وكلمات السر تبقى في cameras.json على هذا الكمبيوتر — لا تُرسَل ولا تُرفع أبداً.
import json, os, sys, time, threading, subprocess, shutil, urllib.parse, urllib.request, socket, uuid, re, webbrowser
import xml.etree.ElementTree as ET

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
        found[ip] = {'ip': ip, 'model': g('DeviceType') or g('DeviceDescription'), 'sn': g('DeviceSN'), 'http': int(g('HttpPort') or 80),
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
    op = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(pm), urllib.request.HTTPBasicAuthHandler(pm))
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


def rtsp_url(cfg, cam):
    """رابط البث: إما مكتوب كاملاً في الكاميرا، أو يُبنى من بيانات الـ NVR ورقم القناة (101 رئيسي / 102 خفيف)."""
    if cam.get('rtsp'):
        return cam['rtsp']
    n = cfg.get('nvr') or {}
    user, pw = urllib.parse.quote(n.get('user', ''), safe=''), urllib.parse.quote(n.get('password', ''), safe='')
    stream = cam.get('stream', 2)  # 2 = البث الخفيف (sub-stream): يكفي للتحليل ولا يثقّل الـ NVR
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


class Cam:
    def __init__(self, cfg, cam):
        self.id, self.name = cam['id'], cam.get('name', cam['id'])
        self.fps, self.width = int(cam.get('fps', cfg.get('fps', 6))), int(cam.get('width', cfg.get('width', 1280)))
        self.src = cam.get('file') or rtsp_url(cfg, cam)
        self.is_file = bool(cam.get('file'))
        self.frame, self.t, self.n, self.err, self.restarts = None, 0.0, 0, '', 0
        self.cv = threading.Condition()
        self.want = threading.Event()   # ملف اختبار: يبدأ من أوله عند أول اتصال (حتى تطابق التجربة ما صُوّر)
        if not self.is_file: self.want.set()
        self.alive, self.proc = True, None
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self.alive = False; self.want.set()
        try: self.proc and self.proc.kill()
        except Exception: pass

    def cmd(self):
        inp = (['-re', '-stream_loop', '-1', '-i', self.src] if self.is_file
               else ['-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', self.src])
        return [FFMPEG, '-nostdin', '-loglevel', 'error', *inp, '-an',
                '-vf', 'fps=%d,scale=%d:-2' % (self.fps, self.width), '-q:v', '3', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']

    def run(self):
        while self.alive:
            self.want.wait()
            if not self.alive: return
            try:
                p = self.proc = subprocess.Popen(self.cmd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                buf = b''
                while True:
                    chunk = p.stdout.read(65536)
                    if not chunk:
                        break
                    buf += chunk
                    while True:
                        a = buf.find(SOI)
                        b = buf.find(EOI, a + 2) if a >= 0 else -1
                        if a < 0 or b < 0:
                            break
                        jpg, buf = buf[a:b + 2], buf[b + 2:]
                        with self.cv:
                            self.frame, self.t, self.n, self.err = jpg, time.time(), self.n + 1, ''
                            self.cv.notify_all()
                    if len(buf) > 8_000_000:
                        buf = b''
                err = (p.stderr.read() or b'').decode('utf-8', 'replace').strip().splitlines()
                self.err = (err[-1] if err else 'انقطع البث') [:200]
            except FileNotFoundError:
                self.err = 'ffmpeg غير مثبّت على هذا الكمبيوتر'
            except Exception as e:
                self.err = str(e)[:200]
            if not self.alive: return
            self.restarts += 1
            print('[%s] %s — إعادة المحاولة بعد 5 ث' % (self.id, safe(self.err)), flush=True)
            time.sleep(5)

    def status(self):
        return {'id': self.id, 'name': self.name, 'fps': self.fps, 'width': self.width, 'frames': self.n,
                'age': round(time.time() - self.t, 1) if self.t else None, 'ok': bool(self.t and time.time() - self.t < 5), 'waiting': not self.want.is_set(),
                'error': safe(self.err), 'hint': hint(self.err), 'restarts': self.restarts, 'source': 'file' if self.is_file else safe(self.src)}


CAMS = {}
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(HERE, 'cameras.json')


def load_cams(cfg):
    for c in CAMS.values(): c.stop()
    CAMS.clear()
    for cam in cfg.get('cameras', []):
        CAMS[cam['id']] = Cam(cfg, cam)


def setup_page(msg=''):
    cfg = {}
    try: cfg = json.load(open(CFG_PATH, encoding='utf-8-sig'))
    except Exception: pass
    n = cfg.get('nvr') or {}
    esc = lambda v: str(v).replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
    saved = json.dumps([{'channel': c.get('channel'), 'name': c.get('name')} for c in cfg.get('cameras', []) if c.get('channel')], ensure_ascii=False)
    html = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>إعداد مِرصاد</title>
<style>body{font:16px/1.7 Tahoma,sans-serif;background:#071631;color:#eaf2ff;margin:0;padding:24px}main{max-width:760px;margin:auto;display:flex;flex-direction:column;gap:16px}
h1{margin:0;font-size:24px}h2{margin:0;font-size:18px;color:#35c8ff}.step{background:#0b1f44;border:1px solid #1d3a6a;border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:10px}
label{display:flex;flex-direction:column;gap:4px;font-size:14px;color:#9fb6d8}input{font:inherit;padding:10px;border-radius:10px;border:1px solid #23406f;background:#0d2148;color:#fff}
button{font:inherit;padding:12px;border-radius:12px;border:0;background:#35c8ff;color:#06142e;font-weight:bold;cursor:pointer}.b2{background:#163061;color:#eaf2ff;text-align:right}
.msg{border-radius:10px;padding:10px;background:#0f3a2a}.err{background:#4a1820}.small{font-size:13px;color:#9fb6d8}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px}.cam{background:#0d2148;border:2px solid #23406f;border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.cam.on{border-color:#35c8ff}.cam img{width:100%;aspect-ratio:16/9;object-fit:cover;background:#000}.cam div{padding:8px;display:flex;flex-direction:column;gap:6px}.cam input[type=text]{padding:6px}</style></head><body><main>
<h1>📡 ربط كاميرات هكفيجن</h1>__MSG__
<div class="step"><h2>١. جهاز التسجيل</h2><button type="button" onclick="find()">🔍 ابحث عن جهاز التسجيل بالشبكة</button><div id="devs" style="display:flex;flex-direction:column;gap:6px"></div>
<label>أو اكتب عنوانه<input id="host" value="__HOST__" placeholder="192.168.1.64" dir="ltr"></label></div>
<div class="step"><h2>٢. الدخول</h2><label>المستخدم (مشاهدة فقط)<input id="user" value="__USER__" placeholder="mirsad_view" dir="ltr"></label>
<label>كلمة السر<input id="pw" type="password" placeholder="__PWH__" dir="ltr"></label><button type="button" onclick="load()">اعرض الكاميرات</button><div id="m2"></div></div>
<div class="step"><h2>٣. اختر الكاميرات</h2><div class="small">أشّر على الكاميرات اللي تريد مِرصاد يراقبها، وغيّر اسمها إذا تحب.</div><div id="cams" class="grid"></div>
<div style="display:flex;gap:8px"><input id="addch" type="number" min="1" placeholder="رقم قناة" style="max-width:130px"><button type="button" class="b2" onclick="addCh()">+ أضف قناة برقمها</button></div>
<button type="button" onclick="save()">✅ حفظ وتشغيل</button><div id="m3"></div></div>
<div class="small"><a href="/app" style="color:#35c8ff">← فتح مِرصاد</a> · <a href="/cameras" style="color:#9fb6d8">حالة الكاميرات</a></div></main>
<script>
const $=id=>document.getElementById(id), SAVED=__SAVED__;
function note(el,t,bad){ $(el).innerHTML=t?'<div class="msg'+(bad?' err':'')+'">'+t+'</div>':''; }
async function find(){ $('devs').innerHTML='<span class="small">يبحث… (3 ثواني)</span>';
  try{ const r=await (await fetch('/discover')).json(); const L=r.devices||[];
    $('devs').innerHTML=L.length?L.map(d=>'<button type="button" class="b2" onclick="$(\\'host\\').value=\\''+d.ip+'\\';window.HTTP='+(d.http||80)+'">'+d.ip+' · '+(d.model||'هكفيجن')+(d.channels?' · '+d.channels+' قناة':'')+'</button>').join(''):'<span class="small">ما لكيت أجهزة. اكتب العنوان يدوياً (قسم الـIT يعرفه).</span>';
    if(L.length===1){ $('host').value=L[0].ip; window.HTTP=L[0].http||80; } }catch(e){ $('devs').innerHTML='<span class="small">تعذّر البحث. اكتب العنوان يدوياً.</span>'; } }
async function load(){ note('m2','يتصل بجهاز التسجيل…'); const b=new URLSearchParams({host:$('host').value,user:$('user').value,password:$('pw').value}); if(window.HTTP) b.append('http',window.HTTP);
  try{ const r=await (await fetch('/channels',{method:'POST',body:b})).json(); if(r.error) return note('m2','❌ '+r.error,1);
    const C=r.channels||[]; if(!C.length){ note('m2','⚠️ وصلت للجهاز بس ما رجّع قائمة الكاميرات (صلاحيات المستخدم). أضفها برقمها من الأسفل.',1); $('cams').innerHTML=''; SAVED.forEach(c=>$('cams').insertAdjacentHTML('beforeend',camCard(c.channel,c.name,true))); return; }
    note('m2','✅ لكيت '+C.length+' كاميرا'); const on=new Set(SAVED.map(c=>c.channel)), nm={}; SAVED.forEach(c=>nm[c.channel]=c.name);
    $('cams').innerHTML=C.map(c=>camCard(c.channel,nm[c.channel]||c.name,on.has(c.channel))).join(''); SAVED.filter(c=>!C.some(x=>x.channel===c.channel)).forEach(c=>$('cams').insertAdjacentHTML('beforeend',camCard(c.channel,c.name,true)));
  }catch(e){ note('m2','❌ تعذّر الاتصال بالجسر',1); } }
function camCard(ch,name,on){ return '<label class="cam'+(on?' on':'')+'"><img loading="lazy" src="/thumb?ch='+ch+'&t='+Date.now()+'" alt="" onerror="this.alt=&quot;لا صورة من هذه القناة&quot;"><div><span><input type="checkbox" data-ch="'+ch+'"'+(on?' checked':'')+' onchange="this.closest(&quot;.cam&quot;).classList.toggle(&quot;on&quot;,this.checked)"> قناة '+ch+'</span><input type="text" data-nm="'+ch+'" value="'+String(name).replace(/"/g,'&quot;')+'"></div></label>'; }
function addCh(){ const ch=parseInt($('addch').value); if(!ch) return; if(document.querySelector('[data-ch="'+ch+'"]')) return note('m3','القناة '+ch+' موجودة بالقائمة'); $('cams').insertAdjacentHTML('beforeend',camCard(ch,'كاميرا '+ch,true)); $('addch').value=''; note('m3',''); }
async function save(){ const b=new URLSearchParams(); document.querySelectorAll('[data-ch]').forEach(x=>{ if(x.checked){ b.append('ch',x.dataset.ch); b.append('name',document.querySelector('[data-nm="'+x.dataset.ch+'"]').value); } });
  if(!b.getAll('ch').length) return note('m3','أشّر على كاميرا وحدة على الأقل',1);
  await fetch('/setup',{method:'POST',body:b}); note('m3','✅ تم. ينفتح مِرصاد بعد ثواني…'); setTimeout(()=>location.href='/app',4000); }
</script></body></html>"""
    return (html.replace('__MSG__', '<div class="msg">%s</div>' % esc(msg) if msg else '').replace('__HOST__', esc(n.get('host', '')))
            .replace('__USER__', esc(n.get('user', ''))).replace('__PWH__', 'محفوظة (اتركها فارغة إذا لم تتغير)' if n.get('password') else '')
            .replace('__SAVED__', saved)).encode()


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
        if o and not (o.startswith('http://127.0.0.1') or o.startswith('http://localhost')):   # لا تقبل حفظ الإعدادات من مواقع أخرى
            self.head(403, 'text/plain'); return
        route = urllib.parse.urlsplit(self.path).path.strip('/')
        if route == 'channels':   # حفظ عنوان الجهاز والمستخدم وكلمة السر، ثم جلب قائمة الكاميرات منه
            q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'), keep_blank_values=True)
            old = {}
            try: old = json.load(open(CFG_PATH, encoding='utf-8-sig'))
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
            old['nvr'] = {'host': host, 'rtsp_port': on.get('rtsp_port', 554), 'http_port': http, 'user': user, 'password': pw}
            old.setdefault('cameras', [])
            json.dump(old, open(CFG_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
            return self.jsend({'channels': chs})
        if route != 'setup':
            self.head(404, 'text/plain'); return
        q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'), keep_blank_values=True)
        old = {}
        try: old = json.load(open(CFG_PATH, encoding='utf-8-sig'))
        except Exception: pass
        pw = (q.get('password') or [''])[0] or (old.get('nvr') or {}).get('password', '')
        cams = [{'id': 'c%d' % int(ch), 'name': nm.strip() or 'كاميرا %d' % int(ch), 'channel': int(ch)} for nm, ch in zip(q.get('name', []), q.get('ch', [])) if ch.strip().isdigit()]
        cfg = {k: v for k, v in old.items() if k not in ('nvr', 'cameras')}
        on = old.get('nvr') or {}
        cfg['nvr'] = {'host': (q.get('host') or [on.get('host', '')])[0].strip(), 'rtsp_port': on.get('rtsp_port', 554), 'http_port': on.get('http_port', 80), 'user': (q.get('user') or [on.get('user', '')])[0].strip(), 'password': pw}
        cfg['cameras'] = cams
        json.dump(cfg, open(CFG_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        load_cams(cfg)
        self.head(200, 'text/html; charset=utf-8'); self.wfile.write(setup_page('✅ تم الحفظ. انتظر 10 ثواني ثم افتح «حالة الكاميرات» أو «فتح مِرصاد».'))

    def creds(self):
        cfg = {}
        try: cfg = json.load(open(CFG_PATH, encoding='utf-8-sig'))
        except Exception: pass
        return cfg.get('nvr') or {}

    def jsend(self, obj, code=200):
        self.head(code, 'application/json; charset=utf-8'); self.wfile.write(json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        sp = urllib.parse.urlsplit(self.path); path = sp.path.strip('/'); qs = urllib.parse.parse_qs(sp.query)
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
        if path == 'app':   # مِرصاد نفسه من نفس الكمبيوتر (mirsad.html أو haris.html بجانب الجسر)
            for fp in [os.path.join(HERE, f) for f in ('mirsad.html', 'haris.html')] + ([os.path.join(BUNDLE, 'haris.html')] if BUNDLE else []):
                if os.path.exists(fp):
                    self.head(200, 'text/html; charset=utf-8'); self.wfile.write(open(fp, 'rb').read()); return
            self.head(404, 'text/plain; charset=utf-8'); self.wfile.write('ضع mirsad.html بجانب الجسر'.encode()); return
        if path in ('', 'cameras'):
            body = json.dumps({'mirsad_bridge': 1, 'cameras': [c.status() for c in CAMS.values()]}, ensure_ascii=False).encode()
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
            if ext == '.mjpg':
                c.want.set()
                self.head(200, 'multipart/x-mixed-replace; boundary=mirsadframe')
                last = c.n if c.frame is None else -1   # لا صورة بعد: ننتظر أول صورة
                try:
                    while True:
                        with c.cv:
                            c.cv.wait_for(lambda: c.n != last and c.frame is not None, timeout=10)
                            if c.n == last or c.frame is None:
                                continue
                            jpg, last = c.frame, c.n
                        self.wfile.write(b'--mirsadframe\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(jpg) + jpg + b'\r\n')
                except (BrokenPipeError, ConnectionResetError):
                    return
        self.head(404, 'text/plain')


def main():
    global CFG_PATH, HERE
    if BUNDLE: HERE = os.path.dirname(os.path.abspath(sys.executable)); CFG_PATH = os.path.join(HERE, 'cameras.json')
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if args: CFG_PATH = os.path.abspath(args[0])
    cfg = {}
    if os.path.exists(CFG_PATH): cfg = json.load(open(CFG_PATH, encoding='utf-8-sig'))
    if FFMPEG == 'ffmpeg' and not shutil.which('ffmpeg'):
        print('تنبيه: ffmpeg غير موجود. نزّله من ffmpeg.org وأضفه للـ PATH.', flush=True)
    load_cams(cfg)
    host, port = cfg.get('listen', '127.0.0.1'), int(cfg.get('port', 8765))
    print('جسر مِرصاد يعمل: http://%s:%d — %d كاميرا. الإعداد: http://127.0.0.1:%d/setup' % (host, port, len(CAMS), port), flush=True)
    for c in CAMS.values():
        print('  %-10s %s' % (c.id, c.status()['source']), flush=True)
    srv = ThreadingHTTPServer((host, port), H)
    if BUNDLE or '--open' in sys.argv:   # ملف exe: يفتح المتصفح وحده
        threading.Timer(1.5, lambda: webbrowser.open('http://127.0.0.1:%d/%s' % (port, 'app' if CAMS else 'setup'))).start()
    srv.serve_forever()


if __name__ == '__main__':
    main()
