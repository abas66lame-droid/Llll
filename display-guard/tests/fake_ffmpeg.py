#!/usr/bin/env python3
# بديل ffmpeg للاختبار (tests/test_bridge_stall.py): بث JPEG سليم على stdout، مع أحد عيبين ميدانيين حسب FAKE_MODE:
#   flood: يكتب أخطاء فكّ ترميز كثيرة على stderr (كما يفعل ffmpeg الحقيقي مع بث RTSP متقطع على مدى أيام)
#   stall: يرسل 10 صور ثم يسكت وهو حيّ (بث متجمّد)
import os, sys, time
mode = os.environ.get('FAKE_MODE', 'flood'); n = 0
jpg = b'\xff\xd8' + b'\x11' * 70000 + b'\xff\xd9'
while True:
    sys.stdout.buffer.write(jpg); sys.stdout.buffer.flush(); n += 1
    if mode == 'flood':
        for k in range(20):
            sys.stderr.write('[h264 @ 0x55d0c0ffee00] error while decoding MB %d %d, bytestream %d\n' % (n % 80, k, -n % 9)); sys.stderr.flush()
    if mode == 'stall' and n >= 10: time.sleep(3600)
    time.sleep(1 / 6)
