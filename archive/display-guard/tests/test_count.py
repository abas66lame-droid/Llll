# -*- coding: utf-8 -*-
"""عدّاد الكراتين (bridge/mirsad_count.py): منطق العدّ + الجسر الحقيقي على فيديو اختبار.
فيديو 50 ث (مستطيلات برتقالية = كراتين، الكاشف الوهمي MIRSAD_COUNT_FAKE=1 ثقته = الأزرق ÷ 100)، خط أفقي بالنص، «دخل» = نزول:
  A (ثقة 0.9) تنزل = دخل · B (0.9) تصعد = طلع · C (0.4) تنزل = «تنتظر جوابك» وسؤال · D (0.9) تنزل وتهتز گرب الخط وترجع = دخل + طلع (مو أكثر)
  E (0.9) واگفة على الرف = ولا عدّة · F (0.35) واگفة = سؤال (مو عدّة)
ويفحص: مقطع حول العدّة من نسخة البث بلا إعادة ترميز، الجواب يحسم العدّة، قتل عملية التحليل = ترجع وحدها والجدار ما يوگف،
التقرير اليومي ومقارنة السجلات ونسبة الغلط، والتعلّم (يعتمد بس الأدق على المجموعة الثابتة، ويرفض العشوائي، والرجوع لنسخة قديمة).
  python3 tests/test_count.py"""
import json, os, sys, time, shutil, subprocess, tempfile, urllib.request, random, signal
HERE = os.path.dirname(os.path.abspath(__file__)); BR = os.path.join(HERE, '..', 'bridge'); sys.path.insert(0, BR)
import numpy as np
import mirsad_count as mc

FAIL = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  ' + str(info)), flush=True)
    if not ok: FAIL.append(name)

# ---------------- منطق صافي ----------------
def run_track(path_fn, n=40, p=0.9, in_side=1):
    tr = mc.Tracker([0.1, 0.5, 0.9, 0.5], in_side); out = []
    for k in range(n):
        y = path_fn(k); dets = [] if y is None else [(0.4, y - 0.06, 0.5, y + 0.06, p)]
        out += [c[1] for c in tr.update(dets, k)[1]]
    return out
check('tracker_in', run_track(lambda k: 0.2 + 0.6 * k / 39) == ['in'])
check('tracker_out', run_track(lambda k: 0.8 - 0.6 * k / 39) == ['out'])
check('tracker_flip_side', run_track(lambda k: 0.2 + 0.6 * k / 39, in_side=-1) == ['out'])
check('tracker_jitter_once', run_track(lambda k: 0.2 + 0.015 * k if k < 20 else 0.5 + 0.01 * ((-1) ** k)) == [] and
      run_track(lambda k: 0.3 + 0.02 * k if k < 15 else 0.6 + 0.012 * ((-1) ** k)) == ['in'], run_track(lambda k: 0.3 + 0.02 * k if k < 15 else 0.6 + 0.012 * ((-1) ** k)))
check('tracker_return', run_track(lambda k: 0.2 + 0.03 * k if k < 20 else 0.8 - 0.03 * (k - 20)) == ['in', 'out'])
check('tracker_one_frame_flicker', run_track(lambda k: 0.2 + 0.005 * k if k != 12 else 0.6) == [])   # صورة وحدة غلط بالجهة الثانية ما تنحسب
check('tracker_leaves_after_crossing', run_track(lambda k: 0.2 + 0.1 * k if k <= 5 else None) == ['in'] and run_track(lambda k: 0.2 + 0.12 * k if k <= 4 else None) == ['in'])   # تعبر وتطلع من الصورة فوراً: تنحسب
check('tracker_gap', run_track(lambda k: None if 18 <= k <= 21 else 0.2 + 0.6 * k / 39) == ['in'])   # الكرتونة تختفي ورا إيد ثانيتين وترجع: نفس المسار
check('tracker_outside_segment', mc.Tracker([0.6, 0.5, 0.9, 0.5]).update([(0.1, 0.1, 0.2, 0.2, 0.9)], 0) is not None and
      run_track(lambda k: 0.2 + 0.6 * k / 39) == ['in'])
