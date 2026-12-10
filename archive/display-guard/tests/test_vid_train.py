#!/usr/bin/env python3
# تدريب نموذج الفيديو على كاميرات الشركة (طلب المستخدم: «ندربه ببرنامجنا على الكاميرات والأماكن اللي أبثها»). بلا ملف النموذج الكبير وبلا متصفح:
#   1) بصمات زيارات + حالات مصحَّحة (✓ أخذ / ✗ غلط / بلا حالة) ← الرأس يتدرب، يصير أدق على أمثلة ما شافها، ينحفظ يمّ البرنامج والقديم نسخة
#   2) أوسام عشوائية (ماكو شي ينتعلم) ← البوابة ترفض والرأس ما يتغيّر     3) أمثلة قليلة ← «يحتاج أكثر» بلا تغيير
#   4) الربط بالوقت والكاميرا: حالة بكاميرا ثانية ما تنحسب، وحالة ما انحكمت ما تنحسب عادي
#   python3 tests/test_vid_train.py
import base64, importlib.util, json, os, shutil, sys, tempfile, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); BR = os.path.join(HERE, '..', 'bridge'); ok = True
def check(name, cond, info=''):
    global ok; ok = ok and bool(cond); print(('PASS' if cond else 'FAIL'), name, info, flush=True)
spec = importlib.util.spec_from_file_location('mb', os.path.join(BR, 'mirsad_bridge.py')); mb = importlib.util.module_from_spec(spec); sys.argv = ['x']; spec.loader.exec_module(mb)
H = json.load(open(os.path.join(BR, 'vid_head.json'), encoding='utf-8')); MEAN, SCALE, COEF = (np.array(H[k], np.float32) for k in ('mean', 'scale', 'coef'))
def world(npos, nneg, nweak, signal=True, seed=1):
    """مجلد برنامج مؤقت: بصمات بـvid/*.jsonl وحالات بمجلد اليوم. «الأخذ» بهذا المحل يبيّن باتجاه غير اتجاه الرأس الحالي (محل جديد)."""
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(BR, 'vid_head.json'), d); rs = np.random.RandomState(seed)
    mb.HERE = d; mb.VT_PATH = os.path.join(d, 'vid_train.json'); mb.CASEF.clear(); mb.SCAN_T.clear(); mb.VID['head'] = dict(H)
    day = time.strftime('%Y-%m-%d'); os.makedirs(os.path.join(d, 'نسخة مرصاد', 'vid')); os.makedirs(os.path.join(d, 'نسخة مرصاد', day))
    u = rs.randn(512).astype(np.float32); u -= COEF * (u @ COEF) / (COEF @ COEF); u /= np.linalg.norm(u)   # عمودي على الرأس الحالي
    t0 = time.time() - 3600; n = 0
    with open(os.path.join(d, 'نسخة مرصاد', 'vid', day + '.jsonl'), 'w', encoding='utf-8') as fh:
        for kind, cnt in (('pos', npos), ('neg', nneg), ('weak', nweak), ('other_cam', 5), ('unjudged', 5)):
            for _ in range(cnt):
                n += 1; t = t0 + n * 120; lab = rs.rand() < 0.5 if not signal else kind == 'pos'
                f = MEAN + SCALE * (rs.randn(512).astype(np.float32) + (4.0 * u if lab else 0))
                fh.write(json.dumps({'id': 'a-%d' % n, 't': t, 'cam': 'a', 'p': 0.1, 'w': 30, 'f': base64.b64encode(f.astype(np.float16).tobytes()).decode()}) + '\n')
                c = {'pos': {'cam': 'a', 'kind': 'removal', 'truth': 'removal'}, 'neg': {'cam': 'a', 'kind': 'conceal', 'truth': 'false'}, 'other_cam': {'cam': 'b', 'kind': 'removal', 'truth': 'removal'}, 'unjudged': {'cam': 'a', 'kind': 'removal'}}.get(kind)
                if c: json.dump(dict(c, id='c%d' % n, status='resolved', t_start=t - 10), open(os.path.join(d, 'نسخة مرصاد', day, 'case_c%d.json' % n), 'w'))
    return d
# 1) إشارة حقيقية
d = world(40, 30, 150); X, y, wt, npos, nneg, nweak = mb.vt_data()
check('labels: ✓ = take, ✗ = normal, no case = likely normal; other camera and unjudged cases are not counted', (npos, nneg, nweak) == (40, 30, 155) and len(y) == 225 and int(y.sum()) == 40, (npos, nneg, nweak, len(y)))
st = mb.vid_train(); nh = json.load(open(os.path.join(d, 'vid_head.json'), encoding='utf-8'))
check('trains on the company cameras and becomes more accurate on unseen examples', st['took'] and st['new_auc'] >= 0.9 and st['old_auc'] < 0.7 and 'كاميرات الشركة' in nh['trained_on'], st)
check('new head is saved next to the program, the old one kept, and used at once', nh['coef'] != H['coef'] and json.load(open(os.path.join(d, 'vid_head.prev.json')))['coef'] == H['coef'] and mb.VID['head']['coef'] == nh['coef'] and 0.3 <= nh['th'] <= 0.9 and len(nh['mean']) == 512)
Z = (X - MEAN) / SCALE; a = mb.vt_auc(y, Z @ np.array(nh['coef'], np.float32) + nh['b'])
check('state file tells the wall what happened', mb.vt_state().get('took') is True and 'صار أدق' in mb.vt_state()['msg'], '%.3f' % a)
# 2) ضوضاء: البوابة ترفض
d = world(40, 30, 150, signal=False, seed=3); st = mb.vid_train()
check('random labels: the gate refuses and the head stays', not st['took'] and json.load(open(os.path.join(d, 'vid_head.json')))['coef'] == H['coef'] and not os.path.exists(os.path.join(d, 'vid_head.prev.json')) and 'بقى النموذج الحالي' in st['msg'], st)
# 3) قليل
d = world(5, 30, 50); st = mb.vid_train()
check('too few confirmed takes: asks for more, changes nothing', not st['took'] and 'يحتاج أمثلة أكثر' in st['msg'] and st['pos'] == 5 and json.load(open(os.path.join(d, 'vid_head.json')))['coef'] == H['coef'], st['msg'])
# 4) بلا أي بيانات ولا مجلد
mb.HERE = tempfile.mkdtemp(); mb.VT_PATH = os.path.join(mb.HERE, 'vid_train.json'); mb.CASEF.clear(); st = mb.vid_train()
check('no data at all: no crash', not st['took'] and st.get('msg'), st.get('msg'))
print('PASS' if ok else 'FAIL', 'on-site video training'); sys.exit(0 if ok else 1)
