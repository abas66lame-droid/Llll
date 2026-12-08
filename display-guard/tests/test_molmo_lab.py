#!/usr/bin/env python3
# مختبر Molmo2 (طلب المستخدم 2026-12-07: «برنامج جديد بنفس ربط الكاميرات لكن فارغ وبيه بس هذا النموذج حتى نختبره»).
# البرنامج الحقيقي (molmo_lab.py) + Ollama وهمي + كاميرا من ملف + متصفح (~1 دقيقة):
#   ينزّل Molmo2 وحده ويمتحن عيونه؛ الصفحة: تختار الكاميرا، صورتها تطلع، تسحب مربع، «كم علبة؟» يرسل المربع بس، تضغط الرقم الصحيح فتطلع «صح 1 من 1»؛
#   «قبل» ثم «بعد» = صورتين بنفس الحجم والجواب «نقصت 2»؛ سؤال حر؛ نسخة عمية = تحذير واضح؛ ما يغيّر اختيار جدار مِرصاد ولا يفتح الجدار.
#   CHROME=/usr/bin/google-chrome python3 tests/test_molmo_lab.py
import asyncio, base64, io, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from PIL import Image
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT, OL = 8876, 8877; U = 'http://127.0.0.1:%d' % PORT
MOLMO = 'hf.co/reubk/Molmo2-4B-GGUF:Q4_K_M'
ST = {'tags': ['qwen3.5:4b'], 'pulled': [], 'blind': False, 'seen': []}
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, j, code=200):
        b = json.dumps(j).encode(); self.send_response(code); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.send({'models': [{'name': t} for t in ST['tags']]})
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/pull':
            self.send_response(200); self.end_headers(); time.sleep(0.5)
            self.wfile.write(b'{"status":"success"}\n'); ST['pulled'].append(req['model']); ST['tags'].append(req['model']); return
        if 'think' in req: return self.send({'error': 'model does not support thinking'}, 400)
        u = req['messages'][-1]; ims = [Image.open(io.BytesIO(base64.b64decode(i))) for i in u.get('images', [])]
        ST['seen'].append({'model': req['model'], 'sizes': [i.size for i in ims], 'txt': u['content'][:60], 'sys': req['messages'][0]['role'] == 'system', 'np': (req.get('options') or {}).get('num_predict')})
        if 'white squares' in u['content']:
            g = ims[0].convert('L'); real = round(sum(1 for p in g.getdata() if p > 200) / 4900)
            return self.send({'message': {'content': json.dumps({'count': 3 if ST['blind'] else real})}})
        if u['content'].startswith('Count the small'): c = {'count': 7}
        elif 'BEFORE' in u['content']: c = {'missing': 2, 'in_hand': -1, 'unsure': False, 'confidence': 0.8}
        else: return self.send({'message': {'content': 'بالرف الثاني 4 سماعات بيض'}})
        self.send({'message': {'content': json.dumps(c)}})
def get(u): return json.load(urllib.request.urlopen(U + u, timeout=10))
async def until(fn, sec=30, step=0.25):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False
def aw(fn): return lambda: asyncio.sleep(0, fn())

