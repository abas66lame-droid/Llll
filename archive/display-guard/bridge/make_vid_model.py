#!/usr/bin/env python3
# يبني ملف «العين» mirsad_video.onnx من مصدره العام حتى يُدمج داخل Mirsad.exe (المستخدم لا ينسخ ملفاً ثانياً).
# المصدر: microsoft/xclip-base-patch32 (رخصة MIT) بنسخة مثبّتة وبصمة sha256؛ نأخذ مشفّر الفيديو فقط، نصدّره ONNX ثم نضغطه int8.
# لا يوجد أي بيانات محل هنا. بعد البناء يُفحص الملف على مدخل ثابت مقابل vid_ref.json: إذا اختلف الناتج عن النسخة التي
# تدرّب عليها الرأس (vid_head.json) يفشل البناء بدل أن يخرج برنامج بدقة مختلفة.
# الاستخدام: python make_vid_model.py <out.onnx> [--src <مجلد فيه config.json و model.safetensors>] [--ref]
# يحتاج (وقت البناء فقط، لا تدخل البرنامج): torch transformers onnx onnxruntime numpy
import hashlib, json, os, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO, REV = 'microsoft/xclip-base-patch32', 'a2e27a78a2b5d802e894b8a1ef14f3a8ce490963'
SHA = {'model.safetensors': 'abf286e8cdd0612761c3e42d3a55eca998382dfa67a04a0f3fdcdfa4f150cdbb',
       'config.json': '13bb919d1ef16f3b80b03cdf5c575d688dfafd21d12566849cc557b00e058ce3'}

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def fetch(d):
    os.makedirs(d, exist_ok=True)
    for n, want in SHA.items():
        p = os.path.join(d, n)
        if not (os.path.exists(p) and sha(p) == want):
            url = 'https://huggingface.co/%s/resolve/%s/%s' % (REPO, REV, n)
            print('download', url, flush=True)
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'mirsad-build'}), timeout=120) as r, open(p, 'wb') as f:
                for b in iter(lambda: r.read(1 << 20), b''): f.write(b)
        if sha(p) != want: raise SystemExit('checksum mismatch: ' + n)
    return d

def probe():
    # مدخل ثابت بالمعادلة (تدرّج + مربع يتحرك) بنفس تجهيز الجسر: 8 لقطات RGB 224×224
    import numpy as np
    y, x = np.mgrid[0:224, 0:224]
    fr = []
    for t in range(8):
        im = np.stack([(x + 9 * t) % 256, (y * 2 + 5 * t) % 256, (x + y) // 2 % 256], -1).astype(np.uint8)
        im[60 + 8 * t:110 + 8 * t, 40 + 14 * t:90 + 14 * t] = (200, 40 + 20 * t, 30)
        fr.append(im)
    v = np.stack(fr).astype(np.float32) / 255.0
    return ((v - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)).transpose(0, 3, 1, 2)[None]

def feat(path):
    import onnxruntime as ort
    return ort.InferenceSession(path, providers=['CPUExecutionProvider']).run(None, {'pixel_values': probe()})[0][0]

def prob(f):
    import numpy as np
    h = json.load(open(os.path.join(HERE, 'vid_head.json'), encoding='utf-8'))
    z = float(np.dot((f - np.array(h['mean'], np.float32)) / np.array(h['scale'], np.float32), np.array(h['coef'], np.float32)) + h['b'])
    return 1.0 / (1.0 + float(np.exp(-z)))

def build(src, out):
    import torch
    from transformers import XCLIPModel
    from onnxruntime.quantization import quantize_dynamic, QuantType
    m = XCLIPModel.from_pretrained(src).eval()
    class V(torch.nn.Module):
        def __init__(s, m): super().__init__(); s.m = m
        def forward(s, pixel_values):
            v = s.m.get_video_features(pixel_values=pixel_values)
            return v.pooler_output if hasattr(v, 'pooler_output') else v
    tmp = out + '.fp32'
    torch.onnx.export(V(m), (torch.zeros(1, 8, 3, 224, 224),), tmp, input_names=['pixel_values'], output_names=['feat'], opset_version=17, dynamo=False)
    quantize_dynamic(tmp, out, weight_type=QuantType.QUInt8)
    for p in (tmp, tmp + '.data'):
        if os.path.exists(p): os.remove(p)

def main():
    import numpy as np
    a = sys.argv[1:]
    out = os.path.abspath(a[0]) if a and not a[0].startswith('--') else os.path.join(HERE, 'mirsad_video.onnx')
    refp = os.path.join(HERE, 'vid_ref.json')
    if '--ref' in a:   # يكتب المرجع من ملف موجود (النسخة التي تدرّب عليها الرأس)
        f = feat(out)
        json.dump({'sha256': sha(out), 'p': round(prob(f), 5), 'f': [round(float(v), 5) for v in f]}, open(refp, 'w'))
        return print('ref written', sha(out)[:12], 'p=%.4f' % prob(f))
    src = a[a.index('--src') + 1] if '--src' in a else fetch(os.path.join(tempfile.gettempdir(), 'mirsad_xclip'))
    build(src, out)
    ref = json.load(open(refp)); f = feat(out); r = np.array(ref['f'], np.float32)
    cos = float(np.dot(f, r) / (np.linalg.norm(f) * np.linalg.norm(r))); dp = abs(prob(f) - ref['p'])
    print('built %s  %.0f MB  sha256 %s  (%s the reference file)' % (out, os.path.getsize(out) / 1e6, sha(out)[:12], 'identical to' if sha(out) == ref['sha256'] else 'differs from'))
    print('check: cosine %.6f  |dp| %.5f' % (cos, dp))
    if cos < 0.9995 or dp > 0.01: raise SystemExit('built model does not match the one the head was trained on')

if __name__ == '__main__': main()
