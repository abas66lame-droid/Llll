# -*- coding: utf-8 -*-
"""
ينزّل «ذكاء الصفحة» (مكتبة MediaPipe ونماذجها) مرة واحدة إلى مجلد mp/ حتى يشتغل مِرصاد بلا إنترنت (كيبل للسويتش فقط).
(طلب المستخدم 2026-12: «خليه يتحمل مع البرنامج بحيث أقدر أشغله بدون إنترنت».)
كل ملف نسخته مثبّتة وبصمته (sha256) مسجّلة في ai_ref.json: ملف لا يطابق بصمته يُرفض. المجلد لا يُرفع للمستودع (60MB تقريباً).
  python3 bridge/get_ai.py [مجلد الوجهة = bridge/mp]        ← Mirsad.exe يبنيه معه تلقائياً (.github/workflows/mirsad-exe.yml)
  python3 bridge/get_ai.py --pin                             ← يعيد كتابة ai_ref.json من الملفات المنزَّلة (عند تغيير نسخة فقط)
"""
import hashlib, json, os, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); REF = os.path.join(HERE, 'ai_ref.json')
MPV = '0.10.14'   # نفس MPV في src/page.html
CDN, MODELS = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@%s/' % MPV, 'https://storage.googleapis.com/mediapipe-models/'
FILES = {  # المسار داخل mp/ ← المصدر
    'vision_bundle.mjs': CDN + 'vision_bundle.mjs',
    **{'wasm/' + f: CDN + 'wasm/' + f for f in ('vision_wasm_internal.js', 'vision_wasm_internal.wasm', 'vision_wasm_nosimd_internal.js', 'vision_wasm_nosimd_internal.wasm')},
    **{'models/' + m: MODELS + m for m in (
        'object_detector/efficientdet_lite0/float16/1/efficientdet_lite0.tflite',
        'object_detector/efficientdet_lite2/float16/1/efficientdet_lite2.tflite',
        'gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task',
        'image_embedder/mobilenet_v3_small/float32/1/mobilenet_v3_small.tflite',
        'pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task')},
}


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def fetch(url, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'mirsad-build'}), timeout=120) as r, open(dst + '.part', 'wb') as f:
                for b in iter(lambda: r.read(1 << 20), b''): f.write(b)
            os.replace(dst + '.part', dst); return
        except Exception as e:
            print('  retry %d: %s' % (k + 1, e), flush=True); time.sleep(3 * (k + 1))
    raise SystemExit('download failed: ' + url)


def main():
    pin = '--pin' in sys.argv; args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out = os.path.abspath(args[0]) if args else os.path.join(HERE, 'mp')
    ref = {} if pin or not os.path.exists(REF) else json.load(open(REF, encoding='utf-8'))['files']
    if not pin and set(ref) != set(FILES): raise SystemExit('ai_ref.json does not list the same files as get_ai.py')
    total = 0
    for rel, url in FILES.items():
        dst = os.path.join(out, *rel.split('/'))
        if not (os.path.exists(dst) and (pin or sha(dst) == ref[rel]['sha256'])): fetch(url, dst)
        h, n = sha(dst), os.path.getsize(dst); total += n
        if pin: ref[rel] = {'sha256': h, 'bytes': n}
        elif h != ref[rel]['sha256']:
            os.remove(dst); raise SystemExit('checksum mismatch, refused: ' + rel)
        print('ok %9d  %s' % (n, rel), flush=True)
    if pin: json.dump({'mediapipe': MPV, 'files': ref}, open(REF, 'w', encoding='utf-8'), indent=1)
    print('%d files, %.1f MB -> %s' % (len(FILES), total / 1e6, out))


if __name__ == '__main__':
    main()
