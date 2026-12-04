#!/usr/bin/env python3
# بديل ffmpeg للاختبار (tests/test_bridge_stall.py): بث JPEG سليم على stdout، مع أحد عيبين ميدانيين حسب FAKE_MODE:
#   flood: يكتب أخطاء فكّ ترميز كثيرة على stderr (كما يفعل ffmpeg الحقيقي مع بث RTSP متقطع على مدى أيام)
#   stall: يرسل 10 صور ثم يسكت وهو حيّ (بث متجمّد)
import os, sys, time
#   slow / fast / nomain (جودة الصورة): على البث الرئيسي (‎…/101) يكتب سطور التقدّم out_time_us كل ثانيتين — slow: الفيديو يمشي بنصف سرعة
#   الساعة (الحاسبة ما تلحّگ)، fast: بسرعتها، nomain: يفشل فوراً بلا صور. على البث الخفيف (‎…/102) يشتغل طبيعي دائماً
mode = os.environ.get('FAKE_MODE', 'flood'); n = 0
main = any('Channels/101' in a for a in sys.argv); t0 = time.time(); tp = t0
if mode == 'nomain' and main: sys.stderr.write('[rtsp @ 0x1] method DESCRIBE failed: 404 Not Found\n'); sys.exit(1)
jpg = b'\xff\xd8' + b'\x11' * 70000 + b'\xff\xd9'
while True:
    sys.stdout.buffer.write(jpg); sys.stdout.buffer.flush(); n += 1
    if mode == 'flood':
        for k in range(20):
            sys.stderr.write('[h264 @ 0x55d0c0ffee00] error while decoding MB %d %d, bytestream %d\n' % (n % 80, k, -n % 9)); sys.stderr.flush()
    if mode == 'stall' and n >= 10: time.sleep(3600)
    if main and mode in ('slow', 'fast') and time.time() - tp >= 2:
        tp = time.time(); sys.stderr.write('frame=%d\nfps=6.0\nout_time_us=%d\nspeed=1.0x\nprogress=continue\n' % (n, (tp - t0) * (0.5e6 if mode == 'slow' else 1e6))); sys.stderr.flush()
    time.sleep(1 / 6)
