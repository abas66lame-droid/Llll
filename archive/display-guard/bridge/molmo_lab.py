#!/usr/bin/env python3
# مختبر Molmo2 (طلب المستخدم 2026-12-07: «سويلي برنامج جديد بنفس الأساس من ناحية ربط الكاميرات لكن فارغ وبيه فقط هذا النموذج حتى نختبره»).
# نفس ربط الكاميرات مال مِرصاد (معالج /setup وجهاز التسجيل وcameras.json) بس الواجهة صفحة وحدة /lab: تختار كاميرا، تشوف صورتها،
# وتسأل Molmo2 المضغوط: «كم علبة؟»، «قبل/بعد: كم علبة نقصت؟»، أو سؤال حر. كل جواب تگول عليه الصحيح، فيطلع «صح كذا من كذا».
# لا جدار ولا محرك مِرصاد ولا عدّاد ولا تنبيهات. يشتغل على منفذ 8766 حتى يكدر يشتغل وية Mirsad.exe بنفس الوقت وبنفس المجلد
# (يقرا نفس cameras.json وما يغيّر اختيار الجدار، ويستعمل نفس Ollama). ملفات التجارب بمجلد molmo_lab يمّ البرنامج.
#   python3 molmo_lab.py [cameras.json]
import base64, json, os, re, shutil, subprocess, sys, threading, time, urllib.parse, webbrowser
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirsad_bridge as B
from http.server import ThreadingHTTPServer

MODEL = os.environ.get('MIRSAD_LAB_MODEL') or B.SHELF_TRY
PORT = 8766
LAB = {'state': '', 'msg': '', 'eyes': '', 'eyes_ok': None, 'model': MODEL}
WAKE = threading.Event(); BEFORE = {}; RES_LOCK = threading.Lock(); ASK_LOCK = threading.Lock()
COUNT_Q = 'Count the small retail packages (boxed or blister-packed items such as earphones, chargers, cables) visible in this image. Reply ONLY with JSON {"count": integer}.'
DIFF_SYS = B.SHELF_SYSTEM.replace('Sometimes image 3 shows the moment a hand was there.', 'There is no hand image, so in_hand = -1.')

def D(*a): return os.path.join(B.HERE, 'molmo_lab', *a)
def cfg_now():
    try: return B.migrate(B.cfg_read())
    except Exception: return {}
def lab_set(st, msg=''):
    if LAB['state'] != st or msg != LAB['msg']: B.ai_log('[مختبر Molmo2] %s %s' % (st, msg))
    LAB.update(state=st, msg=msg)

def lab_ai():
    """يجهّز الذكاء وحده: يشغّل Ollama (أو ينزّله بويندوز)، ينزّل Molmo2 المضغوط، ويمتحن عيونه بصورتين جوابهن معروف."""
    time.sleep(float(os.environ.get('MIRSAD_LAB_DELAY') or 2))
    while True:
        try:
            if not B.ollama_up():
                lab_set('start', 'يشغّل برنامج الذكاء…')
                if not B.start_ollama():
                    if os.name != 'nt': lab_set('wait', 'برنامج الذكاء (Ollama) مو موجود على هاي الحاسبة')
                    else:
                        lab_set('install', 'ينزّل برنامج الذكاء…'); B.install_ollama()
                        if not B.ollama_up(): lab_set('wait', B.INST['error'] or 'برنامج الذكاء ما اشتغل')
            if B.ollama_up():
                if MODEL not in B.local_model()[1]:
                    try: free = shutil.disk_usage(os.path.expanduser('~')).free / 1e9
                    except Exception: free = 99
                    if free < float(os.environ.get('MIRSAD_TRIAL_DISK') or 5): lab_set('disk', 'القرص بيه %.1f غيغا بس، وMolmo2 يحتاج ~4' % free)
                    else:
                        lab_set('pull', 'ينزل Molmo2 المضغوط (~3.6 غيغا)…'); B.pull_model(MODEL)
                        if B.PULL['error']: lab_set('wait', 'ما نزل: ' + B.PULL['error'])
                if MODEL in B.local_model()[1]:
                    lab_set('eyes', 'امتحان العيون…'); ok, why = B.eye_test(MODEL)
                    LAB.update(eyes=why, eyes_ok=ok); lab_set('ready', '')
                    WAKE.wait(); WAKE.clear(); continue   # «أعد امتحان العيون»
        except Exception as e: lab_set('wait', 'خطأ: %s' % str(e)[:120])
        WAKE.wait(float(os.environ.get('MIRSAD_LAB_RETRY') or 600)); WAKE.clear()

