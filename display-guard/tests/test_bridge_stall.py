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

# جودة الصورة (شكوى ميدانية 2026-12: «مو مثل قسم المتابعة»): الافتراضي البث الرئيسي؛ وإذا ما لحّگت الحاسبة أو ما انفتح يرجع للخفيف وحده
mb.STALL = 30; NV = {'nvrs': {'n': {'host': '127.0.0.1', 'user': 'u', 'password': 'p'}}}; CAMJ = lambda i: {'id': i, 'channel': 1, 'nvr': 'n'}
os.environ['FAKE_MODE'] = 'fast'
c = mb.Cam(NV, CAMJ('hi')); cmd = c.cmd(); time.sleep(34); st = c.status(); c.stop()
check('high quality is the default: main stream, 12 fps, up to 1920, and it stays high when the PC keeps up',
      st['quality'] == 'high' and not st['fell'] and st['ok'] and 'Channels/101' in c.src and st['fps'] == 12 and st['width'] == 1920 and 'nobuffer' not in cmd and '-hwaccel' in cmd and any("min(1920,iw)" in a for a in cmd),
      {'quality': st['quality'], 'fell': st['fell'], 'fps': st['fps'], 'width': st['width']})
os.environ['FAKE_MODE'] = 'slow'
c = mb.Cam(NV, CAMJ('slow')); time.sleep(40); st = c.status(); n1 = c.n; time.sleep(4); n2 = c.n; cmd = c.cmd(); c.stop()
check('PC cannot keep up with the main stream: this camera falls back to light by itself and frames keep flowing',
      st['quality'] == 'light' and st['fell'] and 'Channels/102' in c.src and st['fps'] == 6 and n2 > n1 + 10 and '-hwaccel' not in cmd and '-progress' not in cmd, {'quality': st['quality'], 'fell': st['fell'], 'n': [n1, n2]})
os.environ['FAKE_MODE'] = 'nomain'
c = mb.Cam(NV, CAMJ('nomain')); time.sleep(20); st = c.status(); c.stop()
check('main stream does not open: falls back to light after two tries', st['quality'] == 'light' and st['fell'] and st['ok'], {'quality': st['quality'], 'fell': st['fell'], 'ok': st['ok']})
c = mb.Cam(dict(NV, quality='light'), CAMJ('lite')); st = c.status(); cmd = c.cmd(); c.stop()
check('light quality on request: sub stream as before', st['quality'] == 'light' and 'Channels/102' in c.src and st['fps'] == 6 and st['width'] == 1280 and 'fps=6,scale=1280:-2' in cmd, {'src_ok': 'Channels/102' in c.src})
c = mb.Cam(NV, {'id': 'f', 'file': 'x.mp4'}); st = c.status(); c.stop()
check('test video files are never switched to high', st['quality'] == 'light' and st['fps'] == 6, st['quality'])
print('%s' % ('ALL PASS' if ok else 'FAILED')); sys.exit(0 if ok else 1)
