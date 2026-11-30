#!/usr/bin/env python3
# الحارس بالجسر: تبويب كاميرا بطّل يرسل نبضة ← الجسر يفتحه من جديد؛ إيقاف بإيدك ← ما يرجّعه؛
# وبعد إعادة تشغيل الحاسبة (الجسر من جديد) ← يفتح الكاميرات اللي كانت مفتوحة.   python3 tests/test_watchdog.py
import json, os, subprocess, sys, tempfile, time, shutil, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8841
d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); log = os.path.join(d, 'opened.log')
json.dump({'port': PORT, 'cameras': [{'id': 't', 'name': 'اختبار', 'file': os.path.join(HERE, 'out', 'carrytake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
fake = os.path.join(d, 'browser.py'); open(fake, 'w').write('import sys\nopen(%r, "a").write(sys.argv[1] + "\\n")\n' % log)
env = dict(os.environ, MIRSAD_WD_GRACE='4', MIRSAD_WD_TICK='1', MIRSAD_WD_START='0', BROWSER='%s %s %%s' % (sys.executable, fake))
def start(*extra): return subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json'), *extra], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def get(u, post=False):
    r = urllib.request.Request('http://127.0.0.1:%d%s' % (PORT, u), data=b'' if post else None, headers={'Origin': 'http://127.0.0.1:%d' % PORT})
    return json.load(urllib.request.urlopen(r, timeout=3))
def wait_up():
    for _ in range(40):
        try: get('/cameras.json'); return
        except Exception: time.sleep(0.25)
opened = lambda: open(log).read().count('#cam-t') if os.path.exists(log) else 0
res = {}; br = start(); wait_up()
try:
    res['hb'] = get('/hb?cam=t')['ok'] and json.load(open(os.path.join(d, 'tabs.json'))) == ['t']
    res['unknown'] = not get('/hb?cam=zz')['ok']
    time.sleep(7); res['reopened'] = opened() >= 1
    get('/hb?cam=t', post=True); n = opened(); time.sleep(7); res['stopped'] = opened() == n and json.load(open(os.path.join(d, 'tabs.json'))) == []
    get('/hb?cam=t'); br.terminate(); br.wait(); n = opened()
    br = start('--open'); wait_up(); time.sleep(3); res['reboot'] = opened() > n
finally:
    br.terminate()
ok = all(res.values()); print('PASS' if ok else 'FAIL', 'bridge watchdog', res); sys.exit(0 if ok else 1)
