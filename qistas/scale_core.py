#!/usr/bin/env python3
# قسطاس: حساب الوزن (منقول من مرصاد القديم 2026-12-10). طلب المستخدم 2026-12-07: ميزان تحت كل علّاگة.
# القطعة (firmware/mirsad_firmware/qistas_scale/qistas_scale.ino: ESP32 + HX711 + خلية وزن) تنطي الوزن الخام 10 مرات بالثانية. هنا كل الحساب:
#   • نلكَه القطع بالشبكة (رسالة UDP «MIRSAD_SCALE?» على 47800) أو من عناوين بالإعدادات (qistas.json: "scales": ["192.168.1.50"])
#   • نسحب القراءات كل ثلث ثانية (GET /w?since=N) وما تضيع وحدة
#   • الوزن «ثابت» = تذبذب صغير قد تذبذب القطعة نفسها. يتغيّر وبعدين يثبت على مستوى جديد 1.5 ثانية = حدث؛ الإيد على العلّاگة = مو ثابت = ننتظر
#   • وزن العلبة الوحدة نتعلّمه منك مرة («شيل علبة وحدة هسة»)، وكل ما تصحّح يتعدّل. حدث = (التغيير ÷ وزن العلبة): قريب من رقم صحيح = أكيد،
#     بنص الطريق = «❓ كم علبة طلعت؟». شيل ورجوع بنفس الثواني (لمسة) = ولا شي
#   • ميلان بطيء (حرارة، زحف الخلية) ينبلع بهدوء، فما يصير حدث
#   • كل حدث وياه صورة الكاميرا المربوطة لحظة ما الإيد كانت على العلّاگة
import json, os, re, shutil, socket, statistics, subprocess, threading, time, urllib.request, collections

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

def bg_fits(g, bg):
    """الغرامات تتقسم على وزن العلبة بعدد صحيح؟ None إذا ما نعرف وزن العلبة."""
    if not bg: return None
    x = abs(g) / bg; return abs(x - round(x)) <= 0.25 and round(x) >= 1

