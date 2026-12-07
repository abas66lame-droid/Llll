#!/usr/bin/env python3
# قطعة ميزان وهمية بنفس كلام القطعة الحقيقية (scale/mirsad_scale.ino): GET /w?since=N و /info، وجواب «MIRSAD_SCALE?» على UDP.
# الوزن الخام: علبة = UNIT عدّة (الشيل ينقّص)، تذبذب، وزحف بطيء. hand(sec) = إيد على العلّاگة (هزّ قوي)، take(n) يشيل، put(n) يرجّع.
import json, random, socket, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
class FakeScale:
    def __init__(self, http_port, udp_port, packs=10, unit=41000, noise=80, drift=2.0, dev='ms-FAKE00000001'):
        self.unit, self.noise, self.drift, self.dev = unit, noise, drift, dev
        self.packs, self.extra, self.hand_until, self.t0, self.dz = float(packs), 0.0, 0.0, time.time(), 0.0
        self.ring, self.seq, self.lock, self.stopped = [], 0, threading.Lock(), False
        me = self
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if self.path.startswith('/info'): b = {'id': me.dev, 'fw': 1, 'ap': False, 'rssi': -50}
                elif self.path.startswith('/w'):
                    since = int(self.path.split('since=')[1]) if 'since=' in self.path else 0
                    with me.lock: b = {'id': me.dev, 'fw': 1, 'seq': me.seq, 'ms': int((time.time() - me.t0) * 1000), 'r': [r for r in me.ring if r[0] >= since]}
                else: self.send_response(404); self.end_headers(); return
                x = json.dumps(b).encode(); self.send_response(200); self.end_headers(); self.wfile.write(x)
        self.http = ThreadingHTTPServer(('127.0.0.1', http_port), H); self.http_port = http_port
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.udp.bind(('127.0.0.1', udp_port))
        threading.Thread(target=self.udp_loop, daemon=True).start(); threading.Thread(target=self.gen, daemon=True).start()
    def udp_loop(self):
        while True:
            b, a = self.udp.recvfrom(64)
            if b.startswith(b'MIRSAD_SCALE?'): self.udp.sendto(json.dumps({'id': self.dev, 'fw': 1, 'port': self.http_port}).encode(), a)
    def raw(self):
        t = time.time(); v = 500000 + self.packs * self.unit + self.extra + self.dz + random.gauss(0, self.noise)
        if t < self.hand_until: v += random.uniform(-0.6, 0.6) * self.unit   # الإيد تهز العلّاگة
        return int(v)
    def gen(self):
        while True:
            time.sleep(0.1)
            if self.stopped: continue
            self.dz += self.drift * 0.1   # زحف بطيء متراكم
            with self.lock:
                self.ring.append([self.seq, int((time.time() - self.t0) * 1000), self.raw()]); self.seq += 1; self.ring = self.ring[-256:]
    def hand(self, sec): self.hand_until = time.time() + sec
    def take(self, n, sec=2.0): self.hand(sec); time.sleep(sec / 2); self.packs -= n; time.sleep(sec / 2 + 0.1)
    def put(self, n, sec=2.0): self.take(-n, sec)
    def restart(self):
        with self.lock: self.ring, self.seq, self.t0 = [], 0, time.time()
