#!/usr/bin/env python3
# (طلب المستخدم: «النموذج ما يتنصب تلقائي داخل النظام، أريده تلقائي بالكامل») الجسر وحده، بلا أي ضغطة:
#   1) Ollama شغّال وما بيه نموذج يشوف صور ← ينزّل النموذج المناسب للحاسبة وحده ويصير /ai/status جاهز
#   2) النموذج موجود أصلاً ← ما ينزّل شي     3) Ollama مو موجود (خارج ويندوز) ← ما يعلّگ والبرنامج يبقى شغّال
#   python3 tests/test_auto_ai.py   (Ollama وهمي، بلا متصفح)
import json, os, subprocess, sys, tempfile, time, shutil, threading, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); BR, OL = 8891, 8892; TAGS = ['llama3:8b']; PULLED = []; FAIL = {'n': 0}
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({'models': [{'name': t} for t in TAGS]}).encode(); self.send_response(200 if self.path == '/api/tags' else 404); self.end_headers(); self.wfile.write(b if self.path == '/api/tags' else b'')
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length']))); self.send_response(200); self.end_headers()
        if FAIL['n'] > 0: FAIL['n'] -= 1; self.wfile.write(b'{"error":"pull model manifest: timeout"}\n'); return   # النت قطع وقت تنزيل النموذج
        for c in (0, 50, 100): self.wfile.write((json.dumps({'status': 'pulling', 'total': 100, 'completed': c}) + '\n').encode()); self.wfile.flush(); time.sleep(0.2)
        self.wfile.write(b'{"status":"success"}\n'); PULLED.append(req.get('model')); TAGS.append(req.get('model'))
srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); env = dict(os.environ, MIRSAD_AUTO_AI='1', MIRSAD_AUTO_AI_DELAY='0', MIRSAD_AUTO_AI_RETRY='2')
def run(port, ollama, **kw):
    json.dump({'port': port, 'ollama': ollama, 'cameras': []}, open(os.path.join(d, 'cameras.json'), 'w'))
    return subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(env, **kw))
def status(port, want, sec=15):
    st = {}
    for _ in range(sec * 4):
        try:
            st = json.load(urllib.request.urlopen('http://127.0.0.1:%d/ai/status' % port, timeout=4))
            if want(st): break
        except Exception: pass
        time.sleep(0.25)
    return st
res = {}
br = run(BR, 'http://127.0.0.1:%d' % OL)
try: st = status(BR, lambda s: s.get('ok')); res['pulled_alone'] = st.get('ok') is True and PULLED == [st.get('suggest')] == ['qwen3.5:4b'] and st.get('model') == PULLED[0] and st.get('auto') == 'ready' and st.get('auto_on') is True and 'pull qwen3.5:4b' in open(os.path.join(d, 'mirsad_ai.log'), encoding='utf-8').read()
finally: br.terminate(); br.wait()
br = run(BR + 2, 'http://127.0.0.1:%d' % OL)
try: st = status(BR + 2, lambda s: s.get('auto') == 'ready'); res['no_second_pull'] = st.get('auto') == 'ready' and len(PULLED) == 1
finally: br.terminate(); br.wait()
br = run(BR + 4, 'http://127.0.0.1:9')   # ماكو Ollama
try: st = status(BR + 4, lambda s: s.get('auto') in ('no_ollama', 'wait', 'install'), 60); res['no_ollama_ok'] = st.get('ok') is False and st.get('auto') in (('no_ollama',) if not shutil.which('ollama') else ('no_ollama', 'wait')) and len(PULLED) == 1
finally: br.terminate(); br.wait()
# (ميداني: «النموذج ما جاي يطلع ولا يندمج») تنزيل النموذج فشل ← الحالة «wait» مع السبب (يطلع بزر 🧠 بالجدار)، و«أعد المحاولة هسة» تكمّل فوراً بدون انتظار
TAGS[:] = ['llama3:8b']; FAIL['n'] = 1; br = run(BR + 6, 'http://127.0.0.1:%d' % OL, MIRSAD_AUTO_AI_RETRY='600')
try:
    st = status(BR + 6, lambda s: s.get('auto') == 'wait'); res['fail_shown'] = st.get('auto') == 'wait' and 'timeout' in (st.get('err') or '') and st.get('ok') is False
    urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:%d/ai/retry' % (BR + 6), data=b'', headers={'Origin': 'http://127.0.0.1:%d' % (BR + 6)}))
    st = status(BR + 6, lambda s: s.get('ok'), 10); res['retry_now'] = st.get('ok') is True and st.get('auto') == 'ready'
