#!/usr/bin/env python3
# تجربة Molmo2 المضغوط للعدّ (طلب المستخدم 2026-12-07 «ضيفه خصوصا المضغوطة»). الجسر الحقيقي + Ollama وهمي، بلا متصفح (~1 دقيقة):
#   1) جوابات قليلة ← ما ينزّل شي ويگول «يحتاج 8 جوابات»
#   2) نسخة عمية (ما تشوف الصور، مثل ما صاحبها كاتب) ← تنزل، تفشل بامتحان العيون، تنمسح، والعدّ يبقى على الحالي
#   3) نسخة أشطر من الحالي على جواباتك ← تنعتمد، والحالات الجديدة ينعدّها هي؛ «رجّع للحالي» يرجّع
#   4) نسخة أضعف ← تنمسح ونبقى على الحالي.   وكمان: نموذج يرفض حقل «التفكير» ينعاد طلبه بدونه.
#   python3 tests/test_shelf_trial.py   (يحتاج ffmpeg و pillow)
import base64, io, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT, OL = 8871, 8872
MOLMO = 'hf.co/reubk/Molmo2-4B-GGUF:Q4_K_M'
ST = {'tags': ['qwen3.5:4b'], 'pulled': [], 'deleted': [], 'mode': 'blind', 'think_refused': 0, 'asked': []}
ANS = [1, 2, 3, 2, 1, 3, 2, 2, 1, 3]   # جوابات المستخدم؛ الحالي يگول 1 دائماً (صح 3 من 10)

def jpg(im):
    b = io.BytesIO(); im.save(b, 'JPEG', quality=92); return b.getvalue()
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, j, code=200):
        b = json.dumps(j).encode(); self.send_response(code); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.send({'models': [{'name': t} for t in ST['tags']]})
    def do_DELETE(self):
        j = json.loads(self.rfile.read(int(self.headers['Content-Length']))); ST['deleted'].append(j['model'])
        ST['tags'] = [t for t in ST['tags'] if t != j['model']]; self.send({})
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/pull':
            self.send_response(200); self.end_headers()
            for c in (0, 100): self.wfile.write((json.dumps({'status': 'pulling', 'total': 100, 'completed': c}) + '\n').encode()); self.wfile.flush()
            self.wfile.write(b'{"status":"success"}\n'); ST['pulled'].append(req['model']); ST['tags'].append(req['model']); return
        m = req['model']; msgs = req['messages']; ims = [Image.open(io.BytesIO(base64.b64decode(i))).convert('L') for i in msgs[-1].get('images', [])]
        if m == MOLMO and 'think' in req: ST['think_refused'] += 1; return self.send({'error': '"%s" does not support thinking' % m}, 400)
        ST['asked'].append(m)
        if 'white squares' in msgs[-1]['content']:   # امتحان العيون
            real = round(sum(1 for p in ims[0].getdata() if p > 200) / 4900)
            n = real if (m != MOLMO or ST['mode'] != 'blind') else 3
            return self.send({'message': {'content': json.dumps({'count': n})}})
        if m == MOLMO: n = {'good': round(sum(ims[0].getdata()) / (ims[0].width * ims[0].height) / 40), 'worse': 0, 'blind': 0}[ST['mode']]
        else: n = 1
        self.send({'message': {'content': json.dumps({'missing': n, 'in_hand': -1, 'unsure': False, 'confidence': 0.9})}})

def case(d, i, ans, t):
    w, h = 200, 150; c = Image.new('L', (2 * w + 10, h + 24), 0)
    c.paste(Image.new('L', (w, h), 40 * ans), (w + 10, 24)); c.paste(Image.new('L', (w, h), 10), (0, 24))   # يمين = قبل (لونه = الجواب الصحيح)
    e = {'id': 'c%d' % i, 'cam': 'sh', 'cam_name': 'رف', 'zone_name': 'z', 'kind': 'removal', 'status': 'incident', 't_start': t, 'box': {'x': 0.1, 'y': 0.1, 'w': 0.1, 'h': 0.1},
         'img_c': 'data:image/jpeg;base64,' + base64.b64encode(jpg(c.convert('RGB'))).decode()}
    json.dump(e, open(os.path.join(d, 'case_%s.json' % e['id']), 'w', encoding='utf-8'))
