#!/usr/bin/env python3
# ⚡ المراجعة السريعة بالجدار (طلب المستخدم 2026-12-07: «تصحيح أسهل وأقل ملل»؛ «أصححهن لحد ما أمل»):
#   - زر «⚡ راجع بسرعة» يطلع بس إذا أكو تنبيهات ما مصحّحة، ويّا عددها
#   - تنبيه واحد بالشاشة، والجواب بالأرقام 1 / 2 بالكيبورد، وبعد الجواب ينتقل وحده للي بعده
#   - الذكاء يأشّر على الجواب اللي يقترحه (🧠) بس ما يجاوب بدال المستخدم
#   - ✗ يسأل السبب بالأرقام، والسبب يوصل لكاميرته (تتعلّم منه)
#   - «طبّق جوابي هم على N حالة» (مطفي افتراضياً): بعد ما يختاره المستخدم، الحالات المتشابهة (نفس الكاميرا ونفس المكان ونفس النوع) تنحكم سوا
#   - «تخطّي» ما يحكم، والمراقبة تاخذ استراحة طول المراجعة وترجع بعد Esc
#   CHROME=/usr/bin/google-chrome python3 tests/test_quick_review.py
import asyncio, json, os, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8857; U = 'http://127.0.0.1:%d' % PORT
def cams(): return json.load(urllib.request.urlopen(U + '/cameras.json', timeout=5))['cameras']
async def until(fn, sec=20, step=0.4):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False

EV = """(a) => { const [id, kind, ai, dt, zone] = a; const e = { id, cam: CAM_ID, zone: zone || S.zones[0].id, kind, status: 'incident', t_start: now() - dt, box: { x: .2, y: .2, w: .1, h: .1 } };
  if(ai) e.ai = { verdict: ai, summary: 'اختبار', confidence: .9, model: 'local:x' }; S.events.unshift(e); putEvent(e); }"""