tr = mc.Tracker([0.6, 0.5, 0.9, 0.5]); ev = []
for k in range(40): ev += tr.update([(0.1, 0.14 + 0.6 * k / 39, 0.2, 0.26 + 0.6 * k / 39, 0.9)], k)[1]
check('tracker_beside_line_no_count', ev == [])
t = time.mktime((2026, 12, 7, 9, 0, 0, 0, 0, -1))
check('hours', mc.in_hours(t, '08:00-22:00') and not mc.in_hours(t, '10:00-22:00') and mc.in_hours(t, '22:00-10:00') and not mc.in_hours(t, '08:00-22:00', [time.localtime(t).tm_wday]))
qa = {'p': 0.38, 'box': [0, 0, .1, .1], 'cross': 'in'}; qb = {'p': 0.38, 'box': [.5, .5, .6, .6]}; qc = {'p': 0.27, 'box': [.5, .5, .6, .6]}
check('q_priority', mc.q_priority(qa, []) > mc.q_priority(qb, []) > mc.q_priority(qc, []) and mc.q_priority(qb, [[.5, .5, .6, .6]]) < mc.q_priority(qb, []))
r0 = mc.roi_crop([0.6, 0.5, 0.8, 0.55])
check('roi_zooms_short_line_same_aspect', abs((r0[2] - r0[0]) - (r0[3] - r0[1])) < 1e-9 and r0[2] - r0[0] < 0.95 and r0[0] <= 0.6 and r0[2] >= 0.8 and r0[1] <= 0.5 and r0[3] >= 0.55 and 0 <= r0[0] and r0[3] <= 1, r0)
check('roi_full_for_wide_line', mc.roi_crop([0.05, 0.72, 0.95, 0.72]) == (0.0, 0.0, 1.0, 1.0) and mc.roi_crop(None) == (0.0, 0.0, 1.0, 1.0))
mo = mc.Motion(); a0 = np.full((90, 160, 3), 80, np.uint8); a1 = a0.copy(); a1[30:60, 40:80] = 200
noise = np.clip(a0.astype(int) + np.random.randint(-6, 7, a0.shape), 0, 255).astype(np.uint8)
check('motion_gate', mo(a0, (0, 0, 1, 1), 0) and not mo(a0, (0, 0, 1, 1), 1) and not mo(noise, (0, 0, 1, 1), 2) and mo(a1, (0, 0, 1, 1), 3))
mo2 = mc.Motion(); mo2(a0, (0, 0, 1, 1), 0); mo2(a0, (0, 0, 1, 1), 0.1); mo2(a0, (0, 0, 1, 1), 0.2)   # 8 صور/ث: المرجع يبقى صورة عمرها ربع ثانية
check('motion_ref_quarter_second', mo2.pt == 0 and (mo2(a0, (0, 0, 1, 1), 0.3) or True) and mo2.pt == 0.3, mo2.pt)
# كرت الشاشة (DirectML بويندوز، ما موجود هنا): نقلّده. أسرع وجوابه نفسه = يشتغل عليه؛ أبطأ / يخرب / جوابه غلط / MIRSAD_GPU=0 = يبقى على المعالج
MP = os.path.join(BR, 'count_model.onnx')
if os.path.exists(MP):
    import onnxruntime as ort
    RealS, realp = ort.InferenceSession, ort.get_available_providers
    def fake_gpu(mode):
        class S2(RealS):
            def __init__(self, path, so=None, providers=None, **k):
                self.g = bool(providers and providers[0] == 'DmlExecutionProvider')
                if self.g and mode == 'boom': raise RuntimeError('no device')
                super().__init__(path, so, providers=['CPUExecutionProvider'])
            def run(self, out, feed):
                if not self.g: time.sleep(0.4 if mode == 'slow_cpu' else 0); return super().run(out, feed)
                if mode == 'slow': time.sleep(0.6)
                r = super().run(out, feed)
                return [r[0] + 5] + r[1:] if mode == 'wrong' else r
        ort.InferenceSession, ort.get_available_providers = S2, lambda: ['DmlExecutionProvider', 'CPUExecutionProvider']
    got = {}
    try:
        for mode in ('slow_cpu', 'slow', 'boom', 'wrong'):
            fake_gpu(mode); d = mc.Detector(MP, threads=2); got[mode] = (d.prov, d.why[:40])
        os.environ['MIRSAD_GPU'] = '0'; fake_gpu('slow_cpu'); d = mc.Detector(MP); got['off'] = (d.prov, d.why)
    finally: ort.InferenceSession, ort.get_available_providers = RealS, realp; os.environ.pop('MIRSAD_GPU', None)
    d = mc.Detector(MP); got['here'] = (d.prov, d.why)
    print('  gpu choice:', got, flush=True)
    check('gpu_choice', got['slow_cpu'][0] == 'gpu' and all(got[k][0] == 'cpu' and got[k][1] for k in ('slow', 'boom', 'wrong', 'off', 'here')), got)
