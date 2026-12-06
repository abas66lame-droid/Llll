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
env = dict(os.environ, MIRSAD_COUNT_FAKE='1', MIRSAD_WD_START='99999')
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
    r = post('count/settings', {'cam': 'door', 'enabled': True, 'line': [0.1, 0.5, 0.9, 0.5], 'in_side': 1, 'fps': 5, 'hours': '00:00-23:59'})
    check('settings_saved', r.get('ok') and r['settings']['cam'] == 'door', r)
    t0 = None
    for _ in range(60):
        s = get('count/state.json')
        if s['hb'].get('up') and s['hb'].get('an_fps'): t0 = time.time() - 1; break
        time.sleep(0.5)
    check('worker_up', t0 is not None, s)
    while time.time() - t0 < 47:
        time.sleep(2); s = get('count/state.json')
    s = get('count/state.json'); h = s['hb']
    print('  stats:', {k: h.get(k) for k in ('in_fps', 'an_fps', 'delay', 'det_ms', 'dropped', 'cpu', 'mem', 'ff_cpu', 'ff_mem')}, 'rec', s['rec'], flush=True)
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
    check('questions_static_mid', q['open'] >= 2, q)
    post('count/answer', {'qid': q['q']['qid'], 'ans': 'yes'})
    E = get('count/events.json')['events']; c = [e for e in E if e.get('qid') == q['q']['qid']]
    check('answer_settles_count', c and c[0]['status'] == 'ok', c)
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
    check('wall_unaffected', n0 > 5 and seen['n'] - n0 > 100 and time.time() - seen.get('t', 0) < 2 and cam['ok'] and cam['restarts'] == 0, (n0, seen, cam))
    check('log_has_events', 'علّگ' in get('count/log.txt').decode('utf-8'))
    r = post('count/soak', {'hours': 0.002})
    time.sleep(12); s = get('count/state.json')
    print('  soak:', s['soak'].get('now'), flush=True)
    check('soak_report', s['soak'].get('end') and 'pass' in s['soak']['now'], s['soak'])
finally:
    B.terminate()
    try: B.wait(10)
    except Exception: B.kill()
    subprocess.run(['pkill', '-f', T])
print('ALL PASS' if not FAIL else 'FAILED: ' + ', '.join(FAIL))
sys.exit(1 if FAIL else 0)