async def main():
    srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp(); res = {}
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'molmo_lab.py', 'lab.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shot = os.path.join(d, 'shelf.mp4')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=1280x720:rate=5', '-t', '3', '-pix_fmt', 'yuv420p', shot], check=True)
    cfg = {'port': 8875, 'ollama': 'http://127.0.0.1:%d' % OL, 'wall': ['a'], 'cameras': [{'id': 'a', 'name': 'رف الإكسسوار', 'file': shot}, {'id': 'b', 'name': 'باب', 'file': shot}]}
    json.dump(cfg, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'molmo_lab.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env=dict(os.environ, MIRSAD_LAB_PORT=str(PORT), MIRSAD_LAB_DELAY='0', MIRSAD_TRIAL_DISK='0'))
    try:
        await until(aw(lambda: get('/lab/state.json')), 15)
        res['pulls_molmo_alone'] = bool(await until(aw(lambda: get('/lab/state.json')['lab']['state'] == 'ready'), 30)) and ST['pulled'] == [MOLMO]
        s = get('/lab/state.json'); res['eye_test_passed'] = s['lab']['eyes_ok'] is True
        r = urllib.request.urlopen(U + '/', timeout=5); res['root_is_lab'] = r.geturl().endswith('/lab')
        res['setup_served'] = urllib.request.urlopen(U + '/setup', timeout=5).status == 200
        try: urllib.request.urlopen(urllib.request.Request(U + '/pick', b'{"ids":["b"]}', {'Content-Type': 'application/json'}), timeout=5); pk = 200
        except urllib.error.HTTPError as e: pk = e.code
        res['wall_choice_untouched'] = pk == 404 and json.load(open(os.path.join(d, 'cameras.json')))['wall'] == ['a']
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); errs = []
            pg = await b.new_page(viewport={'width': 1200, 'height': 900}); pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(U + '/lab')
            res['page_ready_line'] = bool(await until(lambda: pg.evaluate("/جاهز/.test(document.getElementById('stt').textContent)"), 10))
            await pg.click('.cam[data-id="a"]')
            res['camera_picture'] = bool(await until(lambda: pg.evaluate("document.getElementById('img').naturalWidth >= 1000"), 20))
            bb = await pg.locator('#cv').bounding_box()
            await pg.mouse.move(bb['x'] + bb['width'] * 0.25, bb['y'] + bb['height'] * 0.25); await pg.mouse.down()
            await pg.mouse.move(bb['x'] + bb['width'] * 0.75, bb['y'] + bb['height'] * 0.75, steps=5); await pg.mouse.up()
            ST['seen'].clear(); await pg.click('#cnt')
            res['count_answer_shown'] = bool(await until(lambda: pg.evaluate("[...document.querySelectorAll('#res .a')].some(e => e.textContent === '7')"), 20))
            sz = next((x['sizes'][0] for x in ST['seen'] if x['txt'].startswith('Count')), None)
            res['only_the_box_sent'] = bool(sz) and abs(sz[0] / sz[1] - 16 / 9) < 0.05 and 600 <= sz[0] <= 680   # نص العرض ونص الارتفاع من 1280×720
            res['_box'] = sz
            await pg.click('#res [data-n="7"]')
            res['truth_scores'] = bool(await until(lambda: pg.evaluate("document.getElementById('ac').textContent === '1 صح من 1'"), 10))
            await pg.click('#bef'); res['after_enabled'] = bool(await until(lambda: pg.evaluate("!document.getElementById('aft').disabled"), 15))
            ST['seen'].clear(); await pg.click('#aft')
            res['diff_answer'] = bool(await until(lambda: pg.evaluate("[...document.querySelectorAll('#res .a')][0].textContent === '2'"), 20))
            dv = next((x for x in ST['seen'] if 'BEFORE' in x['txt']), None)
            res['diff_two_same_size'] = bool(dv) and len(dv['sizes']) == 2 and dv['sizes'][0] == dv['sizes'][1] and dv['sizes'][0][1] == 672 and dv['sys']
            await pg.fill('#q', 'شكد سماعة بيضة؟'); await pg.click('#ask')
            res['free_question'] = bool(await until(lambda: pg.evaluate("/4 سماعات/.test(document.getElementById('res').textContent)"), 20))
            res['think_dropped'] = all(x['model'] == MOLMO for x in ST['seen'])
            res['answer_length_capped'] = bool(ST['seen']) and all(x['np'] for x in ST['seen'])   # «يعلّگ»: نموذج يكتب بلا نهاية
            ST['blind'] = True; await pg.click('#rt')
            res['blind_warning'] = bool(await until(lambda: pg.evaluate("/فشل بامتحان العيون/.test(document.getElementById('stt').textContent)"), 20))
            res['saved_results'] = len(json.load(open(os.path.join(d, 'molmo_lab', 'results.json'), encoding='utf-8'))) == 3
            os.makedirs(os.path.join(HERE, 'out'), exist_ok=True); await pg.screenshot(path=os.path.join(HERE, 'out', 'molmo_lab.png'), full_page=True)
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True); srv.shutdown()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

asyncio.run(main())
