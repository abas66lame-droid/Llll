#!/usr/bin/env python3
# ميزان مِرصاد (طلب المستخدم 2026-12-07: «لازم نبدي نجرب الميزان»؛ قراره: ميزان تحت كل علّاگة، والتجربة على علّاگة وحدة).
# القطعة (scale/mirsad_scale.ino: ESP32 + HX711 + خلية وزن) تنطي الوزن الخام 10 مرات بالثانية. هنا كل الحساب:
#   • نلكَه القطع بالشبكة (رسالة UDP «MIRSAD_SCALE?» على 47800) أو من عناوين بالإعدادات (cameras.json: "scales": ["192.168.1.50"])
#   • نسحب القراءات كل ثلث ثانية (GET /w?since=N) وما تضيع وحدة
#   • الوزن «ثابت» = تذبذب صغير قد تذبذب القطعة نفسها. يتغيّر وبعدين يثبت على مستوى جديد 1.5 ثانية = حدث؛ الإيد على العلّاگة = مو ثابت = ننتظر
#   • وزن العلبة الوحدة نتعلّمه منك مرة («شيل علبة وحدة هسة»)، وكل ما تصحّح يتعدّل. حدث = (التغيير ÷ وزن العلبة): قريب من رقم صحيح = أكيد،
#     بنص الطريق = «❓ كم علبة طلعت؟». شيل ورجوع بنفس الثواني (لمسة) = ولا شي
#   • ميلان بطيء (حرارة، زحف الخلية) ينبلع بهدوء، فما يصير حدث
#   • كل حدث وياه صورة الكاميرا المربوطة لحظة ما الإيد كانت على العلّاگة
import json, os, shutil, socket, statistics, threading, time, urllib.request, collections

def jread(fp, d=None):
    for f in (fp, fp + '.bak'):   # (مراجعة 2026-12-08) ملف انقطع وقت الحفظ (كهرباء) ينقرا من النسخة الاحتياطية: قبل كانت المعايرة تروح بصمت
        try: return json.load(open(f, encoding='utf-8'))
        except Exception: pass
    return d
def jwrite(fp, obj):
    tmp = fp + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False); f.flush(); os.fsync(f.fileno())
    if os.path.exists(fp):
        try: shutil.copyfile(fp, fp + '.bak')
        except OSError: pass
    for i in range(6):   # ويندوز: برنامج ثاني (مضاد فايروسات) ماسك الملف لحظة
        try: os.replace(tmp, fp); return
        except PermissionError:
            if i == 5: raise
            time.sleep(0.1 * (i + 1))
DAY = lambda t: time.strftime('%Y-%m-%d', time.localtime(t))

