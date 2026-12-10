# -*- coding: utf-8 -*-
"""العرض بلا إعادة ترميز (go2rtc، طلب المستخدم 2026-12-06؛ تجريبي ومطفي افتراضياً): بعد التشغيل من /g2r/set، العارض يشغّل البث الرئيسي
نفسه (1920، H.264) بـ MSE من خلال ممر الجسر؛ كلمة سر جهاز التسجيل ما تنكتب بملف ولا بسطر الأوامر؛ go2rtc ما يجاوب بدون كلمة سره؛
موقع غريب ما يفتح الممر؛ الاستراحة (hold) توقف البث وتخلّي آخر صورة وترجع بعدها؛ وإذا go2rtc وگف العارض يرجع للصور (MJPEG)
والجسر يعيد تشغيله. يحتاج ملف go2rtc مبني من مصدره (g2r/go2rtc_ref.json):
  MIRSAD_GO2RTC=/path/to/go2rtc CHROME=/usr/bin/google-chrome python3 tests/test_go2rtc.py"""
import json, os, sys, time, shutil, subprocess, tempfile, urllib.request, signal
HERE = os.path.dirname(os.path.abspath(__file__)); BR = os.path.join(HERE, '..', 'bridge')
G2 = os.environ.get('MIRSAD_GO2RTC')
if not G2 or not os.path.exists(G2): print('SKIP: MIRSAD_GO2RTC (go2rtc binary) not set'); sys.exit(0)
from playwright.sync_api import sync_playwright
FAIL = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  ' + str(info)), flush=True)
    if not ok: FAIL.append(name)
os.makedirs(os.path.join(HERE, 'out'), exist_ok=True); VID = os.path.join(HERE, 'out', 'g2r_main.mp4')
if not os.path.exists(VID):
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1920x1080:rate=25', '-t', '20', '-c:v', 'libx264', '-preset', 'veryfast', '-g', '50', '-pix_fmt', 'yuv420p', VID], check=True)
T = tempfile.mkdtemp()
for f in ('mirsad_bridge.py', 'mirsad_count.py', 'count.html'): shutil.copy(os.path.join(BR, f), T)
shutil.copytree(os.path.join(BR, 'g2r'), os.path.join(T, 'g2r'))
PORT, SECRET = 8793, 'SECRET' + 'x9q7'
json.dump({'listen': '127.0.0.1', 'port': PORT, 'g2r_port': 19841, 'nvr': {'host': '127.0.0.9', 'user': 'viewer', 'password': SECRET},
           'cameras': [{'id': 'door', 'name': 'باب', 'file': VID}, {'id': 'nvr1', 'name': 'NVR', 'channel': 1}], 'wall': ['door', 'nvr1']}, open(os.path.join(T, 'cameras.json'), 'w'))
