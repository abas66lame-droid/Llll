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
        threading.Thread(target=self.run, daemon=True).start()

    def cmd(self):
        inp = (['-re', '-stream_loop', '-1', '-i', self.src] if self.is_file
               else ['-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', self.src])
        return ['ffmpeg', '-nostdin', '-loglevel', 'error', *inp, '-an',
                '-vf', 'fps=%d,scale=%d:-2' % (self.fps, self.width), '-q:v', '3', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-']

    def run(self):
        while True:
            self.want.wait()
            try:
                p = subprocess.Popen(self.cmd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
            self.restarts += 1
            print('[%s] %s — إعادة المحاولة بعد 5 ث' % (self.id, safe(self.err)), flush=True)
            time.sleep(5)

    def status(self):
        return {'id': self.id, 'name': self.name, 'fps': self.fps, 'width': self.width, 'frames': self.n,
                'age': round(time.time() - self.t, 1) if self.t else None, 'ok': bool(self.t and time.time() - self.t < 5), 'waiting': not self.want.is_set(),
                'error': safe(self.err), 'restarts': self.restarts, 'source': 'file' if self.is_file else safe(self.src)}


CAMS = {}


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

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path.strip('/')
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
    if len(sys.argv) < 2:
        print('الاستعمال: python3 mirsad_bridge.py cameras.json'); sys.exit(1)
    cfg = json.load(open(sys.argv[1], encoding='utf-8-sig'))
    if not shutil.which('ffmpeg'):
        print('تنبيه: ffmpeg غير موجود. نزّله من ffmpeg.org وأضفه للـ PATH.', flush=True)
    for cam in cfg['cameras']:
        CAMS[cam['id']] = Cam(cfg, cam)
    host, port = cfg.get('listen', '127.0.0.1'), int(cfg.get('port', 8765))
    print('جسر مِرصاد يعمل: http://%s:%d — %d كاميرا' % (host, port, len(CAMS)), flush=True)
    for c in CAMS.values():
        print('  %-10s %s' % (c.id, c.status()['source']), flush=True)
    ThreadingHTTPServer((host, port), H).serve_forever()


if __name__ == '__main__':
    main()