class Det:
    """كاشف الأحداث من الوزن الخام. unit_d = تغيّر الوزن الخام لما تطلع علبة وحدة (بإشارته)، None قبل المعايرة.
    (مراجعة 2026-12-08) النافذة بالثواني مو بعدد القراءات (لوحة HX711 بـ 80 قراءة/ث كانت تضيّع الشيل)، وتذبذب القطعة نتعلّمه بس من
    الفترات الهادئة: الإيد اللي تبقى على العلّاگة 25 ث كانت تكبّر «التذبذب» لحد ما علبة حقيقية تنبلع كأنها ميلان."""
    WS, HOLD = 0.7, 1.5
    def __init__(self, unit_d=None):
        self.unit_d = unit_d; self.win = collections.deque(); self.sds = collections.deque(maxlen=300); self.last_t = None
        self.base = None; self.cand = None; self.cand_t = 0.0; self.level = None; self.moving = False; self.move_t = 0.0
    def noise(self):
        if len(self.sds) < 10: return None
        return sorted(self.sds)[len(self.sds) // 5]   # أهدأ الفترات = تذبذب القطعة نفسها
    def small(self):
        n = self.noise() or 0
        return 0.35 * abs(self.unit_d) if self.unit_d else max(25 * n, 1.0)
    def feed(self, t, v):
        """قراءة وحدة. يرجّع حدث {'t','d','t0'} إذا الوزن انتقل لمستوى ثابت جديد، وإلا None."""
        if self.last_t is not None and t < self.last_t - 5:   # (مراجعة 2026-12-08) ساعة الحاسبة رجعت لورا (تصحيح الوقت): كان الميزان يطرش لحد ما
            self.last_t = None; self.win.clear(); self.cand = None   # الساعة توصل للوقت القديم (ساعة، أو سنة). المستوى (base) يبقى؛ التكرار يمنعه رقم القراءة
        if self.last_t is not None and t < self.last_t - 0.5: return None   # قراءات قديمة انعادت (القطعة غيّرت عنوانها): ما نحسبها مرتين
        self.last_t = t if self.last_t is None else max(self.last_t, t)
        self.win.append((t, float(v)))
        while len(self.win) > 4 and t - self.win[0][0] > self.WS: self.win.popleft()
        if len(self.win) < 4 or t - self.win[0][0] < self.WS * 0.6: return None
        vs = [x for _, x in self.win]; m = sum(vs) / len(vs); sd = statistics.pstdev(vs); n0 = self.noise()
        if n0 is None or sd <= 4 * n0: self.sds.append(sd); self.rej = 0   # الإيد (تذبذب كبير) ما تدخل بحساب تذبذب القطعة
        else:
            # (مراجعة 2026-12-08) التذبذب صار أعلى للأبد (مروحة، باب، ثلاجة جنبها): ولا فترة تنقبل فالتذبذب ما يتعلّم من جديد والعلّاگة
            # تبقى «✋ إيد» للأبد. إذا دقيقة ونص كلها مرفوضة (أطول من أي إيد) نقبل هالتذبذب الجديد
            self.rej = getattr(self, 'rej', 0) + 1
            if self.rej >= 900: self.sds.clear(); self.sds.extend([sd] * 10); self.rej = 0
        n = self.noise() or sd
        stable = sd <= max(4 * n, 0.04 * abs(self.unit_d) if self.unit_d else 0) + 1e-9
        if not stable:
            if not self.moving: self.moving, self.move_t = True, t
            self.cand = None; return None
        self.level = m
        if self.base is None: self.base = m; self.moving = False; return None
        d = m - self.base
        if abs(d) < self.small():
            self.base += 0.05 * (m - self.base); self.cand = None; self.moving = False; return None   # ميلان بطيء أو تذبذب: ينبلع
        if self.cand is None or abs(m - self.cand) > self.small() / 2: self.cand, self.cand_t = m, t; return None
        if t - self.cand_t < self.HOLD: return None
        ev = {'t': t, 'd': m - self.base, 't0': self.move_t if self.moving else self.cand_t}
        self.base, self.cand, self.moving = m, None, False
        return ev

class Scales:
    CALIB_S, RESTOCK_GAP = 180, 60
    def __init__(self, d, snap=None, log=lambda m: None, hosts=lambda: [], tick=0.3):
        self.D = d; os.makedirs(os.path.join(d, 'img'), exist_ok=True)
        self.snap, self.log, self.hosts, self.tick = snap, log, hosts, tick
        self.cfg = jread(self.p('scales.json'), {}) or {}; self.ev = jread(self.p('events.json'), []) or []
        self.dev = {}; self.lock = threading.RLock(); self.det = {}; self.live = {}; self.hand = {}; self.calib = {}   # الميزان ← وقت ضغط «عرّفه وزن العلبة»
        threading.Thread(target=self.discover_loop, daemon=True).start()
    def p(self, *a): return os.path.join(self.D, *a)
    def save(self):
        with self.lock:
            drop = self.ev[:-3000]; self.ev = self.ev[-3000:]
            jwrite(self.p('scales.json'), self.cfg); jwrite(self.p('events.json'), self.ev)
        for e in drop:   # صور الأحداث القديمة تنمسح وياها (مئات العلّاگات = گيگات)
            if e.get('img'):
                try: os.remove(self.p('img', e['img']))
                except OSError: pass
    def clean_img(self, days=40):
        old = time.time() - days * 86400
        try:
            for f in os.listdir(self.p('img')):
                fp = self.p('img', f)
                if os.path.getmtime(fp) < old: os.remove(fp)
        except OSError: pass

    # ---------- إيجاد القطع ----------
    def discover(self, extra=()):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1); s.settimeout(0.3); found = {}
        for addr in ['255.255.255.255'] + list(extra):
            try: s.sendto(b'MIRSAD_SCALE?', (addr.split(':')[0], int(addr.split(':')[1]) if ':' in addr else 47800))
            except OSError: pass
        end = time.time() + 1.5
        while time.time() < end:
            try: b, a = s.recvfrom(512); j = json.loads(b.decode())
            except socket.timeout: continue
            except Exception: continue
            if str(j.get('id', '')).startswith('ms-'): found[j['id']] = '%s:%d' % (a[0], int(j.get('port') or 80))
        s.close(); return found
    def add(self, sid, addr):
        with self.lock:
            new = sid not in self.dev
            if not new: self.dev[sid]['addr'] = addr; self.log('[ميزان] القطعة %s صار عنوانها %s' % (sid, addr)); return   # نفس القطعة بعنوان جديد: نكمّل من نفس القراءة (لا نعيد آخر 25 ث)
            self.dev[sid] = {'addr': addr, 'seq': 0, 'ok': 0.0, 'new': 0.0, 'err': '', 'fw': None, 'sat': 0.0}
            self.ensure(sid)
        if new: self.log('[ميزان] لكَينا القطعة %s على %s' % (sid, addr)); threading.Thread(target=self.poll, args=(sid,), daemon=True).start(); self.save()
    def ensure(self, sub):
        """ميزان وحد (علّاگة). قطعة بيها أكثر من علّاگة (FW 3): الأولى برقم القطعة، والباقي «رقم:h2»، «رقم:h3»…"""
        with self.lock:
            if sub not in self.cfg: self.cfg[sub] = {'name': 'علّاگة %d' % (len(self.cfg) + 1), 'cam': '', 'unit_d': None, 'empty': None, 'samples': []}; self._dirty = True
            if sub not in self.det: self.det[sub] = Det(self.cfg[sub].get('unit_d')); self.live[sub] = collections.deque(maxlen=150)
    @staticmethod
    def parent(sub): return sub.split(':h')[0]
    def discover_loop(self):
        tc = 0
        while True:
            if time.time() - tc > 3600: tc = time.time(); self.clean_img()
            hs = [h for h in (self.hosts() or []) if isinstance(h, str)]
            try:
                for sid, addr in self.discover([h for h in hs if h.count('.') == 3]).items():
                    if sid not in self.dev or self.dev[sid]['addr'] != addr: self.add(sid, addr)
            except Exception: pass
            for h in hs:   # عنوان مكتوب باليد: نسأله مباشرة
                if any(v['addr'] == (h if ':' in h else h + ':80') for v in self.dev.values()): continue
                try:
                    j = json.load(urllib.request.urlopen('http://%s/info' % (h if ':' in h else h + ':80'), timeout=2))
                    if str(j.get('id', '')).startswith('ms-'): self.add(j['id'], h if ':' in h else h + ':80')
                except Exception: pass
            time.sleep(10 if self.dev else 4)

    # ---------- سحب القراءات ----------
    def poll(self, sid):
        while True:
            d = self.dev[sid]
            try:
                j = json.load(urllib.request.urlopen('http://%s/w?since=%d' % (d['addr'], d['seq']), timeout=3)); now = time.time()
                if int(j.get('seq', 0)) < d['seq']: d['seq'] = 0; continue   # القطعة انطفت ورجعت
                # (مراجعة 2026-12-08) وقت القراءة = ساعة القطعة + فرق ثابت. قبل كان من لحظة وصول الجواب، فجواب متأخر ثانية ونص يخلّي
                # القراءات اللي بعده «قديمة» وتنرمى. الفرق ياخذ أصغر قيمة (التأخير يزيده بس)، وينعاد إذا تغيّر أكثر من 5 ث (القطعة انعادت، ساعة الحاسبة اتصلّحت)
                jms = int(j.get('ms') or 0); off = now - jms / 1000.0; o = d.get('off')
                if o is None or off < o or off - o > 5: d['off'] = o = off
                d.update(ok=now, err='', fw=j.get('fw'))
                for row in j.get('r') or []:
                    q, ms, raws = row[0], row[1], row[2:]
                    if int(q) < d['seq']: continue
                    d['seq'] = int(q) + 1; d['new'] = now; t = o + jms / 1000.0 - ((jms - int(ms)) & 0xFFFFFFFF) / 1000.0   # millis() يرجع صفر كل 49.7 يوم
                    for i, raw in enumerate(raws):   # كل خام = علّاگة (القطعة تقرا لحد 8 علّاگات)
                        sub = sid if i == 0 else '%s:h%d' % (sid, i + 1)
                        if sub not in self.det: self.ensure(sub); self.log('[ميزان] القطعة %s: علّاگة %d' % (sid, i + 1))
                        if raw is not None and int(raw) == -2147483648: d.setdefault('dead_h', {})[sub] = now; continue   # (FW 4) هاي العلّاگة ما تقرا (سلكها مفصول)، الباقيات عادي
                        if raw is None or int(raw) in (8388607, -8388608): d.setdefault('sat_h', {})[sub] = now; d['sat'] = now; continue   # الحسّاس واصل حدّه (خلية مثقلة أو سلك مفصول): ما نحسبه وزن
                        self.feed(sub, t, raw)
                if getattr(self, '_dirty', False): self._dirty = False; self.save()
            except Exception as e: d['err'] = type(e).__name__
            time.sleep(self.tick)
    def feed(self, sid, t, raw):
        cs = self.calib.get(sid)
        if cs and time.time() - cs > self.CALIB_S:   # (مراجعة 2026-12-08) المعايرة ما تبقى مفتوحة للأبد: بعد 3 دقايق بلا شيل نرجع لوزن العلبة القديم
            self.calib.pop(sid, None); self.det[sid].unit_d = self.cfg[sid].get('unit_d'); self.log('[ميزان] %s: المعايرة انتهى وقتها بلا شيل' % self.cfg[sid]['name'])
        det = self.det[sid]; was = det.moving; ev = det.feed(t, raw)
        if det.level is not None: self.live[sid].append((round(t, 2), det.level if not det.moving else float(raw)))
        if det.moving and not was and self.snap:   # الإيد وصلت للعلّاگة: صورة الكاميرا هسة (مو بعد ما تروح)
            cam = self.cfg[sid].get('cam')
            if cam: threading.Thread(target=self.grab, args=(sid, cam, t), daemon=True).start()
        if ev: self.event(sid, ev)
    def grab(self, sid, cam, t):
        try: jpg = self.snap(cam)
        except Exception: jpg = None
        if jpg: self.hand[sid] = (t, jpg)

    # ---------- الأحداث ----------
    def event(self, sid, ev):
        with self.lock: return self._event(sid, ev)
    def _event(self, sid, ev):
        c = self.cfg[sid]; u = c.get('unit_d'); eid = 'e%d' % int(ev['t'] * 1000)
        while any(x['id'] == eid for x in self.ev[-50:]): eid = 'e%d' % (int(eid[1:]) + 1)   # (مراجعة 2026-12-08) «e…b» ما كانت صورته تنفتح (اسمها مو أرقام)
        e = {'id': eid, 'sid': sid, 't': ev['t'], 'd': round(ev['d'], 1), 'n': None, 'x': None, 'kind': 'unsure', 'fixed': False, 'img': ''}
        h = self.hand.pop(sid, None)
        if h and abs(h[0] - ev['t0']) < 30:
            f = '%s.jpg' % eid; open(self.p('img', f), 'wb').write(h[1]); e['img'] = f
        nz = self.det[sid].noise() or 0
        # (مراجعة 2026-12-08) إذا وزن العلبة معروف من قبل، تغيير بالاتجاه المعاكس (رجّعوا علبة) ما يصير هو «علبة وحدة»: كان يقلب الحساب كله
        if sid in self.calib and ev['t0'] >= self.calib[sid] - 0.5 and abs(ev['d']) >= 20 * nz and not (u and ev['d'] * u < 0):   # «شيل علبة وحدة هسة»: أول تغيير بعد الضغطة = علبة وحدة
            self.calib.pop(sid, None); c['unit_d'] = ev['d']; c['samples'] = [ev['d']]; c['alt'] = []; self.det[sid].unit_d = ev['d']
            e.update(n=1, x=1.0, kind='taken', calib=True); self.log('[ميزان] %s: عرفنا وزن العلبة' % c['name'])
        elif u:   # وقت المعايرة: تغيير ما ينفع معايرة (بالاتجاه المعاكس) ينحسب بوزن العلبة القديم
            x = ev['d'] / u; n = round(x); e['x'] = round(x, 2)
            if n <= -3 or x < -2.5: e.update(n=min(n, -3), kind='restock')   # علّگوا علب جديدة (تعبئة): مو «رجعت»، وما تنقص عدد اليوم
            elif n != 0 and abs(x - n) <= 0.25: e.update(n=n, kind='taken' if n > 0 else 'returned')
            elif n == 0 and abs(x) < 0.25: e.update(n=0, kind='touch')
        with self.lock:
            last = next((p for p in reversed(self.ev) if p['sid'] == sid), None)
            if last and e['kind'] in ('taken', 'returned') and last['kind'] in ('taken', 'returned') and not last.get('calib') and not last.get('fixed') \
                    and 0 <= ev['t'] - last['t'] < 20 and e['n'] == -last['n']:
                last['kind'] = e['kind'] = 'touch'; last['undo'] = e['id']   # شالها ورجّعها بنفس الثواني: ولا شي
            self.ev.append(e)
            if e['kind'] == 'returned':   # (مراجعة 2026-12-08) تعبئة علبة علبة (3 ث بين كل وحدة) كانت تطلع «رجعت 1» ×10 وتنقص عدد اليوم 10
                chain, tn = [], e['t']
                for p in reversed(self.ev):
                    if p['sid'] != sid: continue
                    if p['kind'] not in ('returned', 'restock') or p.get('fixed') or tn - p['t'] > self.RESTOCK_GAP: break
                    chain.append(p); tn = p['t']
                if -sum(p['n'] or 0 for p in chain) >= 3:
                    for p in chain: p['kind'] = 'restock'
        self.save(); return e
    def fix(self, j):
        """المستخدم يصحّح حدث: n = كم علبة طلعت (سالب = رجعت، 0 = ولا شي)، أو restock = علّگوا علب جديدة. وزن العلبة يتعدّل من تصحيحاتك."""
        eid = str(j.get('eid') or '')
        with self.lock:
            e = next((x for x in self.ev if x['id'] == eid), None)
            if not e: raise ValueError('الحدث مو موجود')
            c = self.cfg[e['sid']]; u = c.get('unit_d')
            if j.get('restock'):
                e.update(kind='restock', fixed=True, n=min(-1, round(e['d'] / u)) if u else (e.get('n') or -1)); self.save(); return e['n']
            n = int(j.get('n'))
            if not -200 <= n <= 200: raise ValueError('العدد غير صالح')
            e.update(n=n, fixed=True, kind='taken' if n > 0 else 'returned' if n < 0 else 'touch')
            if n and (not u or abs(e['d'] / n / u - 1) < 0.15):   # بس التصحيح اللي يطابق وزن العلبة يعدّله (علبة أثقل من نوع ثاني ما تخربه)
                c['samples'] = (c.get('samples') or [])[-19:] + [e['d'] / n]; c['unit_d'] = statistics.median(c['samples']); self.det[e['sid']].unit_d = c['unit_d']; c['alt'] = []
            elif n:   # ما يطابق: إذا 3 تصحيحات ورا بعض متفقة بينها، فوزن العلبة المحفوظ هو الغلط (معايرة خربانة) ← ناخذ الجديد
                c['alt'] = (c.get('alt') or [])[-2:] + [e['d'] / n]; A = c['alt']; md = statistics.median(A)
                if len(A) == 3 and md and all(abs(a / md - 1) < 0.1 for a in A):
                    c['samples'] = list(A); c['unit_d'] = md; c['alt'] = []; self.det[e['sid']].unit_d = md
                    self.log('[ميزان] %s: وزن العلبة انصلح من 3 تصحيحات متفقة' % c['name'])
        self.save(); return n
    def set(self, j):
        with self.lock: return self._set(j)
    def _set(self, j):   # (مراجعة 2026-12-08) بالقفل: حفظ من خيط ثاني وقت التعديل كان يطلع «dictionary changed size»
        sid = str(j.get('id') or '')
        if sid not in self.cfg: raise ValueError('الميزان مو موجود')
        c = self.cfg[sid]
        if 'name' in j: c['name'] = str(j['name'])[:40] or c['name']
        if 'cam' in j: c['cam'] = str(j['cam'])[:80]
        if j.get('calib'):   # (مراجعة 2026-12-08) معايرة جديدة تنسى وزن العلبة القديم وقتها (لو كان غلط، مثلاً 3 علب، الشيل الوحد كان ينبلع كميلان)
            self.calib[sid] = time.time(); self.det[sid].unit_d = None
        if 'now' in j:   # «كم علبة بيها هسة؟»: منها نعرف وزن العلّاگة فارغة
            lv = self.det[sid].level; u = c.get('unit_d')
            if lv is None or not u: raise ValueError('عرّفني وزن العلبة أول')
            c['empty'] = lv + int(j['now']) * u
        self.save(); return c

    def for_cam(self, cam, day=None):
        """(2026-12-08) موازين مربوطة بنفس الكاميرا، لصفحة العدّاد: عددها اليوم وأحداث الشيل/الرجوع بأوقاتها، حتى الرقمين ينقارنون."""
        if not cam: return []
        day = day or DAY(time.time()); out = []
        with self.lock:
            items = [(sid, dict(c)) for sid, c in self.cfg.items() if c.get('cam') == cam]
            evs = [dict(e) for e in self.ev if DAY(e['t']) == day]
        for sid, c in items:
            E = [e for e in evs if e['sid'] == sid]; d = self.dev.get(self.parent(sid)) or {}
            out.append({'id': sid, 'name': c['name'], 'online': bool(d.get('ok') and time.time() - d['ok'] < 5), 'calibrated': bool(c.get('unit_d')),
                        'out': sum(e['n'] for e in E if e['kind'] in ('taken', 'returned')),
                        'ev': [[e['t'], e['n']] for e in E if e['kind'] in ('taken', 'returned') and e['n']]})
        return out

    # ---------- للصفحة ----------
    def state(self, day=None):
        day = day or DAY(time.time()); out = []
        with self.lock: items = list(self.cfg.items())
        for sid, c in items:
            d = self.dev.get(self.parent(sid)) or {}; det = self.det.get(sid); u = c.get('unit_d')
            E = [e for e in self.ev if e['sid'] == sid and DAY(e['t']) == day]
            taken = sum(e['n'] for e in E if e['kind'] == 'taken'); back = -sum(e['n'] for e in E if e['kind'] == 'returned'); fill = -sum(e['n'] or 0 for e in E if e['kind'] == 'restock')
            tn = time.time(); online = bool(d.get('ok') and tn - d['ok'] < 5); sensor = online and tn - (d.get('new') or 0) < 5
            now = round((det.level - c['empty']) / -u) if det and det.level is not None and u and c.get('empty') is not None else None
            lv = list(self.live.get(sid) or [])[-120:]; base = det.base if det and det.base is not None else (lv[-1][1] if lv else 0)
            out.append({'id': sid, 'name': c['name'], 'cam': c.get('cam') or '', 'online': online, 'err': d.get('err') or '', 'fill': fill,
                        'sensor': (sensor and tn - ((d.get('dead_h') or {}).get(sid) or 0) > 5) or not online, 'sat': bool(tn - ((d.get('sat_h') or {}).get(sid) or 0) < 30), 'board': self.parent(sid), 'hook': int(sid.split(':h')[1]) if ':h' in sid else 1,
                        'addr': d.get('addr') or '', 'fw': d.get('fw'), 'calibrated': bool(u), 'calibrating': sid in self.calib, 'moving': bool(det and det.moving),
                        'out': taken - back, 'taken': taken, 'back': back, 'ask': sum(1 for e in E if e['kind'] == 'unsure'), 'now': now,
                        'live': [[t, round((v - base) / -u, 2) if u else round(v - base)] for t, v in lv[::2]],
                        'events': [dict(e) for e in sorted(E, key=lambda e: -e['t'])[:100]]})
        return {'day': day, 'scales': out}
