#!/usr/bin/env python3
# «وظائف بالعربي» (توجيه الإدارة: محرك عام تنضاف له الوظيفة بسؤال عربي بدل برمجة كل وظيفة): Ollama وهمي + كاميرتين من ملف
#   - وظيفة جديدة تبدي «تجربة»: «نعم» من النموذج = حالة بقائمة التنبيهات بلا تنبيه، للكاميرا المختارة فقط، واللقطة تنطلب وحدها
#   - نفس الحالة ما تتكرر (تنحدّث مدتها)، و«لا» بعدها = انحلّت مع المدة؛ بعد الاعتماد تصير تنبيه
#   - ✓/✗ على حالة الوظيفة ينحسب بدقة الوظيفة نفسها؛ «جرّب هسة» يجاوب بلا حفظ؛ موقع خارجي ما يكدر يضيف وظيفة؛ بلا نموذج ما يعلّگ
#   - الواجهة بالجدار: زر «🧩 وظائف»، مقترح، حفظ، اعتماد، والحالة تطلع بقائمة التنبيهات
#   CHROME=/usr/bin/google-chrome python3 tests/test_rules.py
import asyncio, base64, json, os, subprocess, sys, tempfile, time, shutil, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); BR, OL = 8861, 8862; U = 'http://127.0.0.1:%d' % BR
TAGS = ['qwen3.5:4b']; ANS = {'v': 'yes'}; SEEN = []
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({'models': [{'name': t} for t in TAGS]}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length']))); u = req['messages'][1]; img = base64.b64decode(u['images'][0])
        SEEN.append({'q': u['content'], 'jpg': img[:2] == b'\xff\xd8', 'kb': len(img) // 1024})
        a = ANS['v'] if 'كراتين' in u['content'] else 'no'
        out = {'message': {'content': json.dumps({'answer': a, 'confidence': 0.9, 'reason': 'كراتين على الأرض يم العارضة' if a == 'yes' else 'المكان مرتب'}, ensure_ascii=False)}}
        b = json.dumps(out).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
def get(p): return json.load(urllib.request.urlopen(U + p, timeout=8))
def post(p, o, origin=None):
    r = urllib.request.Request(U + p, data=json.dumps(o).encode(), headers={'Origin': origin} if origin else {})
    try: return json.load(urllib.request.urlopen(r, timeout=30))
    except urllib.error.HTTPError as e: return {'http': e.code}
def wait(fn, sec=25, step=0.4):
    for _ in range(int(sec / step)):
        try:
            v = fn()
            if v: return v
        except Exception: pass
        time.sleep(step)
    return None
rule_cases = lambda: [c for c in get('/cases?days=1')['cases'] if c['kind'] == 'rule']
async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d); still = os.path.join(d, 'still.mp4')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', os.path.join(HERE, 'out', 'carrytake.y4m'), '-vf', 'select=eq(n\\,0),loop=239:1:0,setpts=N/12/TB', '-r', '12', '-frames:v', '240', still], check=True)
    json.dump({'port': BR, 'fps': 6, 'ollama': 'http://127.0.0.1:%d' % OL, 'wall': ['a', 'b'], 'cameras': [{'id': 'a', 'name': 'صالة الإكسسوار', 'file': still}, {'id': 'b', 'name': 'المدخل', 'file': still}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, MIRSAD_RULES_TICK='1', MIRSAD_RULES_UNIT='2')); res = {}
    def pull(cid):   # كاميرا الملف تبدي عند أول اتصال (الحقيقية تسحب دائماً): نفتح بثها مثل ما الجدار يسوي
        try:
            r = urllib.request.urlopen(U + '/cam/%s.mjpg' % cid, timeout=20)
            while r.read(65536): pass
        except Exception: pass
    try:
        wait(lambda: get('/cameras.json'), 15)
        for cid in 'ab': threading.Thread(target=pull, args=(cid,), daemon=True).start()
        wait(lambda: all(c['ok'] for c in get('/cameras.json')['cameras']) and len(get('/cameras.json')['cameras']) == 2, 30)
        res['local_only'] = post('/rules', {'op': 'save', 'rule': {'q': 'هل توجد كراتين؟'}}, origin='http://evil.example') == {'http': 403} and not get('/rules.json')['rules']
        j = post('/rules', {'op': 'save', 'rule': {'name': 'كراتين بمكان العرض', 'q': 'هل توجد كراتين في مكان العرض؟', 'every': 2, 'cams': ['a'], 'mode': 'on'}}); rid = j['rules'][0]['id']
        res['starts_trial'] = j['ok'] and j['rules'][0]['mode'] == 'trial' and j['ai'] is True   # الجديدة «تجربة» حتى لو الطلب گال «معتمدة»
        L = wait(rule_cases) or []
        res['trial_case'] = len(L) == 1 and L[0]['cam'] == 'a' and L[0]['status'] == 'info' and L[0]['trial'] is True and L[0]['rule_name'] == 'كراتين بمكان العرض' and 'كراتين' in L[0]['note'] and L[0]['ai']['verdict'] == 'yes'
        im = urllib.request.urlopen(U + L[0]['img'], timeout=5).read(); res['snapshot'] = im[:2] == b'\xff\xd8' and all(x['jpg'] for x in SEEN) and 'data:' not in json.dumps(L)
        res['no_repeat'] = bool(wait(lambda: 'مستمرة' in rule_cases()[0]['note'], 20)) and len(rule_cases()) == 1
        ANS['v'] = 'no'; c0 = wait(lambda: [c for c in rule_cases() if c['status'] == 'resolved'], 20)
        res['cleared'] = bool(c0) and 'انحلّت بعد' in c0[0]['note'] and c0[0]['resolution'] == 'cleared'
        ANS['v'] = 'yes'; post('/rules', {'op': 'mode', 'id': rid, 'mode': 'on'})
        inc = wait(lambda: [c for c in rule_cases() if c['status'] == 'incident'], 20)
        res['approved_alerts'] = bool(inc) and inc[0]['trial'] is False and inc[0]['cam'] == 'a' and not [c for c in rule_cases() if c['cam'] == 'b']
        post('/cases/judge', {'id': inc[0]['id'], 'ok': False}); cj = get('/cases?days=1'); me = [c for c in cj['cases'] if c['id'] == inc[0]['id']][0]; r0 = get('/rules.json')['rules'][0]
        res['judged'] = me['truth'] == 'false' and me['status'] == 'resolved' and r0['bad'] == 1 and r0['ok'] == 0
        res['per_function'] = cj['stats']['kinds'].get('🧩 كراتين بمكان العرض') == {'ok': 0, 'bad': 1} and cj['stats']['day']['bad'] == 1
        t = post('/rules/try', {'q': 'هل سلة النفايات ممتلئة؟', 'cam': 'b'}); n0 = len(rule_cases())
        res['try_now'] = t.get('ok') is True and t['answer'] == 'no' and 'sec' in t and len(rule_cases()) == n0
        post('/rules', {'op': 'mode', 'id': rid, 'mode': 'off'})
        # الواجهة بالجدار
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1500, 'height': 900}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            w = await ctx.new_page(); w.on('pageerror', lambda e: errs.append(str(e))); await w.goto(U + '/cameras'); await w.wait_for_selector('.t iframe')
            await w.click('#rbtn'); await w.wait_for_selector('#rl .rr'); res['ui_list'] = 'موقوف' in await w.inner_text('#rl') and 'غلط 1' in await w.inner_text('#rl')
            res['ui_simple'] = await w.locator('#rb input').count() == 0   # بس مربع السؤال: لا اسم ولا مدة ولا «اعتماد»
            await w.click('#rb .chips button[data-s="2"]'); res['ui_suggest'] = 'سلة' in await w.input_value('#rq')   # المقترح ينسأل فوراً على كل الكاميرات
            await w.wait_for_selector('#rkeep', timeout=30000); res['ui_try'] = 'الجواب: لا' in await w.inner_text('#rt') and await w.locator('#rt .ra').count() == 2 and await w.locator('#rt .ra img').count() == 2
            os.environ.get('SHOT') and await w.screenshot(path=os.environ['SHOT']); await w.click('#rkeep'); await w.wait_for_function("document.querySelectorAll('#rl .rr').length === 2", timeout=8000)
            await w.click('#rl .rr >> nth=1 >> button[data-m="on"]'); await w.wait_for_function("document.querySelectorAll('#rl .m.on').length === 1", timeout=8000)
            res['ui_save_approve'] = [r['mode'] for r in get('/rules.json')['rules']] == ['off', 'on']
            await w.click('#rx'); await w.click('#cb'); await w.wait_for_selector('#cs .c')
            res['ui_alerts'] = '🧩 كراتين بمكان العرض' in await w.inner_text('#cs') and '(تجربة)' in await w.inner_text('#cs')
            res['no_errors'] = not errs; await b.close()
        TAGS.clear(); t = post('/rules/try', {'q': 'هل توجد كراتين؟', 'cam': 'a'}); res['no_ai_ok'] = t.get('ok') is False and 'الذكاء' in t.get('error', '') and get('/rules.json')['ai'] is False
    finally: br.terminate()
    ok = all(v for v in res.values()); print('PASS' if ok else 'FAIL', 'arabic rules', res, SEEN[:1]); sys.exit(0 if ok else 1)
asyncio.run(main())