class Det:
    """كاشف الأحداث من الوزن الخام. unit_d = تغيّر الوزن الخام لما تطلع علبة وحدة (بإشارته)، None قبل المعايرة.
    (مراجعة 2026-12-08) النافذة بالثواني مو بعدد القراءات (لوحة HX711 بـ 80 قراءة/ث كانت تضيّع الشيل)، وتذبذب القطعة نتعلّمه بس من
    الفترات الهادئة: الإيد اللي تبقى على العلّاگة 25 ث كانت تكبّر «التذبذب» لحد ما علبة حقيقية تنبلع كأنها ميلان."""
    WS, HOLD = 0.7, 1.5
    def __init__(self, unit_d=None):
        self.unit_d = unit_d; self.min_raw = None; self.win = collections.deque(); self.sds = collections.deque(maxlen=300); self.last_t = None
        self.base = None; self.cand = None; self.cand_t = 0.0; self.level = None; self.moving = False; self.move_t = 0.0
    def noise(self):
        if len(self.sds) < 10: return None
        return sorted(self.sds)[len(self.sds) // 5]   # أهدأ الفترات = تذبذب القطعة نفسها
    def small(self):
        n = self.noise() or 0
        if self.min_raw: return max(self.min_raw, 8 * n)   # حساب IT حدّد «أقل وزن» لهاي العارضة: هو الحد (وما ينزل تحت تذبذب الحسّاس)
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

class Rec:
    """(قرار المستخدم 2026-12-10: «الوزن هو الحَكَم والكاميرا تلتقط لحظة نقص الوزن») مسجّل آخر 80 ثانية لكل كاميرا مربوطة بميزان:
    مقاطع 2 ث من البث الرئيسي بلا إعادة ترميز (-c copy، ما يتعب المعالج)، ومنها نقص مقطع الحدث: 5 ث قبل ما الإيد توصل للعلّاگة لحد 10 ث بعد النقص.
    src(cam) -> (المدخل، ملف؟) أو None."""
    SEG, WRAP = 2, 40
    def __init__(self, d, ff, src, log=lambda m: None):
        self.D, self.FF, self.src, self.log = d, ff, src, log; self.run = {}; self.lock = threading.Lock(); self.restarts = 0
    def dir(self, cam): return os.path.join(self.D, 'ring', re.sub(r'[^\w-]', '_', cam)[:60])
    def want(self, cams):
        with self.lock:
            for c in cams:
                if c and c not in self.run:
                    self.run[c] = True; threading.Thread(target=self.loop, args=(c,), daemon=True).start()
            for c in list(self.run):
                if c not in cams: self.run[c] = False; self.run.pop(c, None)
    def loop(self, cam):
        rd = self.dir(cam); os.makedirs(rd, exist_ok=True)
        while self.run.get(cam):
            cc = self.src(cam)
            if not cc or not self.FF: time.sleep(5); continue
            for f in os.listdir(rd):
                try: os.remove(os.path.join(rd, f))
                except OSError: pass
            inp = ['-re', '-stream_loop', '-1', '-i', cc[0]] if cc[1] else ['-rtsp_transport', 'tcp', '-timeout', '10000000', '-i', cc[0]]
            args = [self.FF, '-nostdin', '-loglevel', 'error', *inp, '-map', '0:v:0', '-c', 'copy', '-f', 'segment', '-segment_time', str(self.SEG),
                    '-segment_wrap', str(self.WRAP), '-reset_timestamps', '1', '-segment_format', 'mpegts', os.path.join(rd, 's%02d.ts')]
            t0 = time.time()
            try: p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except Exception as e: self.log('[قسطاس] تسجيل الكاميرا %s ما اشتغل: %s' % (cam, e)); time.sleep(10); continue
            while p.poll() is None and self.run.get(cam):
                time.sleep(3)
                fs = [os.path.getmtime(os.path.join(rd, f)) for f in os.listdir(rd) if f.endswith('.ts')]
                if time.time() - max(fs or [t0]) > 30: self.log('[قسطاس] تسجيل الكاميرا %s متجمّد 30 ث، أعيد تشغيله' % cam); break
            try: p.kill(); p.wait(5)
            except Exception: pass
            if self.run.get(cam): self.restarts += 1; time.sleep(3)
    def clip(self, cam, t0, t1, out):
        """مقطع من t0 لحد t1 (وقت الحاسبة). المقطع اللي ينكتب هسة ما ندخله. يرجّع True إذا انكتب."""
        rd = self.dir(cam)
        try: fs = sorted(((os.path.getmtime(os.path.join(rd, f)), os.path.join(rd, f)) for f in os.listdir(rd) if f.endswith('.ts')))
        except OSError: return False
        fs = fs[:-1]   # الأحدث بعده ينكتب
        pick = [f for m, f in fs if m >= t0 and m - self.SEG - 0.5 <= t1]
        if not pick: return False
        lst = out + '.txt'
        with open(lst, 'w', encoding='utf-8') as f:
            for x in pick: f.write("file '%s'\n" % x.replace('\\', '/').replace("'", "'\\''"))
        try:
            r = subprocess.run([self.FF, '-nostdin', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', out],
                               capture_output=True, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            return r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000
        except Exception: return False
        finally:
            try: os.remove(lst)
            except OSError: pass

class Scales:
    CALIB_S, RESTOCK_GAP = 180, 60
    SALE_WAIT = int(os.environ.get('QISTAS_SALE_WAIT') or 1800)   # (قرار المستخدم 2026-12-10) العلبة اللي طلعت وما انباعت خلال نص ساعة = إنذار
    CLIP_PRE, CLIP_POST = 5, 10
    def __init__(self, d, snap=None, log=lambda m: None, hosts=lambda: [], tick=0.3, rec=None, alert=None, is_open=lambda: True):
        self.D = d; os.makedirs(os.path.join(d, 'img'), exist_ok=True); os.makedirs(os.path.join(d, 'clip'), exist_ok=True)
        self.snap, self.log, self.hosts, self.tick = snap, log, hosts, tick
        self.rec, self.alert, self.is_open = rec, alert, is_open
        self.cfg = jread(self.p('scales.json'), {}) or {}; self.ev = jread(self.p('events.json'), []) or []
        self.dev = {}; self.lock = threading.RLock(); self.det = {}; self.live = {}; self.hand = {}; self.calib = {}; self.staff = {}; self.emit = None   # emit: كل تغيير يطلع للـAPI (webhook)
        self.refs = jread(self.p('sale_refs.json'), {}) or {}   # الميزان ← وقت ضغط «عرّفه وزن العلبة»
        # (قرار 2026-12-10: «المنتجات متغيرة والوضع متغير كامل»، «اريد النظام دقيق للغاية ماريده صعب») الچنگال ينعاير بالغرام مرة وحدة بعمره
        # (gpr = غرام لكل وحدة خام، empty = قراءة الچنگال فارغ)، ووزن علبة كل منتج بدفتر وحد للشركة (products.json: باركود ← غرام).
        # المنتج يتبدّل؟ وزن علبته من الدفتر يصير وزن الچنگال وحده، وإذا انعلّگ شي ما يطابق نسأل الموظف بدوسة وحدة.
        self.prods = jread(self.p('products.json'), {}) or {}; self.gcal = {}
        threading.Thread(target=self.discover_loop, daemon=True).start(); threading.Thread(target=self.sale_loop, daemon=True).start()
        self.rec_sync()
    def p(self, *a): return os.path.join(self.D, *a)
    def _emit(self, typ, e):
        if self.emit:
            try: self.emit(typ, dict(e))
            except Exception as x: self.log('[قسطاس] الإرسال للربط: %s' % x)
    def save(self):
        with self.lock:
            drop = self.ev[:-3000]; self.ev = self.ev[-3000:]
            jwrite(self.p('scales.json'), self.cfg); jwrite(self.p('events.json'), self.ev)
        for e in drop:   # صور ومقاطع الأحداث القديمة تنمسح وياها (مئات العلّاگات = گيگات)
            for k, sub in (('img', 'img'), ('img_a', 'img'), ('clip', 'clip')):
                if e.get(k):
                    try: os.remove(self.p(sub, e[k]))
                    except OSError: pass
    def clean_img(self, days=40):
        old = time.time() - days * 86400
        for sub in ('img', 'clip'):
            try:
                for f in os.listdir(self.p(sub)):
                    fp = self.p(sub, f)
                    if os.path.getmtime(fp) < old: os.remove(fp)
            except OSError: pass
    def rec_sync(self):
        if self.rec: self.rec.want({c.get('cam') for c in self.cfg.values() if c.get('cam')} - {''})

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
            if not new: self.dev[sid]['addr'] = addr; self.log('[قسطاس] القطعة %s صار عنوانها %s' % (sid, addr)); return   # نفس القطعة بعنوان جديد: نكمّل من نفس القراءة (لا نعيد آخر 25 ث)
            self.dev[sid] = {'addr': addr, 'seq': 0, 'ok': 0.0, 'new': 0.0, 'err': '', 'fw': None, 'sat': 0.0}
            self.ensure(sid)
        if new: self.log('[قسطاس] لكَينا القطعة %s على %s' % (sid, addr)); threading.Thread(target=self.poll, args=(sid,), daemon=True).start(); self.save()
    def ensure(self, sub):
        """ميزان وحد (علّاگة). قطعة بيها أكثر من علّاگة (FW 3): الأولى برقم القطعة، والباقي «رقم:h2»، «رقم:h3»…"""
        with self.lock:
            if sub not in self.cfg: self.cfg[sub] = {'name': 'علّاگة %d' % (len(self.cfg) + 1), 'cam': '', 'unit_d': None, 'empty': None, 'samples': []}; self._dirty = True
            if sub not in self.det: self.det[sub] = Det(self.cfg[sub].get('unit_d')); self.live[sub] = collections.deque(maxlen=150); self._min_sync(sub)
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
            d = self.dev.get(sid)
            if d is None: return   # القطعة انشالت (مثلاً وضع التجربة انطفى)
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
                        if sub not in self.det: self.ensure(sub); self.log('[قسطاس] القطعة %s: علّاگة %d' % (sid, i + 1))
                        if raw is not None and int(raw) == -2147483648: d.setdefault('dead_h', {})[sub] = now; continue   # (FW 4) هاي العلّاگة ما تقرا (سلكها مفصول)، الباقيات عادي
                        if raw is None or int(raw) in (8388607, -8388608): d.setdefault('sat_h', {})[sub] = now; d['sat'] = now; continue   # الحسّاس واصل حدّه (خلية مثقلة أو سلك مفصول): ما نحسبه وزن
                        self.feed(sub, t, raw)
                if getattr(self, '_dirty', False): self._dirty = False; self.save()
            except Exception as e: d['err'] = type(e).__name__
            time.sleep(self.tick)
    def feed(self, sid, t, raw):
        cs = self.calib.get(sid)
        if cs and time.time() - cs > self.CALIB_S:   # (مراجعة 2026-12-08) المعايرة ما تبقى مفتوحة للأبد: بعد 3 دقايق بلا شيل نرجع لوزن العلبة القديم
            self.calib.pop(sid, None); self.det[sid].unit_d = self.cfg[sid].get('unit_d'); self.log('[قسطاس] %s: المعايرة انتهى وقتها بلا شيل' % self.cfg[sid]['name'])
        gc = self.gcal.get(sid)
        if gc and time.time() - gc[0] > self.CALIB_S: self.gcal.pop(sid, None)   # معايرة الغرام بلا وزن خلال 3 دقايق: تنلغي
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

    # ---------- الغرام ودفتر المنتجات ----------
    def load_g(self, sid, lv=None):
        """كم غرام معلّگ على الچنگال (يحتاج معايرة الغرام). None إذا ما نعرف."""
        c = self.cfg.get(sid) or {}; g = c.get('gpr'); det = self.det.get(sid)
        lv = det.level if lv is None and det else lv
        if not g or c.get('empty') is None or lv is None: return None
        return -(lv - c['empty']) * g
    def box_g(self, sid):
        c = self.cfg.get(sid) or {}
        return abs(c['unit_d'] * c['gpr']) if c.get('unit_d') and c.get('gpr') else None
    def _save_prods(self): jwrite(self.p('products.json'), self.prods)
    def _learn_prod(self, sid):
        """الچنگال يعرف وزن علبته بالغرام: ينحفظ بدفتر المنتجات حتى أي چنگال ثاني يعلّگ نفس المنتج يعرفه وحده."""
        c = self.cfg[sid]; code = str(c.get('code') or '').strip(); g = self.box_g(sid)
        if not code or not g: return
        p = self.prods.setdefault(code, {'name': '', 'g': None, 'ss': []})
        p['ss'] = (p.get('ss') or [])[-19:] + [round(g, 1)]; p['g'] = round(statistics.median(p['ss']), 1); p['t'] = time.time()
        self._save_prods()
    def _unit_from_prod(self, sid):
        """وزن علبة المنتج من الدفتر ← وزن الچنگال الخام (بلا ما أحد يشيل علبة ويعاير)."""
        c = self.cfg[sid]; p = self.prods.get(str(c.get('code') or '').strip()) or {}
        if not (c.get('gpr') and p.get('g')): return False
        c['unit_d'] = p['g'] / c['gpr']; c['samples'] = [c['unit_d']]; c['alt'] = []; self.det[sid].unit_d = c['unit_d']; return True
    def guess(self, grams, n_max=60):
        """شنو المنتج اللي ينعلّگ؟ المنتجات اللي وزن علبتها يقسم الوزن بعدد صحيح، الأقرب أول."""
        out = []
        for code, p in self.prods.items():
            g = p.get('g')
            if not g or g < 5: continue
            x = grams / g; k = round(x)
            if 1 <= k <= n_max and abs(x - k) <= 0.08: out.append((abs(x - k), code, p.get('name') or code, k))
        return [{'code': c, 'name': nm, 'n': k} for _, c, nm, k in sorted(out)[:4]]
    def products(self, j):
        """دفتر المنتجات: {items:[{code,name,g}]} يضيف أو يعدّل، {delete: code} يمسح. يرجّع العدد."""
        with self.lock:
            if j.get('delete'): self.prods.pop(str(j['delete']).strip(), None)
            for it in j.get('items') or []:
                if not isinstance(it, dict): continue
                code = str(it.get('code') or '').strip()[:40]
                if not code: continue
                p = self.prods.setdefault(code, {'name': '', 'g': None, 'ss': []})
                if it.get('name'): p['name'] = str(it['name']).strip()[:60]
                g = it.get('g', it.get('grams'))
                if g not in (None, ''):
                    g = float(g)
                    if not 1 <= g <= 20000: raise ValueError('وزن العلبة لازم من 1 لـ 20000 غرام (%s)' % code)
                    p['g'] = round(g, 1); p['ss'] = [p['g']]
            for sid, c in self.cfg.items():   # چنگالات منتجها انضاف وزنه هسة
                if c.get('code') in self.prods and not c.get('unit_d'): self._unit_from_prod(sid)
            self._save_prods(); self.save(); return len(self.prods)
    def prod_list(self):
        return sorted(({'code': k, 'name': v.get('name') or '', 'g': v.get('g')} for k, v in self.prods.items()), key=lambda x: x['name'] or x['code'])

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
        gc = self.gcal.get(sid)
        if gc and abs(ev['d']) >= 20 * nz and (gc[2] == 'hang' and ev['t0'] >= gc[0] - 0.5 or gc[2] == 'off' and gc[3] and abs(ev['d'] / -gc[3] - 1) < 0.15):
            # معايرة الغرام: «علّگ الوزن المعروف» ثم «شيله». ما تنحسب شيل ولا رجوع
            if gc[2] == 'hang':
                c['gpr'] = -gc[1] / ev['d']; c['empty'] = (self.det[sid].base or 0) - ev['d']; self._min_sync(sid); self.gcal[sid] = [time.time(), gc[1], 'off', ev['d']]
                if not self._unit_from_prod(sid): self._learn_prod(sid)
                self.log('[قسطاس] %s: انعاير بالغرام' % c['name'])
            else: self.gcal.pop(sid, None)
            e['kind'] = 'cal'; self.ev.append(e); self.save(); return e
        if c.get('gpr'): e['g'] = round(ev['d'] * c['gpr'])   # كم غرام طلع (سالب = انحط)
        # (مراجعة 2026-12-08) إذا وزن العلبة معروف من قبل، تغيير بالاتجاه المعاكس (رجّعوا علبة) ما يصير هو «علبة وحدة»: كان يقلب الحساب كله
        if sid in self.calib and ev['t0'] >= self.calib[sid] - 0.5 and abs(ev['d']) >= 20 * nz and not (u and ev['d'] * u < 0):   # «شيل علبة وحدة هسة»: أول تغيير بعد الضغطة = علبة وحدة
            self.calib.pop(sid, None); c['unit_d'] = ev['d']; c['samples'] = [ev['d']]; c['alt'] = []; self.det[sid].unit_d = ev['d']
            e.update(n=1, x=1.0, kind='taken', calib=True); self.log('[قسطاس] %s: عرفنا وزن العلبة' % c['name']); self._learn_prod(sid); c.pop('chk', None)
            if getattr(self, 'on_calib', None): threading.Thread(target=self.on_calib, daemon=True).start()   # أول ميزان جاهز: وضع الوزن ينشغل
        elif u:   # وقت المعايرة: تغيير ما ينفع معايرة (بالاتجاه المعاكس) ينحسب بوزن العلبة القديم
            x = ev['d'] / u; n = round(x); e['x'] = round(x, 2)
            if n <= -3 or x < -2.5:   # 3 علب أو أكثر انحطت سوا: تعبئة، إلا إذا عدد العلب الطالعة المنتظرة يغطيها (زبون رجّع 5 من 10)
                n = min(n, -3)
                back = abs(x - n) <= 0.25 and -n <= self._pending(sid) and not self._restocking(sid)
                e.update(n=n, kind='returned' if back else 'restock')
            elif n != 0 and abs(x - n) <= 0.25: e.update(n=n, kind='taken' if n > 0 else 'restock' if self._restocking(sid) else 'returned')
            elif n == 0 and abs(x) < 0.25: e.update(n=0, kind='touch')
        lg = self.load_g(sid)
        if lg is not None and e.get('g') is not None and e['g'] < 0 and lg - (-e['g']) < max(15, 0.5 * (self.box_g(sid) or 0)):
            # الچنگال كان فارغ وانعلّگ عليه: نفس المنتج؟ إذا الوزن الجديد يتقسم على وزن علبته = تعبئة عادية، وإلا منتج جديد
            bg = self.box_g(sid); x = lg / bg if bg else 0
            if bg and (abs(x - round(x)) > 0.15 or round(x) < 1) or not bg and not c.get('code'):   # منتج مختار وزنه مو معروف: يتعلّمه من أول «كم علبة؟»
                if c.get('unit_d'): c['prev_unit'] = c['unit_d']
                c['unit_d'] = None; self.det[sid].unit_d = None
                c['chk'] = {'t': ev['t'], 'eid': eid, 'g': round(lg), 'cand': self.guess(lg)}
                e.update(kind='newprod', n=None)
            elif e['kind'] == 'unsure' and not c.get('unit_d'): e['kind'] = 'restock'   # منتج مختار وزنه بعد ما معروف: تعليق = تعبئة (العدد يبين بعد أول «كم علبة؟»)
        elif e['kind'] == 'unsure' and lg is not None and e.get('g') and bg_fits(e['g'], self.box_g(sid)) is False and len([p for p in self.ev[-30:] if p['sid'] == sid and p['kind'] == 'unsure']) >= 1:
            # ثاني «ما متأكد» ورا بعض: غالباً المنتج تبدّل بدون ما الچنگال يفرغ
            c['chk'] = {'t': ev['t'], 'eid': eid, 'g': round(lg), 'cand': self.guess(lg)}
        with self.lock:
            last = next((p for p in reversed(self.ev) if p['sid'] == sid), None)
            if last and e['kind'] in ('taken', 'returned') and last['kind'] in ('taken', 'returned') and not last.get('calib') and not last.get('fixed') \
                    and 0 <= ev['t'] - last['t'] < 20 and e['n'] == -last['n']:
                last['kind'] = e['kind'] = 'touch'; last['undo'] = e['id']   # شالها ورجّعها بنفس الثواني: ولا شي
                if last.get('cov'): self._uncover(last)   # رجّعها وشالها مرة ثانية: العلب الطالعة رجعت تنتظر
            self.ev.append(e)
            if last and last.get('undo') == e['id']: self._emit('update', last)
            if e['kind'] == 'unsure' and ((e.get('g') or 0) > 0 or (u and e.get('x') is not None and e['x'] > 0.5)):
                self.sale_wait(e, ev['t'])   # ما نعرف كم علبة، بس الوزن نقص: ينتظر سبب مثل أي شيل، وإلا تنبيه بالغرام
            if e['kind'] == 'taken' and (e['n'] or 0) > 0 and not e.get('calib'):
                st = self.staff.get(sid)
                if st and time.time() < st[0] and st[1] in ('move', 'service'): e['staff'] = st[1]; self._acc(e, st[1], e['n'])   # موظف داس «شيل للنقل/الصيانة» قبل ما يشيل: ما تنتظر بيع
                else: self.sale_wait(e, ev['t'])
            if e['kind'] != 'touch': self._emit('event', e)   # بعد ما ينحسب انتظار البيع (أو وضع الموظف)
            cam = c.get('cam')
            if cam and (self.rec or self.snap): threading.Thread(target=self.evidence, args=(e['id'], cam, ev['t0'], ev['t']), daemon=True).start()
            if e['kind'] == 'returned':   # (مراجعة 2026-12-08) تعبئة علبة علبة (3 ث بين كل وحدة) كانت تطلع «رجعت 1» ×10 وتنقص عدد اليوم 10
                chain, tn = [], e['t']
                for p in reversed(self.ev):
                    if p['sid'] != sid: continue
                    if p['kind'] not in ('returned', 'restock') or p.get('fixed') or tn - p['t'] > self.RESTOCK_GAP: break
                    chain.append(p); tn = p['t']
                # (اختبار المستخدم 2026-12-10: 10 طلعت، 2 نقل، 2 بيع، 1 صيانة، 5 رجعن ورا بعض = كانت تنحسب «تعبئة» وتنبّه على 5)
                # سلسلة رجوع 3 أو أكثر تبقى «رجعت» إذا ما تتجاوز العلب الطالعة المنتظرة؛ إذا أكثر منها فهي تعبئة وما تغطي شي
                total = -sum(p['n'] or 0 for p in chain)
                cap = self._pending(sid) + sum(m for p in chain if p is not e for _, m in (p.get('cov') or []))
                if total >= 3 and (total > cap or any(p['kind'] == 'restock' for p in chain)):
                    for p in chain: p['kind'] = 'restock'; self._uncover(p); self._emit('update', p)
                else: self._cover(e)
            if e['kind'] == 'restock' and not self._restocking(sid):   # (قرار المستخدم 2026-12-10) تعبئة بلا «📦 راح أعبّي» = مخالفة محتملة
                chain, tn = [], e['t']
                for p in reversed(self.ev):
                    if p['sid'] != sid: continue
                    if p['kind'] != 'restock' or tn - p['t'] > self.RESTOCK_GAP: break
                    chain.append(p); tn = p['t']
                if not any(p.get('viol') for p in chain): self._flag(chain[-1], 'restock')
        self.save(); return e
    # ---------- الدليل: مقطع + صورة بعد ----------
    def evidence(self, eid, cam, t0, t1):
        if self.snap:
            try: jpg = self.snap(cam)
            except Exception: jpg = None
            if jpg:
                f = '%s_a.jpg' % eid; open(self.p('img', f), 'wb').write(jpg)
                with self.lock:
                    e = self.find(eid)
                    if e: e['img_a'] = f
        if not self.rec: return
        end = t1 + self.CLIP_POST; time.sleep(max(0, end - time.time()) + self.rec.SEG + 1.5)   # المقطع اللي يغطي آخر ثانية لازم يتسكّر أول
        f = '%s.mp4' % eid; ok = self.rec.clip(cam, t0 - self.CLIP_PRE, end, self.p('clip', f))
        with self.lock:
            e = self.find(eid)
            if e: e['clip'] = f if ok else ''; e['clip_done'] = True; self._emit('media', e)
        if not ok: self.log('[قسطاس] مقطع الحدث %s ما انقص (الكاميرا %s ما كانت تسجّل)' % (eid, cam))
        self.save()
    def find(self, eid): return next((x for x in reversed(self.ev) if x['id'] == eid), None)

    # ---------- البيع: كل علبة تطلع تنتظر بيعها، وإلا إنذار ----------
    def sale_wait(self, e, t):
        shut = not self.is_open()   # بعد الدوام ماكو بيع: إنذار فوري
        e.update(sale='wait', due=t + (0 if shut else self.SALE_WAIT), shut=shut or None, sold=0)
    # (طلب المستخدم 2026-12-10) بنفس المهلة ممكن 2 ينقلن، 2 ينباعن، 1 صيانة، 5 يرجعن: كل علبة طالعة تنحسب بسببها،
    # والإنذار بس على اللي بقت بلا سبب. sold = كم علبة انحسبت، why = {السبب: العدد}
    WHY = {'sold': 'انباعت', 'move': 'نقل', 'service': 'صيانة', 'back': 'رجعت'}
    def _left(self, e): return max(0, (e.get('n') or 1) - (e.get('sold') or 0))
    def _pending(self, sid):
        """كم علبة طالعة من هالعلّاگة بعدها بمهلة البيع وبلا سبب. اللي نبّهت ما تنحسب: رجوع كبير بعد التنبيه أغلب الظن تعبئة،
        وتنبيهات قديمة ما لازم تخلّي تعبئة تنحسب «رجعت» وتمسح سرقة جديدة."""
        return sum(self._left(p) for p in self.ev[-500:] if p['sid'] == sid and p['kind'] == 'taken' and p.get('sale') == 'wait')
    def _restocking(self, sid):
        st = self.staff.get(sid); return bool(st and st[1] == 'restock' and time.time() < st[0])
    def _acc(self, e, why, m):
        if m <= 0: return 0
        w = dict(e.get('why') or {}); w[why] = w.get(why, 0) + m; e['why'] = w; e['sold'] = (e.get('sold') or 0) + m
        if e['sold'] >= (e.get('n') or 1): e['sale'] = 'sold'
        self._emit('settled' if e['sale'] == 'sold' else 'update', e)
        return m
    def _cover(self, r):
        """علبة رجعت للعلّاگة: تغطي أحدث علب طالعة من نفس العلّاگة تنتظر البيع (أو نبّهت). يرجّع كم غطّت."""
        k, r['cov'] = -(r.get('n') or 0), []
        for p in reversed(self.ev):
            if k <= 0: break
            if p is r or p['sid'] != r['sid'] or p.get('sale') not in ('wait', 'alert') or p['kind'] != 'taken': continue
            m = self._acc(p, 'back', min(k, self._left(p))); k -= m
            if m: r['cov'].append([p['id'], m])
        return sum(m for _, m in r['cov'])
    def _uncover(self, r):
        """صارت «تعبئة» (موظف علّگ علب جديدة): ما تغطي علب طالعة، حتى ما تنمسح سرقة بالتعبئة."""
        for pid, m in r.pop('cov', None) or []:
            p = self.find(pid)
            if not p: continue
            w = dict(p.get('why') or {}); w['back'] = max(0, w.get('back', 0) - m); p['why'] = {a: b for a, b in w.items() if b}
            p['sold'] = max(0, (p.get('sold') or 0) - m)
            if p.get('sale') == 'sold' and self._left(p): p['sale'] = 'alert' if p.get('alert_t') else 'wait'
            self._emit('update', p)
    # ---------- ⚠️ المخالفات (قرار المستخدم 2026-12-10: الغرامة يسويها المدير برّا التطبيق، قسطاس يعلّم ويبلّغ بس) ----------
    VIOL = {'restock': 'تعبئة بدون «📦 راح أعبّي»', 'move': 'نقل بدون «🚚 شيل للنقل»', 'service': 'صيانة بدون «🔧 شيل للصيانة»'}
    on_flag = None
    def _flag(self, e, kind):
        if e.get('viol'): return
        e['viol'] = kind; self._emit('violation', e)
        if self.on_flag: threading.Thread(target=self.on_flag, args=(dict(e),), daemon=True).start()
    def seen(self, j):
        """المدير شاف المخالفة (ويتصرف هو برّا التطبيق): تنشال من عداد التنبيهات."""
        with self.lock:
            e = self.find(str(j.get('eid') or ''))
            if not e or not e.get('viol'): raise ValueError('الحدث مو مخالفة')
            if j.get('undo'): e.pop('seen', None)
            else: e['seen'] = time.time()
            self._emit('update', e)
        self.save(); return True
    def staff_mode(self, j):
        """موظف راح يشيل علب للنقل أو الصيانة: اللي يطلع من هالعلّاگة بالدقايق الجاية ما ينتظر بيع."""
        sid, why = str(j.get('id') or ''), str(j.get('why') or '')
        if sid not in self.cfg: raise ValueError('العلّاگة مو موجودة')
        if why == 'off': self.staff.pop(sid, None); return 0
        if why not in ('move', 'service', 'restock'): raise ValueError('السبب غير صالح')
        mins = min(15, max(1, int(j.get('min') or 3))); self.staff[sid] = (time.time() + mins * 60, why); return mins
    def sold(self, j):
        """«✓ انباعت» أو سبب ثاني (نقل/صيانة/رجعت) لكم علبة، أو «✗ ما انباعت = إنذار هسة»."""
        with self.lock:
            e = self.find(str(j.get('eid') or ''))
            if not e or e.get('sale') not in ('wait', 'alert', 'sold'): raise ValueError('الحدث ما ينتظر بيع')
            if j.get('no'): e.update(due=time.time()) if e['sale'] == 'wait' else None
            elif e['sale'] != 'sold':
                why = str(j.get('why') or 'sold')
                if why not in self.WHY: raise ValueError('السبب غير صالح')
                q = self._left(e) if j.get('qty') in (None, '') else int(j.get('qty'))
                if not 1 <= q <= self._left(e): raise ValueError('العدد لازم من 1 لـ %d' % self._left(e))
                self._acc(e, why, q)
                if why == 'sold': e['by'] = 'يدوي'
                if why in ('move', 'service') and not e.get('staff'): self._flag(e, why)   # نقل/صيانة بلا ما يدوس الزر قبل الشيل
        self.save(); return e.get('sale')
    def sales(self, j): return sum(r['covered'] for r in self.sales_detail(j.get('items') or []))
    def sales_detail(self, items):
        """مبيعات الكاشير: [{"code": "123", "qty": 1, "t": وقت، "ref": رقم الفاتورة}]. كل علّاگة إلها رمز منتج (code)؛ البيع يغطي أقدم علب
        طالعة من نفس الرمز طلعت قبل البيع أو بعده بالمهلة. ref (اختياري): نفس الفاتورة إذا انرسلت مرتين ما تنحسب مرتين."""
        if not isinstance(items, list): raise ValueError('items لازم قائمة')
        rows = []
        for it in items[:5000]:   # نتأكد من كل الأسطر قبل ما نغيّر شي
            if not isinstance(it, dict): raise ValueError('كل سطر لازم {code, qty}')
            q = it.get('qty'); q = 1 if q in (None, '') else int(float(q)); t = it.get('t')
            rows.append((str(it.get('code') or '').strip()[:60], q, float(t) if t not in (None, '') else time.time(), str(it.get('ref') or '').strip()[:80]))
        out = []
        with self.lock:
            for code, q, t, ref in rows:
                r = {'code': code, 'qty': q, 'covered': 0}
                if ref: r['ref'] = ref
                key = ref and '%s|%s' % (ref, code)
                if not code or q <= 0: r['skip'] = 'بلا رمز أو العدد صفر'; out.append(r); continue
                if key and key in self.refs: r['dup'] = True; out.append(r); continue
                hooks = {sid for sid, c in self.cfg.items() if str(c.get('code') or '').strip() == code}
                if not hooks: r['unknown_code'] = True
                left = q
                for e in self.ev:
                    if left <= 0: break
                    if e['sid'] in hooks and e.get('sale') in ('wait', 'alert') and abs(e['t'] - t) <= self.SALE_WAIT:
                        k = self._acc(e, 'sold', min(left, self._left(e))); left -= k
                        if k: e['by'] = 'الكاشير'; r.setdefault('events', []).append(e['id'])
                r['covered'] = q - left
                if key: self.refs[key] = time.time()
                out.append(r)
            if len(self.refs) > 20000 or any(time.time() - v > 3 * 86400 for v in list(self.refs.values())[:1]):
                self.refs = {k: v for k, v in self.refs.items() if time.time() - v < 3 * 86400}
                self.refs = dict(list(self.refs.items())[-20000:])
            jwrite(self.p('sale_refs.json'), self.refs)
        self.save(); return out
    def sale_loop(self):
        while True:
            time.sleep(min(5, max(0.5, self.SALE_WAIT / 10)))
            try:
                now, go = time.time(), []
                with self.lock:
                    for e in self.ev[-500:]:
                        if e.get('sale') == 'wait':
                            if not (e['kind'] == 'taken' and (e.get('n') or 0) > 0 or e['kind'] == 'unsure'): e['sale'] = None; continue   # صارت «لمسة» أو صحّحتها
                            if now < e['due']: continue
                            if not e.get('clip_done') and self.rec and self.cfg[e['sid']].get('cam') and now < e['due'] + 60: continue   # ننتظر المقطع شوية
                            e['sale'] = 'alert'; e['alert_t'] = now; go.append(dict(e)); self._emit('alert', e)
                        elif e.get('sale') == 'alert' and e.get('tg') == 'fail' and now - (e.get('tg_t') or 0) > 60 and now - e['alert_t'] < 12 * 3600:
                            go.append(dict(e))   # الإنترنت كان مقطوع: نعيد كل دقيقة لحد 12 ساعة
                if go: self.save()
                for e in go:
                    ok = False
                    if self.alert:
                        try: ok = self.alert(e, dict(self.cfg.get(e['sid']) or {}), self.p('clip', e['clip']) if e.get('clip') else None,
                                             self.p('img', e['img']) if e.get('img') else None, self.p('img', e['img_a']) if e.get('img_a') else None)
                        except Exception as x: self.log('[قسطاس] الإنذار ما وصل: %s' % x)
                    with self.lock:
                        f = self.find(e['id'])
                        if f: f['tg'] = 'off' if ok is None else 'sent' if ok else 'fail'; f['tg_t'] = time.time()   # None = ماكو تلگرام مربوط: ما نعيد
                    self.save()
            except Exception as x: self.log('[قسطاس] فحص البيع: %s' % x)
    def fix(self, j):
        """المستخدم يصحّح حدث: n = كم علبة طلعت (سالب = رجعت، 0 = ولا شي)، أو restock = علّگوا علب جديدة. وزن العلبة يتعدّل من تصحيحاتك."""
        eid = str(j.get('eid') or '')
        with self.lock:
            e = next((x for x in self.ev if x['id'] == eid), None)
            if not e: raise ValueError('الحدث مو موجود')
            c = self.cfg[e['sid']]; u = c.get('unit_d')
            if j.get('restock'):
                e.update(kind='restock', fixed=True, n=min(-1, round(e['d'] / u)) if u else (e.get('n') or -1)); self._emit('update', e); self.save(); return e['n']
            n = int(j.get('n'))
            if not -200 <= n <= 200: raise ValueError('العدد غير صالح')
            e.update(n=n, fixed=True, kind='taken' if n > 0 else 'returned' if n < 0 else 'touch')
            if n > 0 and not e.get('sale'): self.sale_wait(e, e['t'])
            elif n <= 0 and e.get('sale') in ('wait', 'alert'): e['sale'] = None
            self._emit('update', e)
            if n and (not u or abs(e['d'] / n / u - 1) < 0.15):   # بس التصحيح اللي يطابق وزن العلبة يعدّله (علبة أثقل من نوع ثاني ما تخربه)
                c['samples'] = (c.get('samples') or [])[-19:] + [e['d'] / n]; c['unit_d'] = statistics.median(c['samples']); self.det[e['sid']].unit_d = c['unit_d']; c['alt'] = []
            elif n:   # ما يطابق: إذا 3 تصحيحات ورا بعض متفقة بينها، فوزن العلبة المحفوظ هو الغلط (معايرة خربانة) ← ناخذ الجديد
                c['alt'] = (c.get('alt') or [])[-2:] + [e['d'] / n]; A = c['alt']; md = statistics.median(A)
                if len(A) == 3 and md and all(abs(a / md - 1) < 0.1 for a in A):
                    c['samples'] = list(A); c['unit_d'] = md; c['alt'] = []; self.det[e['sid']].unit_d = md
                    self.log('[قسطاس] %s: وزن العلبة انصلح من 3 تصحيحات متفقة' % c['name'])
            if n and c.get('unit_d'): self._learn_prod(e['sid'])
        self.save(); return n
    def _fill_chk(self, sid):
        """سؤال «منتج جديد؟» انجاوب: حدث التعليق يصير تعبئة بعدد العلب (إذا نعرف وزن العلبة)."""
        c = self.cfg[sid]; ch = c.pop('chk', None); c.pop('prev_unit', None)
        e = self.find(ch['eid']) if ch else None; bg = self.box_g(sid)
        if e and e['kind'] == 'newprod':
            e['kind'] = 'restock'
            if bg and e.get('g'): e['n'] = -max(1, round(-e['g'] / bg))
            self._emit('update', e)
    # ---------- حساب IT: أقل وزن لكل عارضة (طلب المستخدم 2026-12-12 «حساب it يبرمجون كل عارضة على اقل وزن تحسبه وتهتم فيه») ----------
    # العارضة = لوحة الوزن (ESP32) وكل چنگالاتها. القيمة بالغرام محفوظة على أول چنگال باللوحة (cfg[board]['min_g']).
    # تتحوّل لوحدات الحسّاس بمعايرة الغرام مال كل چنگال (gpr)؛ چنگال بلا معايرة غرام يبقى على الحساب التلقائي.
    MIN_G_MAX = 2000
    def min_g(self, sid):
        return (self.cfg.get(self.parent(sid)) or {}).get('min_g') or None
    def _min_sync(self, sid):
        det = self.det.get(sid); g = abs((self.cfg.get(sid) or {}).get('gpr') or 0); m = self.min_g(sid)
        if det: det.min_raw = m / g if m and g else None
    # العارضة اسم يجمع أكثر من لوحة (طلب المستخدم 2026-12-12 «خلي العارضة اسم يجمع اكثر من لوحة»): cfg[board]['stand'].
    # اللوحات اللي إلها نفس الاسم = عارضة وحدة، و«أقل وزن» ينضبط إلها كلها سوا. لوحة بلا اسم = لحالها.
    def stand(self, sid):
        return (self.cfg.get(self.parent(sid)) or {}).get('stand') or ''
    def _boards(self, stand=None):
        return sorted(x for x in self.cfg if self.parent(x) == x and (stand is None or (self.cfg[x].get('stand') or '') == stand))
    # القسم اسم يجمع أكثر من عارضة (طلب المستخدم 2026-12-12 «ممكن نخلي اكثر من عارضة بقسم ونقسمهن على هالاساس»): cfg[board]['sect'].
    # الترتيب: قسم ← عارضة ← لوحة ← چنگال. الصفحة تفلتر بالقسم، والتقرير يجمع حسب القسم، و«أقل وزن» ينضبط لقسم كامل.
    def sect(self, sid):
        return (self.cfg.get(self.parent(sid)) or {}).get('sect') or ''
    def set_sect(self, j):
        """{'stand': اسم العارضة أو 'board': رقم اللوحة, 'section': اسم القسم (فارغ = بلا قسم)}."""
        sn = ' '.join(str(j.get('stand') or '').split()); b = str(j.get('board') or ''); name = ' '.join(str(j.get('section') or '').split())[:40]
        with self.lock:
            boards = self._boards(sn) if sn else [b]
            if (sn and not boards) or (not sn and (b not in self.cfg or self.parent(b) != b)): raise ValueError('العارضة مو موجودة')
            for x in boards:
                if name: self.cfg[x]['sect'] = name
                else: self.cfg[x].pop('sect', None)
            self._dirty = True
        self.log('[قسطاس] IT: %s %s' % ('العارضة «%s»' % sn if sn else 'اللوحة ' + b, ('صارت بالقسم «%s»' % name) if name else 'صارت بلا قسم'))
        self.save(); return {'boards': len(boards), 'section': name}
    def set_stand(self, j):
        """{'board': رقم اللوحة, 'stand': اسم العارضة (فارغ = تطلع من العارضة)}. لوحة تدخل عارضة موجودة تاخذ «أقل وزن» مالتها."""
        b = str(j.get('board') or ''); name = ' '.join(str(j.get('stand') or '').split())[:40]
        with self.lock:
            if b not in self.cfg or self.parent(b) != b: raise ValueError('اللوحة مو موجودة')
            if name:
                mates = [x for x in self._boards(name) if x != b]
                self.cfg[b]['stand'] = name
                if mates:
                    for k in ('min_g', 'sect'):   # تاخذ أقل وزن العارضة وقسمها
                        m = self.cfg[mates[0]].get(k)
                        if m: self.cfg[b][k] = m
                        else: self.cfg[b].pop(k, None)
            else: self.cfg[b].pop('stand', None)
            for s in self.cfg:
                if self.parent(s) == b: self._min_sync(s)
            self._dirty = True
        self.log('[قسطاس] IT: اللوحة %s %s' % (b, ('صارت بالعارضة «%s»' % name) if name else 'طلعت من عارضتها'))
        self.save(); return {'board': b, 'stand': name, 'min_g': self.min_g(b)}
    def set_min(self, j):
        """{'board': رقم اللوحة أو 'all'، أو 'stand': اسم العارضة, 'min_g': غرام (0 أو فارغ = تلقائي)}. يرجّع عدد اللوحات اللي تغيّرت."""
        raw = str(j.get('min_g') if j.get('min_g') is not None else '').strip()
        try: g = float(raw) if raw else 0.0
        except ValueError: raise ValueError('اكتب الوزن بالغرام (رقم)')
        if g != g or g < 0 or g > self.MIN_G_MAX: raise ValueError('أقل وزن من 1 لـ %d غرام (0 = تلقائي)' % self.MIN_G_MAX)
        b = str(j.get('board') or ''); sn = ' '.join(str(j.get('stand') or '').split()); sc = ' '.join(str(j.get('section') or '').split())
        with self.lock:
            boards = [x for x in self._boards() if (self.cfg[x].get('sect') or '') == sc] if sc else self._boards(sn) if sn else self._boards() if b == 'all' else [b]
            if (sc and not boards): raise ValueError('القسم مو موجود')
            if (sn and not boards) or (not sn and not sc and b != 'all' and (b not in self.cfg or self.parent(b) != b)): raise ValueError('العارضة مو موجودة')
            for x in boards:
                if g: self.cfg[x]['min_g'] = round(g, 1)
                else: self.cfg[x].pop('min_g', None)
            for s in self.cfg:
                if self.parent(s) in boards: self._min_sync(s)
            self._dirty = True
        self.log('[قسطاس] IT: أقل وزن %s = %s' % ('للقسم «%s»' % sc if sc else 'للعارضة «%s»' % sn if sn else 'لكل العارضات' if b == 'all' else 'للوحة ' + b, ('%g غرام' % g) if g else 'تلقائي'))
        self.save(); return {'boards': len(boards), 'min_g': round(g, 1) if g else None}
    def set(self, j):
        with self.lock: return self._set(j)
    def _set(self, j):   # (مراجعة 2026-12-08) بالقفل: حفظ من خيط ثاني وقت التعديل كان يطلع «dictionary changed size»
        sid = str(j.get('id') or '')
        if sid not in self.cfg: raise ValueError('الميزان مو موجود')
        c = self.cfg[sid]
        if 'name' in j: c['name'] = str(j['name'])[:40] or c['name']
        if 'cam' in j: c['cam'] = str(j['cam'])[:80]; self.rec_sync()
        if 'code' in j:   # المنتج (باركود الكاشير). منتج ثاني: وزن علبته من دفتر المنتجات، وإذا ما بالدفتر يتعلّمه من أول شيل
            new, old = str(j['code']).strip()[:40], str(c.get('code') or '').strip(); c['code'] = new
            if j.get('name_p') and new: self.prods.setdefault(new, {'name': '', 'g': None, 'ss': []})['name'] = str(j['name_p']).strip()[:60]; self._save_prods()
            if new and new != old or c.get('chk'):
                if not self._unit_from_prod(sid):
                    if c.get('chk') or old: c['unit_d'] = None; self.det[sid].unit_d = None; c['samples'] = []; c['alt'] = []
                    else: self._learn_prod(sid)   # أول مرة نكتب رمز لچنگال وزنه معروف: الدفتر يتعلّم
                self._fill_chk(sid)
            elif new and not old: self._learn_prod(sid)
        if j.get('same'):   # «✓ نفس المنتج»: رجّع وزن العلبة القديم
            if c.get('prev_unit'): c['unit_d'] = c['prev_unit']; self.det[sid].unit_d = c['unit_d']
            self._fill_chk(sid)
        if j.get('gcal'):   # معايرة الغرام: الچنگال فارغ، علّگ وزن معروف، وبعدين شيله
            g = float(j['gcal'])
            if not 50 <= g <= 4500: raise ValueError('الوزن المعروف لازم من 50 لـ 4500 غرام')
            self.gcal[sid] = [time.time(), g, 'hang', None]
        if j.get('calib'):   # (مراجعة 2026-12-08) معايرة جديدة تنسى وزن العلبة القديم وقتها (لو كان غلط، مثلاً 3 علب، الشيل الوحد كان ينبلع كميلان)
            self.calib[sid] = time.time(); self.det[sid].unit_d = None
        if 'now' in j:   # «كم علبة بيها هسة؟»: منها نعرف وزن العلّاگة فارغة
            lv = self.det[sid].level; u = c.get('unit_d')
            if lv is not None and int(j['now']) == 0: c['empty'] = lv; self.save(); return c   # «الچنگال فارغ هسة»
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

    # ---------- 📊 التقرير (طلب المستخدم 2026-12-11): كم علبة طلعت بالفترة وشصار بيها، لكل علّاگة ----------
    def report(self, t0, t1):
        with self.lock:
            E = [dict(e) for e in self.ev if t0 <= e['t'] < t1]
            names = {sid: (c.get('name') or sid, c.get('code') or '') for sid, c in self.cfg.items()}
        K = ('taken', 'sold', 'back', 'move', 'service', 'missing', 'waiting', 'refill', 'unsure', 'viol', 'night')
        tot = dict.fromkeys(K, 0); H = {}
        for e in E:
            a = dict.fromkeys(K, 0)
            if e['kind'] == 'taken' and (e.get('n') or 0) > 0 and not e.get('calib'):
                w = e.get('why') or {}; left = max(0, e['n'] - (e.get('sold') or 0))
                a.update(taken=e['n'], sold=w.get('sold', 0), back=w.get('back', 0), move=w.get('move', 0), service=w.get('service', 0))
                if e.get('sale') == 'alert': a['missing'] = left
                elif e.get('sale') == 'wait': a['waiting'] = left
                if e.get('shut'): a['night'] = e['n']
            elif e['kind'] == 'unsure' and e.get('sale') == 'alert': a['unsure'] = 1   # نقص وزن ما معروف عدده، وما إله سبب
            elif e['kind'] == 'restock': a['refill'] = -(e.get('n') or 0)
            if e.get('viol'): a['viol'] = 1
            if not any(a.values()): continue
            h = H.setdefault(e['sid'], dict.fromkeys(K, 0))
            for k in K: h[k] += a[k]; tot[k] += a[k]
        hooks = [{'id': sid, 'name': names.get(sid, (sid, ''))[0], 'code': names.get(sid, (sid, ''))[1], 'stand': self.stand(sid), 'sect': self.sect(sid)} | h for sid, h in H.items()]
        hooks.sort(key=lambda x: (-x['missing'], -x['unsure'], -x['taken']))
        SG = {}   # حسب القسم (بس إذا أكو قسم مسمّى)
        for x in hooks:
            g = SG.setdefault(x['sect'], dict.fromkeys(K, 0) | {'name': x['sect'], 'hooks': 0}); g['hooks'] += 1
            for k in K: g[k] += x[k]
        sections = sorted(SG.values(), key=lambda g: (-g['missing'], -g['unsure'], -g['taken'])) if any(SG) else []
        return {'t0': t0, 't1': t1, 'total': tot, 'hooks': hooks, 'sections': sections}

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
            out.append({'id': sid, 'name': c['name'], 'cam': c.get('cam') or '', 'code': c.get('code') or '', 'online': online,
                        'wait': sum(1 for e in E if e.get('sale') == 'wait'), 'alerts': sum(1 for e in E if e.get('sale') == 'alert'), 'err': d.get('err') or '', 'fill': fill,
                        'sensor': (sensor and tn - ((d.get('dead_h') or {}).get(sid) or 0) > 5) or not online, 'sat': bool(tn - ((d.get('sat_h') or {}).get(sid) or 0) < 30), 'board': self.parent(sid), 'hook': int(sid.split(':h')[1]) if ':h' in sid else 1,
                        'addr': d.get('addr') or '', 'fw': d.get('fw'), 'calibrated': bool(u), 'calibrating': sid in self.calib, 'moving': bool(det and det.moving),
                        'staff': [self.staff[sid][1], self.staff[sid][0]] if sid in self.staff and tn < self.staff[sid][0] else None,
                        'stand': self.stand(sid), 'sect': self.sect(sid), 'min_g': self.min_g(sid), 'min_on': bool(det and det.min_raw),
                        'gpr': bool(c.get('gpr')), 'gcal': (self.gcal.get(sid) or [0, 0, ''])[2] if tn - (self.gcal.get(sid) or [0])[0] < self.CALIB_S else '',
                        'prod': (self.prods.get(c.get('code') or '') or {}).get('name') or '', 'box_g': round(self.box_g(sid)) if self.box_g(sid) else None,
                        'load_g': round(self.load_g(sid)) if self.load_g(sid) is not None else None, 'chk': c.get('chk'),
                        'out': taken - back, 'taken': taken, 'back': back, 'ask': sum(1 for e in E if e['kind'] == 'unsure'), 'now': now,
                        'live': [[t, round((v - base) / -u, 2) if u else round(v - base)] for t, v in lv[::2]],
                        'events': [dict(e) for e in sorted(E, key=lambda e: -e['t'])[:100]]})
        return {'day': day, 'scales': out, 'sale_wait': self.SALE_WAIT, 'products': self.prod_list()[:5000]}
