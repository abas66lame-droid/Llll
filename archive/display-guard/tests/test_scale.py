#!/usr/bin/env python3
# ميزان العلّاگة (طلب المستخدم 2026-12-07 «لازم نبدي نجرب الميزان»): قطعة وهمية (tests/fake_scale.py) بنفس كلام القطعة الحقيقية، ~2 دقيقة:
#   1) بلا متصفح، الحساب نفسه: يلكَه القطعة بالشبكة؛ «شيل علبة وحدة» يعلّمه وزن العلبة؛ شيل 2 = «طلعت 2»؛ شيل ورجوع بنفس الثواني = لمسة؛
#      رجوع = «رجعت 1»؛ علبة وزنها مو مضبوط = «❓ مو متأكد» وتصحيحك يحسم بدون ما يخرب وزن العلبة؛ الزحف البطيء ما يسوي حدث؛
#      «كم بيها هسة؟» يعطي العدد الحالي؛ صورة الكاميرا لحظة الإيد؛ القطعة تنطفي وترجع (العدّاد يبدي من صفر) وما يضيع شي؛ يتذكر بعد إعادة التشغيل
#   2) الجسر الحقيقي + الصفحة (إذا CHROME): زر الجدار، الكارت، المعايرة من الزر، «طلعت 1» بالصفحة، سؤال ❓ والجواب من الصفحة
#   CHROME=/usr/bin/google-chrome python3 tests/test_scale.py
import asyncio, json, os, shutil, subprocess, sys, tempfile, time, threading, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, os.path.join(ROOT, 'bridge')); sys.path.insert(0, HERE)
import mirsad_scale
from fake_scale import FakeScale
JPG = b'\xff\xd8\xff\xe0fake-camera-frame\xff\xd9'

def wait(fn, sec=20):
    for _ in range(int(sec / 0.1)):
        try:
            v = fn()
            if v: return v
        except Exception: pass
        time.sleep(0.1)
    return False

def core():
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8961, 47911); snaps = []
    def snap(cam): snaps.append(cam); return JPG
    S = mirsad_scale.Scales(d, snap=snap, hosts=lambda: ['127.0.0.1:47911'], tick=0.2)
    try:
        res['found_on_network'] = bool(wait(lambda: S.state()['scales'] and S.state()['scales'][0]['online'], 15))
        sid = S.state()['scales'][0]['id']; S.set({'id': sid, 'cam': 'as56', 'name': 'سماعات بيض'}); time.sleep(3)
        ev = lambda: S.state()['scales'][0]['events']
        S.set({'id': sid, 'calib': 1}); fs.take(1)
        res['calibrated_by_one_take'] = bool(wait(lambda: S.state()['scales'][0]['calibrated'], 10)) and abs(S.cfg[sid]['unit_d'] + 41000) < 2000
        fs.take(2); e = wait(lambda: next((x for x in ev() if not x.get('calib') and x['kind'] == 'taken'), None), 10)
        res['take_two'] = bool(e) and e['n'] == 2 and e['img'] and open(os.path.join(d, 'img', e['img']), 'rb').read() == JPG and 'as56' in snaps
        time.sleep(1); fs.take(1); time.sleep(4); fs.put(1)
        res['take_and_put_back_is_touch'] = bool(wait(lambda: sum(1 for x in ev() if x['kind'] == 'touch') == 2, 10))
        time.sleep(1); fs.put(1); res['return_one'] = bool(wait(lambda: any(x['kind'] == 'returned' and x['n'] == -1 for x in ev()), 10))
        time.sleep(1); u0 = S.cfg[sid]['unit_d']; fs.take(1.5)   # علبة أثقل (نوع ثاني): نص الطريق
        q = wait(lambda: next((x for x in ev() if x['kind'] == 'unsure'), None), 10)
        res['odd_weight_asks'] = bool(q) and S.state()['scales'][0]['ask'] == 1
        if q: S.fix({'eid': q['id'], 'n': 2})
        res['answer_settles_keeps_unit'] = S.state()['scales'][0]['ask'] == 0 and S.cfg[sid]['unit_d'] == u0
        n_ev = len(ev()); fs.drift = 300; time.sleep(8); fs.drift = 2   # زحف بطيء (حرارة): 0.06 علبة/ثانية
        res['slow_drift_no_event'] = len(ev()) == n_ev
        S.set({'id': sid, 'now': 6}); time.sleep(1); res['now_count'] = S.state()['scales'][0]['now'] == 6
        fs.take(1); wait(lambda: len(ev()) == n_ev + 1, 10); res['now_follows_take'] = S.state()['scales'][0]['now'] == 5
        st = S.state()['scales'][0]; res['day_total'] = st['taken'] == 1 + 2 + 2 + 1 and st['back'] == 1 and st['out'] == 5
        fc = S.for_cam('as56'); res['for_counter_page'] = len(fc) == 1 and fc[0]['out'] == 5 and fc[0]['calibrated'] and sum(n for _, n in fc[0]['ev']) == 5 and S.for_cam('other') == []
        res['_events'] = [(x['kind'], x['n'], x['x']) for x in sorted(ev(), key=lambda x: x['t'])]
        fs.restart(); time.sleep(2); fs.take(1)
        res['device_restart_ok'] = bool(wait(lambda: S.state()['scales'][0]['taken'] == 7, 12))
        S2 = mirsad_scale.Scales(d, hosts=lambda: []); st2 = S2.state()['scales'][0]
        res['remembers_after_restart'] = st2['calibrated'] and st2['taken'] == 7 and st2['name'] == 'سماعات بيض'
    finally: fs.http.shutdown(); shutil.rmtree(d, ignore_errors=True)
    return res

