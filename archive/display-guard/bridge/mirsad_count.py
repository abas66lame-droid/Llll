# -*- coding: utf-8 -*-
"""
عدّاد الكراتين داخل مِرصاد (طلب المستخدم 2026-12-06): كاميرا وحدة گدّام المنتجات (باب زجاجي، الموظف يطلّع الكرتونة).
- التحليل بعملية منفصلة (‎--count-worker) بأولوية منخفضة، على البث الخفيف (102) بـ 3 إلى 5 صور/ث، ودائماً على أحدث صورة:
  إذا تأخر التحليل تنرمى الصور القديمة (ماكو طابور ولا تأخير). بث الجدار ما يتلمس أبداً.
- المقاطع: نسخة من البث الرئيسي بلا إعادة ترميز (‎-c copy) بحلقة مقاطع قصيرة، ومنها مقطع حول كل عدّة.
- الكاشف: D-FINE (Apache-2.0) المدرَّب على Objects365، الصنف «Storage box»، ملف ONNX مثبّت البصمة (count_ref.json).
- كل صندوق يتتبّع، وينحسب مرة وحدة لما مركزه يعبر الخط اللي رسمه المستخدم، ويّا الاتجاه.
- الثقة الوسط ما تنحزر: تنحفظ الصورة وتنسأل للمستخدم («هذي كرتونة؟») بحد يومي، والأهم أولاً.
- أجوبة المستخدم = بيانات تدريب. كل 200 جواب جديد: طبقة تصحيح (numpy) تنعاد بوقت الفراغ، وتنقارن ويّا القديمة على مجموعة
  صور ثابتة ما تدرّبت عليها أبداً، وما تتبدّل إلا إذا صارت أدق. كل النسخ تنحفظ ويگدر يرجع لأي وحدة.
- بدون تعرّف على الوجوه. الحالات المشكوك بيها «تحتاج مراجعة» ويّا الدليل؛ القرار للإنسان.
"""
import shutil, json, os, sys, time, threading, subprocess, collections, hashlib, math, re

DAY = lambda t: time.strftime('%Y-%m-%d', time.localtime(t))
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
try: from winjob import own   # تنسد ويّا مِرصاد على ويندوز
except Exception: own = lambda p: p
LOWPRI = 0x00004000 if os.name == 'nt' else 0   # BELOW_NORMAL_PRIORITY_CLASS: التحليل ما ياخذ المعالج من البث

DEFAULTS = {'enabled': False, 'cam': '', 'stream': 2, 'fps': 3, 'line': None, 'in_side': 1, 'hours': '08:00-22:00', 'off_days': [],
            'keep_days': 30, 'q_per_day': 30, 'retrain_at': 200, 'hi': 0.5, 'lo': 0.25, 'classes': [21], 'threads': 2, 'pre': 8, 'post': 8,
            'verify': 0.5, 'gate': True, 'mode': 'line'}
DEFAULT_LINE = [0.05, 0.72, 0.95, 0.72]   # خط أفقي قرب أسفل الصورة: الكرتونة الطالعة تنزل باتجاه الكاميرا = «طلع»


# ======================= منطق صافي (ينفحص بلا كاميرا) =======================
def iou(a, b):
    ix, iy = max(0.0, min(a[2], b[2]) - max(a[0], b[0])), max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy; u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def nms(dets, th=0.6):
    out = []
    for d in sorted(dets, key=lambda d: -d[4]):
        if all(iou(d, o) < th for o in out): out.append(d)
    return out


def line_pos(line, p):
    """(المسافة الموقّعة عن الخط بنسبة طوله، وموقع الإسقاط على القطعة 0..1)"""
    x1, y1, x2, y2 = line; dx, dy = x2 - x1, y2 - y1; L = math.hypot(dx, dy) or 1e-9
    return (dx * (p[1] - y1) - dy * (p[0] - x1)) / L, ((p[0] - x1) * dx + (p[1] - y1) * dy) / (L * L)


class Track:
    __slots__ = ('id', 'box', 'vel', 'ps', 'n', 'miss', 'side', 'cross', 't0', 't', 'best', 'done', 'pend')
    def __init__(self, tid, d, t):
        self.id, self.box, self.vel, self.ps, self.n, self.miss = tid, list(d[:4]), [0.0, 0.0], [d[4]], 1, 0
        self.side, self.cross, self.t0, self.t, self.best, self.done, self.pend = 0, [], t, t, (d[4], list(d[:4])), False, None
    def pred(self):
        return [self.box[0] + self.vel[0], self.box[1] + self.vel[1], self.box[2] + self.vel[0], self.box[3] + self.vel[1]]
    def center(self): return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)
    def conf(self):
        """ثقة المسار كله: أعلى ثقة، بس صورة وحدة عالية بين ضعيفات ما تكفي (متوسط أعلى ثلاث)"""
        s = sorted(self.ps, reverse=True)[:3]; return sum(s) / len(s)


class Tracker:
    """تتبّع بسيط (تطابق تداخل + توقّع الحركة). العبور = مركز الصندوق ينتقل من جهة للجهة الثانية بفرق أكبر من الهامش،
    وضمن طول الخط. كل عبور ينحسب مرة وحدة؛ رجوع نفس الكرتونة يُحسب عبور معاكس (يعني صافي صفر)."""
    def __init__(self, line, in_side=1, margin=0.03, max_miss=6, lo=0.25, confirm=2):
        self.line, self.in_side, self.margin, self.max_miss, self.lo, self.confirm = line, in_side, margin, max_miss, lo, confirm
        self.tracks, self.nid = [], 1

    def update(self, dets, t):
        """dets = [(x1,y1,x2,y2,p)] بنسب 0..1. يرجّع المسارات اللي خلصت (للحسم) والعبورات الجديدة [(track, dir, t)]"""
        dets = [d for d in dets if d[4] >= self.lo * 0.6]   # الضعيفة شوية تكمّل مسار موجود بس (فكرة ByteTrack)
        pairs = []
        for i, tr in enumerate(self.tracks):
            pb = tr.pred(); cx, cy = (pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2; w = max(0.02, pb[2] - pb[0], pb[3] - pb[1])
            for j, d in enumerate(dets):
                o = iou(pb, d); dist = math.hypot((d[0] + d[2]) / 2 - cx, (d[1] + d[3]) / 2 - cy) / w
                ar = ((d[2] - d[0]) * (d[3] - d[1])) / max(1e-6, (pb[2] - pb[0]) * (pb[3] - pb[1]))
                # 3 صور/ث: الكرتونة بإيد الموظف تگدر تتحرك أكثر من حجمها بين صورتين، فنقبل مسافة لحد 1.5 من حجمها إذا الحجم مقارب
                if o > 0.15 or (dist < 1.5 and 0.4 < ar < 2.5): pairs.append((o - 0.1 * dist, i, j))
        used_t, used_d = set(), set()
        for _, i, j in sorted(pairs, reverse=True):
            if i in used_t or j in used_d: continue
            used_t.add(i); used_d.add(j); tr, d = self.tracks[i], dets[j]
            ocx, ocy = tr.center(); tr.box = list(d[:4]); ncx, ncy = tr.center()
            tr.vel = [0.5 * tr.vel[0] + 0.5 * (ncx - ocx), 0.5 * tr.vel[1] + 0.5 * (ncy - ocy)]
            tr.ps.append(d[4]); tr.n += 1; tr.miss = 0; tr.t = t
            if d[4] > tr.best[0]: tr.best = (d[4], list(d[:4]))
        for j, d in enumerate(dets):
            if j not in used_d and d[4] >= self.lo:
                self.tracks.append(Track(self.nid, d, t)); self.nid += 1
        crossings = []
        for i, tr in enumerate(self.tracks):
            if i not in used_t and tr.t != t: tr.miss += 1
            if not self.line or tr.miss: continue
            dist, u = line_pos(self.line, tr.center())
            if abs(dist) < self.margin or not (-0.05 <= u <= 1.05): continue
            s = 1 if dist > 0 else -1
            if tr.side == 0: tr.side = s; continue
            if s == tr.side: tr.pend = None; continue
            # تثبيت العبور (نفس فكرة minimum_crossing_threshold بمكتبة supervision): لازم الكرتونة تبقى صورتين بالجهة الثانية،
            # حتى الهزّة گرب الخط ما تنحسب. إذا اختفت بعد صورة وحدة بس وهي بعيدة عن الخط بوضوح، تنحسب بنهاية المسار
            tr.pend = (s, (tr.pend[1] + 1) if tr.pend and tr.pend[0] == s else 1, t, abs(dist))
            if tr.pend[1] >= self.confirm: self._cross(tr, crossings)
        ended = [tr for tr in self.tracks if tr.miss > self.max_miss]
        for tr in ended:
            if tr.pend and tr.pend[3] >= 2 * self.margin: self._cross(tr, crossings)
        self.tracks = [tr for tr in self.tracks if tr.miss <= self.max_miss]
        return ended, crossings

    def _cross(self, tr, crossings):
        s, _, t, _ = tr.pend; tr.side, tr.pend = s, None; dr = 'in' if s == self.in_side else 'out'
        tr.cross.append((dr, t)); crossings.append((tr, dr, t))


def in_hours(t, hours, off_days=()):
    """هل الوقت ضمن الدوام؟ hours مثل «08:00-22:00» (يقبل دوام يعبر نص الليل)، off_days أيام العطلة 0=الاثنين..6=الأحد"""
    lt = time.localtime(t)
    if lt.tm_wday in (off_days or ()): return False
    try:
        a, b = [int(x[:2]) * 60 + int(x[3:5]) for x in hours.split('-')]
    except Exception: return True
    m = lt.tm_hour * 60 + lt.tm_min
    return a <= m < b if a <= b else (m >= a or m < b)


def q_priority(q, asked):
    """الأهم أولاً: (1) صندوق عبر الخط وثقته وسط = يغيّر العدّ مباشرة، (2) الأقرب لنص المجال (النموذج أكثر حيرة)،
    (3) مكان جديد ما انسأل عنه (التنويع يعلّم أكثر من تكرار نفس الكرتونة الواگفة)"""
    u = 1 - abs(q.get('p', 0.4) - 0.375) / 0.375
    near = max([iou(q['box'], a) for a in asked] or [0])
    return round((2.0 if q.get('cross') else 0) + u - 0.8 * near, 4)


def roi_crop(line, pad=0.3, minf=0.5):
    """مربع حول خط العدّ بنفس نسبة الصورة (نفس الكسر بالعرض والطول): الكرتونة تطلع أكبر للكاشف فيصير أدق،
    وما تتشوّه أكثر من الصورة الكاملة. خط يعبر الصورة كلها = الصورة كلها."""
    if not line: return (0.0, 0.0, 1.0, 1.0)
    x0, x1 = min(line[0], line[2]) - pad, max(line[0], line[2]) + pad
    y0, y1 = min(line[1], line[3]) - pad, max(line[1], line[3]) + pad
    f = max(minf, x1 - x0, y1 - y0)
    if f >= 0.95: return (0.0, 0.0, 1.0, 1.0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x0 = min(max(0.0, cx - f / 2), 1 - f); y0 = min(max(0.0, cy - f / 2), 1 - f)
    return (x0, y0, x0 + f, y0 + f)


class Motion:
    """بوابة الحركة: فرق رمادي مصغّر حول الخط. ماكو حركة = ما نشغّل الكاشف (يوفّر المعالج والحاسبة تبقى سلسة)؛
    الكرتونة اللي تتحرك دائماً تسوّي حركة، فما تفوت."""
    def __init__(self, thr=18, frac=0.0025, gap=0.25):
        self.prev, self.pt, self.last, self.thr, self.frac, self.gap = None, 0.0, 0.0, thr, frac, gap
    def __call__(self, rgb, roi, t):
        import numpy as np
        h, w = rgb.shape[:2]
        g = rgb[int(roi[1] * h):max(int(roi[1] * h) + 1, int(roi[3] * h)):4, int(roi[0] * w):max(int(roi[0] * w) + 1, int(roi[2] * w)):4].astype(np.int16).sum(2) // 3
        pv = self.prev
        if pv is None or pv.shape != g.shape or t - self.pt >= self.gap or t < self.pt: self.prev, self.pt = g, t   # المرجع: صورة عمرها ربع ثانية على الأقل
        if pv is None or pv.shape != g.shape: self.last = t; return True
        if float((np.abs(g - pv) > self.thr).mean()) > self.frac: self.last = t; return True
        return False


# ----- طبقة التصحيح المتعلَّمة (numpy): تعيد حساب ثقة كل صندوق من خصائصه، تتعلم من «نعم/لا» -----
def feats(p, box):
    w, h = max(1e-3, box[2] - box[0]), max(1e-3, box[3] - box[1]); p = min(0.999, max(0.001, p))
    return [1.0, math.log(p / (1 - p)), math.log(w * h), math.log(w / h), (box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def rescore(m, p, box):
    if not m: return p
    z = sum(a * b for a, b in zip(m['w'], feats(p, box)))
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def fit_logit(X, y, lam=0.05, iters=600, lr=0.5, w0=None):
    import numpy as np
    X, y = np.asarray(X, float), np.asarray(y, float); w = np.zeros(X.shape[1]) if w0 is None else np.asarray(w0, float)
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30))); g = X.T @ (p - y) / len(y) + lam * np.r_[0, w[1:]]
        w -= lr * g
    return [float(v) for v in w]


def is_test(qid): return int(hashlib.md5(qid.encode()).hexdigest(), 16) % 5 == 0   # كل خامس جواب للمجموعة الثابتة (ما تنتدرّب عليها أبداً)


def acc(m, rows):
    if not rows: return None
    ok = sum((rescore(m, r['p'], r['box']) >= 0.5) == (r['y'] == 1) for r in rows); return ok / len(rows)


# ======================= ملفات وأدوات عملية =======================
def jread(fp, d=None):
    try:
        with open(fp, encoding='utf-8') as f: return json.load(f)
    except Exception:
        try:   # (مراجعة 2026-12-08) ملف انقطع وسط الحفظ (الكهرباء): نقرا النسخة الاحتياطية بدل ما نرجع فارغ ونمسح كل الأجوبة
            with open(fp + '.bak', encoding='utf-8') as f: return json.load(f)
        except Exception: return d


def jwrite(fp, obj, safe=False):
    tmp = fp + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)
        if safe: f.flush(); os.fsync(f.fileno())
    if safe and os.path.exists(fp):   # أجوبة المستخدم: نسخة احتياطية قبل الاستبدال
        try: shutil.copyfile(fp, fp + '.bak')
        except OSError: pass
    for i in range(6):   # ويندوز: قارئ ثاني ماسك الملف لحظة = PermissionError، نعيد
        try: os.replace(tmp, fp); return
        except PermissionError:
            if i == 5: raise
            time.sleep(0.05)


