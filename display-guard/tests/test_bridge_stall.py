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

# جودة وحدة فقط (طلب المستخدم 2026-12: «الخيار الخفيف ينلغى، أريد بس الدقة العالية»): دائماً البث الرئيسي، بلا رجوع للخفيف مهما صار
mb.STALL = 30; NV = {'nvrs': {'n': {'host': '127.0.0.1', 'user': 'u', 'password': 'p'}}}; CAMJ = lambda i: {'id': i, 'channel': 1, 'nvr': 'n'}
os.environ['FAKE_MODE'] = 'fast'
c = mb.Cam(NV, CAMJ('hi')); cmd = c.cmd(); time.sleep(34); st = c.status(); c.stop()
check('always the main stream; one or two cameras get 1920 wide and every camera frame, hardware decoding when available',
      st['quality'] == 'high' and not st['slow'] and st['ok'] and 'Channels/101' in c.src and st['fps'] == 0 and st['width'] == 1920 and 'nobuffer' not in cmd and '-hwaccel' in cmd and any(a == "scale='min(1920,iw)':-2" for a in cmd) and 'passthrough' in cmd,
      {'slow': st['slow'], 'fps': st['fps'], 'width': st['width']})
MANY = lambda n: dict(NV, cameras=[CAMJ('m%d' % i) for i in range(n)], wall=['m%d' % i for i in range(n)])   # الحصة تتبع عدد الكاميرات المختارة للجدار
c4 = mb.Cam(MANY(4), CAMJ('m0')); c9 = mb.Cam(MANY(9), CAMJ('m0')); s4, s9, k9 = c4.status(), c9.status(), c9.cmd(); c4.stop(); c9.stop()
check('share per camera follows the number of cameras: 3-4 = 1920 at 20 fps, more = 1280 at 15 fps (still the main stream)',
      (s4['fps'], s4['width']) == (20, 1920) and (s9['fps'], s9['width']) == (15, 1280) and 'Channels/101' in c9.src and any("fps=15,scale='min(1280,iw)':-2" == a for a in k9), {'four': [s4['fps'], s4['width']], 'nine': [s9['fps'], s9['width']]})
# (طلب المستخدم: «أريد أتحكم بالعدد والكاميرات اللي أختارهن قبل الجدار») المختارة فقط تشتغل وتاخذ حصة عددها؛ وإعداد قديم بكاميرات هواي وبلا اختيار = ولا وحدة لحد ما يختار
mb.load_cams(dict(MANY(9), wall=['m3', 'm1'])); ids = list(mb.CAMS); p = mb.CAMS['m1'].status(); mb.load_cams({'cameras': []})
nowall = lambda n: mb.wall_ids(dict(NV, cameras=[CAMJ('m%d' % i) for i in range(n)]))
check('only the cameras picked for the wall run, with the share of their count (2 of 9 = 1920 wide, every frame); many cameras and no choice yet = none run',
      ids == ['m1', 'm3'] and (p['fps'], p['width']) == (0, 1920) and nowall(9) == [] and len(nowall(3)) == 3 and not mb.CAMS, {'ids': ids, 'share': [p['fps'], p['width']], 'nowall9': nowall(9)})
os.environ['FAKE_MODE'] = 'slow'
c = mb.Cam(NV, CAMJ('slow')); time.sleep(40); st = c.status(); n1 = c.n; time.sleep(4); n2 = c.n; r = c.restarts; c.stop()
check('PC cannot keep up: a warning only, the camera stays on the main stream and is not restarted',
      st['slow'] and st['quality'] == 'high' and 'Channels/101' in c.src and n2 > n1 + 10 and r == 0, {'slow': st['slow'], 'n': [n1, n2], 'restarts': r})
os.environ['FAKE_MODE'] = 'nomain'
c = mb.Cam(NV, CAMJ('nomain')); time.sleep(14); st = c.status(); r = c.restarts; src = c.src; c.stop()
check('main stream does not open: keeps retrying the main stream, never the sub stream', 'Channels/101' in src and r >= 2 and not st['ok'] and st['error'], {'restarts': r, 'ok': st['ok']})
os.environ['FAKE_MODE'] = 'fast'
c = mb.Cam(dict(NV, quality='light', fps=6, width=640, stream=2), dict(CAMJ('old'), stream=2, quality='light', fps=6)); st = c.status(); cmd = c.cmd(); c.stop()
check('settings left over from older versions (light, sub stream, 6 fps) are ignored', 'Channels/101' in c.src and st['fps'] == 0 and st['width'] == 1920 and st['quality'] == 'high', {'fps': st['fps']})
c = mb.Cam(NV, CAMJ('zoom')); fc = c.cmd(full=True); c.full.open(); time.sleep(3); run1, n = c.full.running(), c.full.n; c.full.close(); time.sleep(11); run2 = c.full.running(); c.stop()
check('zoomed camera: full camera size (no scaling, every frame) only while someone is watching it',
      'Channels/101' in ' '.join(fc) and '-vf' not in fc and 'passthrough' in fc and run1 and n >= 8 and not run2, {'running': run1, 'frames': n, 'after_close': run2})
c = mb.Cam(NV, {'id': 'f', 'file': 'x.mp4'}); st = c.status(); cmd = c.cmd(); c.stop()
check('test video files keep their own speed', st['fps'] == 6 and 'fps=6,scale=1280:-2' in cmd and '-hwaccel' not in cmd, st['fps'])
print('%s' % ('ALL PASS' if ok else 'FAILED')); sys.exit(0 if ok else 1)