img = (np.random.rand(37, 53, 3) * 255).astype(np.uint8)
check('bmp_roundtrip', np.array_equal(mc.bmp_decode(mc.bmp_encode(img)), img))

# ---------------- التعلّم (طبقة التصحيح) ----------------
d = tempfile.mkdtemp(); C = mc.Counter(d, 'ffmpeg', None, lambda *a: None, lambda m: None)
rnd = random.Random(3)
def fake_answers(n, rule):
    with open(C.p('answers.jsonl'), 'a', encoding='utf-8') as f:
        for i in range(n):
            p = rnd.uniform(0.25, 0.5); s = rnd.uniform(0.05, 0.3); y0 = rnd.uniform(0, 0.6); box = [0.3, y0, 0.3 + s, y0 + s]
            qid = 'q%d_%d' % (1000 + len(open(C.p('answers.jsonl')).readlines()) if os.path.exists(C.p('answers.jsonl')) else 1000, i)
            y = rule(p, box)
            f.write(json.dumps({'qid': qid, 'ans': 'yes' if y else 'no', 'p': p, 'box': box, 'test': mc.is_test(qid), 'day': '2026-12-06'}) + '\n')
check('train_waits_for_200', C.maybe_train() is None)
fake_answers(220, lambda p, b: (b[2] - b[0]) > 0.15)   # الكرتونة الحقيقية كبيرة: الثقة وحدها ما تكفي، الحجم يفرّق
r = C.maybe_train()
check('train_accepts_better', r and r['accepted'] and r['acc_new'] > r['acc_old'] and C.models()['current'] == 1, r)
fake_answers(220, lambda p, b: rnd.random() < 0.5)
r2 = C.maybe_train()
check('train_refuses_worse', r2 and not r2['accepted'] and C.models()['current'] == 1, r2)
check('rollback', C.rollback(0)['current'] == 0 and C.rollback(1)['current'] == 1)
check('versions_kept', [v['v'] for v in C.models()['versions']] == [1, 2])

# ---------------- الجسر الحقيقي ----------------
os.makedirs(os.path.join(HERE, 'out'), exist_ok=True); VID = os.path.join(HERE, 'out', 'count_door.mp4')
W, H, FPS, DUR = 640, 360, 10, 50
def frame(t):
    f = np.full((H, W, 3), (60, 62, 70), np.uint8); f[176:184, 64:576] = (200, 0, 200)   # الخط مرسوم بالفيديو للعين بس
    def box(cx, cy, blue, w=70, h=56):
        x0, y0 = int(cx * W - w / 2), int(cy * H - h / 2); f[max(0, y0):y0 + h, max(0, x0):x0 + w] = (235, 120, blue)
    box(0.85, 0.15, 90); box(0.15, 0.82, 35)   # E و F واگفات
    seg = lambda a, b, ya, yb: ya + (yb - ya) * (t - a) / (b - a) if a <= t <= b else None
    for a, b, ya, yb, bl, x in ((3, 8, 0.15, 0.85, 90, 0.35), (12, 17, 0.85, 0.15, 90, 0.5), (22, 27, 0.15, 0.85, 40, 0.65)):
        y = seg(a, b, ya, yb)
        if y is not None: box(x, y, bl)
    if 32 <= t <= 36: box(0.45, 0.15 + 0.6 * (t - 32) / 4, 90)
    elif 36 < t <= 39: box(0.45, 0.75 + 0.01 * ((-1) ** int(t * 10)), 90)
    elif 39 < t <= 43: box(0.45, 0.75 - 0.6 * (t - 39) / 4, 90)
    return f