def jl_read(fp):
    out = []
    try:
        with open(fp, encoding='utf-8') as f:
            for ln in f:
                try: out.append(json.loads(ln))
                except Exception: pass
    except Exception: pass
    return out


def jl_add(fp, obj):
    with open(fp, 'a', encoding='utf-8') as f: f.write(json.dumps(obj, ensure_ascii=False) + '\n')


def bmp_encode(rgb):
    h, w, _ = rgb.shape; row = (w * 3 + 3) & ~3; import numpy as np
    buf = np.zeros((h, row), np.uint8); buf[:, :w * 3] = rgb[::-1, :, ::-1].reshape(h, w * 3)
    import struct
    hdr = b'BM' + struct.pack('<IHHI', 54 + row * h, 0, 0, 54) + struct.pack('<IiiHHIIiiII', 40, w, h, 1, 24, 0, row * h, 2835, 2835, 0, 0)
    return hdr + buf.tobytes()


def bmp_decode(b):
    import numpy as np, struct
    off = struct.unpack_from('<I', b, 10)[0]; w, h = struct.unpack_from('<ii', b, 18); bpp = struct.unpack_from('<H', b, 28)[0]
    if bpp != 24: raise ValueError('bmp %d bit' % bpp)
    row = (w * 3 + 3) & ~3; a = np.frombuffer(b, np.uint8, row * abs(h), off).reshape(abs(h), row)[:, :w * 3].reshape(abs(h), w, 3)
    return (a[::-1] if h > 0 else a)[:, :, ::-1]


def read_bmps(stream):
    """صور BMP متتالية من أنبوب ffmpeg (الحجم مكتوب برأس كل صورة: ما نحتاج نعرف أبعاد البث مسبقاً)"""
    import struct
    while True:
        h = stream.read(14)
        if len(h) < 14 or h[:2] != b'BM': return
        n = struct.unpack_from('<I', h, 2)[0] - 14; body = b''
        while len(body) < n:
            c = stream.read(n - len(body))
            if not c: return
            body += c
        yield h + body


