# -*- coding: utf-8 -*-
"""
الجسر لا يتجمّد أبداً بسبب ffmpeg (بدون كاميرات حقيقية، ببديل tests/fake_ffmpeg.py):
  1) ffmpeg يكتب أخطاء كثيرة على stderr (بث RTSP متقطع): الصور تبقى تتدفق. (قبل الإصلاح: يمتلئ أنبوب الأخطاء 64KB فيتجمّد البث للأبد)
  2) ffmpeg حيّ لكنه توقف عن إرسال الصور: الجسر يقتله ويعيد تشغيله وحده.
  python3 tests/test_bridge_stall.py
"""
import importlib.util, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('mb', os.path.join(HERE, '..', 'bridge', 'mirsad_bridge.py')); mb = importlib.util.module_from_spec(spec); spec.loader.exec_module(mb)
mb.FFMPEG = os.path.join(HERE, 'fake_ffmpeg.py')
ok = True
def check(name, cond, info):
    global ok; ok = ok and bool(cond); print(('PASS' if cond else 'FAIL'), name, info, flush=True)

os.environ['FAKE_MODE'] = 'flood'
c = mb.Cam({}, {'id': 'flood', 'rtsp': 'rtsp://u:p@127.0.0.1:1/Streaming/Channels/102'})
time.sleep(8); n1 = c.n; time.sleep(8); n2 = c.n; st = c.status(); c.stop()
check('stderr flood: frames keep flowing', n1 > 20 and n2 > n1 + 20 and st['ok'] and c.restarts == 0, {'at8s': n1, 'at16s': n2, 'ok': st['ok'], 'restarts': c.restarts})

os.environ['FAKE_MODE'] = 'stall'; mb.STALL = 4
c = mb.Cam({}, {'id': 'stall', 'rtsp': 'rtsp://u:p@127.0.0.1:1/Streaming/Channels/102'})
time.sleep(3); n1 = c.n; time.sleep(16); n2 = c.n; r = c.restarts; c.stop()
check('stalled stream: ffmpeg restarted and frames resume', 8 <= n1 <= 10 and r >= 1 and n2 >= n1 + 8, {'first': n1, 'after': n2, 'restarts': r})
print('%s' % ('ALL PASS' if ok else 'FAILED')); sys.exit(0 if ok else 1)