def sim():
    """(مراجعة 2026-12-08) نفس نموذج القطعة الوهمية، بس نغذّي الكاشف مباشرة: علبة = -41000، تذبذب 80، إيد ترجّ ±0.6 علبة"""
    import random, math
    res = {}; U = -41000.0
    def run(rate, steps, noise=80, unit=U, seed=1):
        R = random.Random(seed); det = mirsad_scale.Det(unit); t = 0.0; lvl = 10 * -unit; evs = []
        for kind, sec, k in steps:
            for i in range(int(sec * rate)):
                t += 1.0 / rate; v = lvl + R.gauss(0, noise)
                if kind == 'hand': v += 0.6 * -unit * math.sin(2 * math.pi * 1.7 * t + R.random()) + R.gauss(0, 0.2 * -unit)
                e = det.feed(t, v)
                if e: evs.append(round(e['d'] / unit, 2))
            if kind == 'take': lvl += k * unit
            if kind == 'put': lvl -= k * unit
        return evs
    long = lambda h: [('still', 20, 0), ('hand', h, 0), ('take', 0, 1), ('still', 6, 0)]
    res['hand_25s_then_take_counted'] = all(run(10, long(25), seed=s) == [1.0] for s in range(3))
    res['hand_40s_then_take_counted'] = all(run(10, long(40), seed=s) == [1.0] for s in range(3))
    rush = [('still', 10, 0)] + [x for _ in range(6) for x in (('hand', 2.5, 0), ('take', 0, 1), ('still', 0.5, 0))] + [('still', 6, 0)]
    r = run(10, rush); res['rush_hour_total_right'] = abs(sum(r) - 6) < 0.3; res['_rush'] = r
    res['fast_board_80hz'] = all(run(80, [('still', 15, 0), ('hand', h, 0), ('take', 0, 1), ('still', 6, 0)], noise=200, seed=h) == [1.0] for h in (2, 4, 6, 10))
    # المدير: تعبئة، معايرة، عنوان جديد، دوران millis، 3 تصحيحات
    d = tempfile.mkdtemp()
    try:
        S = mirsad_scale.Scales(d, hosts=lambda: [], tick=99); sid = 'ms-TEST'
        S.cfg[sid] = {'name': 'ت', 'cam': '', 'unit_d': U, 'empty': None, 'samples': [U]}; S.det[sid] = mirsad_scale.Det(U); S.live[sid] = mirsad_scale.collections.deque(maxlen=150)
        for i in range(30): S.det[sid].sds.append(80)
        e = S.event(sid, {'t': 1000.0, 'd': -10.3 * U, 't0': 998.0})
        res['restock_not_a_return'] = e['kind'] == 'restock' and e['n'] == -10
        st = S.state(time.strftime('%Y-%m-%d', time.localtime(1000)))['scales'][0]
        res['restock_keeps_day_number'] = st['out'] == 0 and st['back'] == 0 and st['fill'] == 10
        res['restock_answer'] = S.fix({'eid': e['id'], 'restock': 1}) == -10 and S.fix({'eid': e['id'], 'n': -30}) == -30
        S.cfg[sid]['unit_d'] = None; S.det[sid].unit_d = None; S.calib[sid] = 2000.0
        e1 = S.event(sid, {'t': 2001.0, 'd': 10 * -U, 't0': 1999.0})   # تحميل بدا قبل الضغطة
        res['calib_ignores_change_before_click'] = S.cfg[sid]['unit_d'] is None and not e1.get('calib') and sid in S.calib
        e2 = S.event(sid, {'t': 2010.0, 'd': U, 't0': 2008.0})
        res['calib_takes_next_real_take'] = e2.get('calib') and S.cfg[sid]['unit_d'] == U and sid not in S.calib
        S.cfg[sid]['unit_d'] = S.det[sid].unit_d = 10 * -U; S.cfg[sid]['samples'] = [10 * -U]   # معايرة خربانة: إشارة غلط و10 أضعاف
        ids = [S.event(sid, {'t': 3000.0 + 30 * i, 'd': U, 't0': 2999.0 + 30 * i})['id'] for i in range(3)]
        for i in ids: S.fix({'eid': i, 'n': 1})
        res['three_corrections_heal_bad_unit'] = abs(S.cfg[sid]['unit_d'] - U) < 1
        n0 = len(S.ev); S.dev[sid] = {'addr': 'a:80', 'seq': 500, 'ok': 0.0, 'new': 0.0, 'err': '', 'fw': 1, 'sat': 0.0}
        S.add(sid, 'b:80'); res['new_address_keeps_reading_place'] = S.dev[sid]['seq'] == 500 and S.dev[sid]['addr'] == 'b:80'
        det = S.det[sid]; det.last_t = 5000.0
        res['old_readings_replay_ignored'] = det.feed(4998.0, 1) is None and det.last_t == 5000.0
        # (مراجعة 2026-12-08) مراجع مستقل على الميزان:
        # 1) معايرة خربانة (3 علب انحسبت «علبة وحدة»): الشيل الوحد ينبلع كميلان؛ معايرة جديدة لازم تنساها وتاخذ الشيل الجاي
        S2 = mirsad_scale.Scales(tempfile.mkdtemp(), hosts=lambda: [], tick=99); h = 'ms-CAL'
        S2.cfg[h] = {'name': 'م', 'cam': '', 'unit_d': 3 * U, 'empty': None, 'samples': [3 * U]}; S2.det[h] = mirsad_scale.Det(3 * U); S2.live[h] = mirsad_scale.collections.deque(maxlen=150)
        R = random.Random(3); tt = [time.time() - 30]; lv = [10 * -U]
        def feedS(sec, sc=S2, sid=h):
            for i in range(int(sec * 10)): tt[0] += 0.1; sc.feed(sid, tt[0], lv[0] + R.gauss(0, 80))
        feedS(8); lv[0] += U; feedS(20)
        res['_bad_unit_swallows'] = len(S2.ev) == 0
        S2.set({'id': h, 'calib': 1}); tt[0] = time.time(); lv[0] += U; feedS(5)
        res['recalibration_fixes_bad_unit'] = abs(S2.cfg[h]['unit_d'] - U) < 1500 and h not in S2.calib
        # 2) معايرة بالاتجاه المعاكس (رجّعوا علبة) ما تصير وزن العلبة
        S2.set({'id': h, 'calib': 1}); lv[0] -= U; feedS(5)
        res['calib_refuses_opposite_sign'] = S2.cfg[h]['unit_d'] < 0 and h in S2.calib and S2.ev[-1]['kind'] == 'returned'
        # 3) المعايرة تنتهي وحدها بعد 3 دقايق بلا شيل
        S2.CALIB_S = 0.5; time.sleep(0.6); feedS(1)
        res['calib_expires'] = h not in S2.calib and S2.det[h].unit_d == S2.cfg[h]['unit_d']
        # 4) تعبئة علبة علبة: «تعبئة» مو «رجعت»، وعدد اليوم ما ينقص
        for i in range(2): lv[0] += U; feedS(5)
        feedS(25); n0 = len(S2.ev)   # (شيل ورجوع خلال 20 ث = لمسة، فالتعبئة تبدي بعدها)
        for i in range(5): lv[0] -= U; feedS(4)
        st = S2.state()['scales'][0]
        res['restock_one_by_one'] = [e['kind'] for e in S2.ev[n0:]] == ['restock'] * 5 and st['out'] == 2 and st['back'] == 0 and st['fill'] == 5   # (الرجعة من فحص 2 والشيل وراها = لمسة)
        res['_restock'] = [(e['kind'], e['n']) for e in S2.ev[n0:]], st['out'], st['fill'], st['taken'], st['back']
        # 5) ساعة الحاسبة رجعت ساعة لورا: الميزان يكمل يحسب (قبل: أطرش لحد ما الساعة توصل للوقت القديم)
        tt[0] -= 3600; feedS(5); n1 = len(S2.ev); lv[0] += U; feedS(5)
        res['clock_back_keeps_counting'] = len(S2.ev) == n1 + 1 and S2.ev[-1]['kind'] == 'taken'
        # 6) أرقام الأحداث أرقام بس (صورة «e…b» ما كانت تنفتح)
        a = S2.event(h, {'t': 7000.0, 'd': U, 't0': 6999.0}); b = S2.event(h, {'t': 7000.0, 'd': U, 't0': 6999.0})
        res['event_ids_numeric'] = all(x['id'][1:].isdigit() for x in (a, b)) and a['id'] != b['id']
        # 7) انقطاع الكهرباء وقت الحفظ: الملف المقطوع ينقرا من النسخة الاحتياطية (المعايرة ما تروح)
        S2.save(); S2.save(); open(S2.p('scales.json'), 'w').close()
        res['torn_file_from_backup'] = abs((mirsad_scale.jread(S2.p('scales.json'), {}).get(h) or {}).get('unit_d') or 0) > 0
    finally: shutil.rmtree(d, ignore_errors=True)
    # (مراجعة 2026-12-08) اهتزاز دائم جديد (مروحة/ثلاجة جنب الرف): العلّاگة لازم ترجع «ثابتة» بعد دقيقتين، مو «إيد» للأبد
    R = random.Random(5); det = mirsad_scale.Det(None); t = 0.0
    for i in range(300): t += 0.1; det.feed(t, 400000 + R.gauss(0, 80))
    for i in range(1500): t += 0.1; det.feed(t, 400000 + R.gauss(0, 1500))
    res['new_vibration_relearned'] = not det.moving and (det.noise() or 0) > 600
    return res