env = dict(os.environ, MIRSAD_GO2RTC=G2, MIRSAD_WD_START='99999')
B = subprocess.Popen([sys.executable, os.path.join(T, 'mirsad_bridge.py'), os.path.join(T, 'cameras.json')], cwd=T, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
U = 'http://127.0.0.1:%d/' % PORT
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(u, hdr=None):
    try:
        with OP.open(urllib.request.Request(U + u, headers=hdr or {}), timeout=10) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
def post(u, j):
    with OP.open(urllib.request.Request(U + u, json.dumps(j).encode(), {'Content-Type': 'application/json'}), timeout=10) as r: return json.loads(r.read())
try:
    for _ in range(40):
        try: st, b = get('g2r/state.json'); break
        except Exception: time.sleep(0.5)
    check('off_by_default', not json.loads(b)['on'] and not json.loads(b)['ok'], b)
    post('g2r/set', {'on': True})
    ok = False
    for _ in range(60):
        try:
            if json.loads(get('g2r.json?id=door')[1])['ok']: ok = True; break
        except Exception: pass
        time.sleep(0.5)
    check('go2rtc_started', ok)
    conf = open(os.path.join(T, 'mirsad_go2rtc.yaml'), encoding='utf-8').read()
    args = subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True).stdout
    check('no_password_in_file_or_cmdline', SECRET not in conf and SECRET not in args and '${MIRSAD_SRC_1}' in conf)
    try: OP.open('http://127.0.0.1:19841/api/streams', timeout=5); open_api = True
    except urllib.error.HTTPError as e: open_api = e.code != 401
    except Exception: open_api = False
    check('go2rtc_needs_password', not open_api)
    name = json.loads(get('g2r.json?id=door')[1])['name']
    st, _ = get('g2r/ws?src=' + name, {'Origin': 'http://evil.example', 'Upgrade': 'websocket', 'Connection': 'Upgrade', 'Sec-WebSocket-Key': 'dGhlIHNhbXBsZSBub25jZQ==', 'Sec-WebSocket-Version': '13'})
    check('foreign_site_refused', st == 403, st)
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--autoplay-policy=no-user-gesture-required'])
        pg = br.new_page()
        pg.goto('http://k1234567890.localhost:%d/g2r.json?id=door' % PORT)
        pg.evaluate("""p=>{ document.body.innerHTML=''; const f=document.createElement('iframe'); f.id='v'; f.style.cssText='width:960px;height:540px';
            f.src='http://v1234567890.localhost:'+p+'/view?id=door'; document.body.appendChild(f); window.V=[]; addEventListener('message',e=>{ if(e.data&&e.data.mirsadView) V.push(e.data); }); }""", PORT)
        fr = None
        for _ in range(60):
            time.sleep(0.5); fr = pg.frame(url=lambda u: '/view?id=door' in u)
            if fr and fr.evaluate("()=>{ const e=document.querySelector('video-rtc'); return !!(e&&e.video&&e.video.videoWidth&&!document.getElementById('g').hidden) }"): break
        st = fr.evaluate("()=>{ const v=document.querySelector('video-rtc'); return v&&{w:v.video.videoWidth,h:v.video.videoHeight,t:v.video.currentTime,img:document.getElementById('a').getAttribute('src')||''} }")
        time.sleep(3); t2 = fr.evaluate("()=>{ const v=document.querySelector('video-rtc'); return v?v.video.currentTime:0 }")
        print('  video:', st, t2, flush=True)
        check('main_stream_plays_1920', st and st['w'] == 1920 and st['h'] == 1080 and t2 > st['t'] + 2 and not st['img'], st)
        time.sleep(2); V = pg.evaluate('V')
        check('view_reports_g2r', V and V[-1].get('mode') == 'g2r' and V[-1]['w'] == 1920, V[-1:] if V else V)
        time.sleep(6); d = [c for c in json.loads(get('cameras')[1])['cameras'] if c['id'] == 'door'][0]
        check('bridge_knows_live', d['view'] == 'g2r', d)
        pg.evaluate("()=>document.getElementById('v').contentWindow.postMessage({hold:true},'*')"); time.sleep(1.5)
        h = fr.evaluate("()=>({vid:!!document.querySelector('video-rtc'),canvas:!document.getElementById('c').hidden,w:document.getElementById('c').width})")
        check('hold_stops_and_keeps_frame', not h['vid'] and h['canvas'] and h['w'] == 1920, h)
        pg.evaluate("()=>document.getElementById('v').contentWindow.postMessage({hold:false},'*')")
        ok = False
        for _ in range(40):
            time.sleep(0.5)
            if fr.evaluate("()=>{ const e=document.querySelector('video-rtc'); return !!(e&&e.video&&e.video.readyState>=2&&!document.getElementById('g').hidden) }"): ok = True; break
        check('resume_after_hold', ok)
        for ln in subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True, text=True).stdout.splitlines():
            if 'mirsad_go2rtc.yaml' in ln and T in ln: os.kill(int(ln.split()[0]), signal.SIGKILL)
        ok = False
        for _ in range(40):
            time.sleep(0.5)
            if fr.evaluate("()=>!document.querySelector('video-rtc') && document.getElementById('a').naturalWidth>0"): ok = True; break
        check('fallback_to_mjpeg', ok)
        ok = False
        for _ in range(60):
            time.sleep(0.5)
            try:
                if json.loads(get('g2r.json?id=door')[1])['ok']: ok = True; break
            except Exception: pass
        check('go2rtc_restarted', ok)
        br.close()
    check('log_mentions', 'go2rtc' in open(os.path.join(T, 'mirsad_cams.log'), encoding='utf-8').read())
finally:
    B.terminate()
    try: B.wait(10)
    except Exception: B.kill()
    subprocess.run(['pkill', '-f', T])
print('ALL PASS' if not FAIL else 'FAILED: ' + ', '.join(FAIL))
sys.exit(1 if FAIL else 0)
