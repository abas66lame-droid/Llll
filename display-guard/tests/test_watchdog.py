#!/usr/bin/env python3
# الحارس بالجسر: جدار الكاميرات (هو اللي يشغّل كل الكاميرات) بطّل يرسل نبضة ← الجسر يفتحه من جديد؛ إيقاف باليد (زر ⏻) ← ما يرجّعه؛
# وبعد إعادة تشغيل الحاسبة (الجسر من جديد) ← يفتح الجدار فقط (ما يفتح تبويبات كاميرات مثل قبل).   python3 tests/test_watchdog.py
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
opened = lambda k='/cameras': open(log).read().count(k) if os.path.exists(log) else 0
res = {}; br = start(); wait_up()
try:
    res['hb'] = get('/hb?cam=t&st=green')['ok'] and get('/cameras.json')['cameras'][0]['hb'] is not None and not os.path.exists(os.path.join(d, 'tabs.json'))
    res['unknown'] = not get('/hb?cam=zz')['ok']
    for _ in range(6): get('/hb?wall=1'); time.sleep(1)          # الجدار ينبض: الحارس ما يفتح شي
    res['quiet'] = opened() == 0
    time.sleep(7); res['reopened'] = opened() >= 1                # الجدار سكت (انسد أو علّگ): ينفتح من جديد
    get('/hb?wall=1'); get('/hb?wall=stop', post=True); n = opened(); time.sleep(7); res['stopped'] = opened() == n   # ⏻ باليد: يبقى موقّف
    get('/hb?wall=1'); time.sleep(7); res['resumed'] = opened() > n   # رجع انفتح الجدار ثم سكت: الحراسة ترجع
    json.dump(['t'], open(os.path.join(d, 'tabs.json'), 'w'))      # ملف تبويبات من إصدار قديم: ما ينقرا
    br.terminate(); br.wait(); n = opened('/pick?auto=1'); c = opened('#cam-')
    # بدء البرنامج يفتح شاشة اختيار الكاميرات (تكمل وحدها بآخر اختيار بعد 15 ث)، مو تبويبات كاميرات
    br = start('--open'); wait_up(); time.sleep(3); res['reboot'] = opened('/pick?auto=1') > n and opened('#cam-') == c
finally:
    br.terminate()
ok = all(res.values()); print('PASS' if ok else 'FAIL', 'bridge watchdog', res); sys.exit(0 if ok else 1)
