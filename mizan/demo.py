# «🧪 وضع التجربة» (طلب المستخدم 2026-12-10: «اريد اجربه على الهاتف واريده جاهز»): قطعة ميزان وهمية داخل البرنامج نفسه،
# تحچي نفس كلام القطعة الحقيقية (UDP «MIRSAD_SCALE?» + GET /w?since=N)، فكل الحساب والمقاطع والتنبيهات تمشي مثل الحقيقي.
# المستخدم يدوس «شيل علبة» بالهاتف بدل ما يشيلها بإيده. وكاميرا تجربة = فيديو صغير يسوّيه ffmpeg.
import json, os, random, socket, subprocess, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

DEV = 'ms-DEMO00000001'
UNIT = 41000   # وزن العلبة بوحدات القطعة الخام

class Board:
    def __init__(self, packs=20):
        self.packs, self.hand, self.t0, self.ring, self.seq = float(packs), 0.0, time.time(), [], 0
        self.lock, self.on = threading.Lock(), True
        me = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if self.path.startswith('/info'): b = {'id': DEV, 'fw': 5, 'ap': False, 'rssi': -50}
                elif self.path.startswith('/w'):
                    since = int(self.path.split('since=')[1]) if 'since=' in self.path else 0
                    with me.lock: b = {'id': DEV, 'fw': 5, 'seq': me.seq, 'ms': int((time.time() - me.t0) * 1000), 'r': [r for r in me.ring if r[0] >= since]}
                else: self.send_response(404); self.end_headers(); return
                x = json.dumps(b).encode(); self.send_response(200); self.send_header('Content-Length', str(len(x))); self.end_headers(); self.wfile.write(x)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), H); self.http_port = self.http.server_address[1]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.udp.bind(('127.0.0.1', 0)); self.udp.settimeout(1)
        self.udp_port = self.udp.getsockname()[1]
        for f in (self.http.serve_forever, self.udp_loop, self.gen): threading.Thread(target=f, daemon=True).start()
    @property
    def addr(self): return '127.0.0.1:%d' % self.udp_port
    def udp_loop(self):
        while self.on:
            try: b, a = self.udp.recvfrom(64)
            except OSError: continue
            if b.startswith(b'MIRSAD_SCALE?'): self.udp.sendto(json.dumps({'id': DEV, 'fw': 5, 'port': self.http_port}).encode(), a)
    def gen(self):
        while self.on:
            time.sleep(0.1)
            v = 500000 + self.packs * UNIT + random.gauss(0, 80)
            if time.time() < self.hand: v += random.uniform(-0.6, 0.6) * UNIT   # الإيد تهز العلّاگة
            with self.lock:
                self.ring.append([self.seq, int((time.time() - self.t0) * 1000), int(v)]); self.seq += 1; self.ring = self.ring[-256:]
    def take(self, n):
        """n موجب = شيل، سالب = رجّع. مثل الإيد: هزّة ثانيتين، والوزن يتغيّر بنصها."""
        if n > 0 and self.packs < n: raise ValueError('العلّاگة بيها %d بس' % self.packs)
        def go():
            self.hand = time.time() + 2.0; time.sleep(1.0); self.packs -= n
        threading.Thread(target=go, daemon=True).start()
    def stop(self):
        self.on = False
        try: self.http.shutdown(); self.http.server_close(); self.udp.close()
        except Exception: pass

def make_video(ff, out):
    """فيديو تجربة 30 ث (صورة ملوّنة تتحرك، وساعة) حتى المقطع يبين. يرجّع المسار أو None."""
    if os.path.exists(out) and os.path.getsize(out) > 10000: return out
    try:
        r = subprocess.run([ff, '-nostdin', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=960x540:rate=15', '-t', '30',
                            '-c:v', 'libx264', '-preset', 'veryfast', '-g', '15', '-pix_fmt', 'yuv420p', out],
                           capture_output=True, timeout=120, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return out if r.returncode == 0 and os.path.exists(out) else None
    except Exception: return None
