#!/usr/bin/env python3
# الذكاء المفتوح المصدر المحلي + التعلّم الذاتي، مع Ollama وهمي:
# 1) الجسر يلكه النموذج اللي يشوف صور ويحوّل الحالة إله بالصور (حكم بنفس شكل Claude)؛ 2) الحكم الواثق يصير تصنيف ذاتي (aiLabel)؛
# 3) التدريب اليومي يتعلّم من 60 حالة ويعتمد النموذج الجديد بس إذا صار أدق.   CHROME=/usr/bin/google-chrome python3 tests/test_local_ai.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, threading, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); BR, OL = 8881, 8882; SEEN = []; PULLED = []
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, o): b = json.dumps(o).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == '/api/tags': return self._j({'models': [{'name': 'llama3:8b'}, {'name': 'qwen2.5vl:7b'}, {'name': 'qwen3.5:9b'}]})
        self.send_response(404); self.end_headers()
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/pull':   # تنزيل نموذج: سطور تقدّم مثل Ollama
            self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
            for c in (0, 50, 100): self.wfile.write((json.dumps({'status': 'pulling', 'total': 100, 'completed': c}) + '\n').encode()); self.wfile.flush(); time.sleep(0.2)
            self.wfile.write(b'{"status":"success"}\n'); PULLED.append(req.get('model')); return
        SEEN.append({'model': req['model'], 'images': len(req['messages'][1].get('images', [])), 'fmt': req.get('format'), 'txt': req['messages'][1].get('content', '')})
        if 'strip of consecutive frames' in req['messages'][1].get('content', ''):   # نموذج صغير «يتخيّل» إخفاءً بثقة عالية: يجب ألا يصير إنذاراً
            return self._j({'message': {'role': 'assistant', 'content': json.dumps({'verdict': 'concealed', 'item': 'x', 'summary': 'يخفي 看不见 قطعة', 'confidence': 0.95, 'risk': 'high'})}})
        self._j({'message': {'role': 'assistant', 'content': json.dumps({'verdict': 'no_change', 'item': '', 'summary': 'مرور شخص بدون أخذ شي', 'confidence': 0.92, 'risk': 'low'})}})
async def main():
    srv = ThreadingHTTPServer(('127.0.0.1', OL), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    json.dump({'port': BR, 'ollama': 'http://127.0.0.1:%d' % OL, 'cameras': [{'id': 't', 'name': 'اختبار', 'file': os.path.join(HERE, 'out', 'carrytake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); res = {}
    try:
        for _ in range(40):
            try: urllib.request.urlopen('http://127.0.0.1:%d/cameras.json' % BR, timeout=1); break
            except Exception: time.sleep(0.25)
        st = json.load(urllib.request.urlopen('http://127.0.0.1:%d/ai/status' % BR)); res['status'] = st['model']; res['ollama'] = st['ollama']
        r = json.load(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:%d/ai/pull' % BR, data=b'model=gemma4%3A31b', headers={'Origin': 'http://127.0.0.1:%d' % BR})))
        for _ in range(30):
            pl = json.load(urllib.request.urlopen('http://127.0.0.1:%d/ai/status' % BR))['pull']
            if pl['done']: break
            time.sleep(0.2)
        res['pull'] = [r['ok'], PULLED, pl['pct'], pl['error']]
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page(); errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto('http://127.0.0.1:%d/app?solo=1#cam-t' % BR); await pg.wait_for_timeout(4000)
            res['ok'] = await pg.evaluate("LOCALAI.ok")
            await pg.evaluate("""() => { const c = document.createElement('canvas'); c.width = 64; c.height = 36; const im = c.toDataURL('image/jpeg');
              const e = { id: 'L1', zone: (S.zones[0] || {}).id, kind: 'removal', status: 'pending', t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 }, img_b: im, img_a: im, img_c: im }; S.events.unshift(e); JUDGE.ask(e); }""")
            await pg.wait_for_timeout(3000)
            # اشتباه إخفاء (شريط لقطات): التعليمات تُبنى في الجسر للنموذج المحلي كما تُبنى في خادم Claude
            await pg.evaluate("""() => { const c = document.createElement('canvas'); c.width = 64; c.height = 36; const im = c.toDataURL('image/jpeg');
              const e = { id: 'L2', zone: (S.zones[0] || {}).id, kind: 'conceal', status: 'info', seq: 1, t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 }, note: 'اشتباه إخفاء غير مؤكد', img_b: im, img_a: im }; S.events.unshift(e); JUDGE.ask(e); }""")
            await pg.wait_for_timeout(2500)
            res['L2'] = await pg.evaluate("(() => { const e = S.events.find(x => x.id === 'L2'); return [e.status, e.ai && e.ai.verdict, e.ai && e.ai.summary] })()")
            res['ev'] = await pg.evaluate("(() => { const e = S.events.find(x => x.id === 'L1'); return [e.ai && e.ai.verdict, e.ai && e.ai.model, e.aiLabel || ''] })()")
            res['still'] = await pg.evaluate("S.events.find(x => x.id === 'L1').status")   # المحلي (ثقة 92%) ما يسكّر الحالة ولا يعلّم «خطأ» تحت 95%
            # التدريب اليومي: نموذج أولي «أعمى» (أوزان صفر) و60 حالة: السرقة الحقيقية pol سالب
            res['fit'] = await pg.evaluate("""() => { window.HARIS_MODEL = { mu: [0,0,0,0,0,0,0,-4,0], sd: [1,1,1,1,1,1,1,1,1], w: [0,0,0,0,0,0,0,0,0], b: 0 }; LEARN.base = null; LEARN.st.lastFit = 0;
              for(let i = 0; i < 60; i++){ const y = i % 2, pol = y ? -0.6 - (i % 7) * 0.05 : 0.4 + (i % 5) * 0.05;
                S.events.push({ id: 'F' + i, zone: 'z', kind: 'removal', status: 'resolved', t_start: now() - i * 60, box: { x: .1, y: .1, w: .1, h: .1 }, dbg: { pol, self: 0.3, hand: !!y, type: 'rem' }, truth: y ? 'removal' : 'false' }); }
              const r = LEARN.refit(true); return { n: r.n, before: r.before, after: r.after, took: r.took, again: LEARN.refit(false) }; }""")
            await pg.evaluate("go('rep')"); res['rep'] = '🤖' in await pg.inner_text('#view') if await pg.query_selector('#view') else True
            await b.close()
    finally: br.terminate(); srv.shutdown()
    ok = (res['pull'] == [True, ['gemma4:31b'], 100, ''] and res['ollama'] and res['status'] == 'qwen3.5:9b' and res['ok'] and res['ev'] == ['no_change', 'local:qwen3.5:9b', ''] and res['still'] in ('pending', 'incident') and SEEN and SEEN[0]['images'] >= 2 and isinstance(SEEN[0]['fmt'], dict)
          and res['fit']['took'] and res['fit']['after'] > res['fit']['before'] and res['fit']['again'] is None and not errs
          and res['L2'][0] == 'info' and res['L2'][1] == 'concealed' and '看' not in (res['L2'][2] or '') and any('strip of consecutive frames' in x['txt'] and 'time sequence' in x['txt'] for x in SEEN) and 'time sequence' not in SEEN[0]['txt'])
    print('PASS' if ok else 'FAIL', 'local AI + self-learning', res, [{k: v for k, v in x.items() if k != 'txt'} for x in SEEN[:1]], errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
