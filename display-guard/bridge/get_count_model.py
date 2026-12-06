# -*- coding: utf-8 -*-
"""
ينزّل نموذج الكراتين (count_model.onnx) لعدّاد مِرصاد: D-FINE صغير (Apache-2.0) مدرَّب على Objects365، الصنف 21 «Storage box».
النسخة والبصمة مثبّتتان في count_ref.json: ملف لا يطابق يُرفض. Mirsad.exe يبنيه معه تلقائياً (.github/workflows/mirsad-exe.yml).
  python3 bridge/get_count_model.py [الوجهة = bridge/count_model.onnx]
"""
import hashlib, json, os, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); REF = json.load(open(os.path.join(HERE, 'count_ref.json'), encoding='utf-8'))


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def main(dst):
    if os.path.exists(dst) and sha(dst) == REF['sha256']: print('count model ok', dst); return 0
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(REF['url'], headers={'User-Agent': 'mirsad-build'}), timeout=180) as r, open(dst + '.part', 'wb') as f:
                for b in iter(lambda: r.read(1 << 20), b''): f.write(b)
            if sha(dst + '.part') != REF['sha256']: raise ValueError('بصمة النموذج ما تطابق count_ref.json')
            os.replace(dst + '.part', dst); print('count model ok', dst); return 0
        except Exception as e:
            print('retry %d: %s' % (k + 1, e), flush=True); time.sleep(5 * (k + 1))
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'count_model.onnx')))