def grab(cid):
    """صورة جديدة كاملة الحجم: لقطة من جهاز التسجيل، وإلا صورة وحدة من البث الرئيسي."""
    cfg = cfg_now(); cam = next((c for c in cfg.get('cameras', []) if c.get('id') == cid), None)
    if not cam: raise ValueError('الكاميرا مو موجودة')
    jpg = None
    if not cam.get('file') and not cam.get('rtsp'):
        n = (cfg.get('nvrs') or {}).get(cam.get('nvr') or '') or cfg.get('nvr') or {}
        try: jpg = B.snapshot(n['host'], n['user'], n['password'], int(cam['channel']), int(n.get('http_port', 80)))
        except Exception: jpg = None
    if not jpg or jpg[:2] != B.SOI:
        inp = ['-i', cam['file']] if cam.get('file') else ['-rtsp_transport', 'tcp', '-timeout', '8000000', '-i', B.rtsp_url(cfg, cam, 1)]
        try:
            r = subprocess.run([B.FFMPEG, '-nostdin', '-loglevel', 'error', *inp, '-an', '-frames:v', '1', '-q:v', '2', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], capture_output=True, timeout=15)
            jpg = r.stdout if r.stdout[:2] == B.SOI else None
        except Exception: jpg = None
    if not jpg: raise ValueError('ما وصلت صورة من الكاميرا')
    return jpg, cam.get('name') or cid

def cut(jpg, box, h=None):
    """المربع اللي رسمه المستخدم (نِسَب من الصورة)، ويتصغّر حتى ما يثگل على الذكاء."""
    vf = []
    if box:
        x, y, w, hh = [min(1.0, max(0.0, float(v))) for v in box]
        if w > 0.02 and hh > 0.02: vf.append('crop=iw*%.4f:ih*%.4f:iw*%.4f:ih*%.4f' % (w, hh, x, y))
    vf.append('scale=-2:%d' % h if h else "scale='min(1280,iw)':-2")
    out = B.ff_jpg(jpg, ','.join(vf))
    if not out: raise ValueError('ما گدرت أقص الصورة')
    return out

def ask(images, text, system=None, schema=None, most=150):
    msgs = ([{'role': 'system', 'content': system}] if system else []) + [{'role': 'user', 'content': text, 'images': [base64.b64encode(i).decode() for i in images]}]
    req = {'model': MODEL, 'stream': False, 'think': False, 'options': {'temperature': 0, 'num_predict': most}, 'messages': msgs}   # «يعلّگ» (المستخدم 2026-12-07): نموذج يكتب بلا نهاية = حد للجواب
    if schema: req['format'] = schema
    t0 = time.time()
    with ASK_LOCK: out = B.ollama_chat(req, timeout=150)
    return ((out.get('message') or {}).get('content') or '').strip(), round(time.time() - t0, 1)

def results():
    try: return json.load(open(D('results.json'), encoding='utf-8')) or []
    except Exception: return []
def save_result(r, ims):
    os.makedirs(D(), exist_ok=True)
    r['imgs'] = []
    for i, im in enumerate(ims):
        f = '%s_%d.jpg' % (r['id'], i); open(D(f), 'wb').write(im); r['imgs'].append(f)
    with RES_LOCK:
        L = results(); L.insert(0, r); keep = L[:300]
        for x in L[300:]:
            for f in x.get('imgs') or []:
                try: os.remove(D(f))
                except OSError: pass
        tmp = D('results.json.tmp'); json.dump(keep, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, D('results.json'))
    return r
