#!/usr/bin/env python3
# اختبار طرف-لطرف لجسر هكفيجن: الجسر يقرأ فيديو اختبار كأنه كاميرا NVR ويقدّمه MJPEG، والصفحة تفتحه بـ startBridge
# ويجب أن يكشف المحرك السرقة كما مع الكاميرا العادية. يحتاج ffmpeg.
#   CHROME=/usr/bin/google-chrome python3 tests/run_bridge.py
import asyncio, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
HTML = 'file://' + os.path.join(ROOT, 'haris.html'); CHROME = os.environ.get('CHROME')
src = open(os.path.join(HERE, 'run_scenarios.py'), encoding='utf-8').read().split('async def run_one')[0]
G = {'__file__': os.path.join(HERE, 'run_scenarios.py')}; exec(src, G)
PORT = 8799


async def main():
    from playwright.async_api import async_playwright
    cfg = {'port': PORT, 'fps': 6, 'width': 640, 'cameras': [{'id': 't', 'name': 'اختبار', 'file': os.path.join(HERE, 'out', 'carrytake.y4m')}]}
    cf = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False); json.dump(cfg, cf); cf.close()
    br = subprocess.Popen([sys.executable, os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), cf.name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ok = False
    try:
        for _ in range(60):
            try:
                L = json.load(urllib.request.urlopen('http://127.0.0.1:%d/cameras' % PORT, timeout=2))
                if L['cameras']: break
            except Exception: pass
            time.sleep(0.5)
        print('bridge status', L['cameras'][0])
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch())
            pg = await (await b.new_context(viewport={'width': 390, 'height': 844})).new_page()
            errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(HTML); await pg.wait_for_timeout(600)
            await pg.evaluate("([z, u]) => { S.zones = z; S.cfg.test = true; S.cfg.testSec = 10; S.cfg.bridgeUrl = u; saveZones(); saveCfg(); }", [[G['ZALL']], 'http://127.0.0.1:%d' % PORT])
            await pg.evaluate("window.loadMP = async () => {}; window.loadPose = async () => {};"); await pg.evaluate(G['MOCK_HAND'])
            await pg.evaluate("startBridge('t')")
            for k in range(17):
                await pg.wait_for_timeout(2000)
                if os.environ.get("DBGEV"): print(k*2, await pg.evaluate("[S.camState, JSON.stringify(ENG.hb), JSON.stringify(DET.health(DET.frameFromCanvas(frameCv)))]"))
            ev = await pg.evaluate("S.events.map(e => [e.kind, e.status, !!e.clip])"); print(await pg.evaluate("JSON.stringify(S.events.map(e => [e.kind, e.note, +(e.t_start - S.t0 || 0).toFixed(1)]))")); print(await pg.evaluate("[$('#vid').videoWidth, $('#vid').videoHeight, S.camState]"))
            src_ok = await pg.evaluate("!!S.bridgeStop && S.src === 'camera' && $('#vid').videoWidth > 0")
            await b.close()
        ok = src_ok and any(k == 'removal' and s == 'incident' for k, s, _ in ev) and not errs
        print(('PASS' if ok else 'FAIL'), 'bridge e2e', ev, 'video', src_ok, errs)
    finally:
        br.terminate(); os.unlink(cf.name)
    sys.exit(0 if ok else 1)

asyncio.run(main())