def multi():
    """قطعة وحدة عليها 3 علّاگات (FW 3): تطلع 3 موازين، والشيل من الثانية يحسب بيها بس"""
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8965, 47915, hooks=3, dev='ms-FAKEMULTI001')
    S = mirsad_scale.Scales(d, hosts=lambda: ['127.0.0.1:47915'], tick=0.2)
    try:
        res['three_hooks_found'] = bool(wait(lambda: len(S.state()['scales']) == 3 and all(x['online'] for x in S.state()['scales']), 15))
        st = {x['hook']: x for x in S.state()['scales']}; h2 = st[2]['id']
        res['hooks_named_by_board'] = st[1]['id'] == 'ms-FAKEMULTI001' and h2 == 'ms-FAKEMULTI001:h2' and st[3]['board'] == 'ms-FAKEMULTI001'
        time.sleep(3); S.set({'id': h2, 'calib': 1}); fs.take(1, hook=1)
        res['calibrate_one_hook'] = bool(wait(lambda: S.cfg[h2]['unit_d'], 10)) and not S.cfg['ms-FAKEMULTI001']['unit_d']
        fs.take(2, hook=1); e = wait(lambda: next(x for x in S.state()['scales'] if x['id'] == h2)['taken'] == 3, 10)
        others = [x for x in S.state()['scales'] if x['id'] != h2]
        res['take_counts_on_that_hook_only'] = bool(e) and all(not x['events'] for x in others)
        # (FW 4) سلك العلّاگة الثالثة انفصل: هي بس «ما تقرا»، والثانية تبقى تحسب
        fs.dead.add(2); time.sleep(2.5)
        st = {x['hook']: x for x in S.state()['scales']}
        fs.take(1, hook=1); e2 = wait(lambda: next(x for x in S.state()['scales'] if x['id'] == h2)['taken'] == 4, 10)
        res['one_dead_hook_only'] = not st[3]['sensor'] and st[1]['sensor'] and st[2]['sensor'] and bool(e2)
        fs.dead.clear(); time.sleep(6.5); res['dead_hook_comes_back'] = all(x['sensor'] for x in S.state()['scales'])
    finally: fs.http.shutdown(); shutil.rmtree(d, ignore_errors=True)
    return res