def proc_usage(p):
    """(ثواني المعالج، الذاكرة MB) لعملية (Popen) أو لهذه العملية (None)"""
    if os.name == 'nt':
        import ctypes; from ctypes import wintypes
        k = ctypes.windll.kernel32; hnd = k.GetCurrentProcess() if p is None else wintypes.HANDLE(int(p._handle))
        c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
        cpu = None
        if k.GetProcessTimes(hnd, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
            ft = lambda x: ((x.dwHighDateTime << 32) | x.dwLowDateTime) / 1e7; cpu = ft(kt) + ft(ut)
        class PMC(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
        m = PMC(); m.cb = ctypes.sizeof(PMC); mem = None
        try:
            if ctypes.windll.psapi.GetProcessMemoryInfo(hnd, ctypes.byref(m), m.cb): mem = m.WorkingSetSize / 1048576
        except Exception: pass
        return cpu, mem
    pid = os.getpid() if p is None else p.pid
    try:
        v = open('/proc/%d/stat' % pid).read().rsplit(')', 1)[1].split(); hz = os.sysconf('SC_CLK_TCK')
        rss = int(open('/proc/%d/statm' % pid).read().split()[1]) * os.sysconf('SC_PAGE_SIZE') / 1048576
        return (int(v[11]) + int(v[12])) / hz, rss
    except Exception: return None, None


class Usage:
    """نسبة المعالج (من كل الأنوية) والذاكرة لعملية، تنقاس بين نداء والثاني"""
    def __init__(self): self.last = None
    def __call__(self, p):
        cpu, mem = proc_usage(p); now = time.time(); pct = None
        if cpu is not None and self.last and now > self.last[0]: pct = round(100 * (cpu - self.last[1]) / (now - self.last[0]) / (os.cpu_count() or 1), 1)
        if cpu is not None: self.last = (now, cpu)
        return pct, None if mem is None else round(mem)


# ======================= الكاشف =======================
class Detector:
    """الكاشف. يجرّب كرت الشاشة (DirectML: ويندوز، أي كرت NVIDIA/AMD/Intel) أول مرة: يشتغل عليه بس إذا ما خرب، وجوابه نفس جواب المعالج،
    وأسرع منه فعلاً؛ غير هيج يبقى على المعالج. MIRSAD_GPU=0 يطفيه. (شكوى المستخدم 2026-12-07: «بطيء جداً» على المعالج بس)"""
    def __init__(self, path, classes=(21,), threads=2, size=640, gpu=None):
        import onnxruntime as ort, numpy as np
        self.np, self.size, self.cls, self.prov, self.why, self.ms = np, size, list(classes), 'cpu', '', {}
        def mk(dml):
            so = ort.SessionOptions(); so.intra_op_num_threads = max(1, int(threads)); so.inter_op_num_threads = 1
            if dml: so.enable_mem_pattern = False; so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL   # شرط DirectML
            return ort.InferenceSession(path, so, providers=['DmlExecutionProvider', 'CPUExecutionProvider'] if dml else ['CPUExecutionProvider'])
        self.s = mk(False); self.inp = self.s.get_inputs()[0].name
        if gpu is None: gpu = os.environ.get('MIRSAD_GPU', '1') != '0'
        try: has = 'DmlExecutionProvider' in ort.get_available_providers()
        except Exception: has = False
        if not gpu: self.why = 'مطفي'
        elif not has: self.why = 'هالنسخة ما بيها كرت الشاشة'
        else:
            try:
                yy, xx = np.mgrid[0:size, 0:size]; x = np.stack([(xx * 7 + yy * 3) % 256, (xx * 5) % 256, (yy * 11) % 256]).astype(np.float32)[None] / 255.0
                def tm(sess, n):
                    out, best = None, 1e9
                    for _ in range(n): t0 = time.time(); out = sess.run(None, {self.inp: x}); best = min(best, time.time() - t0)
                    return out, 1000 * best
                g = mk(True); tm(g, 2)   # أول مرتين يجهّز نفسه
                og, tg = tm(g, 3); oc, tc = tm(self.s, 2); self.ms = {'gpu': round(tg), 'cpu': round(tc)}
                diff = float(np.abs(og[0] - oc[0]).max())
                if not np.isfinite(diff) or diff > 0.5: self.why = 'جواب كرت الشاشة مو مثل المعالج (%.2f)' % diff
                elif tg > 0.8 * tc: self.why = 'كرت الشاشة مو أسرع (%d ms مقابل %d ms)' % (tg, tc)
                else: self.s, self.prov = g, 'gpu'
            except Exception as e: self.why = ('ما اشتغل على كرت الشاشة: %s' % e)[:160]

    def __call__(self, rgb):
        np = self.np; h, w, _ = rgb.shape; S = self.size
        ys, xs = (np.arange(S) * h // S), (np.arange(S) * w // S)
        x = rgb[ys][:, xs].astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        lg, bx = self.s.run(None, {self.inp: x}); p = 1 / (1 + np.exp(-lg[0][:, self.cls].max(1))); b = bx[0]
        out = []
        for i in np.nonzero(p > 0.12)[0]:
            cx, cy, bw, bh = [float(v) for v in b[i]]
            out.append((max(0, cx - bw / 2), max(0, cy - bh / 2), min(1, cx + bw / 2), min(1, cy + bh / 2), float(p[i])))
        return nms(out)


class FakeDetector:
    """للاختبارات فقط (MIRSAD_COUNT_FAKE=1): «الكرتونة» مستطيل برتقالي، وثقته = القناة الزرقاء ÷ 100"""
    def __init__(self, *a, **k): import numpy as np; self.np, self.prov, self.why, self.ms = np, 'cpu', 'اختبار', {}
    def __call__(self, rgb):
        np = self.np; h, w, _ = rgb.shape; g = 8
        r, gg, b = [rgb[::g, ::g, i].astype(int) for i in range(3)]
        m = (r > 170) & (gg > 70) & (gg < 170) & (b < 120); H, W = m.shape; seen = np.zeros_like(m); out = []
        for y0 in range(H):
            for x0 in range(W):
                if not m[y0, x0] or seen[y0, x0]: continue
                st, pts = [(y0, x0)], []; seen[y0, x0] = True
                while st:
                    y, x = st.pop(); pts.append((y, x))
                    for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= yy < H and 0 <= xx < W and m[yy, xx] and not seen[yy, xx]: seen[yy, xx] = True; st.append((yy, xx))
                if len(pts) < 6: continue
                yy, xx = zip(*pts); bb = float(np.mean([b[y, x] for y, x in pts]))
                out.append((min(xx) / W, min(yy) / H, (max(xx) + 1) / W, (max(yy) + 1) / H, max(0.01, min(0.99, bb / 100))))
        return out


# ======================= عملية التحليل (--count-worker) =======================
def say(obj):
    try: sys.stdout.write(json.dumps(obj) + '\n'); sys.stdout.flush()   # ASCII فقط: أنبوب ويندوز ما يتحمل العربي بكل الترميزات
    except Exception: os._exit(3)   # الجسر سكّر الأنبوب: نطلع حتى ما نبقى يتامى


def worker_main(argv):
    """argv = [ملف الإعداد]. الإعداد يكتبه الجسر: src، ffmpeg، model، dir، وإعدادات العدّ."""
    import numpy as np
    W = json.loads(sys.stdin.readline()) if not argv or argv[0] == '-' else jread(argv[0], {}); S = {**DEFAULTS, **W.get('settings', {})}; D = W['dir']; FF = W['ffmpeg']
    os.makedirs(os.path.join(D, 'review'), exist_ok=True)
    det = (FakeDetector if os.environ.get('MIRSAD_COUNT_FAKE') else Detector)(W.get('model'), S['classes'], S['threads'])
    an_cap = 8 if det.prov == 'gpu' else max(1, min(6, int(S['fps']))); fps = max(an_cap, 8)   # الصورة الحية 8/ث دائماً، التحليل بحدّه
    say({'log': 'الكاشف على %s%s' % ('كرت الشاشة 🎮' if det.prov == 'gpu' else 'المعالج', (' — ' + det.why) if det.why else '') + (' %s' % det.ms if det.ms else '')})
    live_flag = os.path.join(D, 'want_live'); live_st = {'t': 0.0, 'chk': 0.0, 'on': False}
    slot = {'f': None, 't': 0.0, 'n': 0, 'seq': 0}; cv = threading.Condition()
    st = {'reconnects': 0, 'freezes': 0, 'dropped': 0, 'in': collections.deque(maxlen=60), 'an': collections.deque(maxlen=60), 'err': '', 'ffproc': None, 'up': False, 'w': 0, 'h': 0}

    def cmd():
        src = W['src']; hw = W.get('hwaccel', 'auto')
        inp = (['-re', '-stream_loop', '-1', '-i', src] if W.get('is_file') else [*(['-hwaccel', hw] if hw != 'none' else []), '-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', src])
        return [FF, '-nostdin', '-loglevel', 'error', *inp, '-an', '-vf', "fps=%d,scale='min(640,iw)':-2" % fps, '-c:v', 'bmp', '-f', 'image2pipe', '-']

    def reader():
        while True:
            t_run = time.time(); err = collections.deque(maxlen=8)
            try:
                p = st['ffproc'] = own(subprocess.Popen(cmd(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN | LOWPRI))
                threading.Thread(target=lambda: [err.append(l[:200]) for l in iter(p.stderr.readline, b'')], daemon=True).start()
                for b in read_bmps(p.stdout):
                    with cv:
                        if slot['f'] is not None and slot['seq'] != slot.get('used') and time.time() - slot['t'] >= 1.0 / an_cap: st['dropped'] += 1   # التحليل ما لحّگ بحدّه: الأقدم ينرمى
                        slot['f'], slot['t'] = b, time.time(); slot['seq'] += 1; st['in'].append(slot['t']); st['up'] = True; cv.notify_all()
                    live_write(b)
                p.kill(); p.wait(5)
            except Exception as e: err.append(str(e).encode())
            st['up'] = False; st['reconnects'] += 1; st['err'] = (b''.join(err).decode('utf-8', 'replace').strip().splitlines() or ['انقطع'])[-1][:160]
            say({'log': 'البث الخفيف انقطع بعد %d ث — %s — يعيد الاتصال بعد 3 ث' % (time.time() - t_run, st['err'])}); time.sleep(3)

    def live_write(b):
        # الصورة الحية (بس والصفحة مفتوحة) من القارئ نفسه، 8 مرات بالثانية بالأكثر: تبقى تتحرك حتى لو التحليل أبطأ. المربعات بملف live.json
        now = time.time()
        if now - live_st['chk'] > 1: live_st['chk'] = now; live_st['on'] = os.path.exists(live_flag) and now - os.path.getmtime(live_flag) < 10
        if not live_st['on'] or now - live_st['t'] < 0.09: return
        live_st['t'] = now
        try:   # ويندوز ما يخلي نبدّل ملف الصفحة دا تقراه هسة: نفوّت هالصورة بس
            tmp = os.path.join(D, 'live.bmp.tmp'); open(tmp, 'wb').write(b); os.replace(tmp, os.path.join(D, 'live.bmp'))
        except OSError: pass

    def freezer():   # بث حي بلا صور 20 ث = متجمّد: نقتل ffmpeg بس (القارئ يعيد الاتصال وحده)
        while True:
            time.sleep(2)
            p = st['ffproc']
            if p and p.poll() is None and time.time() - max(slot['t'], getattr(p, '_t0', 0) or 0) > 20:
                if not getattr(p, '_t0', 0): p._t0 = time.time(); continue
                st['freezes'] += 1; say({'log': 'البث الخفيف متجمّد 20 ث، أعيد تشغيله'})
                try: p.kill()
                except Exception: pass

    threading.Thread(target=reader, daemon=True).start(); threading.Thread(target=freezer, daemon=True).start()
    tr = Tracker(S.get('line'), int(S.get('in_side') or 1), lo=float(S['lo']), max_miss=max(6, round(1.2 * an_cap))); hi, lo = float(S['hi']), float(S['lo'])   # المسار يصبر ~1.2 ث مهما كانت السرعة (مثل قبل)
    roi = roi_crop(S.get('line')); mo = Motion(); last_det, gate, verify = 0.0, bool(S.get('gate', True)), float(S.get('verify') or 0)
    st['idle'] = 0; shown = []; recent = collections.deque(maxlen=12)   # آخر الصور (BMP) حتى صورة السؤال تكون نفس صورة المربع
    import random
    model, mt = None, 0; mfile = os.path.join(D, 'models', 'current.json')
    me, ffu, last_hb, last_live, delays, det_ms = Usage(), Usage(), 0.0, 0.0, collections.deque(maxlen=40), collections.deque(maxlen=20)
    recent_q, last_q, saveq = collections.deque(maxlen=200), 0.0, []
    seq_seen, last_an = 0, 0.0
    rate = lambda q: round((len(q) - 1) / (q[-1] - q[0]), 1) if len(q) > 2 and q[-1] > q[0] else 0
    rate_an = lambda: rate(st['an']) or an_cap

    def save_q(rgb, q):
        try:
            jp = os.path.join(D, 'review', q['qid'] + '.jpg')
            subprocess.run([FF, '-nostdin', '-loglevel', 'error', '-y', '-f', 'image2pipe', '-c:v', 'bmp', '-i', '-', '-q:v', '3', jp], input=rgb if isinstance(rgb, bytes) else bmp_encode(rgb), timeout=20, creationflags=NOWIN)
            if os.path.exists(jp): say({'q': q})
        except Exception as e: say({'log': 'ما انحفظت صورة السؤال: %s' % e})

    while True:
        with cv:
            cv.wait_for(lambda: slot['seq'] != seq_seen, timeout=1.0)
        wait = 1.0 / an_cap - (time.time() - last_an)
        if wait > 0: time.sleep(wait)   # حد التحليل بالثانية (المعالج يبقى مرتاح للجدار)؛ بعد الانتظار ناخذ أحدث صورة
        with cv:
            b, ft, seq = slot['f'], slot['t'], slot['seq']; slot['used'] = seq
        now = time.time()
        if seq != seq_seen and b is not None:
            seq_seen = seq; last_an = now
            try:
                rgb = bmp_decode(b); st['h'], st['w'] = rgb.shape[:2]
                try:   # طبقة التصحيح الحالية (تتبدّل وحدها لما الجسر يعتمد نسخة جديدة أو يرجع لقديمة)
                    m2 = os.path.getmtime(mfile)
                    if m2 != mt: mt = m2; cur = jread(mfile, {}); model = jread(os.path.join(D, 'models', 'rescore_v%d.json' % cur['rescore'])) if cur.get('rescore') else None
                except OSError: model = None
                recent.append((ft, b)); moving = mo(rgb, roi, ft)
                idle = gate and not moving and ft - mo.last > 1.5 and now - last_det < 4   # ماكو حركة قرب الخط: نرتاح (المسارات تبقى مثل ما هي)
                if idle:
                    st['idle'] += 1; raw, ended, crossings = [], [], []
                else:
                    last_det = now; t0 = time.time()
                    if roi != (0.0, 0.0, 1.0, 1.0):   # نقص المنطقة حول الخط ونكبّرها للكاشف، ونرجّع المربعات لمكانها بالصورة الكاملة
                        H0, W0 = rgb.shape[:2]; x0, y0, x1, y1 = int(roi[0] * W0), int(roi[1] * H0), int(roi[2] * W0), int(roi[3] * H0)
                        fx, fy = (x1 - x0) / W0, (y1 - y0) / H0
                        raw = [(roi[0] + d[0] * fx, roi[1] + d[1] * fy, roi[0] + d[2] * fx, roi[1] + d[3] * fy, d[4]) for d in det(rgb[y0:y1, x0:x1])]
                    else: raw = det(rgb)
                    det_ms.append(1000 * (time.time() - t0))
                    shown = [(d[0], d[1], d[2], d[3], rescore(model, d[4], d)) for d in raw]
                    ended, crossings = tr.update(shown, ft)
                dets = [] if idle else shown
                # عبور ثقته مو عالية: سؤال للمستخدم (الأهم، لأنه يغيّر العدّ)، والعدّة تنتظر جوابه. البقية: وحدة كل 10 ث بالأكثر وما نكرر نفس المكان
                for trk, dr, t in crossings:
                    ver = trk.conf() >= hi and random.random() < verify   # عدّة واثقة: نسأل عن قسم منها حتى نتأكد ونتعلّم («لا» تشيلها)
                    qid = 'q%d_%d' % (int(t * 1000), trk.id) if trk.conf() < hi or ver else None
                    say({'cross': {'track': trk.id, 'dir': dr, 't': round(t, 2), 'p': round(trk.conf(), 3), 'box': [round(v, 4) for v in trk.box], 'qid': qid}})
                    if qid:
                        q = {'qid': qid, 't': round(t, 2), 'box': [round(v, 4) for v in trk.box], 'p': round(trk.conf(), 3), 'raw': None, 'cross': dr, 'track': trk.id, 'verify': ver}
                        img = next((fb for ff, fb in recent if ff == trk.t), b); q['t'] = round(trk.t, 2)   # الصورة اللي انشافت بيها الكرتونة بهذا المربع
                        recent_q.append((now, q['box'])); threading.Thread(target=save_q, args=(img, q), daemon=True).start()
                if now - last_q > 10:
                    for d, rd in zip(dets, raw):
                        if min(lo, 0.15) <= d[4] < hi and all(iou(d, bx) < 0.5 for tq, bx in recent_q if now - tq < 3600):
                            q = {'qid': 'q%d_%d' % (int(now * 1000), len(recent_q)), 't': round(ft, 2), 'box': [round(v, 4) for v in d[:4]], 'p': round(d[4], 3), 'raw': round(rd[4], 3)}
                            recent_q.append((now, q['box'])); last_q = now; threading.Thread(target=save_q, args=(rgb, q), daemon=True).start(); break
                for trk in ended:
                    if trk.cross: say({'end': {'track': trk.id, 'p': round(trk.conf(), 3)}})
                st['an'].append(time.time()); delays.append(time.time() - ft)
                # العرض المباشر (طلب المستخدم 2026-12-07: «يعد مباشر ويحدد عليهن»): بس والصفحة مفتوحة، بعد كل صورة تنحلل.
                # لكل مسار: المربع + ثقته + آخر عبور (دخل/طلع) + سرعته، حتى الصفحة ترسم المربع على الصورة الأحدث وتگول «انحسبت» لحظة العبور
                if live_st['on'] and now - last_live > 0.1:
                    last_live = now
                    try:
                        jwrite(os.path.join(D, 'live.json'), {'t': ft, 'idle': bool(idle), 'dets': [[round(v, 4) for v in d] for d in shown],
                               'tracks': [[t2.id] + [round(v, 4) for v in t2.box] + [round(t2.conf(), 3), t2.cross[-1][0] if t2.cross else ''] for t2 in tr.tracks if not t2.miss],
                               'gap': round(1.0 / max(0.5, rate_an()), 3) if not idle else 0})
                    except OSError: pass
            except Exception as e:
                say({'log': 'خطأ بالتحليل: %s' % str(e)[:160]}); time.sleep(0.5)
        if now - last_hb >= 1:
            last_hb = now
            c1, m1 = me(None); c2, m2 = ffu(st['ffproc']) if st['ffproc'] else (None, None)
            say({'hb': {'t': round(now, 2), 'up': st['up'], 'in_fps': rate(st['in']), 'an_fps': rate(st['an']), 'delay': round(max(delays), 2) if delays else None,
                        'delay_avg': round(sum(delays) / len(delays), 2) if delays else None, 'det_ms': round(sum(det_ms) / len(det_ms)) if det_ms else None,
                        'dropped': st['dropped'], 'reconnects': st['reconnects'], 'freezes': st['freezes'], 'err': st['err'], 'size': [st['w'], st['h']],
                        'cpu': c1, 'mem': m1, 'ff_cpu': c2, 'ff_mem': m2, 'tracks': len(tr.tracks), 'idle': st['idle'], 'roi': [round(v, 3) for v in roi],
                        'prov': det.prov, 'prov_why': det.why, 'prov_ms': det.ms, 'an_cap': an_cap}})


# ======================= داخل الجسر: المشرف، المقاطع، الأسئلة، التقارير، التعلّم =======================
class Counter:
    def __init__(self, here, ffmpeg, bundle, cam_cfg, log):
        """cam_cfg(cam_id) -> (src_sub, src_main, is_file, hwaccel) أو None. log(msg) يكتب بسجل البث."""
        self.D = os.path.join(here, 'count'); self.FF, self.bundle, self.cam_cfg, self.log = ffmpeg, bundle, cam_cfg, log
        for d in ('review', 'clips', 'ring', 'models'): os.makedirs(os.path.join(self.D, d), exist_ok=True)
        self.here = here; self.lock = threading.RLock(); saved = jread(self.p('settings.json'), {}) or {}
        if saved and 'mode' not in saved:   # (خلل ميداني 2026-12-07: «بعده على الخط القديم» وعدّ صفر): إعداد قديم بلا طريقة = نقص الرف (قرار المستخدم)
            saved['mode'] = 'shelf'; jwrite(self.p('settings.json'), saved)
        self.S = {**DEFAULTS, **saved}
        self.hb, self.wp, self.rec, self.gen = {}, None, None, 0
        self.sup = {'worker_restarts': 0, 'rec_restarts': 0, 'clips_failed': 0, 'last_hb': 0.0, 'started': time.time()}
        self.pending = {}   # track -> عبورات تنتظر نهاية المسار (حتى نعرف ثقته الكاملة)
        self.clipq = collections.deque(); self.ru = Usage(); self.wu = Usage()
        self.soak = jread(self.p('soak.json'), None)
        self.ai_err, self.ai_fail = '', {}
        self.fix_lock = threading.Lock()
        for fn in (self.supervise, self.recorder, self.clipper, self.housekeep, self.soak_loop, self.shelf_ai_loop): threading.Thread(target=fn, daemon=True).start()

    def p(self, *a): return os.path.join(self.D, *a)

    # ---------- الإعداد ----------
    def model_path(self):
        for fp in [os.path.join(self.here, 'count_model.onnx')] + ([os.path.join(self.bundle, 'count_model.onnx')] if self.bundle else []):
            if os.path.exists(fp): return fp
        return None

    def set(self, upd):
        ok = {k: v for k, v in (upd or {}).items() if k in DEFAULTS}
        if 'line' in ok and ok['line'] is not None:
            l = [float(v) for v in ok['line']][:4]
            if len(l) != 4 or not all(0 <= v <= 1 for v in l) or math.hypot(l[2] - l[0], l[3] - l[1]) < 0.03: raise ValueError('الخط غير صالح')
            ok['line'] = l
        if 'in_side' in ok: ok['in_side'] = 1 if int(ok['in_side']) >= 0 else -1
        if 'fps' in ok: ok['fps'] = max(3, min(5, int(ok['fps'])))
        if 'q_per_day' in ok: ok['q_per_day'] = max(1, min(200, int(ok['q_per_day'])))
        if 'retrain_at' in ok: ok['retrain_at'] = max(20, min(5000, int(ok['retrain_at'])))
        if 'verify' in ok: ok['verify'] = max(0.0, min(1.0, float(ok['verify'])))
        if ok.get('enabled', self.S.get('enabled')) and ok.get('mode', self.S.get('mode')) != 'shelf' and not ok.get('line') and not self.S.get('line'): ok['line'], ok['in_side'] = list(DEFAULT_LINE), -1   # ضغطة وحدة: خط جاهز
        if 'mode' in ok and ok['mode'] not in ('line', 'shelf'): raise ValueError('طريقة العد غير معروفة')
        if 'hours' in ok and not re.fullmatch(r'\d\d:\d\d-\d\d:\d\d', str(ok['hours'])): raise ValueError('أوقات الدوام مثل 08:00-22:00')
        with self.lock:
            old = dict(self.S); self.S.update(ok); jwrite(self.p('settings.json'), self.S)
        if any(old.get(k) != self.S.get(k) for k in ('enabled', 'cam', 'stream', 'fps', 'line', 'in_side', 'hi', 'lo', 'classes', 'threads', 'mode')): self.restart('settings')
        return self.S

    def restart(self, why):
        self.gen += 1
        for pr in (self.wp, self.rec):
            try: pr and pr.kill()
            except Exception: pass

    def active(self):   # عملية التحليل والتسجيل: بس بطريقة «عبور الخط». طريقة «نقص الرف» تعتمد على محرك مرصاد بالجدار نفسه
        return bool(self.S.get('enabled') and self.S.get('mode') != 'shelf' and self.S.get('cam') and self.cam_cfg(self.S['cam'], int(self.S.get('stream') or 2)))

    # ---------- طريقة «نقص الرف + الإيد» (طلب المستخدم 2026-12-07: «الاثنين سوا»، «كم علبة طلعت باليوم») ----------
    # بكاميرا الإكسسوار العلب صغيرة وملزوگة ببعض (رفوف معلّقة ورا زجاج): ولا كاشف جاهز يشوفها وحدة وحدة، حتى الأقوى (جرّبناها على صورة الكاميرا).
    # فنعدّ من محرك مرصاد اللي يشتغل على الكاميرا بالجدار: «شيل» = إيد أو شخص وصل للرف وبعدها مكان ناقص. كل حالة = علبة طلعت،
    # إلا اللي رجعت، أو صحّحتها ✗ (ماكو شي صار)، أو انگال عنها «غلط». shelf_src يعطيه الجسر: سطور الحالات من الذاكرة (بلا قرص)
    shelf_src = None
    shelf_scales = None   # (2026-12-08) الموازين المربوطة بنفس الكاميرا (للمقارنة فقط: ما تغيّر العدّ لحد ما نجربها بالمحل)
    SHELF_KINDS = ('removal', 'night', 'weak')
    # العدّ الذكي (طلب المستخدم 2026-12-07: «أعلى تقنية تحسب وتشوف شيل الإيد»): لكل شيل، الذكاء المحلي (Ollama على نفس الحاسبة) يشوف
    # نفس المكان قبل وبعد كصورتين منفصلتين + لحظة الإيد، ويجاوب سؤال ضيّق: كم علبة نقصت هنا؟ (البحث: السؤال عن نفس المكان نزّل
    # الإنذارات الكاذبة من 93% إلى 12%). إذا اتفق وية تقدير المساحة ينحسب وحده؛ إذا اختلف أو مو متأكد: «كم علبة طلعت؟» للمستخدم.
    # shelf_ai يعطيه الجسر: (مسار ملف الحالة) -> {'missing','in_hand','unsure','confidence','model','sec'}، أو None إذا ماكو ذكاء محلي
    shelf_ai = None
    trial = None   # الجسر: حالة تجربة النموذج الثاني (Molmo2 المضغوط) حتى تبين بالصفحة

    shelf_yield = None   # الجسر: True = الذكاء مشغول بحكم سرقة أو المستخدم يراجع = العدّ الذكي ينتظر (حكم السرقة أولى)
    AI_BACKOFF = (60, 300, 1800)   # (مراجعة 2026-12-08) خطأ مؤقت بـ Ollama كان يحرم الحالة من الذكاء للأبد بعد 3 محاولات: هسة يعيد بتمهّل

    def shelf_todo(self, A, day):
        F = jread(self.p('shelf_fix.json'), {}) or {}; now = time.time()
        def want(r):
            if r.get('cam') != self.S['cam'] or r.get('kind') not in self.SHELF_KINDS or not r.get('_fp') or r.get('fmem'): return False
            if DAY(float(r.get('t_start') or 0)) != day or r['id'] in A or r['id'] in F: return False
            if r.get('status') in ('returned', 'moved') or r.get('resolution') in ('returned', 'false') or r.get('truth') == 'false': return False   # ما نضيّع وقت الذكاء
            k, t = self.ai_fail.get(r['id'], (0, 0))
            return not k or now - t >= self.AI_BACKOFF[min(k, len(self.AI_BACKOFF)) - 1]
        return sorted((r for r in (self.shelf_src() or []) if want(r)), key=lambda r: -(r.get('t_start') or 0))

    def shelf_ai_loop(self):
        while True:
            time.sleep(1.5)
            try:
                if not (self.shelf_ai and self.shelf_src and self.S.get('enabled') and self.S.get('mode') == 'shelf' and self.S.get('cam')): continue
                if self.shelf_yield and self.shelf_yield(): continue
                A = jread(self.p('shelf_ai.json'), {}) or {}
                for k in [k for k, (_, t) in self.ai_fail.items() if time.time() - t > 2 * 86400]: self.ai_fail.pop(k, None)
                todo = self.shelf_todo(A, DAY(time.time()))
                if not todo: continue
                r = todo[0]
                try: v = self.shelf_ai(r['_fp'])
                except Exception as e:
                    k = self.ai_fail.get(r['id'], (0, 0))[0] + 1; self.ai_fail[r['id']] = (k, time.time())
                    self.ai_err = str(e)[:160]; self.log('[عدّاد] العدّ الذكي ما اشتغل (%d): %s' % (k, self.ai_err)); time.sleep(5); continue
                if v is None: self.ai_err = 'off'; time.sleep(20); continue
                self.ai_fail.pop(r['id'], None)
                A = jread(self.p('shelf_ai.json'), {}) or {}; old = time.time() - 40 * 86400
                A = {k: x for k, x in A.items() if (x.get('t') or 0) > old}; A[r['id']] = {**v, 't': time.time()}; jwrite(self.p('shelf_ai.json'), A); self.ai_err = ''
            except Exception as e: self.ai_err = str(e)[:160]; time.sleep(5)

    @staticmethod
    def ai_n(v):
        """عدد الذكاء: الناقص من الرف، أو اللي بالإيد إذا شافها أكثر (العلبة الثانية تكون مخفية ورا الأولى، بس الإيد تطلع ماسكتهن)"""
        try: m, h = int(v.get('missing') or 0), int(v.get('in_hand') if v.get('in_hand') is not None else -1)
        except Exception: return 0
        return max(m, h)

    @staticmethod
    def _area(b):
        try: return max(0.0, float(b['w'])) * max(0.0, float(b['h']))
        except Exception: return 0.0

    def shelf_n(self, j):
        """المستخدم يصحّح عدد العلب بحالة وحدة (مثلاً شال 3 سوا). 0 = ماكو علبة."""
        cid = str(j.get('id') or '')[:80]; n = int(j.get('n'))
        if not cid or not 0 <= n <= 50: raise ValueError('العدد غير صالح')
        with self.fix_lock:   # جوابين بنفس اللحظة (تبويبين، أو «−» وجواب) ما يمسح واحد الثاني
            F = jread(self.p('shelf_fix.json'), {}) or {}; F.pop(cid, None); F[cid] = n
            while len(F) > 5000: F.pop(next(iter(F)))   # الأقدم أول (الترتيب محفوظ)
            jwrite(self.p('shelf_fix.json'), F, safe=True)
        return n

    @staticmethod
    def shelf_back(r):
        return r.get('status') in ('returned', 'moved') or r.get('resolution') in ('returned', 'false') or r.get('truth') == 'false'

    def shelf_unit(self, mine, F, zone=None):
        """حجم العلبة الوحدة بهالكاميرا (مراجعة 2026-12-08: كان يتسمّم من حالات «غير مؤكد» صغيرة وتنبيهات ✗ كبيرة ومن كل الأيام،
        وحالة جديدة تغيّر أرقام حالات قديمة). هسة: آخر 14 يوم، بس «شيل» حقيقي (مو غير مؤكد، مو راجع، مو ✗)، بنفس المكان إذا عنده 5،
        وإلا كل الكاميرا، ونشيل الشاذ (IQR). تصحيحك «1» يغلب. أقل من 5 = ما نعرف (كل حالة علبة وحدة)."""
        t0 = time.time() - 14 * 86400; ok = lambda r: isinstance(r.get('box'), dict) and float(r.get('t_start') or 0) >= t0 and not self.shelf_back(r)
        one = [r for r in mine if ok(r) and F.get(r['id']) == 1 and r.get('kind') != 'missed']
        base = [r for r in mine if ok(r) and r.get('kind') == 'removal' and r['id'] not in F]
        inz = lambda L: [r for r in L if r.get('zone_name') == zone] if zone else []
        # (مراجعة 2026-12-08) جواباتك «1» بنفس المكان أول، بعدين شيل المكان، بعدين الكاميرا كلها (كانت «1» من مكان ثاني بعلب أكبر تغلب)
        for L, need, answered in ((inz(one), 3, True), (inz(base), 5, False), (one, 3, True), (base, 5, False)):
            a = sorted(x for x in (self._area(r.get('box')) for r in L) if x > 0)
            if len(a) < need: continue
            if answered: return a[len(a) // 2]
            q1, q3 = a[len(a) // 4], a[(3 * len(a)) // 4]; k = [x for x in a if q1 - 1.5 * (q3 - q1) <= x <= q3 + 1.5 * (q3 - q1)] or a
            return k[len(k) // 2]
        return 0

    def shelf_report(self, day):
        cam = self.S.get('cam'); rows = []
        try: rows = list(self.shelf_src() or []) if self.shelf_src else []
        except Exception: rows = []
        mine = [r for r in rows if r.get('cam') == cam]; F = jread(self.p('shelf_fix.json'), {}) or {}
        items, A, acc = [], (jread(self.p('shelf_ai.json'), {}) or {}) if self.shelf_ai else {}, {'ai': [0, 0], 'area': [0, 0]}
        units = {}; now = time.time(); EST = jread(self.p('shelf_est.json'), {}) or {}; est_new = False
        for r in mine:
            missed = r.get('kind') == 'missed' and r.get('truth') == 'removal'   # «فات النظام: شيل» من المستخدم = علبة طلعت
            if (r.get('kind') not in self.SHELF_KINDS and not missed) or DAY(float(r.get('t_start') or 0)) != day: continue
            if r.get('fmem'): continue   # نفس غلط علّمته ✗ قبل بنفس المكان والشكل: مو شيل أبد
            weak = r.get('kind') == 'weak' and r.get('truth') != 'weak'   # المحرك نفسه گال «غير مؤكد»
            z = r.get('zone_name') or ''
            if z not in units: units[z] = self.shelf_unit(mine, F, z)
            unit = units[z]; a = self._area(r.get('box'))
            est = 1 if missed else (max(1, min(9, round(a / unit))) if unit and a > 1.7 * unit else 1)
            # (مراجعة 2026-12-08) حجم العلبة يتعلّم مع كل حالة جديدة، فتقدير حالة قديمة كان يتغيّر (العدد ينزل وسؤال يرجع): أول تقدير ينثبت
            if r['id'] in EST: est = EST[r['id']][0]
            else: EST[r['id']] = [est, now]; est_new = True
            v = A.get(r['id']); nai = self.ai_n(v) if v else None; sure = bool(v) and not v.get('unsure') and float(v.get('confidence') or 0) >= 0.6
            if r['id'] in F:
                n, ask = F[r['id']], False
                if v: acc['ai'][1] += 1; acc['ai'][0] += int(nai == n); acc['area'][1] += 1; acc['area'][0] += int(est == n)
            elif r.get('truth') and r.get('truth') != 'false': n, ask = est if est == 1 or (v and sure and nai == est) else 1, est > 1 and not (v and sure and nai == est)
            elif weak:   # «غير مؤكد» ما ينحسب إلا إذا الذكاء متأكد إنه طلع شي، وإلا نسألك وما نحسبه لحد ما تجاوب
                n, ask = (nai, False) if (v and sure and nai and nai > 0) else (0, True)
            elif v and sure and nai == est: n, ask = est, False   # دليلين مستقلين اتفقوا = ينحسب وحده
            elif v or est > 1: n, ask = 1, True   # اختلفوا، أو الحجم وحده يگول أكثر من علبة: نحسبها وحدة مؤقتاً ونسألك (ما ننفخ العدد)
            else: n, ask = 1, False
            back = (F[r['id']] == 0) if r['id'] in F else self.shelf_back(r)   # (مراجعة 2026-12-08) رقمك الأخير يغلب: «−» لصفر بالغلط ثم «+» يرجّعها
            items.append({'id': r['id'], 't': r.get('t_start'), 'zone': z, 'status': r.get('status'), 'resolution': r.get('resolution'), 'kind': r.get('kind'),
                          'truth': r.get('truth') or '', 'img': r.get('img') or '', 'box': r.get('box') if isinstance(r.get('box'), dict) else None, 'weak': weak,
                          'n': n if not back else 0, 'est': r['id'] not in F and est > 1, 'out': not back and n > 0, 'wait': r.get('status') == 'pending' and not back,
                          'ask': ask and not back, 'fixed': r['id'] in F, 'area': est,
                          'ai_fail': bool(self.ai_fail.get(r['id'])) and not v,
                          'ai': {'n': nai, 'sure': sure, 'hand': v.get('in_hand'), 'conf': v.get('confidence'), 'model': v.get('model'), 'sec': v.get('sec')} if v else None})
        if est_new:
            try: jwrite(self.p('shelf_est.json'), {k: v for k, v in EST.items() if now - (v[1] or 0) < 3 * 86400})
            except Exception: pass
        items.sort(key=lambda x: -(x['t'] or 0)); out = [x for x in items if x['out']]
        try: sc = list(self.shelf_scales(cam, day) or []) if self.shelf_scales else []
        except Exception: sc = []
        for x in items:   # الميزان شاف شيل بنفس الوقت تقريباً (من 20 ث قبل الحالة لـ 40 ث بعدها): نحط رقمه يمّها كدليل ثاني
            t = float(x['t'] or 0); m = [n for s_ in sc for tt, n in s_['ev'] if t - 20 <= tt <= t + 40]
            x['scale_n'] = sum(m) if m else None
        return {'day': day, 'scales': [{k: s_[k] for k in ('id', 'name', 'online', 'calibrated', 'out')} for s_ in sc], 'out': sum(x['n'] for x in out), 'events': len(out), 'wait': sum(x['n'] for x in out if x['wait']), 'sure': sum(x['n'] for x in out if x['truth']),
                'unjudged': sum(1 for x in out if not x['truth']), 'back': sum(1 for x in items if not x['out'] and not x['ask']), 'items': items[:200],
                'cam_today': sum(1 for r in mine if DAY(float(r.get('t_start') or 0)) == day), 'unit': round(units.get('', 0) or (max(units.values()) if units else 0), 6), 'ask': sum(1 for x in items if x['ask']),
                'ai_state': ('off' if not self.shelf_ai else 'off' if self.ai_err == 'off' else ('err' if self.ai_err else 'on')), 'ai_err': self.ai_err if self.ai_err != 'off' else '',
                'ai_wait': sum(1 for x in items if x['out'] and not x['ai'] and not x['fixed'] and not x['ai_fail'] and not x['truth']),
                'ai_failed': sum(1 for x in items if x['ai_fail']), 'acc': acc,
                'trial': self.trial() if self.trial else None}

    # ---------- مشرف عملية التحليل (المراقب: إذا علّگت أو سكتت 20 ث نعيد تشغيلها هي بس) ----------
    def supervise(self):
        while True:
            if not self.active(): self.hb = {}; time.sleep(2); continue
            cc = self.cam_cfg(self.S['cam'], int(self.S.get('stream') or 2)); g = self.gen; mp = self.model_path()
            if not mp and not os.environ.get('MIRSAD_COUNT_FAKE'): self.hb = {'err': 'ملف نموذج الكراتين (count_model.onnx) ناقص'}; time.sleep(10); continue
            # الإعداد (بيه رابط البث بكلمة سر جهاز التسجيل) ينطي للعملية من الأنبوب، ما ينكتب بملف
            wcfg = json.dumps({'src': cc[0], 'is_file': cc[2], 'hwaccel': cc[3], 'ffmpeg': self.FF, 'model': mp, 'dir': self.D, 'settings': self.S}) + '\n'
            args = [sys.executable, '--count-worker', '-'] if self.bundle else [sys.executable, os.path.abspath(__file__), '--count-worker', '-']
            t0 = time.time()
            try:
                p = self.wp = own(subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN | LOWPRI))
                p.stdin.write(wcfg.encode()); p.stdin.close()
            except Exception as e:
                self.hb = {'err': str(e)[:160]}; time.sleep(5); continue
            last = [time.time()]; errs = collections.deque(maxlen=10)
            threading.Thread(target=lambda: [errs.append(l[:200]) for l in iter(p.stderr.readline, b'')], daemon=True).start()
            def wd():
                while p.poll() is None:
                    time.sleep(2)
                    if time.time() - last[0] > 20 or g != self.gen:
                        if g == self.gen: self.log('[عدّاد] التحليل علّگ (ساكت 20 ث)، أعيد تشغيله هو بس')
                        try: p.kill()
                        except Exception: pass
            threading.Thread(target=wd, daemon=True).start()
            for ln in iter(p.stdout.readline, b''):
                last[0] = time.time()
                try: m = json.loads(ln)
                except Exception: continue
                try: self.on_msg(m)
                except Exception as e: self.log('[عدّاد] %s' % e)
            p.wait()
            if g != self.gen: continue
            self.sup['worker_restarts'] += 1; e = b''.join(errs).decode('utf-8', 'replace').strip().splitlines()
            self.log('[عدّاد] عملية التحليل طلعت بعد %d ث%s — تنعاد بعد 3 ث' % (time.time() - t0, (' — ' + e[-1][:160]) if e else ''))
            self.soak_note('worker_restarts'); time.sleep(3)

    def on_msg(self, m):
        if 'hb' in m:
            h = m['hb']; cpu, mem = self.wu(self.wp); h['cpu'], h['mem'] = cpu if cpu is not None else h.get('cpu'), mem if mem is not None else h.get('mem')
            old = self.hb; self.hb = h; self.sup['last_hb'] = time.time()
            for k in ('reconnects', 'freezes'):
                if h.get(k, 0) > (old.get(k, 0) or 0) and old: self.soak_note(k)
            self.soak_sample(h)
        elif 'log' in m: self.log('[عدّاد] ' + m['log'])
        elif 'cross' in m:
            c = m['cross']; self.pending.setdefault(c['track'], []).append(c)
            threading.Timer(6.0, self.settle, args=(c['track'], None)).start()   # مسار طويل: ما ننتظر نهايته أكثر من 6 ث
        elif 'end' in m: self.settle(m['end']['track'], m['end']['p'])
        elif 'q' in m: self.q_add(m['q'])

    def settle(self, track, p_end):
        """الحسم: ثقة عالية = عدّة مؤكدة. وسط = «تنتظر جوابك» (ما ننحزر). واطئة = ما تنحسب."""
        with self.lock: L = self.pending.pop(track, None)
        if not L: return
        hi, lo = float(self.S['hi']), float(self.S['lo'])
        for c in L:
            p = max(c['p'], p_end or 0); st = 'ok' if p >= hi else 'ask' if p >= lo else 'low'   # «low» ما تنحسب ولا تنعرض، بس إذا جاوبت سؤالها «نعم» تنحسب
            ev = {'id': 'e%d_%d' % (int(c['t'] * 1000), track), 't': c['t'], 'cam': self.S['cam'], 'dir': c['dir'], 'p': round(p, 3), 'status': st, 'box': c['box'],
                  'outside': not in_hours(c['t'], self.S['hours'], self.S['off_days'])}
            if c.get('qid'): ev['qid'] = c['qid']
            jl_add(self.p('events.jsonl'), ev)
            if st != 'low': self.clipq.append(ev)

    # ---------- المقاطع: نسخة من البث الرئيسي بلا إعادة ترميز ----------
    def recorder(self):
        while True:
            if not self.active(): time.sleep(2); continue
            cc = self.cam_cfg(self.S['cam'], int(self.S.get('stream') or 2)); g = self.gen; rd = self.p('ring')
            for f in os.listdir(rd):
                try: os.remove(os.path.join(rd, f))
                except OSError: pass
            inp = ['-re', '-stream_loop', '-1', '-i', cc[1]] if cc[2] else ['-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', cc[1]]
            args = [self.FF, '-nostdin', '-loglevel', 'error', *inp, '-map', '0:v:0', '-c', 'copy', '-f', 'segment', '-segment_time', '2', '-segment_wrap', '60',
                    '-reset_timestamps', '1', '-segment_format', 'mpegts', os.path.join(rd, 's%02d.ts')]
            t0 = time.time()
            try: p = self.rec = own(subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NOWIN))
            except Exception as e: self.log('[عدّاد] المسجّل ما اشتغل: %s' % e); time.sleep(5); continue
            errs = collections.deque(maxlen=6)
            threading.Thread(target=lambda: [errs.append(l[:200]) for l in iter(p.stderr.readline, b'')], daemon=True).start()
            while p.poll() is None:   # المراقب: ماكو مقطع جديد 30 ث = المسجّل علّگ
                time.sleep(3)
                if g != self.gen: p.kill(); break
                newest = max([os.path.getmtime(os.path.join(rd, f)) for f in os.listdir(rd) if f.endswith('.ts')] or [t0])
                if time.time() - newest > 30:
                    self.log('[عدّاد] تسجيل المقاطع متجمّد 30 ث، أعيد تشغيله'); p.kill(); break
            p.wait()
            if g == self.gen:
                self.sup['rec_restarts'] += 1; self.soak_note('rec_restarts')
                e = b''.join(errs).decode('utf-8', 'replace').strip().splitlines()
                self.log('[عدّاد] تسجيل المقاطع وقف بعد %d ث%s — يرجع بعد 3 ث' % (time.time() - t0, (' — ' + e[-1][:160]) if e else ''))
                time.sleep(3)

    def clipper(self):
        while True:
            if not self.clipq: time.sleep(1); continue
            ev = self.clipq[0]; post, pre = int(self.S['post']), int(self.S['pre'])
            if time.time() < ev['t'] + post + 4: time.sleep(0.5); continue
            self.clipq.popleft()
            try:
                rd = self.p('ring'); segs = sorted(((os.path.getmtime(os.path.join(rd, f)), f) for f in os.listdir(rd) if f.endswith('.ts')))
                segs = segs[:-1]   # الأحدث بعده ينكتب
                use = [f for mt, f in segs if ev['t'] - pre <= mt <= ev['t'] + post + 6]
                out = self.p('clips', ev['id'] + '.mp4')
                if not use: raise RuntimeError('ماكو مقاطع بالحلقة')
                r = subprocess.run([self.FF, '-nostdin', '-loglevel', 'error', '-y', '-i', 'concat:' + '|'.join(os.path.join(rd, f) for f in use), '-c', 'copy', '-movflags', '+faststart', out],
                                   capture_output=True, timeout=60, creationflags=NOWIN)
                if r.returncode or not os.path.exists(out): raise RuntimeError(r.stderr.decode('utf-8', 'replace')[-160:])
            except Exception as e:
                self.sup['clips_failed'] += 1; self.log('[عدّاد] ما انسوى مقطع العدّة %s: %s' % (ev['id'], e))

    # ---------- الأسئلة ----------
    def q_add(self, q):
        q['state'] = 'new'; q['cam'] = self.S['cam']; jl_add(self.p('questions.jsonl'), q)

    def q_all(self):
        Q, A = {}, {}
        for q in jl_read(self.p('questions.jsonl')): Q[q['qid']] = q
        for a in jl_read(self.p('answers.jsonl')): A[a['qid']] = a
        return Q, A

    def q_next(self):
        Q, A = self.q_all(); today = DAY(time.time())
        done_today = sum(1 for a in A.values() if a.get('day') == today and a.get('kind') != 'add_live')
        left = max(0, int(self.S['q_per_day']) - done_today)
        open_ = [q for q in Q.values() if q['qid'] not in A and os.path.exists(self.p('review', q['qid'] + '.jpg'))]
        if not left or not open_: return {'q': None, 'left': left, 'open': len(open_), 'answered': len(A)}
        asked = [a['box'] for a in A.values() if a.get('box')]
        q = max(open_, key=lambda q: (q_priority(q, asked), q['t']))
        return {'q': q, 'left': left, 'open': len(open_), 'answered': len(A)}

    def q_answer(self, j):
        Q, A = self.q_all(); qid = str(j.get('qid', '')); ans = j.get('ans')
        if ans == 'add_live':   # «أضف كرتونة فاتته» على الصورة الحية هسة
            src = self.p('live.bmp')
            if not os.path.exists(src): raise ValueError('ماكو صورة حية')
            qid = 'a%d' % int(time.time() * 1000); jp = self.p('review', qid + '.jpg')
            subprocess.run([self.FF, '-nostdin', '-loglevel', 'error', '-y', '-i', src, '-q:v', '3', jp], timeout=20, creationflags=NOWIN)
            q = {'qid': qid, 't': time.time(), 'box': None, 'p': None, 'cam': self.S['cam'], 'state': 'live'}; jl_add(self.p('questions.jsonl'), q)
        else:
            q = Q.get(qid)
            if not q or ans not in ('yes', 'no', 'adj', 'add', 'skip'): raise ValueError('سؤال غير معروف')
        boxes = [[round(min(1, max(0, float(v))), 4) for v in b][:4] for b in (j.get('boxes') or [])][:20]
        a = {'qid': qid, 'ans': ans, 'kind': ans, 'day': DAY(time.time()), 't': time.time(), 'p': q.get('p'), 'box': q.get('box'), 'boxes': boxes, 'test': is_test(qid)}
        jl_add(self.p('answers.jsonl'), a)
        if q.get('cross') or qid.startswith('q'):   # عدّة «تنتظر جوابك» تنحسم بالجواب
            for ev in self.events():
                if ev.get('qid') == qid and ev['status'] in ('ask', 'low', 'no', 'ok'):
                    nst = 'ok' if ans in ('yes', 'adj') else 'no' if ans == 'no' else ev['status']
                    jl_add(self.p('event_fix.jsonl'), {'id': ev['id'], 'status': nst, 't': time.time()})
                    if nst == 'ok' and not ev.get('clip') and time.time() - ev['t'] < 60: self.clipq.append(ev)   # الحلقة بعدها بيها المقطع
        threading.Thread(target=self.maybe_train, daemon=True).start()
        return a

    # ---------- العدّات والتقارير ----------
    def events(self, day=None):
        fix = {f['id']: f['status'] for f in jl_read(self.p('event_fix.jsonl'))}; out = []
        for e in jl_read(self.p('events.jsonl')):
            if day and DAY(e['t']) != day: continue
            if e['id'] in fix: e['status'] = fix[e['id']]
            e['clip'] = os.path.exists(self.p('clips', e['id'] + '.mp4')); out.append(e)
        return out

    def manual(self): return jread(self.p('manual.json'), {}) or {}

    def set_manual(self, j):
        day = str(j.get('day', ''))
        if not re.fullmatch(r'\d{4}-\d\d-\d\d', day): raise ValueError('اليوم غير صالح')
        M = self.manual(); r = M.get(day, {})
        for k in ('real_in', 'real_out', 'rec_in', 'rec_out'):
            if k in j: r[k] = None if j[k] in (None, '') else max(0, int(j[k]))
        M[day] = r; jwrite(self.p('manual.json'), M); return r

    def day_report(self, day):
        E = self.events(day); M = self.manual().get(day, {})
        n = lambda d, s='ok': sum(1 for e in E if e['dir'] == d and e['status'] == s)
        r = {'day': day, 'in': n('in'), 'out': n('out'), 'ask_in': n('in', 'ask'), 'ask_out': n('out', 'ask'), 'outside': [e['id'] for e in E if e.get('outside') and e['status'] != 'no'], **M}
        flags = []
        for d in ('in', 'out'):
            if M.get('rec_' + d) is not None and M['rec_' + d] != r[d]: flags.append('%s: النظام %d والسجلات %d (الفرق %+d)' % ('دخل' if d == 'in' else 'طلع', r[d], M['rec_' + d], r[d] - M['rec_' + d]))
        if r['outside']: flags.append('%d حركة برّه الدوام' % len(r['outside']))
        if r['ask_in'] + r['ask_out']: flags.append('%d عدّة تنتظر جوابك' % (r['ask_in'] + r['ask_out']))
        r['flags'] = flags
        if M.get('real_in') is not None or M.get('real_out') is not None:
            ri, ro = M.get('real_in') or 0, M.get('real_out') or 0
            r['err'] = round(100 * (abs(r['in'] - ri) * (M.get('real_in') is not None) + abs(r['out'] - ro) * (M.get('real_out') is not None)) / max(1, ri + ro), 1)
        return r

    def days(self, n=60):
        ds = sorted({DAY(e['t']) for e in jl_read(self.p('events.jsonl'))} | set(self.manual()) | {DAY(time.time())}, reverse=True)[:n]
        R = [self.day_report(d) for d in ds]; W = {}
        for r in R:
            if 'err' not in r: continue
            k = time.strftime('%G-W%V', time.strptime(r['day'], '%Y-%m-%d')); a = W.setdefault(k, {'week': k, 'diff': 0, 'real': 0, 'days': 0})
            a['diff'] += abs(r['in'] - (r.get('real_in') or 0)) * (r.get('real_in') is not None) + abs(r['out'] - (r.get('real_out') or 0)) * (r.get('real_out') is not None)
            a['real'] += (r.get('real_in') or 0) + (r.get('real_out') or 0); a['days'] += 1
        weeks = sorted(({**a, 'err': round(100 * a['diff'] / max(1, a['real']), 1), 'acc': round(100 - 100 * a['diff'] / max(1, a['real']), 1)} for a in W.values()), key=lambda a: a['week'])
        return {'days': R, 'weeks': weeks}

    # ---------- التعلّم ----------
    def models(self):
        cur = jread(self.p('models', 'current.json'), {}) or {}; V = []
        for f in sorted(os.listdir(self.p('models'))):
            mm = re.fullmatch(r'rescore_v(\d+)\.json', f)
            if mm: v = jread(self.p('models', f), {}) or {}; V.append({k: v.get(k) for k in ('v', 't', 'n_train', 'n_test', 'acc_new', 'acc_old', 'accepted', 'why')})
        return {'current': cur.get('rescore', 0), 'versions': sorted(V, key=lambda v: v['v'] or 0)}

    def rollback(self, v):
        v = int(v)
        if v and not os.path.exists(self.p('models', 'rescore_v%d.json' % v)): raise ValueError('ماكو هالنسخة')
        jwrite(self.p('models', 'current.json'), {'rescore': v, 't': time.time(), 'by': 'user'}); return self.models()

    def train_rows(self):
        rows = []
        for a in jl_read(self.p('answers.jsonl')):
            if a.get('ans') not in ('yes', 'no', 'adj') or a.get('p') is None or not a.get('box'): continue
            rows.append({'p': a['p'], 'box': a['box'], 'y': 0 if a['ans'] == 'no' else 1, 'test': a.get('test', is_test(a['qid'])), 'qid': a['qid']})
        return rows

    def maybe_train(self, force=False):
        """كل retrain_at جواب جديد: ندرّب بوقت الفراغ (التحليل نايم أو الحاسبة مرتاحة). ما يتبدّل إلا إذا صار أدق على المجموعة الثابتة."""
        if not self.lock.acquire(blocking=False): return None
        try:
            rows = self.train_rows(); M = self.models(); last_n = max([v['n_train'] + v['n_test'] for v in M['versions'] if v.get('n_train') is not None] or [0])
            if not force and len(rows) - last_n < int(self.S['retrain_at']): return None
            tr = [r for r in rows if not r['test']]; te = [r for r in rows if r['test']]
            v = max([x['v'] for x in M['versions']] or [0]) + 1
            rec = {'v': v, 't': time.time(), 'n_train': len(tr), 'n_test': len(te)}
            if len(te) < 20 or len({r['y'] for r in tr}) < 2:
                rec.update(accepted=False, why='الأجوبة بعدها قليلة (نحتاج 20 بالمجموعة الثابتة وأجوبة «نعم» و«لا» سوا)')
            else:
                w = fit_logit([feats(r['p'], r['box']) for r in tr], [r['y'] for r in tr])
                cur = jread(self.p('models', 'rescore_v%d.json' % M['current'])) if M['current'] else None
                a_new, a_old = acc({'w': w}, te), acc(cur, te)
                rec.update(w=w, acc_new=round(100 * a_new, 1), acc_old=round(100 * a_old, 1), accepted=a_new > a_old,
                           why='أدق على صور ما شافها' if a_new > a_old else 'ما صار أدق من الحالي، بقى القديم')
            jwrite(self.p('models', 'rescore_v%d.json' % v), rec)
            if rec['accepted']: jwrite(self.p('models', 'current.json'), {'rescore': v, 't': time.time(), 'by': 'train'})
            self.log('[عدّاد] تدريب النسخة %d: %s' % (v, rec['why'])); return rec
        finally: self.lock.release()

    # ---------- اختبار الـ24 ساعة ----------
    def soak_start(self, hours=24, cams=None):
        self.soak = {'start': time.time(), 'hours': hours, 'worker_restarts': 0, 'reconnects': 0, 'freezes': 0, 'rec_restarts': 0, 'hb_gap_max': 0.0,
                     'fps_sum': 0.0, 'fps_n': 0, 'delays': [], 'wall_gap_max': {}, 'wall_restarts0': cams() if cams else {}}
        jwrite(self.p('soak.json'), self.soak); return self.soak

    def soak_note(self, k):
        if self.soak and not self.soak.get('end'): self.soak[k] = self.soak.get(k, 0) + 1

    def soak_sample(self, h):
        s = self.soak
        if not s or s.get('end'): return
        if h.get('an_fps'): s['fps_sum'] += h['an_fps']; s['fps_n'] += 1
        if h.get('delay') is not None and int(time.time()) % 10 == 0: s['delays'] = (s['delays'] + [h['delay']])[-9000:]

    def soak_loop(self, wall=None):
        while True:
            time.sleep(5); s = self.soak
            if not s or s.get('end'): continue
            if self.active() and self.sup['last_hb']: s['hb_gap_max'] = round(max(s['hb_gap_max'], time.time() - self.sup['last_hb']), 1)
            if self.wall:
                for cid, age in self.wall().items():
                    if age is not None: s['wall_gap_max'][cid] = round(max(s['wall_gap_max'].get(cid, 0), age), 1)
            if time.time() - s['start'] >= s['hours'] * 3600: s['end'] = time.time(); s['result'] = self.soak_result()
            if int(time.time()) % 60 < 5: jwrite(self.p('soak.json'), s)
    wall = None

    def soak_result(self):
        s = self.soak or {}
        if not s: return None
        d = sorted(s.get('delays') or [0]); p95 = d[int(0.95 * (len(d) - 1))]; fps = s['fps_sum'] / s['fps_n'] if s.get('fps_n') else 0
        wg = max(s.get('wall_gap_max', {}).values() or [0])
        checks = [('التحليل ما سكت أكثر من 60 ث', s['hb_gap_max'] < 60), ('سرعة التحليل بالمعدل 3 صور/ث أو أكثر', fps >= 3 - 0.2),
                  ('تأخير التحليل (95%%) أقل من 2 ث (كان %.1f)' % p95, p95 < 2), ('ولا كاميرا بالجدار وگفت أكثر من 60 ث (أطول %.0f ث)' % wg, wg < 60)]
        return {'pass': all(c[1] for c in checks), 'checks': checks, 'fps': round(fps, 1), 'p95': p95, 'hours': round((time.time() - s['start']) / 3600, 1)}

    # ---------- تنظيف يومي ----------
    def housekeep(self):
        while True:
            time.sleep(600)
            try:
                lim = time.time() - int(self.S['keep_days']) * 86400
                for f in os.listdir(self.p('clips')):
                    fp = self.p('clips', f)
                    if os.path.getmtime(fp) < lim: os.remove(fp)
                lt = time.localtime()   # تدريب بوقت الفراغ: الليل (2 إلى 5)، والتحليل نفسه بعملية بأولوية واطئة
                if 2 <= lt.tm_hour < 5: self.maybe_train()
            except Exception: pass

    def state(self):
        cc = self.cam_cfg(self.S['cam'], int(self.S.get('stream') or 2)) if self.S.get('cam') else None
        return {'settings': self.S, 'active': self.active(), 'hb': self.hb, 'hb_age': round(time.time() - self.sup['last_hb'], 1) if self.sup['last_hb'] else None,
                'sup': self.sup, 'rec': {'up': bool(self.rec and self.rec.poll() is None), **dict(zip(('cpu', 'mem'), self.ru(self.rec) if self.rec and self.rec.poll() is None else (None, None)))},
                'model': bool(self.model_path()), 'today': self.day_report(DAY(time.time())), 'q': {k: v for k, v in self.q_next().items() if k != 'q'},
                'models': self.models(), 'soak': self.soak and {**{k: v for k, v in self.soak.items() if k not in ('delays',)}, 'now': self.soak_result()},
                'cam_ok': bool(cc), 'configured': bool(self.S.get('enabled') and self.S.get('cam') and (self.S.get('line') or self.S.get('mode') == 'shelf')),
                'shelf': self.shelf_report(DAY(time.time())) if self.S.get('mode') == 'shelf' else None, 'need': int(self.S['retrain_at']), 'rows': len(self.train_rows())}


if __name__ == '__main__' and '--count-worker' in sys.argv:
    worker_main(sys.argv[sys.argv.index('--count-worker') + 1:])