if not os.path.exists(VID):
    p = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                          '-c:v', 'libx264', '-preset', 'veryfast', '-g', '20', '-pix_fmt', 'yuv420p', VID], stdin=subprocess.PIPE)
    for k in range(DUR * FPS): p.stdin.write(frame(k / FPS).tobytes())
    p.stdin.close(); p.wait()

T = tempfile.mkdtemp()
for f in ('mirsad_bridge.py', 'mirsad_count.py', 'count.html'): shutil.copy(os.path.join(BR, f), T)
PORT = 8791
json.dump({'listen': '127.0.0.1', 'port': PORT, 'cameras': [{'id': 'door', 'name': 'باب العارضة', 'file': VID, 'fps': 6, 'width': 640}], 'wall': ['door']}, open(os.path.join(T, 'cameras.json'), 'w'))
env = dict(os.environ, MIRSAD_COUNT_FAKE='1', MIRSAD_WD_START='99999', MIRSAD_CASES_TICK='1')
B = subprocess.Popen([sys.executable, os.path.join(T, 'mirsad_bridge.py'), os.path.join(T, 'cameras.json')], cwd=T, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
U = 'http://127.0.0.1:%d/' % PORT
def get(u):
    with urllib.request.urlopen(U + u, timeout=10) as r: b = r.read(); return json.loads(b) if r.headers.get('Content-Type', '').startswith('application/json') else b
def post(u, j):
    rq = urllib.request.Request(U + u, json.dumps(j).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(rq, timeout=10) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e: return json.loads(e.read() or b'{}') | {'code': e.code}
try:
    for _ in range(40):
        try: get('count/state.json'); break
        except Exception: time.sleep(0.5)
    check('page_served', 'عدّاد الكراتين'.encode() in get('count'))
    check('bad_line_refused', post('count/settings', {'line': [0.1, 0.1, 0.1, 0.11]}).get('code') == 400)
    s0 = get('count/state.json'); b0 = get('count/badge.json')
    check('not_configured_at_first', not s0['configured'] and not b0['on'] and s0['cams'][0]['id'] == 'door', (s0.get('configured'), b0))
    ui = None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:   # الصفحة: أول شي صور الكاميرات، ضغطة وحدة على الصورة تشغّل العدّاد بخط جاهز
            br = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None); pg = br.new_page(viewport={'width': 1000, 'height': 800})
            pg.goto(U + 'count'); pg.wait_for_selector('#pcams .cam', timeout=10000)
            first = pg.evaluate("()=>({pick:!document.getElementById('pick').hidden,main:!document.getElementById('main').hidden,tabs:!document.getElementById('tabs').hidden})")
            pg.click('#pcams .cam'); pg.wait_for_function("()=>!document.getElementById('main').hidden", timeout=10000)
            pg.wait_for_function("()=>/غيّر الكاميرا/.test(document.getElementById('ssub').textContent)", timeout=10000)
            ui = {'first': first, 'status': pg.inner_text('#ssub'), 'shelf': pg.evaluate("!document.getElementById('shelfv').hidden")}
            br.close()
    except ImportError: ui = 'skip'
    s1 = get('count/state.json')
    print('  one-tap:', ui, s1['settings']['line'], s1['settings']['in_side'], flush=True)
    # ضغطة وحدة = طريقة «نقص الرف» (علب صغيرة على رفوف)؛ «عبور الخط» من الإعدادات، وأول تشغيل له يحط الخط الجاهز
    check('one_tap_start', (ui == 'skip' or (ui['first'] == {'pick': True, 'main': False, 'tabs': False} and 'غيّر الكاميرا' in ui['status'] and ui['shelf'])) and s1['configured'] and
          s1['settings']['mode'] == 'shelf' and not s1['active'] and s1['settings']['cam'] == 'door', (ui, s1['settings']))
    r0 = post('count/settings', {'mode': 'line'}); s2 = get('count/state.json')
    check('line_mode_default_line', r0.get('ok') and s2['settings']['line'] == mc.DEFAULT_LINE and s2['settings']['in_side'] == -1 and s2['active'], s2['settings'])
    r = post('count/settings', {'cam': 'door', 'enabled': True, 'line': [0.1, 0.5, 0.9, 0.5], 'in_side': 1, 'fps': 5, 'hours': '00:00-23:59', 'verify': 1})
    check('settings_saved', r.get('ok') and r['settings']['cam'] == 'door', r)
    t0 = None
    for _ in range(60):
        s = get('count/state.json')
        if s['hb'].get('up') and s['hb'].get('an_fps'): t0 = time.time() - 1; break
        time.sleep(0.5)
    check('worker_up', t0 is not None, s)
    # المباشر بالرئيسية (طلب المستخدم 2026-12-07: «يعد مباشر ويحدد عليهن»): والصفحة مفتوحة طول العدّ، الصورة تتحدث أكثر من مرة بالثانية،
    # مربع على كل كرتونة، ولحظة العبور يطلع «+1» فوگ الصورة والرقم الكبير يومض لما تتثبت العدّة
    live = None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None); pg = br.new_page(viewport={'width': 1000, 'height': 900})
            pg.goto(U + 'count'); pg.wait_for_function("()=>!document.getElementById('main').hidden", timeout=10000)
            pg.evaluate("()=>{window._pops=[];window._fl=0;window._img=0;document.getElementById('himg').addEventListener('load',()=>_img++);const p=document.getElementById('pop');new MutationObserver(()=>{if(p.className.includes('on'))_pops.push(p.textContent)}).observe(p,{attributes:true});"
                        "new MutationObserver(m=>{if(m.some(x=>x.target.classList&&x.target.classList.contains('flash')))_fl++}).observe(document.querySelector('#linev .big'),{attributes:true,subtree:true})}")
            ts, maxtr, boxes = set(), 0, 0
            while time.time() - t0 < 47:
                r = pg.evaluate("()=>{const c=document.getElementById('hcv'),x=c.getContext('2d').getImageData(0,0,c.width||1,c.height||1).data;let g=0;for(let i=0;i<x.length;i+=4)if(x[i+3]&&x[i+1]>180&&x[i]<120)g++;"
                                "return {w:document.getElementById('himg').naturalWidth,wait:document.getElementById('hwait').hidden,tr:(LV.j&&LV.j.tracks||[]).length,t:LV.j&&LV.j.t,green:g,st:document.getElementById('lstat').textContent}}")
                if r['t']: ts.add(r['t'])
                maxtr = max(maxtr, r['tr']); boxes = max(boxes, r['green'] if r['tr'] else 0); time.sleep(0.25)
                if os.environ.get('MIRSAD_SHOT') and r['tr'] and not os.path.exists(os.path.join(os.environ['MIRSAD_SHOT'], 'count_live.png')) and pg.evaluate("document.getElementById('pop').className.includes('on')"):
                    pg.screenshot(path=os.path.join(os.environ['MIRSAD_SHOT'], 'count_live.png'))   # صورة للمستخدم (اختياري)
            live = {'frames': len(ts), 'max_tracks': maxtr, 'green_px': boxes, 'pops': pg.evaluate('_pops'), 'flash': pg.evaluate('_fl'), 'img': r['w'], 'shown': r['wait'], 'status': r['st'], 'pic_fps': round(pg.evaluate('_img') / max(1, time.time() - t0), 1)}
            br.close()
    except ImportError:
        live = 'skip'
        while time.time() - t0 < 47: time.sleep(2)
    print('  live:', live, flush=True)
    check('live_view', live == 'skip' or (live['img'] > 0 and live['shown'] and live['frames'] >= 60 and live['pic_fps'] >= 5 and live['max_tracks'] >= 1 and live['green_px'] > 50
                                          and any('+1' in x for x in live['pops']) and live['flash'] >= 1), live)
    s = get('count/state.json'); h = s['hb']
    print('  stats:', {k: h.get(k) for k in ('in_fps', 'an_fps', 'delay', 'det_ms', 'dropped', 'cpu', 'mem', 'ff_cpu', 'ff_mem')}, 'rec', s['rec'], flush=True)
    check('motion_gate_rests', h.get('idle', 0) > 10, h.get('idle'))
    check('stats_shown', h.get('an_fps', 0) >= 3 and h.get('delay') is not None and h.get('delay') < 2 and h.get('mem') and s['rec']['up'], h)
    time.sleep(16)   # المقاطع تنسوى بعد 8 ث من العدّة + نهاية القطعة
    E = sorted(get('count/events.json')['events'], key=lambda e: e['t'])
    E1 = [e for e in E if e['t'] - t0 < 46]
    got = [(e['dir'], e['status']) for e in E1]
    print('  events:', got, flush=True)
    check('counts_exact', got == [('in', 'ok'), ('out', 'ok'), ('in', 'ask'), ('in', 'ok'), ('out', 'ok')], got)
    check('clip_made', all(e['clip'] for e in E1[:2]) and len(get('count/clip?id=' + E1[0]['id'])) > 20000, [e['clip'] for e in E1])
    pr = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_name', '-of', 'json', os.path.join(T, 'count', 'clips', E1[0]['id'] + '.mp4')], capture_output=True, text=True)
    info = json.loads(pr.stdout or '{}'); dur = float(info.get('format', {}).get('duration', 0))
    check('clip_copy_around_event', info.get('streams', [{}])[0].get('codec_name') == 'h264' and 9 <= dur <= 30, info)
    q = get('count/q/next.json')
    check('question_first_is_crossing', q['q'] and q['q'].get('cross') == 'in' and 0.25 <= q['q']['p'] < 0.5, q)
    check('question_img', get('count/q/img?qid=' + q['q']['qid'])[:2] == b'\xff\xd8')
    import io; from PIL import Image
    def box_on_carton(qq):   # المربع الأصفر لازم يكون على الكرتونة بنفس الصورة (خطأ قديم: المربع من صورة أقدم فيطلع على مكان فارغ)
        im = np.asarray(Image.open(io.BytesIO(get('count/q/img?qid=' + qq['qid']))).convert('RGB')).astype(int); hh, ww = im.shape[:2]; b = qq['box']
        c = im[int(b[1] * hh):int(b[3] * hh), int(b[0] * ww):int(b[2] * ww)]
        return float(((c[..., 0] > 170) & (c[..., 1] > 70) & (c[..., 1] < 170)).mean()) if c.size else 0
    QA = [json.loads(l) for l in open(os.path.join(T, 'count', 'questions.jsonl'), encoding='utf-8')]
    fr = [round(box_on_carton(x), 2) for x in QA if x.get('cross')]
    check('question_box_on_carton', fr and min(fr) > 0.5, fr)
    check('questions_static_mid', q['open'] >= 2, q)
    post('count/answer', {'qid': q['q']['qid'], 'ans': 'yes'})
    E = get('count/events.json')['events']; c = [e for e in E if e.get('qid') == q['q']['qid']]
    check('answer_settles_count', c and c[0]['status'] == 'ok', c)
    Qs = [json.loads(l) for l in open(os.path.join(T, 'count', 'questions.jsonl'), encoding='utf-8')]
    vq = [x for x in Qs if x.get('verify') and x.get('cross') == 'out']
    check('confident_counts_asked_too', len([x for x in Qs if x.get('verify')]) >= 3 and vq and get('count/badge.json')['n'] >= 2, [(x.get('cross'), x.get('verify'), x['p']) for x in Qs])
    if vq:
        n_out = get('count/state.json')['today']['out']; post('count/answer', {'qid': vq[0]['qid'], 'ans': 'no'})
        ev = [e for e in get('count/events.json')['events'] if e.get('qid') == vq[0]['qid']]
        check('no_removes_count', ev and ev[0]['status'] == 'no' and get('count/state.json')['today']['out'] == n_out - 1, (ev, n_out))
    q2 = get('count/q/next.json')['q']
    r = post('count/answer', {'qid': q2['qid'], 'ans': 'add', 'boxes': [[0.1, 0.1, 0.2, 0.2]]})
    check('add_missed', r.get('ok') and r['a']['boxes'] == [[0.1, 0.1, 0.2, 0.2]], r)
    day = time.strftime('%Y-%m-%d')
    post('count/manual', {'day': day, 'rec_in': 2, 'rec_out': 2, 'real_in': 4, 'real_out': 2})
    D = get('count/days.json'); rr = [x for x in D['days'] if x['day'] == day][0]
    print('  day:', {k: rr.get(k) for k in ('in', 'out', 'err', 'flags')}, D['weeks'], flush=True)
    check('daily_report', rr['in'] >= 3 and rr['err'] is not None and any('السجلات' in f for f in rr['flags']) and D['weeks'] and D['weeks'][0]['days'] == 1, rr)
    # المراقب: نقتل عملية التحليل -> ترجع وحدها، والجدار يبقى يستلم صور
    wpid = None
    for ln in subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True, text=True).stdout.splitlines():
        if '--count-worker' in ln and T in ln: wpid = int(ln.split()[0])
    seen = {'n': 0}
    def watch():   # مشاهد للجدار: يقرا بث الكاميرا (MJPEG) طول الاختبار
        try:
            with urllib.request.urlopen(U + 'cam/door.mjpg', timeout=60) as r:
                while True:
                    b = r.read(65536)
                    if not b: return
                    seen['n'] += b.count(b'\xff\xd8'); seen['t'] = time.time()
        except Exception: pass
    import threading; threading.Thread(target=watch, daemon=True).start(); time.sleep(4); n0 = seen['n']
    os.kill(wpid, signal.SIGSTOP)   # «علّگت» (ما تطلع، بس ساكتة)
    ok = False
    for _ in range(40):
        time.sleep(1); s = get('count/state.json')
        if s['sup']['worker_restarts'] >= 1 and s['hb_age'] is not None and s['hb_age'] < 3: ok = True; break
    check('watchdog_restarts_stuck_worker', ok, s['sup'])
    cams = get('cameras'); cam = [c for c in cams['cameras'] if c['id'] == 'door'][0]
    for _ in range(10):
        if time.time() - seen.get('t', 0) < 2: break
        time.sleep(0.5)
    age = round(time.time() - seen.get('t', 0), 1)
    check('wall_unaffected', n0 > 5 and seen['n'] - n0 > 100 and age < 2 and cam['ok'] and cam['restarts'] == 0, (n0, seen['n'], age, cam))
    check('log_has_events', 'علّگ' in get('count/log.txt').decode('utf-8'))
    r = post('count/soak', {'hours': 0.002})
    time.sleep(12); s = get('count/state.json')
    print('  soak:', s['soak'].get('now'), flush=True)
    check('soak_report', s['soak'].get('end') and 'pass' in s['soak']['now'], s['soak'])
    # طريقة «نقص الرف + الإيد» (طلب المستخدم 2026-12-07: علب صغيرة ملزوگة على رفوف معلّقة، ولا كاشف شافها؛ «الاثنين سوا»، «كم علبة طلعت باليوم»):
    # العدد من حالات محرك مرصاد لنفس الكاميرا اليوم: اللي رجعت / «غلط» / كاميرا ثانية / نوع ثاني ما تنحسب؛ ✗ من الصفحة تشيلها من العدد
    dd = os.path.join(T, 'نسخة مرصاد', time.strftime('%Y-%m-%d')); os.makedirs(dd, exist_ok=True); tn = time.time()
    for cid, cam_, kind, st, extra in (('s1', 'door', 'removal', 'pending', {}), ('s2', 'door', 'removal', 'incident', {}), ('s3', 'door', 'removal', 'returned', {}),
                                        ('s4', 'other', 'removal', 'incident', {}), ('s5', 'door', 'added', 'info', {}), ('s6', 'door', 'removal', 'resolved', {'truth': 'false', 'resolution': 'false'})):
        json.dump({'id': cid, 'cam': cam_, 'kind': kind, 'status': st, 't_start': tn - 60, 'zone_name': 'رف 1', **extra}, open(os.path.join(dd, 'case_%s.json' % cid), 'w', encoding='utf-8'), ensure_ascii=False)
    r = post('count/settings', {'mode': 'shelf'}); sh = None
    for _ in range(20):
        s = get('count/state.json'); sh = s.get('shelf')
        if sh and len(sh['items']) == 4: break
        time.sleep(0.5)
    print('  shelf:', {k: v for k, v in (sh or {}).items() if k != 'items'}, flush=True)
    check('shelf_counts_engine_takes', r.get('ok') and s['configured'] and sh and sh['out'] == 2 and sh['wait'] == 1 and sh['back'] == 2 and {x['id'] for x in sh['items']} == {'s1', 's2', 's3', 's6'}, sh)
    time.sleep(4); s = get('count/state.json')
    check('shelf_no_worker', not s['active'] and not s['hb'], (s['active'], s['hb']))
    ui = 'skip'
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None); pg = br.new_page(viewport={'width': 1000, 'height': 900})
            pg.goto(U + 'count'); pg.wait_for_function("()=>!document.getElementById('shelfv').hidden&&document.getElementById('sout').textContent==='2'", timeout=10000)
            ui = {'line_hidden': pg.evaluate("document.getElementById('linev').hidden"), 'warn': pg.evaluate("!document.getElementById('swarn').hidden"),
                  'rows': pg.evaluate("document.querySelectorAll('#stab tr').length")}
            pg.click('#stab [data-j="0"][data-id="s2"]')   # ✗ ماكو شي طلع
            pg.wait_for_function("()=>document.getElementById('sout').textContent==='1'", timeout=10000)
            pg.click('#stab [data-j="1"][data-id="s1"]')   # ✓ صح
            pg.wait_for_function("()=>!document.querySelector('#stab [data-j][data-id=\"s1\"]')", timeout=10000)
            ui['after'] = pg.evaluate("document.getElementById('sout').textContent")
            br.close()
    except ImportError: pass
    s = get('count/state.json'); sh = s['shelf']
    print('  shelf ui:', ui, {k: v for k, v in sh.items() if k != 'items'}, flush=True)
    if ui == 'skip':
        post('cases/judge', {'id': 's2', 'ok': False}); post('cases/judge', {'id': 's1', 'ok': True}); time.sleep(2); sh = get('count/state.json')['shelf']
    check('shelf_page_and_judge', (ui == 'skip' or (ui['line_hidden'] and not ui['warn'] and ui['rows'] == 4 and ui['after'] == '1')) and sh['out'] == 1 and sh['sure'] == 1 and sh['back'] == 3, (ui, sh))
finally:
    B.terminate()
    try: B.wait(10)
    except Exception: B.kill()
    subprocess.run(['pkill', '-f', T])
print('ALL PASS' if not FAIL else 'FAILED: ' + ', '.join(FAIL))
sys.exit(1 if FAIL else 0)
