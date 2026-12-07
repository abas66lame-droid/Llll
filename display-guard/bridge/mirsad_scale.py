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
import json, os, socket, statistics, threading, time, urllib.request, collections

def jread(fp, d=None):
    try: return json.load(open(fp, encoding='utf-8'))
    except Exception: return d
def jwrite(fp, obj):
    tmp = fp + '.tmp'; json.dump(obj, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, fp)
DAY = lambda t: time.strftime('%Y-%m-%d', time.localtime(t))

class Det:
    """كاشف الأحداث من الوزن الخام. unit_d = تغيّر الوزن الخام لما تطلع علبة وحدة (بإشارته)، None قبل المعايرة."""
    W, HOLD = 8, 1.5
    def __init__(self, unit_d=None):
        self.unit_d = unit_d; self.win = collections.deque(maxlen=self.W); self.sds = collections.deque(maxlen=300)
        self.base = None; self.cand = None; self.cand_t = 0.0; self.level = None; self.moving = False; self.move_t = 0.0
    def noise(self):
        if len(self.sds) < 10: return None
        return sorted(self.sds)[len(self.sds) // 5]   # أهدأ الفترات = تذبذب القطعة نفسها
    def small(self):
        n = self.noise() or 0
        return max(0.35 * abs(self.unit_d), 6 * n) if self.unit_d else max(25 * n, 1.0)
    def feed(self, t, v):
        """قراءة وحدة. يرجّع حدث {'t','d','t0'} إذا الوزن انتقل لمستوى ثابت جديد، وإلا None."""
        self.win.append(float(v))
        if len(self.win) < self.W: return None
        m = sum(self.win) / self.W; sd = statistics.pstdev(self.win); self.sds.append(sd); n = self.noise() or sd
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
    def __init__(self, d, snap=None, log=lambda m: None, hosts=lambda: [], tick=0.3):
        self.D = d; os.makedirs(os.path.join(d, 'img'), exist_ok=True)
        self.snap, self.log, self.hosts, self.tick = snap, log, hosts, tick
        self.cfg = jread(self.p('scales.json'), {}) or {}; self.ev = jread(self.p('events.json'), []) or []
        self.dev = {}; self.lock = threading.RLock(); self.det = {}; self.live = {}; self.hand = {}; self.calib = set()
        threading.Thread(target=self.discover_loop, daemon=True).start()
    def p(self, *a): return os.path.join(self.D, *a)
    def save(self):
        with self.lock: jwrite(self.p('scales.json'), self.cfg); jwrite(self.p('events.json'), self.ev[-3000:])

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
            self.dev[sid] = {'addr': addr, 'seq': 0, 'ok': 0.0, 'err': '', 'fw': None}
            self.cfg.setdefault(sid, {'name': 'علّاگة %d' % (len(self.cfg) + 1), 'cam': '', 'unit_d': None, 'empty': None, 'samples': []})
            if sid not in self.det: self.det[sid] = Det(self.cfg[sid].get('unit_d')); self.live[sid] = collections.deque(maxlen=150)
        if new: self.log('[ميزان] لكَينا القطعة %s على %s' % (sid, addr)); threading.Thread(target=self.poll, args=(sid,), daemon=True).start(); self.save()
    def discover_loop(self):
        while True:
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
                d.update(ok=now, err='', fw=j.get('fw'))
                for q, ms, raw in j.get('r') or []:
                    d['seq'] = max(d['seq'], int(q) + 1); self.feed(sid, now - (int(j['ms']) - int(ms)) / 1000.0, raw)
            except Exception as e: d['err'] = type(e).__name__
            time.sleep(self.tick)
    def feed(self, sid, t, raw):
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
        c = self.cfg[sid]; u = c.get('unit_d'); eid = 'e%d' % int(ev['t'] * 1000)
        e = {'id': eid, 'sid': sid, 't': ev['t'], 'd': round(ev['d'], 1), 'n': None, 'x': None, 'kind': 'unsure', 'fixed': False, 'img': ''}
        h = self.hand.pop(sid, None)
        if h and abs(h[0] - ev['t0']) < 30:
            f = '%s.jpg' % eid; open(self.p('img', f), 'wb').write(h[1]); e['img'] = f
        if sid in self.calib:   # «شيل علبة وحدة هسة»: هذا التغيير = علبة وحدة
            self.calib.discard(sid); c['unit_d'] = ev['d']; c['samples'] = [ev['d']]; self.det[sid].unit_d = ev['d']
            e.update(n=1, x=1.0, kind='taken', calib=True); self.log('[ميزان] %s: عرفنا وزن العلبة' % c['name'])
        elif u:
            x = ev['d'] / u; n = round(x); e['x'] = round(x, 2)
            if n != 0 and abs(x - n) <= 0.25: e.update(n=n, kind='taken' if n > 0 else 'returned')
            elif n == 0 and abs(x) < 0.25: e.update(n=0, kind='touch')
        with self.lock:
            last = next((p for p in reversed(self.ev) if p['sid'] == sid), None)
            if last and e['kind'] in ('taken', 'returned') and last['kind'] in ('taken', 'returned') and not last.get('calib') and ev['t'] - last['t'] < 20 and e['n'] == -last['n']:
                last['kind'] = e['kind'] = 'touch'; last['undo'] = e['id']   # شالها ورجّعها بنفس الثواني: ولا شي
            self.ev.append(e)
        self.save(); return e
    def fix(self, j):
        """المستخدم يصحّح حدث: n = كم علبة طلعت (سالب = رجعت، 0 = ولا شي). وزن العلبة يتعدّل من تصحيحاتك."""
        eid, n = str(j.get('eid') or ''), int(j.get('n'))
        if not -20 <= n <= 20: raise ValueError('العدد غير صالح')
        with self.lock:
            e = next((x for x in self.ev if x['id'] == eid), None)
            if not e: raise ValueError('الحدث مو موجود')
            e.update(n=n, fixed=True, kind='taken' if n > 0 else 'returned' if n < 0 else 'touch'); c = self.cfg[e['sid']]
            u = c.get('unit_d')
            if n and (not u or abs(e['d'] / n / u - 1) < 0.15):   # بس التصحيح اللي يطابق وزن العلبة يعدّله (علبة أثقل من نوع ثاني ما تخربه)
                c['samples'] = (c.get('samples') or [])[-19:] + [e['d'] / n]; c['unit_d'] = statistics.median(c['samples']); self.det[e['sid']].unit_d = c['unit_d']
        self.save(); return n
    def set(self, j):
        sid = str(j.get('id') or '')
        if sid not in self.cfg: raise ValueError('الميزان مو موجود')
        c = self.cfg[sid]
        if 'name' in j: c['name'] = str(j['name'])[:40] or c['name']
        if 'cam' in j: c['cam'] = str(j['cam'])[:80]
        if j.get('calib'): self.calib.add(sid)
        if 'now' in j:   # «كم علبة بيها هسة؟»: منها نعرف وزن العلّاگة فارغة
            lv = self.det[sid].level; u = c.get('unit_d')
            if lv is None or not u: raise ValueError('عرّفني وزن العلبة أول')
            c['empty'] = lv + int(j['now']) * u
        self.save(); return c

    # ---------- للصفحة ----------
    def state(self, day=None):
        day = day or DAY(time.time()); out = []
        for sid, c in self.cfg.items():
            d = self.dev.get(sid) or {}; det = self.det.get(sid); u = c.get('unit_d')
            E = [e for e in self.ev if e['sid'] == sid and DAY(e['t']) == day]
            taken = sum(e['n'] for e in E if e['kind'] == 'taken'); back = -sum(e['n'] for e in E if e['kind'] == 'returned')
            now = round((det.level - c['empty']) / -u) if det and det.level is not None and u and c.get('empty') is not None else None
            lv = list(self.live.get(sid) or [])[-120:]; base = det.base if det and det.base is not None else (lv[-1][1] if lv else 0)
            out.append({'id': sid, 'name': c['name'], 'cam': c.get('cam') or '', 'online': bool(d.get('ok') and time.time() - d['ok'] < 5), 'err': d.get('err') or '',
                        'addr': d.get('addr') or '', 'fw': d.get('fw'), 'calibrated': bool(u), 'calibrating': sid in self.calib, 'moving': bool(det and det.moving),
                        'out': taken - back, 'taken': taken, 'back': back, 'ask': sum(1 for e in E if e['kind'] == 'unsure'), 'now': now,
                        'live': [[t, round((v - base) / -u, 2) if u else round(v - base)] for t, v in lv[::2]],
                        'events': [dict(e) for e in sorted(E, key=lambda e: -e['t'])[:100]]})
        return {'day': day, 'scales': out}
