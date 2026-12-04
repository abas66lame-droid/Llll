#!/usr/bin/env python3
# (طلب المستخدم: «النموذج ما يتنصب تلقائي داخل النظام، أريده تلقائي بالكامل») الجسر وحده، بلا أي ضغطة:
#   1) Ollama شغّال وما بيه نموذج يشوف صور ← ينزّل النموذج المناسب للحاسبة وحده ويصير /ai/status جاهز
#   2) النموذج موجود أصلاً ← ما ينزّل شي     3) Ollama مو موجود (خارج ويندوز) ← ما يعلّگ والبرنامج يبقى شغّال
#   python3 tests/test_auto_ai.py   (Ollama وهمي، بلا متصفح)
import json, os, subprocess, sys, tempfile, time, shutil, threading, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); BR, OL = 8891, 8892; TAGS = ['llama3:8b']; PULLED = []
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({'models': [{'name': t} for t in TAGS]}).encode(); self.send_response(200 if self.path == '/api/tags' else 404); self.end_headers(); self.wfile.write(b if self.path == '/api/tags' else b'')
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length']))); self.send_response(200); self.end_headers()
        for c in (0, 50, 100): self.wfile.write((json.dumps({'status': 'pulling', 'total': 100, 'completed': c}) + '\n').encode()); self.wfile.flush(); time.sleep(0.2)
        self.wfile.write(b'{"status":"success"}\n'); PULLED.append(req.get('model')); TAGS.append(req.get('model'))
srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); env = dict(os.environ, MIRSAD_AUTO_AI='1', MIRSAD_AUTO_AI_DELAY='0', MIRSAD_AUTO_AI_RETRY='2')
def run(port, ollama):
    json.dump({'port': port, 'ollama': ollama, 'cameras': []}, open(os.path.join(d, 'cameras.json'), 'w'))
    return subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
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
try: st = status(BR, lambda s: s.get('ok')); res['pulled_alone'] = st.get('ok') is True and PULLED == [st.get('suggest')] and st.get('model') == PULLED[0] and st.get('auto') == 'ready'
finally: br.terminate(); br.wait()
br = run(BR + 2, 'http://127.0.0.1:%d' % OL)
try: st = status(BR + 2, lambda s: s.get('auto') == 'ready'); res['no_second_pull'] = st.get('auto') == 'ready' and len(PULLED) == 1
finally: br.terminate(); br.wait()
br = run(BR + 4, 'http://127.0.0.1:9')   # ماكو Ollama
try: st = status(BR + 4, lambda s: s.get('auto') in ('no_ollama', 'wait', 'install'), 60); res['no_ollama_ok'] = st.get('ok') is False and st.get('auto') in (('no_ollama',) if not shutil.which('ollama') else ('no_ollama', 'wait')) and len(PULLED) == 1
finally: br.terminate(); br.wait()
ok = all(res.values()); print('PASS' if ok else 'FAIL', 'auto local AI', res, PULLED); sys.exit(0 if ok else 1)