def num(txt, key):
    try: v = json.loads(re.search(r'\{.*\}', txt, re.S).group(0)).get(key)
    except Exception: v = None
    if isinstance(v, (int, float)): return int(v)
    m = re.search(r'-?\d+', txt or ''); return int(m.group(0)) if m else None

def run(j):
    cid = str(j.get('id') or ''); mode = j.get('mode'); box = j.get('box') if isinstance(j.get('box'), list) and len(j.get('box')) == 4 else None
    if mode not in ('before', 'count', 'diff', 'free'): raise ValueError('نوع التجربة غير معروف')
    if LAB['state'] != 'ready': raise ValueError('Molmo2 بعده مو جاهز: ' + (LAB['msg'] or LAB['state'] or 'يبدي'))
    jpg, name = grab(cid); r = {'id': 'L%d' % int(time.time() * 1000), 't': time.time(), 'cam': cid, 'cam_name': name, 'mode': mode, 'truth': None}
    if mode == 'before':
        BEFORE[cid] = (jpg, box); return {'ok': True, 'before': True}
    if mode == 'count':
        im = cut(jpg, box); txt, sec = ask([im], COUNT_Q, schema={'type': 'object', 'required': ['count'], 'properties': {'count': {'type': 'integer'}}})
        return save_result(r | {'q': 'كم علبة بالصورة؟', 'n': num(txt, 'count'), 'raw': txt[:400], 'sec': sec}, [im])
    if mode == 'diff':
        if cid not in BEFORE: raise ValueError('صوّر «قبل» أول')
        bj, bbox = BEFORE.pop(cid); a, b = cut(bj, bbox, 672), cut(jpg, bbox, 672)
        txt, sec = ask([a, b], 'Image 1: BEFORE. Image 2: AFTER (the same spot, same size). There is no hand image, so in_hand = -1.', DIFF_SYS,
                       {'type': 'object', 'required': ['missing', 'in_hand', 'unsure', 'confidence'], 'properties': {'missing': {'type': 'integer'}, 'in_hand': {'type': 'integer'}, 'unsure': {'type': 'boolean'}, 'confidence': {'type': 'number'}}})
        return save_result(r | {'q': 'قبل/بعد: كم علبة نقصت؟', 'n': num(txt, 'missing'), 'raw': txt[:400], 'sec': sec}, [a, b])
    q = str(j.get('q') or '').strip()[:300]
    if not q: raise ValueError('اكتب سؤالك')
    im = cut(jpg, box); txt, sec = ask([im], q + '\nAnswer in Arabic if you can, short.', most=500)
    return save_result(r | {'q': q, 'n': None, 'raw': txt[:1500], 'sec': sec}, [im])