async def page():
    from playwright.async_api import async_playwright
    res = {}; d = tempfile.mkdtemp(); fs = FakeScale(8963, 47913); PORT = 8962; U = 'http://127.0.0.1:%d' % PORT
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'mirsad_scale.py', 'scale.html', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shot = os.path.join(d, 'cam.mp4'); subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=5', '-t', '3', '-pix_fmt', 'yuv420p', shot], check=True)
    json.dump({'port': PORT, 'auto_ai': False, 'scales': ['127.0.0.1:47913'], 'wall': [], 'cameras': [{'id': 'as56', 'name': 'AS 5+6', 'file': shot}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); errs = []
            pg = await b.new_page(viewport={'width': 1100, 'height': 900}); pg.on('pageerror', lambda e: errs.append(str(e)))
            async def until(js, sec=20):
                for _ in range(sec * 4):
                    try:
                        if await pg.evaluate(js): return True
                    except Exception: pass
                    await asyncio.sleep(0.25)
                return False
            for _ in range(40):
                try: urllib.request.urlopen(U + '/scale/state.json', timeout=2); break
                except Exception: await asyncio.sleep(0.25)
            res['wall_button'] = '⚖️ الميزان' in urllib.request.urlopen(urllib.request.Request(U + '/cameras', headers={'Accept': 'text/html'}), timeout=5).read().decode('utf-8')
            await pg.goto(U + '/scale')
            res['card_online'] = await until("!!document.querySelector('.dot.on')")
            await pg.select_option('[data-cam]', 'as56'); await asyncio.sleep(1.5)
            await pg.click('[data-calib]'); res['calib_prompt'] = await until("/هسة شيل علبة وحدة/.test(document.body.textContent)", 5)
            await asyncio.to_thread(fs.take, 1)
            res['calibrated_on_page'] = await until("!document.querySelector('.warn')", 10)
            await asyncio.sleep(1); await asyncio.to_thread(fs.take, 1)
            res['taken_shows'] = await until("document.querySelector('.vout').textContent === '2'", 10)
            res['event_has_camera_photo'] = await until("[...document.querySelectorAll('.ev img')].some(i => i.naturalWidth > 0)", 10)
            await asyncio.sleep(1); await asyncio.to_thread(fs.take, 1.5)
            res['question_shows'] = await until("!!document.querySelector('.q')", 10)
            res['_page_events'] = await pg.evaluate("[...document.querySelectorAll('.ev')].map(e => e.textContent.slice(0, 60))")
            await pg.evaluate("(() => { const b = document.querySelector('.q [data-n=\"2\"]'); if (b) b.click(); })()")
            res['answer_counts'] = await until("!document.querySelector('.q') && document.querySelector('.vout').textContent === '4'", 10)
            os.makedirs(os.path.join(HERE, 'out'), exist_ok=True); await pg.screenshot(path=os.path.join(HERE, 'out', 'scale_page.png'), full_page=True)
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); fs.http.shutdown(); shutil.rmtree(d, ignore_errors=True)
    return res

res = sim(); print(json.dumps(res, ensure_ascii=False)); res.update(multi()); res.update(core())
if os.environ.get('CHROME'): res.update(asyncio.run(page()))
print(json.dumps(res, ensure_ascii=False, indent=1))
bad = [k for k, v in res.items() if not k.startswith('_') and not v]
print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)
