#!/usr/bin/env python3
# بدون إنترنت (كيبل للسويتش فقط): «ذكاء الصفحة» (MediaPipe ونماذجه) يتحمّل من البرنامج نفسه (/mp/) لا من الإنترنت.
# كل طلب لخارج 127.0.0.1 يُقطع؛ يُفترض: الكاشف يجهز (أشخاص/أيادٍ + بصمة MobileNet + وضعية الجسم) والمراقبة تشتغل.
# يحتاج bridge/mp (ينزَّل مرة واحدة: python3 bridge/get_ai.py — هذا فقط يحتاج إنترنت).
#   CHROME=/usr/bin/google-chrome python3 tests/test_offline.py
import asyncio, hashlib, json, os, subprocess, sys, tempfile, time, shutil, urllib.request, urllib.error
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8857; BR = os.path.join(ROOT, 'bridge')
async def main():
    subprocess.run([sys.executable, os.path.join(BR, 'get_ai.py')], check=True, stdout=subprocess.DEVNULL)   # موجود وبصمته صحيحة = لا تنزيل
    ref = json.load(open(os.path.join(BR, 'ai_ref.json'), encoding='utf-8'))['files']
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(BR, 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d); os.environ.get('PRIV') and shutil.copy(os.environ['PRIV'], os.path.join(d, 'mirsad.html')); os.symlink(os.path.join(BR, 'mp'), os.path.join(d, 'mp'))
    json.dump({'port': PORT, 'fps': 4, 'cameras': [{'id': 't', 'name': 'كاميرا الاختبار', 'file': os.path.join(HERE, 'out', 'carrytake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); res = {}
    U = 'http://127.0.0.1:%d' % PORT
    try:
        for _ in range(40):
            try: urllib.request.urlopen(U + '/cameras.json', timeout=1); break
            except Exception: time.sleep(0.25)
        import importlib.util
        spec = importlib.util.spec_from_file_location('mb', os.path.join(BR, 'mirsad_bridge.py')); mb = importlib.util.module_from_spec(spec); spec.loader.exec_module(mb)
        res['same_list'] = set(mb.MP_FILES) == set(ref)
        res['ok_json'] = json.load(urllib.request.urlopen(U + '/mp/ok.json', timeout=5)) == {'ok': True, 'missing': []}
        res['hashes'] = all(hashlib.sha256(urllib.request.urlopen(U + '/mp/' + f, timeout=30).read()).hexdigest() == ref[f]['sha256'] for f in ('vision_bundle.mjs', 'wasm/vision_wasm_internal.wasm', 'models/image_embedder/mobilenet_v3_small/float32/1/mobilenet_v3_small.tflite'))
        def code(path):
            try: return urllib.request.urlopen(U + path, timeout=5).status
            except urllib.error.HTTPError as e: return e.code
        res['only_listed'] = [code('/mp/cameras.json'), code('/mp/..%2Fcameras.json'), code('/mp/wasm/../../cameras.json')] == [404, 404, 404]
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(); errs = []; blocked = []; local = []
            async def gate(route):
                u = route.request.url
                if u.startswith(U) or u.startswith('blob:') or u.startswith('data:'):
                    if '/mp/' in u: local.append(u.split('/mp/')[1])
                    await route.continue_()
                else: blocked.append(u.split('?')[0][:80]); await route.abort()
            await ctx.route('**/*', gate)
            app = await ctx.new_page(); app.on('pageerror', lambda e: errs.append(str(e)))
            await app.goto(U + '/app?solo=1#cam-t')
            for _ in range(90):
                await app.wait_for_timeout(1000); st = await app.evaluate("({ s: MP.state, hand: !!MP.hand, obj: !!MP.obj, emb: !!MP.emb, pose: !!MP.pose, local: MP_SRC.local, run: !!S.running, err: MP.err })")
                if st['s'] == 'ready' and st['emb'] and st['pose']: break
            res['mp'] = st; res['from_program'] = sorted(set(local)); res['tried_internet'] = sorted(set(blocked))
            await b.close()
    finally: br.terminate()
    st = res['mp']; ai_out = [u for u in res['tried_internet'] if 'jsdelivr' in u or 'mediapipe' in u or 'googleapis' in u]
    ok = (res['same_list'] and res['ok_json'] and res['hashes'] and res['only_listed'] and st['s'] == 'ready' and st['hand'] and st['obj'] and st['emb'] and st['pose'] and st['local'] and st['run']
          and not ai_out and len(res['from_program']) >= 6 and not errs)
    print('PASS' if ok else 'FAIL', 'offline AI', res, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