finally: br.terminate(); br.wait()
# (ميداني: نافذة «The setup files are corrupted» من منصّب نزل ناقص) برنامج الذكاء ينزل مضغوطاً ويفحص نفسه، بلا منصّب:
#   4) النت يقطع بنص التنزيل ← يكمل من نفس المكان والملفات تطلع سليمة   5) ملف متخرب ← ما ينفك ولا يشتغل شي، وينحذف، والمحاولة الجاية تنجح
import io, zipfile, importlib.util
spec = importlib.util.spec_from_file_location('mb', os.path.join(ROOT, 'bridge', 'mirsad_bridge.py')); mb = importlib.util.module_from_spec(spec); spec.loader.exec_module(mb)
buf = io.BytesIO(); body = os.urandom(600_000)
with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as z: z.writestr('ollama.exe', b'MZ' + body); z.writestr('lib/ollama/x.dll', body[::-1])
GOOD = buf.getvalue(); BAD = bytearray(GOOD); BAD[300_000] ^= 0xFF; BAD = bytes(BAD); HITS = {'cut': 0, 'range': 0}
class Zip(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        data = BAD if 'bad' in self.path else GOOD; rg = self.headers.get('Range'); start = int(rg.split('=')[1].rstrip('-')) if rg else 0
        if '404' in self.path: self.send_response(404); self.end_headers(); return
        if start >= len(data): self.send_response(416); self.end_headers(); return
        self.send_response(206 if rg else 200); self.send_header('Content-Length', str(len(data) - start)); self.end_headers(); HITS['range'] += 1 if rg else 0
        if 'cut' in self.path and HITS['cut'] < 2: HITS['cut'] += 1; self.wfile.write(data[start:start + 200_000]); self.wfile.flush(); self.connection.close(); return   # النت يقطع مرتين
        self.wfile.write(data[start:])
zs = ThreadingHTTPServer(('127.0.0.1', OL + 1), Zip); threading.Thread(target=zs.serve_forever, daemon=True).start(); Z = 'http://127.0.0.1:%d/' % (OL + 1)
h = tempfile.mkdtemp(); mb.HERE = h; started = []; mb.start_ollama = lambda: started.append(mb.ollama_exe()) or True
real = os.name != 'nt'   # اسم الملف التنفيذي خارج ويندوز «ollama»
def tree(): return sorted(os.path.relpath(os.path.join(dp, f), h).replace(os.sep, '/') for dp, _, fs in os.walk(h) for f in fs)
mb.NEED_FREE = 2 ** 60; mb.OLLAMA_ZIPS = (Z + 'good.zip',); mb.install_ollama(); res['low_disk'] = tree() == [] and 'المساحة' in mb.INST['error'] and not started   # قرص ممتلي: ما ينزّل شي
mb.NEED_FREE = 0; mb.OLLAMA_ZIPS = (Z + '404.zip', Z + 'cut.zip'); mb.install_ollama()
got = open(os.path.join(h, 'ollama', 'ollama.exe'), 'rb').read() if os.path.exists(os.path.join(h, 'ollama', 'ollama.exe')) else b''
res['resume'] = got == b'MZ' + body and HITS['cut'] == 2 and HITS['range'] >= 2 and tree() == ['ollama/lib/ollama/x.dll', 'ollama/ollama.exe'] and mb.INST['error'] == '' and mb.INST['pct'] == 100 and len(started) == 1
h2 = tempfile.mkdtemp(); mb.HERE = h = h2; n0 = len(started); mb.OLLAMA_ZIPS = (Z + 'bad.zip',); mb.install_ollama()
res['corrupt_not_run'] = tree() == [] and len(started) == n0 and 'يعيد المحاولة' in mb.INST['error'] and mb.INST['done']
mb.OLLAMA_ZIPS = (Z + 'bad.zip', Z + 'good.zip'); mb.install_ollama(); res['next_try_ok'] = tree() == ['ollama/lib/ollama/x.dll', 'ollama/ollama.exe'] and mb.INST['error'] == '' and len(started) == n0 + 1
ok = all(res.values()); print('PASS' if ok else 'FAIL', 'auto local AI', res, PULLED[:1]); sys.exit(0 if ok else 1)