def get(u): return json.load(urllib.request.urlopen('http://127.0.0.1:%d%s' % (PORT, u), timeout=10))
def post(u, j):
    return json.load(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:%d%s' % (PORT, u), json.dumps(j).encode(), {'Content-Type': 'application/json'}), timeout=10))
def trial(): return (get('/count/state.json').get('shelf') or {}).get('trial') or {}
def until(fn, sec=60):
    for _ in range(sec * 4):
        try:
            v = fn()
            if v: return v
        except Exception: pass
        time.sleep(0.25)
    return False

srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
d = tempfile.mkdtemp(); res = {}
for f in ('mirsad_bridge.py', 'mirsad_count.py', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
json.dump({'port': PORT, 'auto_ai': False, 'shelf_try': MOLMO, 'ollama': 'http://127.0.0.1:%d' % OL, 'cameras': [{'id': 'sh', 'name': 'رف', 'file': os.path.join(d, 'none.mp4')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
os.makedirs(os.path.join(d, 'count')); json.dump({'enabled': True, 'cam': 'sh', 'mode': 'shelf'}, open(os.path.join(d, 'count', 'settings.json'), 'w'))
cd = os.path.join(d, 'نسخة مرصاد', time.strftime('%Y-%m-%d')); os.makedirs(cd); t = time.time() - 60
for i, a in enumerate(ANS): case(cd, i, a, t - i)
fix = os.path.join(d, 'count', 'shelf_fix.json'); json.dump({'c%d' % i: ANS[i] for i in range(3)}, open(fix, 'w'))   # 3 جوابات بس
br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                      env=dict(os.environ, MIRSAD_CASES_TICK='1', MIRSAD_TRIAL_TICK='2', MIRSAD_TRIAL_DISK='0'))
try:
    res['few_answers_waits'] = bool(until(lambda: trial().get('state') == 'few' and trial().get('n') == 3)) and not ST['pulled']
    json.dump({'c%d' % i: a for i, a in enumerate(ANS)}, open(fix, 'w'))   # هسة 10 جوابات: التجربة تبدي وحدها
    res['blind_rejected_and_deleted'] = bool(until(lambda: trial().get('state') == 'blind', 90)) and ST['pulled'] == [MOLMO] and ST['deleted'] == [MOLMO] and MOLMO not in ST['tags'] \
        and not trial().get('using') and not os.path.exists(os.path.join(d, 'count', 'shelf_model.json'))
    res['think_retry'] = ST['think_refused'] >= 1
    res['_blind'] = trial().get('msg')
    time.sleep(4); res['blind_not_retried_alone'] = ST['pulled'] == [MOLMO]
    ST['mode'] = 'good'; post('/count/trial', {})   # «🧪 جرّب مرة ثانية»
    res['good_adopted'] = bool(until(lambda: trial().get('state') == 'won', 90)) and trial().get('using') == MOLMO and trial().get('new') == [10, 10] and trial().get('cur') == [3, 10]
    res['_won'] = trial().get('msg')
    ST['asked'].clear(); case(cd, 99, 2, time.time() - 5)   # حالة جديدة بعد الاعتماد: Molmo2 يعدّها
    it = lambda: next((x for x in get('/count/state.json')['shelf']['items'] if x['id'] == 'c99' and x.get('ai')), None)
    x = until(it, 30); res['new_cases_use_new_model'] = bool(x) and x['ai']['model'] == 'local:' + MOLMO and x['ai']['n'] == 2
    post('/count/trial', {'undo': 1}); res['undo_back_to_current'] = not trial().get('using') and not os.path.exists(os.path.join(d, 'count', 'shelf_model.json'))
    ST['mode'] = 'worse'; t0 = trial().get('t'); post('/count/trial', {})   # «رجّع للحالي» خلّاها lost، فننتظر نتيجة جديدة
    res['worse_rejected_and_deleted'] = bool(until(lambda: (lambda x: x.get('state') == 'lost' and x.get('t') != t0)(trial()), 90)) and ST['deleted'].count(MOLMO) == 2 and not trial().get('using') and trial().get('new') == [0, 10]
    res['_lost'] = [trial().get('msg'), trial().get('state'), ST['deleted'], ST['tags'], trial().get('new')]
    # (مراجعة 2026-12-08) نموذج إنت منزّله من قبل: التجربة الفاشلة ما تمسحه (كانت تمسح أي نموذج تجرّبه)
    ST['tags'].append(MOLMO); t0 = trial().get('t'); post('/count/trial', {})
    res['user_model_never_deleted'] = bool(until(lambda: (lambda x: x.get('state') == 'lost' and x.get('t') != t0)(trial()), 90)) and ST['deleted'].count(MOLMO) == 2 and MOLMO in ST['tags']
    page = open(os.path.join(d, 'count.html'), encoding='utf-8').read(); res['page_has_trial_line'] = 'function trialLine' in page and "/count/trial" in page
finally:
    br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True); srv.shutdown()
print(json.dumps(res, ensure_ascii=False, indent=1))
bad = [k for k, v in res.items() if not k.startswith('_') and not v]
print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)