def truth(j):
    rid, n = str(j.get('rid') or ''), j.get('n')
    if not isinstance(n, int) or not 0 <= n <= 99: raise ValueError('العدد غير صالح')
    with RES_LOCK:
        L = results(); hit = next((x for x in L if x['id'] == rid), None)
        if not hit: raise ValueError('التجربة مو موجودة')
        hit['truth'] = n; json.dump(L, open(D('results.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    return n

def state():
    L = results(); judged = [x for x in L if x.get('mode') in ('count', 'diff') and x.get('truth') is not None]
    acc = {m: [sum(1 for x in judged if x['mode'] == m and x.get('n') == x['truth']), sum(1 for x in judged if x['mode'] == m)] for m in ('count', 'diff')}
    cfg = cfg_now()
    return {'lab': dict(LAB), 'pct': B.PULL.get('pct', 0) if LAB['state'] == 'pull' else B.INST.get('pct', 0) if LAB['state'] == 'install' else None,
            'cams': [{'id': c['id'], 'name': c.get('name', c['id'])} for c in cfg.get('cameras', [])], 'before': sorted(BEFORE), 'results': L[:60], 'acc': acc}

def page():
    for fp in [os.path.join(B.HERE, 'lab.html'), os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lab.html')] + ([os.path.join(B.BUNDLE, 'lab.html')] if B.BUNDLE else []):
        if os.path.exists(fp): return open(fp, 'rb').read()
    return 'lab.html ناقص'.encode()

class LabH(B.H):
    def do_GET(self):
        sp = urllib.parse.urlsplit(self.path); path = sp.path.strip('/'); qs = urllib.parse.parse_qs(sp.query)
        if path in ('', 'lab', 'cameras', 'pick', 'app', 'count'):   # واجهة وحدة بس: المختبر
            if path != 'lab': self.send_response(302); self.send_header('Location', '/lab'); self.end_headers(); return
            self.head(200, 'text/html; charset=utf-8'); self.wfile.write(page()); return
        if path.startswith('lab/'):
            if not self.local_host(): return self.plain(403)
            if path == 'lab/state.json': return self.plain(200, state())
            if path == 'lab/snap':
                try: jpg, _ = grab((qs.get('id') or [''])[0]); jpg = B.ff_jpg(jpg, "scale='min(1280,iw)':-2") or jpg
                except Exception as e: return self.plain(502, {'error': str(e)})
                self.head(200, 'image/jpeg'); self.wfile.write(jpg); return
            if path == 'lab/img':
                f = (qs.get('f') or [''])[0]
                if not re.fullmatch(r'L\d+_\d\.jpg', f) or not os.path.exists(D(f)): return self.plain(404)
                self.head(200, 'image/jpeg'); self.wfile.write(open(D(f), 'rb').read()); return
            return self.plain(404)
        return super().do_GET()
    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path.strip('/')
        if path == 'autostart':   # (مراجعة 2026-12-08) صفحة الإعداد المشتركة كانت تسجّل المختبر بمكان مِرصاد بالتشغيل التلقائي: المختبر ما يتسجّل
            self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)); return self.jsend({'ok': False})
        if path.startswith('lab/'):
            n = int(self.headers.get('Content-Length', 0) or 0)
            if n > 64 * 1024 or not self.local_host(): self.rfile.read(n); return self.plain(403)
            try: j = json.loads(self.rfile.read(n).decode('utf-8') or '{}')
            except Exception: return self.plain(400)
            try:
                if path == 'lab/ask': return self.plain(200, {'ok': True, 'r': run(j)})
                if path == 'lab/truth': return self.plain(200, {'ok': True, 'n': truth(j)})
                if path == 'lab/retry': WAKE.set(); return self.plain(200, {'ok': True})
            except ValueError as e: return self.plain(400, {'error': str(e)})
            except Exception as e: return self.plain(500, {'error': 'Molmo2 ما جاوب: %s' % str(e)[:200]})
            return self.plain(404)
        if path in ('pick', 'store', 'count', 'vid/train', 'rules'): self.rfile.read(int(self.headers.get('Content-Length', 0) or 0)); return self.plain(404)   # ما نغيّر شي مال مِرصاد
        return super().do_POST()

def main():
    global PORT
    B.no_quickedit()
    if B.BUNDLE: B.HERE = os.path.dirname(os.path.abspath(sys.executable)); B.CFG_PATH = os.path.join(B.HERE, 'cameras.json')
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if args: B.CFG_PATH = os.path.abspath(args[0]); B.HERE = os.path.dirname(B.CFG_PATH)
    cfg = cfg_now(); B.CFG.update(cfg); PORT = int(os.environ.get('MIRSAD_LAB_PORT') or cfg.get('lab_port') or PORT)
    print('مختبر Molmo2 يعمل: http://127.0.0.1:%d/lab — الإعداد: http://127.0.0.1:%d/setup' % (PORT, PORT), flush=True)
    srv = B.Srv(('127.0.0.1', PORT), LabH)   # نسخة وحدة على المنفذ (ويندوز كان يقبل نسختين)
    threading.Thread(target=lab_ai, daemon=True).start()
    B.keep_awake()
    if B.BUNDLE or '--open' in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open('http://127.0.0.1:%d/%s' % (PORT, 'lab' if cfg.get('cameras') else 'setup'))).start()
    srv.serve_forever()

if __name__ == '__main__':
    main()
