#!/usr/bin/env python3
# العدّاد بطريقة «نقص الرف + الإيد» من أوله لآخره (طلب المستخدم 2026-12-07: «العداد فاشل… يسويه خارق»؛ كان «بعده على الخط القديم» وعدّه صفر):
#   - إعداد قديم بلا «طريقة» ينقلب وحده لنقص الرف
#   - الجدار الحقيقي يشغّل محرك مرصاد على الكاميرا، والمحرك يشوف علبة تنشال، والعدّاد يحسبها خلال ثواني
#   - صفحة العدّاد: الرقم الكبير، صورة الكاميرا المباشرة ومربع أخضر على مكان العلبة اللي طلعت، و«+» يصحّح عدد العلب
#   - العدّ الذكي (طلب المستخدم 2026-12-07: «أعلى تقنية تحسب وتشوف شيل الإيد»): ذكاء محلي وهمي يستلم نفس المكان قبل/بعد كصورتين بنفس الحجم
#     (+ لحظة الإيد)، يقول 2 والمساحة تقول 1 = سؤال «كم علبة طلعت؟» والزر 2 معلّم؛ جوابك 3 يثبت العدد ويحسب دقة الذكاء
#   - منطق الدمج بلا متصفح: اتفقوا = بلا سؤال، مو متأكد = سؤال بتقدير المساحة، بلا ذكاء = مثل قبل، خطأ 3 مرات = يبطّل يعيد
#   CHROME=/usr/bin/google-chrome python3 tests/test_count_shelf.py   (يحتاج ffmpeg و tests/out/handtake.y4m)
import asyncio, base64, io, json, os, subprocess, sys, tempfile, time, shutil, threading, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8859; OL = 8858; U = 'http://127.0.0.1:%d' % PORT
sys.path.insert(0, os.path.join(ROOT, 'bridge')); import mirsad_count
SHELF = {'missing': 2, 'in_hand': 2, 'unsure': False, 'confidence': 0.9}; SEEN = []
class FakeOllama(BaseHTTPRequestHandler):   # ذكاء محلي وهمي: يجاوب العدّ الذكي، وأي حكم ثاني «مو واضح» حتى ما يغيّر الحالة
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({'models': [{'name': 'qwen3.5:4b'}]}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length']))); sysm = req['messages'][0]['content']
        if sysm.startswith('You count small retail packages'):
            from PIL import Image
            ims = [Image.open(io.BytesIO(base64.b64decode(i))) for i in req['messages'][1]['images']]
            SEEN.append({'n': len(ims), 'sizes': [i.size for i in ims], 'jpg': all(i.format == 'JPEG' for i in ims), 'txt': req['messages'][1]['content']})
            v = SHELF
        else: v = {'verdict': 'unclear', 'item': '', 'summary': '', 'confidence': 0.2, 'risk': 'low'}
        b = json.dumps({'message': {'content': json.dumps(v)}}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
ZL = {'id': 'zl', 'name': 'عارضة يسار', 'section': '', 'x': 0.08, 'y': 0.2, 'w': 0.38, 'h': 0.6}
def get(u): return json.load(urllib.request.urlopen(U + u, timeout=5))
def post(u, j):
    rq = urllib.request.Request(U + u, json.dumps(j).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(rq, timeout=10))
async def until(fn, sec=20, step=0.5):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False

def fusion():
    """منطق الدمج بلا متصفح: حالات وهمية بنفس الكاميرا وذكاء وهمي"""
    d = tempfile.mkdtemp(); res = {}; t = time.time()
    try:
        c = mirsad_count.Counter(d, 'ffmpeg', None, lambda *a: None, lambda m: None)
        c.S.update({'enabled': True, 'cam': 'x', 'mode': 'shelf'})
        box = lambda a: {'x': 0.1, 'y': 0.1, 'w': a, 'h': a}
        rows = [{'id': 'u%d' % i, 'cam': 'x', 'kind': 'removal', 'status': 'pending', 't_start': t - i, 'box': box(0.1), '_fp': 'f'} for i in range(5)]   # وحدة العلبة = 0.01
        rows += [{'id': 'big', 'cam': 'x', 'kind': 'removal', 'status': 'pending', 't_start': t - 9, 'box': box(0.2), '_fp': 'f'}]                        # مساحتها 4 علب
        # (مراجعة 2026-12-08) حالات لازم ما تخرّب العدّ: «غير مؤكد»، نفس غلط قديم (fmem)، تنبيه ✗ كبير (ما يسمّم حجم العلبة)، «فات النظام: شيل»
        rows += [{'id': 'w1', 'cam': 'x', 'kind': 'weak', 'status': 'pending', 't_start': t - 11, 'box': box(0.1)},
                 {'id': 'w2', 'cam': 'x', 'kind': 'weak', 'status': 'pending', 't_start': t - 12, 'box': box(0.1)},
                 {'id': 'fm', 'cam': 'x', 'kind': 'removal', 'status': 'pending', 't_start': t - 13, 'box': box(0.1), 'fmem': 1},
                 {'id': 'no1', 'cam': 'x', 'kind': 'removal', 'status': 'resolved', 'resolution': 'false', 'truth': 'false', 't_start': t - 14, 'box': box(0.3)},
                 {'id': 'no2', 'cam': 'x', 'kind': 'removal', 'status': 'resolved', 'resolution': 'false', 'truth': 'false', 't_start': t - 15, 'box': box(0.3)},
                 {'id': 'no3', 'cam': 'x', 'kind': 'removal', 'status': 'resolved', 'resolution': 'false', 'truth': 'false', 't_start': t - 16, 'box': box(0.3)},
                 {'id': 'ms', 'cam': 'x', 'kind': 'missed', 'truth': 'removal', 'status': 'resolved', 't_start': t - 17, 'box': box(0.1)}]
        A = {'u0': {'missing': 1, 'in_hand': -1, 'unsure': False, 'confidence': 0.9},   # يتفق وية المساحة (1)
             'u1': {'missing': 2, 'in_hand': 3, 'unsure': False, 'confidence': 0.9},    # يختلف: بالإيد 3
             'u2': {'missing': 2, 'in_hand': -1, 'unsure': True, 'confidence': 0.9},    # مو متأكد
             'u3': {'missing': 0, 'in_hand': -1, 'unsure': False, 'confidence': 0.9},   # يكول ماكو شي
             'big': {'missing': 4, 'in_hand': -1, 'unsure': False, 'confidence': 0.8},  # يتفق وية المساحة (4)
             'w1': {'missing': 0, 'in_hand': -1, 'unsure': False, 'confidence': 0.9},   # غير مؤكد + الذكاء ما شاف شي = ما ينحسب
             'w2': {'missing': 1, 'in_hand': 1, 'unsure': False, 'confidence': 0.9},    # غير مؤكد + الذكاء متأكد طلعت وحدة = تنحسب
             'ms': {'missing': 1, 'in_hand': -1, 'unsure': False, 'confidence': 0.9}}
        boom = {'n': 0}; asked = []
        for r in rows: r['_fp'] = 'f_' + r['id']
        def fake2(fp_):
            i = fp_[2:]; asked.append(i)
            if i == 'u4': boom['n'] += 1; raise RuntimeError('ollama down')
            return A[i]
        c.shelf_src = lambda: rows; c.shelf_ai = fake2
        for _ in range(100):
            time.sleep(0.5)
            if boom['n'] >= 1 and set(A) <= set(mirsad_count.jread(c.p('shelf_ai.json'), {}) or {}): break
        time.sleep(8)   # بعد خطأ ما يعيد نفس الحالة فوراً (يستنى دقيقة، بعدين 5، بعدين نص ساعة)
        r = c.shelf_report(mirsad_count.DAY(t)); it = {x['id']: x for x in r['items']}
        res['agree_no_question'] = not it['u0']['ask'] and it['u0']['n'] == 1 and not it['big']['ask'] and it['big']['n'] == 4
        res['disagree_asks_counts_one'] = it['u1']['ask'] and it['u1']['n'] == 1 and it['u1']['ai']['n'] == 3   # ما ننفخ العدد قبل جوابك
        res['unsure_asks_keeps_area'] = it['u2']['ask'] and it['u2']['n'] == 1
        res['ai_zero_asks_keeps_count'] = it['u3']['ask'] and it['u3']['n'] == 1 and it['u3']['out']
        res['error_backs_off'] = boom['n'] == 1 and it['u4']['ai'] is None and it['u4']['ai_fail'] and not it['u4']['ask'] and r['ai_failed'] == 1
        res['weak_needs_sure_ai'] = not it['w1']['out'] and it['w1']['ask'] and it['w1']['n'] == 0 and it['w2']['out'] and it['w2']['n'] == 1 and not it['w2']['ask']
        res['same_old_mistake_never_counted'] = 'fm' not in it and 'fm' not in asked
        res['false_alerts_not_counted_nor_asked'] = not any(it.get(k, {}).get('out') for k in ('no1', 'no2', 'no3')) and not set(asked) & {'no1', 'no2', 'no3'}
        res['false_alerts_dont_poison_unit'] = abs(r['unit'] - 0.01) < 0.002
        res['missed_take_counts_one'] = it['ms']['out'] and it['ms']['n'] == 1
        res['_r'] = {k: v for k, v in r.items() if k != 'items'}
        c.shelf_n({'id': 'u1', 'n': 3}); c.shelf_n({'id': 'u2', 'n': 1}); c.shelf_n({'id': 'w1', 'n': 0}); r = c.shelf_report(mirsad_count.DAY(t))
        res['answer_settles_and_scores'] = r['acc'] == {'ai': [2, 3], 'area': [1, 3]} and {x['id']: x for x in r['items']}['u1']['n'] == 3 \
            and not {x['id']: x for x in r['items']}['u1']['ask'] and r['ask'] == 1
        # (2026-12-08) ميزان مربوط بنفس الكاميرا: رقمه اليوم يطلع ويّا الصفحة، وشيل الميزان القريب بالوقت ينحط يمّ الحالة (للمقارنة، ما يغيّر العدّ)
        c.shelf_scales = lambda cam, day: [{'id': 'b1', 'name': 'علّاگة 1', 'online': True, 'calibrated': True, 'out': 2, 'ev': [[t + 30, 2]]}] if cam == 'x' else []
        r2 = c.shelf_report(mirsad_count.DAY(t)); it2 = {x['id']: x for x in r2['items']}
        res['scale_beside_camera'] = r2['scales'] == [{'id': 'b1', 'name': 'علّاگة 1', 'online': True, 'calibrated': True, 'out': 2}] and it2['u0']['scale_n'] == 2 \
            and it2['ms']['scale_n'] is None and r2['out'] == r['out']
        c.shelf_scales = None
        c.shelf_ai = None; r = c.shelf_report(mirsad_count.DAY(t)); it = {x['id']: x for x in r['items']}
        res['no_ai_asks_only_big'] = r['ai_state'] == 'off' and it['u0']['n'] == 1 and not it['u0']['ask'] and it['big']['ask'] and it['big']['n'] == 1 and it['w2']['ask'] and not it['w2']['out'] and r['ask'] == 2   # الكبيرة (الحجم وحده) + «غير مؤكد» بلا ذكاء
        # (مراجعة 2026-12-08) رقمك الأخير يغلب: ✗ (حكم «غلط») ثم «+» = ترجع تنحسب
        c.shelf_n({'id': 'no1', 'n': 1}); it = {x['id']: x for x in c.shelf_report(mirsad_count.DAY(t))['items']}
        res['plus_after_wrong_x_counts'] = it['no1']['out'] and it['no1']['n'] == 1
        # التقدير الأول ينثبت: حالات جديدة أكبر تغيّر حجم العلبة، بس «big» تبقى 4 (ما ينزل العدد ولا يرجع سؤال)
        rows += [{'id': 'L%d' % i, 'cam': 'x', 'kind': 'removal', 'status': 'pending', 't_start': t - 20 - i, 'box': box(0.2), '_fp': 'f'} for i in range(9)]
        it = {x['id']: x for x in c.shelf_report(mirsad_count.DAY(t))['items']}
        res['first_estimate_stays'] = it['big']['area'] == 4 and it['L0']['area'] == 1
        # ملف الأجوبة انقطع وسط الحفظ (الكهرباء): ينقرا من الاحتياط، وما تضيع الأجوبة
        open(c.p('shelf_fix.json'), 'w').write('{"u1": 3, "u2"')
        F = mirsad_count.jread(c.p('shelf_fix.json'), {}); res['torn_answers_from_backup'] = F.get('u1') == 3
        c.shelf_n({'id': 'u3', 'n': 2}); F = mirsad_count.jread(c.p('shelf_fix.json'), {})
        res['answers_survive_torn_file'] = F.get('u1') == 3 and F.get('u3') == 2
        # 20 جواب بنفس اللحظة ما يمسح واحد الثاني
        th = [threading.Thread(target=c.shelf_n, args=({'id': 'p%d' % i, 'n': 1},)) for i in range(20)]; [x.start() for x in th]; [x.join() for x in th]
        F = mirsad_count.jread(c.p('shelf_fix.json'), {}); res['parallel_answers_kept'] = all(F.get('p%d' % i) == 1 for i in range(20)) and F.get('u1') == 3
    finally: shutil.rmtree(d, ignore_errors=True)
    return res

async def main():
    res0 = fusion()
    srv = ThreadingHTTPServer(('127.0.0.1', OL), FakeOllama); threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp()
    for f in ('mirsad_bridge.py', 'mirsad_count.py', 'count.html'): shutil.copy(os.path.join(ROOT, 'bridge', f), d)
    shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    json.dump({'port': PORT, 'fps': 6, 'auto_ai': False, 'ollama': 'http://127.0.0.1:%d' % OL, 'cameras': [{'id': 'sh', 'name': 'رف الإكسسوار', 'file': os.path.join(HERE, 'out', 'handtake.y4m')}]}, open(os.path.join(d, 'cameras.json'), 'w'))
    os.makedirs(os.path.join(d, 'count'))   # إعداد من نسخة قديمة: خط، وبلا «طريقة»
    json.dump({'enabled': True, 'cam': 'sh', 'line': [0.05, 0.72, 0.95, 0.72], 'in_side': -1}, open(os.path.join(d, 'count', 'settings.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env=dict(os.environ, MIRSAD_CASES_TICK='1')); res = dict(res0)
    try:
        for _ in range(40):
            try: get('/count/state.json'); break
            except Exception: time.sleep(0.25)
        s = get('/count/state.json')
        res['old_setting_becomes_shelf'] = s['settings']['mode'] == 'shelf' and s['configured'] and not s['active']
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1300, 'height': 850}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            cp = await ctx.new_page(); cp.on('pageerror', lambda e: errs.append('count: ' + str(e)))
            await cp.goto(U + '/count'); await cp.wait_for_function("()=>!document.getElementById('shelfv').hidden", timeout=10000)
            res['warns_not_on_wall'] = await until(lambda: cp.evaluate("!document.getElementById('swarn').hidden"), 8)
            await cp.click('#saddw')   # «أضفها للجدار هسة»
            res['added_to_wall'] = bool(await until(lambda: asyncio.sleep(0, get('/count/state.json')['cams'][0]['wall']), 8)) \
                and bool(await until(lambda: cp.evaluate("document.getElementById('swarn').hidden"), 8))
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append('wall: ' + str(e)))
            await wall.goto(U + '/cameras')
            fr = lambda: next(f for f in wall.frames if f.url.endswith('#cam-sh'))
            res['cam_runs'] = bool(await until(lambda: fr().evaluate("S.running && S.frames > 1"), 90, 1))
            await fr().evaluate("(z) => { S.zones = [z]; S.cfg.test = true; S.cfg.testSec = 10; S.cfg.ai = false; saveZones(); saveCfg(); }", ZL)
            t0 = time.time()
            res['engine_take_counted'] = bool(await until(lambda: asyncio.sleep(0, (get('/count/state.json')['shelf'] or {}).get('out', 0) >= 1), 150, 1))
            res['_secs_to_count'] = round(time.time() - t0)
            sh = get('/count/state.json')['shelf']; res['_shelf'] = {k: v for k, v in sh.items() if k != 'items'}
            await cp.bring_to_front()
            res['page_number'] = bool(await until(lambda: cp.evaluate("+document.getElementById('sout').textContent >= 1"), 8))
            res['live_picture_with_box'] = bool(await until(lambda: cp.evaluate("""(() => { const i = document.getElementById('simg'), c = document.getElementById('scv'); if(!i.naturalWidth || !c.width) return false;
                const x = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let g = 0; for(let k = 0; k < x.length; k += 4) if(x[k+3] && x[k+1] > 180 && (x[k] < 120 || x[k] > 230) && x[k+2] < 170) g++; return g > 30; })()"""), 10))   # أخضر (طلعت) أو أصفر (تنتظر)
            # العدّ الذكي: نفس المكان قبل/بعد بنفس الحجم (+ لحظة الإيد إذا موجودة)، الذكاء يقول 2 والمساحة 1 = سؤال
            res['ai_got_same_spot_pair'] = bool(await until(lambda: asyncio.sleep(0, bool(SEEN)), 60, 1)) and SEEN[0]['jpg'] and SEEN[0]['n'] >= 2 \
                and SEEN[0]['sizes'][0] == SEEN[0]['sizes'][1] and SEEN[0]['sizes'][0][1] == 448 and 'BEFORE' in SEEN[0]['txt']
            res['_seen'] = SEEN[:1]
            it = lambda: next((x for x in get('/count/state.json')['shelf']['items'] if x.get('ai')), None)
            x = await until(lambda: asyncio.sleep(0, it()), 30, 1)
            res['ai_count_used'] = bool(x) and x['ai']['n'] == 2 and x['n'] == 1 and x['ask']   # الذكاء 2 والمساحة 1: نحسبها وحدة لحد ما تجاوب
            res['question_card_shows'] = bool(await until(lambda: cp.evaluate("!document.getElementById('sask').hidden && document.querySelector('#saskb button.hint').dataset.a === '2'"), 10))
            res['wall_badge_counts_question'] = get('/count/badge.json')['n'] >= 1
            await cp.click('#saskb [data-a="3"]')
            res['answer_settles_count'] = bool(await until(lambda: asyncio.sleep(0, (lambda s: s['acc']['ai'] == [0, 1] and any(i['fixed'] and i['n'] == 3 and not i['ask'] for i in s['items']))(get('/count/state.json')['shelf'])), 10))
            res['answer_reaches_camera_tile'] = bool(await until(lambda: fr().evaluate("S.events.some(e => e.truth && e.status === 'resolved')"), 15))   # الجدار يوصل جوابك للكاميرا حتى تتعلّم منه
            # (مراجعة 2026-12-08) «طلعت» من صفحة العدّاد = بيع، مو «سرقة مؤكدة» بالتقرير اليومي
            res['counted_is_sold_not_theft'] = await fr().evaluate("S.events.filter(e => e.truth && e.status === 'resolved').every(e => e.resolution === 'sold')")
            res['card_hides_after_answer'] = bool(await until(lambda: cp.evaluate("document.getElementById('sask').hidden"), 10))
            res['ai_line_shows_accuracy'] = bool(await until(lambda: cp.evaluate("/الذكاء صح 0 من 1/.test(document.getElementById('ssub').textContent)"), 10))
            n0 = await cp.evaluate("+document.getElementById('sout').textContent")
            await cp.evaluate("document.querySelectorAll('#stab tr')[0].querySelectorAll('[data-n]')[1].click()")   # «+» بأول علبة
            res['plus_fixes_count'] = bool(await until(lambda: cp.evaluate("+document.getElementById('sout').textContent === %d" % (n0 + 1)), 8))
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

if __name__ == "__main__": asyncio.run(main())