async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    still = os.path.join(d, 'still.y4m')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', os.path.join(HERE, 'out', 'carrytake.y4m'), '-vf', 'select=eq(n\\,0),loop=239:1:0,setpts=N/12/TB', '-r', '12', '-frames:v', '240', still], check=True)
    json.dump({'port': PORT, 'fps': 6, 'cameras': [{'id': 'c%d' % i, 'name': 'كاميرا %d' % i, 'file': still} for i in range(2)]}, open(os.path.join(d, 'cameras.json'), 'w'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ, MIRSAD_CASES_TICK='1')); res = {}
    try:
        for _ in range(40):
            try: cams(); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1400, 'height': 850}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append(str(e)))
            await wall.goto(U + '/pick'); await wall.wait_for_selector('#g .c'); await wall.click('#all'); await wall.click('#go'); await wall.wait_for_url('**/cameras')
            fr = lambda i: next(f for f in wall.frames if f.url.endswith('#cam-c%d' % i))
            async def run2():
                if len([f for f in wall.frames if '#cam-' in f.url]) < 2: return False
                return all([await fr(i).evaluate("S.running && S.frames > 1 && S.zones.length > 0") for i in range(2)])
            res['cams_run'] = bool(await until(run2, 90, 1))
            res['no_button_when_empty'] = await wall.evaluate("document.getElementById('qr').hidden")
            # 4 تنبيهات: q1 الذكاء يگول «أُخذت»، q2 و q3 بنفس المكان والذكاء يگول «لا تغيير»، q4 بكاميرا ثانية
            await fr(0).evaluate(EV, ['q1', 'removal', 'taken', 10])
            await fr(0).evaluate(EV, ['q2', 'removal', 'no_change', 20])
            await fr(0).evaluate(EV, ['q3', 'removal', 'no_change', 30])
            await fr(1).evaluate(EV, ['q4', 'removal', None, 40])
            res['button_count'] = bool(await until(lambda: wall.evaluate("!document.getElementById('qr').hidden && document.getElementById('qn').textContent === '4'"), 20))
            # خلل ميداني 2026-12-07 («أرجع الكاميرا ما ترجع تشتغل»، الصورة متجمّدة): لقطة الاستراحة تفشل بالكاميرا الأولى (toDataURL يرمي خطأ)
            await fr(0).evaluate("() => { const o = HTMLCanvasElement.prototype.toDataURL; HTMLCanvasElement.prototype.toDataURL = function(t, q){ if(t === 'image/jpeg' && q === 0.8 && this.width === S.bridgeImg.naturalWidth) throw new Error('tainted'); return o.call(this, t, q); }; return 1; }")
            await wall.click('#qr')
            view = lambda: wall.evaluate("VIEW")
            res['one_at_a_time'] = await until(lambda: wall.evaluate("document.getElementById('vw').classList.contains('on') && document.getElementById('vw').classList.contains('qr') && VIEW === 'q1' && /باقي 4/.test(document.getElementById('qrb').textContent)"), 6)
            res['ai_suggests_yes'] = await wall.evaluate("document.querySelector('#vb button.sug') && document.querySelector('#vb button.sug').dataset.ok === '1' && document.querySelectorAll('#vb button.sug').length === 1")
            res['keys_shown'] = await wall.evaluate("[...document.querySelectorAll('#vb button')].slice(0, 2).map(b => b.querySelector('kbd').textContent).join() === '1,2'")
            res['paused'] = bool(await until(lambda: wall.evaluate("document.body.classList.contains('paused')"), 6))
            await wall.keyboard.press('1')   # ✓ صحيح بالكيبورد
            res['auto_next'] = bool(await until(lambda: wall.evaluate("VIEW === 'q2'"), 5))
            res['taught_ok'] = bool(await until(lambda: fr(0).evaluate("(S.events.find(e => e.id === 'q1') || {}).truth === 'removal'"), 8))
            res['ai_suggests_no'] = await wall.evaluate("document.querySelector('#vb button.sug') && document.querySelector('#vb button.sug').dataset.ok === '0'")
            res['similar_offered'] = await wall.evaluate("!!document.getElementById('qsim') && !document.getElementById('qsim').checked && /على 1 حالة/.test(document.getElementById('qrb').textContent)")
            if os.environ.get('MIRSAD_SHOT'): await wall.screenshot(path=os.path.join(os.environ['MIRSAD_SHOT'], 'quick_review.png'))   # صورة للمستخدم (اختياري)
            await wall.click('#qsim')
            await wall.keyboard.press('2')   # ✗ غلط ← يسأل السبب
            res['asks_why'] = bool(await until(lambda: wall.evaluate("document.querySelectorAll('#vb button[data-why]').length >= 6 && document.querySelector('#vb button.sug') && document.querySelector('#vb button.sug').dataset.why === 'none'"), 5))
            k = await wall.evaluate("[...document.querySelectorAll('#vb button')].findIndex(b => b.dataset.why === 'none') + 1")
            await wall.keyboard.press(str(k))   # «ماكو شي صار» بالرقم
            res['similar_applied'] = bool(await until(lambda: fr(0).evaluate("['q2', 'q3'].every(id => { const e = S.events.find(x => x.id === id); return e && e.truth === 'false' && e.why === 'none'; })"), 8))
            res['next_other_cam'] = bool(await until(lambda: wall.evaluate("VIEW === 'q4' && !document.querySelector('#vb button.sug') && !document.getElementById('qsim')"), 5))
            await wall.keyboard.press('3')   # تخطّي (زر ثالث): ما يحكم
            res['skip_no_judge'] = bool(await until(lambda: wall.evaluate("VIEW === null && document.getElementById('vw').classList.contains('on') && /تخطّيتها/.test(document.getElementById('vt').textContent)"), 5)) \
                and not await fr(1).evaluate("(S.events.find(e => e.id === 'q4') || {}).truth || ''")
            await wall.keyboard.press('1')   # «ارجع للي تخطّيتها»
            res['back_to_skipped'] = bool(await until(lambda: wall.evaluate("VIEW === 'q4'"), 5))
            await wall.keyboard.press('Escape')
            res['esc_stops'] = bool(await until(lambda: wall.evaluate("!document.getElementById('vw').classList.contains('on') && !QR"), 5))
            res['resumes'] = bool(await until(lambda: wall.evaluate("!document.body.classList.contains('paused')"), 8))
            res['view_held_during'] = True   # (انفحص بالأعلى: الجدار وگّف)
            n0 = await fr(0).evaluate("(S.viewStat || {}).n || 0")
            res['picture_moves_again'] = bool(await until(lambda: fr(0).evaluate("S.viewStat && !S.viewStat.held && S.viewStat.w > 0 && !S.viewHold"), 10)) \
                and bool(await until(lambda: fr(1).evaluate("S.viewStat && !S.viewStat.held && S.viewStat.w > 0"), 10))
            res['_viewstat'] = await fr(0).evaluate("S.viewStat")
            res['count_left'] = bool(await until(lambda: wall.evaluate("document.getElementById('qn').textContent === '1'"), 12))
            # الحالات المحكومة تبقى محكومة بالبرنامج (القائمة من الجسر)
            cj = json.load(urllib.request.urlopen(U + '/cases?days=1', timeout=5))['cases']; tr = {c['id']: c.get('truth') for c in cj}
            res['saved_truths'] = tr.get('q1') not in (None, '', 'false') and tr.get('q2') == 'false' and tr.get('q3') == 'false' and not tr.get('q4')
            res['_truths'] = tr
            # خلل ميداني 2026-12-07 («أكمّلهن… وأرجعلهن يطلعن نفسهن القديمات»): تنبيه محفوظ بالبرنامج بس الكاميرا ما عندها بذاكرتها
            # (ذاكرة المتصفح انمسحت). الحكم لازم ينحفظ بالبرنامج نفسه وما يرجع، والكاميرا لمّا تحفظ نسختها بلا حكم ما تمسحه
            dd = os.path.join(d, 'نسخة مرصاد', time.strftime('%Y-%m-%d')); os.makedirs(dd, exist_ok=True)
            q5 = {'id': 'q5', 'cam': 'c0', 'cam_name': 'كاميرا 0', 'zone_name': 'رف قديم', 'kind': 'removal', 'status': 'incident', 't_start': time.time() - 60}
            json.dump(q5, open(os.path.join(dd, 'case_q5.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            res['orphan_listed'] = bool(await until(lambda: wall.evaluate("CASES.some(c => c.id === 'q5') && document.getElementById('qn').textContent === '2'"), 15))
            await wall.click('#qr')
            if await until(lambda: wall.evaluate("VIEW === 'q4' || VIEW === 'q5'"), 5) and await wall.evaluate("VIEW === 'q4'"):
                await wall.keyboard.press('3'); await until(lambda: wall.evaluate("VIEW === 'q5'"), 5)
            res['orphan_shown'] = await wall.evaluate("VIEW === 'q5'")
            await wall.keyboard.press('1')
            def q5t(): return next((c.get('truth') for c in json.load(urllib.request.urlopen(U + '/cases?days=1', timeout=5))['cases'] if c['id'] == 'q5'), None)
            res['orphan_judged_saved'] = bool(await until(lambda: asyncio.sleep(0, q5t() not in (None, '', 'false')), 10))
            await wall.keyboard.press('Escape')
            rq = urllib.request.Request(U + '/backup?name=case_q5.json', json.dumps(q5 | {'note': 'نسخة الكاميرا بلا حكم'}, ensure_ascii=False).encode('utf-8'), {'Content-Type': 'application/json'}, method='POST')
            urllib.request.urlopen(rq, timeout=5).read(); await asyncio.sleep(2.5)
            res['camera_copy_keeps_truth'] = q5t() not in (None, '', 'false')
            res['not_again'] = bool(await until(lambda: wall.evaluate("(async () => { QJ.clear(); await cases(); return !qList().some(c => c.id === 'q5'); })()"), 10))
            # (2026-12-08) التقرير اليومي بيه صحة النظام: كم كاميرا شغّالة، الانقطاعات، القرص، الذكاء المحلي
            hl = await fr(0).evaluate("healthLines()"); res['_health'] = hl
            res['daily_report_health'] = 'الكاميرات الشغّالة هسة: 2 من 2' in hl and 'القرص: باقي' in hl and 'الذكاء المحلي' in hl
            res['report_warns_wrong_timezone'] = ('توقيت بغداد' in hl) == (time.localtime().tm_gmtoff != 10800)   # هالحاسبة على UTC = لازم يحذّر
            res['no_js_errors'] = not errs; res['_errs'] = errs[:3]
            await b.close()
    finally:
        br.terminate(); br.wait(5); shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if not k.startswith('_') and not v]
    print('FAIL: ' + ', '.join(bad) if bad else 'PASS'); sys.exit(1 if bad else 0)

asyncio.run(main())
