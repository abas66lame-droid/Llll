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
import json, os, sys, time, threading, subprocess, shutil, urllib.parse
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
        return ['ffmpeg', '-nostdin', '-loglevel', 'error', *inp, '-an',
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
    cams = [c for c in cfg.get('cameras', []) if c.get('channel')] or [{'name': 'كاميرا 1', 'channel': 1}]
    esc = lambda v: str(v).replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
    rows = ''.join('<div class="r"><input name="name" value="%s" placeholder="اسم الكاميرا"><input name="ch" value="%s" type="number" min="1" style="max-width:90px" placeholder="القناة"></div>' % (esc(c.get('name', '')), esc(c.get('channel', ''))) for c in cams)
    return ('''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>إعداد مِرصاد</title>
<style>body{font:16px/1.7 Tahoma,sans-serif;background:#071631;color:#eaf2ff;margin:0;padding:24px}main{max-width:560px;margin:auto;display:flex;flex-direction:column;gap:14px}
h1{margin:0;font-size:24px}label{display:flex;flex-direction:column;gap:4px;font-size:14px;color:#9fb6d8}input{font:inherit;padding:10px;border-radius:10px;border:1px solid #23406f;background:#0d2148;color:#fff}
.r{display:flex;gap:8px}.r input{flex:1}button{font:inherit;padding:12px;border-radius:12px;border:0;background:#35c8ff;color:#06142e;font-weight:bold;cursor:pointer}
.b2{background:#163061;color:#eaf2ff}.msg{background:#0f3a2a;border-radius:10px;padding:10px}.small{font-size:13px;color:#9fb6d8}</style></head><body><main>
<h1>📡 ربط كاميرات هكفيجن</h1><p class="small">اكتب بيانات جهاز التسجيل (NVR). تُحفظ على هذا الكمبيوتر فقط.</p>%s
<form method="post" action="/setup" style="display:flex;flex-direction:column;gap:12px">
<label>عنوان جهاز التسجيل (IP)<input name="host" value="%s" placeholder="192.168.1.64" dir="ltr" required></label>
<label>اسم المستخدم (مشاهدة فقط)<input name="user" value="%s" placeholder="mirsad_view" dir="ltr" required></label>
<label>كلمة السر<input name="password" type="password" placeholder="%s" dir="ltr"></label>
<div class="small">الكاميرات: الاسم ورقم القناة بجهاز التسجيل (أول كاميرا = 1)</div><div id="cams" style="display:flex;flex-direction:column;gap:8px">%s</div>
<button type="button" class="b2" onclick="cams.insertAdjacentHTML('beforeend','<div class=r><input name=name placeholder=&quot;اسم الكاميرا&quot;><input name=ch type=number min=1 style=max-width:90px placeholder=القناة></div>')">+ كاميرا</button>
<button>حفظ وتشغيل</button></form>
<a href="/app" style="color:#35c8ff">← فتح مِرصاد</a> · <a href="/cameras" style="color:#9fb6d8">حالة الكاميرات</a></main></body></html>''' % (
        '<div class="msg">%s</div>' % esc(msg) if msg else '', esc(n.get('host', '')), esc(n.get('user', '')), 'محفوظة (اتركها فارغة إذا لم تتغير)' if n.get('password') else '', rows)).encode()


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
        if urllib.parse.urlsplit(self.path).path.strip('/') != 'setup':
            self.head(404, 'text/plain'); return
        q = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)).decode('utf-8'), keep_blank_values=True)
        old = {}
        try: old = json.load(open(CFG_PATH, encoding='utf-8-sig'))
        except Exception: pass
        pw = (q.get('password') or [''])[0] or (old.get('nvr') or {}).get('password', '')
        cams = [{'id': 'c%d' % int(ch), 'name': nm.strip() or 'كاميرا %d' % int(ch), 'channel': int(ch)} for nm, ch in zip(q.get('name', []), q.get('ch', [])) if ch.strip().isdigit()]
        cfg = {k: v for k, v in old.items() if k not in ('nvr', 'cameras')}
        cfg['nvr'] = {'host': (q.get('host') or [''])[0].strip(), 'rtsp_port': (old.get('nvr') or {}).get('rtsp_port', 554), 'user': (q.get('user') or [''])[0].strip(), 'password': pw}
        cfg['cameras'] = cams
        json.dump(cfg, open(CFG_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        load_cams(cfg)
        self.head(200, 'text/html; charset=utf-8'); self.wfile.write(setup_page('✅ تم الحفظ. انتظر 10 ثواني ثم افتح «حالة الكاميرات» أو «فتح مِرصاد».'))

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path.strip('/')
        if path == 'setup':
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(setup_page()); return
        if path == 'app':   # مِرصاد نفسه من نفس الكمبيوتر (mirsad.html أو haris.html بجانب الجسر)
            for f in ('mirsad.html', 'haris.html'):
                fp = os.path.join(HERE, f)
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
    global CFG_PATH
    if len(sys.argv) > 1: CFG_PATH = os.path.abspath(sys.argv[1])
    cfg = {}
    if os.path.exists(CFG_PATH): cfg = json.load(open(CFG_PATH, encoding='utf-8-sig'))
    if not shutil.which('ffmpeg'):
        print('تنبيه: ffmpeg غير موجود. نزّله من ffmpeg.org وأضفه للـ PATH.', flush=True)
    load_cams(cfg)
    host, port = cfg.get('listen', '127.0.0.1'), int(cfg.get('port', 8765))
    print('جسر مِرصاد يعمل: http://%s:%d — %d كاميرا. الإعداد: http://127.0.0.1:%d/setup' % (host, port, len(CAMS), port), flush=True)
    for c in CAMS.values():
        print('  %-10s %s' % (c.id, c.status()['source']), flush=True)
    ThreadingHTTPServer((host, port), H).serve_forever()


if __name__ == '__main__':
    main()
