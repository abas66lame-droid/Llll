#!/usr/bin/env python3
# جدار الكاميرات هو الواجهة الوحيدة (طلب المستخدم 2026-12): 9 كاميرات سوا، كل وحدة ببلاطة ثابتة وبداخلها مِرصاد نفسه (بث + محرك) بعنوانها الخاص.
# (شكوى ميدانية: «الكاميرات تفصل وتطفي وتتبدل بيناتها») قبل: المتصفح يفتح 6 بثّات بس لنفس العنوان والجدار يرتّب ويقلّب البلاطات. الآن نتأكد:
#   - التسع كلهن يشتغلن ويراقبن، بنفس ترتيب الإعدادات وبنفس الإطارات (بلا إعادة بناء) بعد نص دقيقة
#   - اللي كان محفوظ بالمتصفح قبل التحديث (عارضة مرسومة + الإعدادات) ينتقل وحده لكل الكاميرات، وأي تغيير بكاميرا يوصل للبقية فوراً
#   - تنبيه = بلاطته حمراء + يظهر بقائمة الحالات؛ الضغط على الحالة يكبّر كاميرتها ويفتح تفاصيلها؛ «✓ صحيح» يرجّعها خضراء
#   - التكبير يسحب الحجم الكامل للكاميرا وينطفي بعد الرجوع؛ والنسخة المحلية (مجلد «نسخة مرصاد») تنحفظ من داخل الإطار
#   CHROME=/usr/bin/google-chrome python3 tests/test_wall_colors.py
import asyncio, glob, json, os, re, subprocess, sys, tempfile, time, shutil, urllib.request
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PORT = 8851; N = 9; U = 'http://127.0.0.1:%d' % PORT
def cams(): return json.load(urllib.request.urlopen(U + '/cameras.json', timeout=5))['cameras']
async def until(fn, sec=20, step=0.5):
    for _ in range(int(sec / step)):
        try:
            v = await fn()
            if v: return v
        except Exception: pass
        await asyncio.sleep(step)
    return False
async def main():
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d); shutil.copy(os.path.join(ROOT, 'haris.html'), d)
    still = os.path.join(d, 'still.y4m')   # مشهد ثابت (أول صورة من مقطع العارضة): لا أحداث طبيعية تخربط الألوان
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', os.path.join(HERE, 'out', 'carrytake.y4m'), '-vf', 'select=eq(n\\,0),loop=239:1:0,setpts=N/12/TB', '-r', '12', '-frames:v', '240', still], check=True)
    json.dump({'port': PORT, 'fps': 6, 'quality': 'light', 'cameras': [{'id': 'c%d' % i, 'name': 'كاميرا %d' % i, 'file': still} for i in range(N)]}, open(os.path.join(d, 'cameras.json'), 'w'))
    # (خلل ميداني) حالات مرصودة وما تطلع بقائمة التنبيهات: مجلد بصمات الفيديو vid كان ينقرا كأنه «أحدث يوم» فتفرغ القائمة،
    # وتنبيه مفتوح من يوم سابق (بلاطته حمراء) ما كان يطلع لأن القائمة «اليوم» فقط
    import base64, io; from PIL import Image
    bk = os.path.join(d, 'نسخة مرصاد'); os.makedirs(os.path.join(bk, 'vid')); open(os.path.join(bk, 'vid', '2026-12-04.jsonl'), 'w').write('{}\n'); os.makedirs(os.path.join(bk, '2026-11-30'))
    bio = io.BytesIO(); Image.new('RGB', (32, 18), (200, 30, 30)).save(bio, 'JPEG'); JPG = 'data:image/jpeg;base64,' + base64.b64encode(bio.getvalue()).decode()
    json.dump({'id': 'old1', 'cam': 'c3', 'cam_name': 'كاميرا 3', 'zone_name': 'رف', 'kind': 'removal', 'status': 'incident', 't_start': time.time() - 4 * 86400, 'img_a': JPG}, open(os.path.join(bk, '2026-11-30', 'case_old1.json'), 'w', encoding='utf-8'))
    json.dump({'id': 'old2', 'cam': 'c3', 'cam_name': 'كاميرا 3', 'kind': 'removal', 'status': 'returned', 't_start': time.time() - 4 * 86400}, open(os.path.join(bk, '2026-11-30', 'case_old2.json'), 'w', encoding='utf-8'))
    br = subprocess.Popen([sys.executable, os.path.join(d, 'mirsad_bridge.py'), os.path.join(d, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); res = {}
    try:
        for _ in range(40):
            try: cams(); break
            except Exception: time.sleep(0.25)
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1600, 'height': 900}); errs = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())   # بلا تحميل ذكاء من الشبكة: 9 نسخ منه بلا كرت شاشة تخنق حاسبة الاختبار
            old = await ctx.new_page(); await old.goto(U + '/setup')   # «قبل التحديث»: عارضة مرسومة وإعدادات محفوظة بتخزين العنوان القديم
            await old.evaluate("() => { localStorage.setItem('haris_zones_c0', JSON.stringify([{ id: 'zold', name: 'عارضة قديمة', section: '', x: .1, y: .1, w: .8, h: .8 }])); localStorage.setItem('haris_cfg', JSON.stringify({ site: 'فرع الاختبار' })); }"); await old.close()
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs.append(str(e)))
            # شاشة الاختيار قبل الجدار: 9 كاميرات بصورها المصغّرة، ولا وحدة تسحب بث لحد ما المستخدم يختار ويضغط «ابدأ»
            await wall.goto(U + '/pick'); await wall.wait_for_selector('#g .c')
            res['pick_list'] = await wall.evaluate("document.querySelectorAll('#g .c').length === %d && !document.querySelector('#g .c.on') && document.getElementById('go').disabled" % N) and cams() == []
            res['pick_thumbs'] = bool(await until(lambda: wall.evaluate("[...document.querySelectorAll('#g img')].every(i => i.naturalWidth > 0)"), 40, 0.5))
            await wall.click('#all'); res['pick_count'] = '(%d)' % N in await wall.inner_text('#go')
            await wall.click('#go'); await wall.wait_for_url('**/cameras'); res['pick_saved'] = json.load(open(os.path.join(d, 'cameras.json')))['wall'] == ['c%d' % i for i in range(N)]
            fr = lambda i: next(f for f in wall.frames if f.url.endswith('#cam-c%d' % i))
            async def all_run():
                if len(wall.frames) < N + 1: return False
                r = [await fr(i).evaluate("S.running && S.frames > 1 && !!(S.bridgeImg && S.bridgeImg.naturalWidth)") for i in range(N)]; return all(r)
            res['all_nine_run'] = bool(await until(all_run, 90, 1))
            await wall.evaluate("document.querySelectorAll('.t iframe').forEach((f, i) => f._mark = i)")
            order = lambda: wall.evaluate("[...document.querySelectorAll('.t')].map(t => t.id).join(',')")
            res['order'] = await order() == ','.join('t_c%d' % i for i in range(N))
            res['all_green'] = bool(await until(lambda: wall.evaluate("[...document.querySelectorAll('.t')].every(t => t.classList.contains('a-green'))"), 40, 1))
            res['migrated'] = await fr(0).evaluate("S.zones.length === 1 && S.zones[0].name === 'عارضة قديمة'") and await fr(5).evaluate("S.cfg.site === 'فرع الاختبار' && S.zones.length === 1 && !!S.zones[0].auto")
            hs = {f.url.split('/')[2] for f in wall.frames[1:]}; res['hosts'] = len([h for h in hs if h.startswith('k')]) == N and len([h for h in hs if h.startswith('v')]) == N and len(hs) == 2 * N and all('.localhost:' in f.url for f in wall.frames[1:])   # لكل كاميرا عنوانين: k للتحليل و v لعرض الصورة
            # تغيير بكاميرا يوصل للبقية فوراً (تخزين مشترك عبر الجسر) + قناة ردود تليكرام تعبر بين الإطارات عبر الجدار
            await fr(2).evaluate("() => { window._st = 0; window.addEventListener('storage', e => { if(e.key === 'haris_cfg') window._st++; }); TG.bc.onmessage = ev => { window._bc = ev.data; }; }")
            await fr(1).evaluate("() => { S.cfg.site = 'فرع جديد'; saveCfg(); TG.bc.postMessage({ probe: 7 }); }")
            res['shared'] = bool(await until(lambda: fr(2).evaluate("LS.get('haris_cfg', {}).site === 'فرع جديد' && window._st > 0 && window._bc && window._bc.probe === 7"), 6, 0.25))
            # تنبيه بكاميرا 7: بلاطتها حمراء والبقية لا
            # (شكوى ميدانية: «البث يقطع بالثانية مرتين»): الصورة تنعرض بصفحة لحالها (عملية متصفح ثانية) ورا صفحة الكاميرا، وصورة التحليل ما تنعرض.
            # نثگّل صفحة الكاميرا عمداً (300 ملي ثانية شغل متواصل كل نص ثانية، مثل تحليل ثگيل): صفحتها تتجمّد، والصورة تبقى ترسم بلا توقف
            async def vs(i): return await fr(i).evaluate("S.viewStat || null")
            async def views_ok():
                v = [await vs(i) for i in range(N)]; return all(x and x['w'] > 0 and not x['held'] for x in v)
            res['view_all'] = bool(await until(views_ok, 20, 0.5)) and await fr(0).evaluate("!!document.getElementById('vfr') && !S.bridgeImg.isConnected && !!document.querySelector('#live div.v') && getComputedStyle(document.getElementById('vfr')).display === 'block'")
            box = await fr(0).evaluate("(() => { const r = document.querySelector('#live div.v').getBoundingClientRect(), W = innerWidth, H = innerHeight, ar = S.bridgeImg.naturalWidth / S.bridgeImg.naturalHeight, w = Math.min(W, H * ar), h = w / ar; return [Math.abs(r.width - w), Math.abs(r.height - h), Math.abs(r.left - (W - w) / 2), Math.abs(r.top - (H - h) / 2)]; })()")
            res['view_box'] = max(box) < 2   # الفراغ الشفاف (فوگه رسوم العارضات) بنفس مكان الصورة بالعارض
            await fr(0).evaluate("() => { window._g = 0; let last = performance.now(); const r = () => { const t = performance.now(); _g = Math.max(_g, t - last); last = t; requestAnimationFrame(r); }; requestAnimationFrame(r); window._bz = setInterval(() => { const t = performance.now(); while(performance.now() - t < 300); }, 500); }")
            await asyncio.sleep(2.5); gaps = []
            for _ in range(4): await asyncio.sleep(1.1); gaps.append((await vs(0))['gap'])
            tile_gap = await fr(0).evaluate("(() => { clearInterval(_bz); return Math.round(_g); })()")
            res['view_smooth'] = tile_gap >= 250 and max(gaps) < 150; res['_view'] = [tile_gap, gaps, box]
            await fr(7).evaluate("() => { const e = { id: 'w1', cam: CAM_ID, zone: S.zones[0].id, kind: 'removal', status: 'incident', t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 }, ai: { verdict: 'taken', summary: 'شخص أخذ علبة', confidence: .9, model: 'local:x' } }; S.events.unshift(e); putEvent(e); }")
            await fr(7).evaluate("() => { CLIP.make(S.events.find(e => e.id === 'w1')); }")   # مقطع التنبيه: البلاطة ترسل صور الحدث والبرنامج يطلع MP4
            cls = lambda i: wall.evaluate("document.getElementById('t_c%d').className" % i)
            res['red'] = bool(await until(lambda: wall.evaluate("document.getElementById('t_c7').classList.contains('a-red') && document.querySelectorAll('.t.a-red').length === 1"), 12))
            # البلاطة فيديو فقط: شريط التنبيه ما يطلع فوگ الكاميرا (الإطار الأحمر هو اللي يحچي)، والتنبيه بقائمة وحدة لكل الكاميرات وبيه ✓ / ✗
            res['tile_clean'] = await fr(7).evaluate("[...document.querySelectorAll('.alertbar, .toast, header, nav.tabs')].every(e => getComputedStyle(e).display === 'none')")
            await wall.click('#cb'); res['wall_case'] = bool(await until(lambda: wall.evaluate("document.querySelectorAll('#cs .c[data-id=w1] .bt button').length === 2"), 12))
            # (طلب المستخدم: «أريدها توگف شوي وأنا بالتنبيهات حتى يخف الأداء»): القائمة مفتوحة ← كل الكاميرات تاخذ استراحة: لا تحليل، والبث
            # مسكّر وآخر لقطة واگفة بمكانه، وسطر أصفر يگول. كاميرا مكبّرة أو قائمة مسكّرة ← الكل يرجع يراقب وحده
            async def states(): return [await fr(i).evaluate("HOLD.on ? (/^data:/.test(S.bridgeImg.src) && S.bridgeImg.naturalWidth > 0 ? 'held' : /\\.mjpg/.test(S.bridgeImg.src) ? 'live' : '?') : (/\\.mjpg/.test(S.bridgeImg.src) ? 'run' : '?')") for i in range(N)]
            async def held_all(v): return await states() == ['held' if v else 'run'] * N
            async def zoom7(): return await states() == ['live' if i == 7 else 'held' for i in range(N)]   # المكبّرة صورتها حية بلا تحليل، والباقي واگف
            pz = bool(await until(lambda: held_all(True), 10, 0.5)); f7 = await fr(7).evaluate("S.frames"); await wall.mouse.move(1300, 400); await asyncio.sleep(2.5); await wall.mouse.move(1310, 420)
            res['pause_on'] = pz and await fr(7).evaluate("S.frames") == f7 and await wall.evaluate("document.body.classList.contains('paused') && getComputedStyle(document.getElementById('pz')).display !== 'none'")
            # حكم الذكاء يطلع داخل التنبيه، وزر «🧠» يگول حالة الذكاء المحلي دائماً ويفتح تفاصيلها
            res['ai_verdict'] = 'أُخذت' in await wall.inner_text('#cs .c[data-id=w1] .ai') and '90%' in await wall.inner_text('#cs .c[data-id=w1] .ai')
            res['ai_button'] = bool(await until(lambda: wall.evaluate("/🧠 (بدون ذكاء محلي|الذكاء)/.test(document.getElementById('ai').textContent)"), 12, 0.5))
            await wall.click('#ai'); res['ai_box'] = await wall.evaluate("document.getElementById('aib').classList.contains('on') && /5 غيغا/.test(document.getElementById('aib').textContent)"); await wall.click('#aix')
            # (شكوى ميدانية: «الفيديوهات بأغلب التنبيهات ما تشتغل وتحمّل، وإذا اشتغلت تعلّگ وطويلة»): المقطع MP4 يطلعه البرنامج بثواني، يشتغل داخل
            # نافذة التنبيه بالجدار، ومدته معروفة (يتقدّم ويرجع)، وينطلب بأجزاء (Range)
            # (طلب المستخدم: «يصنع لكل حالة فيديو، بس لما أدخل قائمة التنبيهات أو التفاصيل يتوقف عن إنشاء المقاطع»): القائمة مفتوحة → المقطع ينتظر
            # (صوره على القرص) والقائمة تگول «مقطع ينتظر»؛ أفتح التنبيه نفسه → مقطعه ينصنع فوراً ويشتغل
            def cj(): return json.load(urllib.request.urlopen(U + '/cases?days=1', timeout=5))
            async def waiting(): return cj().get('clips_wait') == 1
            held = bool(await until(waiting, 15, 0.5)); await asyncio.sleep(3); await wall.hover('#cs'); await wall.mouse.move(1300, 400); await wall.mouse.move(1310, 420)
            j0 = cj(); held = held and j0.get('clips_wait') == 1 and not any(c['id'] == 'w1' and c.get('clip') for c in j0['cases']) and bool(glob.glob(os.path.join(d, 'نسخة مرصاد', '*', 'clip_w1.job')))
            await wall.evaluate("cases()"); await asyncio.sleep(0.6); held = held and 'مقطع ينتظر' in await wall.inner_text('#ch')
            await wall.click('#cs .c[data-id=w1] b')   # الضغط على التنبيه يكبّر صورته، ومنه «🎥 الكاميرا» يكبّر كاميرته
            res['case_opens'] = await wall.evaluate("document.getElementById('vw').classList.contains('on')")
            async def has_clip(): return any(c['id'] == 'w1' and c.get('clip') for c in cj()['cases'])
            got = bool(await until(has_clip, 12, 0.5)); rng = None
            try: rr = urllib.request.urlopen(urllib.request.Request(U + '/clip/w1.mp4', headers={'Range': 'bytes=0-99'}), timeout=8); rng = (rr.status, rr.headers.get('Content-Type'), len(rr.read()), rr.headers.get('Content-Range', '')[:11])
            except Exception as e: rng = str(e)
            vid = await until(lambda: wall.evaluate("(() => { const v = document.getElementById('vv'); return !v.hidden && /\\/clip\\/w1\\.mp4$/.test(v.src) && v.readyState >= 1 && isFinite(v.duration) && v.duration > 1 ? { d: v.duration, w: v.videoWidth } : null; })()"), 12, 0.5)
            ev7 = await fr(7).evaluate("(() => { const e = S.events.find(e => e.id === 'w1'); return e.clip || null; })()")
            res['clip_hold'] = held and got and not glob.glob(os.path.join(d, 'نسخة مرصاد', '*', 'clip_w1.job'))
            res['clip_mp4'] = got and rng == (206, 'video/mp4', 100, 'bytes 0-99/') and bool(vid) and bool(ev7) and ev7.get('type') == 'video/mp4' and ev7.get('srv') == 1; res['_clip'] = [got, rng, vid, ev7]
            await wall.click('#vb button[data-cam]'); res['case_opens'] = res['case_opens'] and bool(await until(lambda: fr(7).evaluate("ZOOMED && S.tab === 'mon'"), 6, 0.25)) and 'zoom' in await cls(7)
            res['zoom_live'] = bool(await until(zoom7, 8, 0.5))
            res['full_size'] = bool(await until(lambda: fr(7).evaluate("!!(S.viewStat && S.viewStat.full) && !S.fullImg"), 15)) and [c['full'] for c in cams()] == [i == 7 for i in range(N)]
            await fr(7).click('.wbar button >> nth=0')   # ✕ رجوع للجدار
            res['unzoom'] = bool(await until(lambda: wall.evaluate("!document.querySelector('.t.zoom')"), 5, 0.25)) and not await fr(7).evaluate("ZOOMED || S.fullImg") and bool(await until(lambda: fr(7).evaluate("S.viewStat && !S.viewStat.full"), 5, 0.3))
            await wall.click('#cs .c[data-id=w1] button[data-ok="1"]')   # ✓ صحيح من قائمة الجدار: الحكم يتنفذ داخل كاميرتها
            res['after_ok'] = bool(await until(lambda: wall.evaluate("document.getElementById('t_c7').classList.contains('a-green')"), 12))
            res['resolved'] = await fr(7).evaluate("S.events.find(e => e.id === 'w1').resolution")
            async def backed():   # النسخة المحلية تنحفظ من داخل الإطار (ننتظرها بدل وقت ثابت: 9 كاميرات على حاسبة الاختبار بطيئة)
                f = glob.glob(os.path.join(d, 'نسخة مرصاد', '*', 'case_w1.json')); return bool(f) and json.load(open(f[0], encoding='utf-8')).get('resolution') == 'theft'
            res['backup'] = bool(await until(backed, 15, 0.5))
            r = await fr(7).evaluate("fetch('/backup?name=' + encodeURIComponent('../evil.json'), { method: 'POST', body: 'x' }).then(r => r.json())"); res['safe_name'] = not r['ok']
            # القائمة: التنبيه المفتوح القديم موجود والمسكّر القديم لا؛ الصور ما تنرسل ويا القائمة بل تنطلب وحدها؛ ومؤشر الصح/الخطأ يم زر الاختبار
            cj = json.load(urllib.request.urlopen(U + '/cases?days=1', timeout=5)); ids = [c['id'] for c in cj['cases']]
            res['list_old_open'] = 'old1' in ids and 'old2' not in ids and 'w1' in ids and bool(await until(lambda: wall.evaluate("!!document.querySelector('#cs .c[data-id=old1]') && /حالة/.test(document.getElementById('ch').textContent)"), 12))
            im = urllib.request.urlopen(U + [c for c in cj['cases'] if c['id'] == 'old1'][0]['img'], timeout=5)
            # «⚙»: حمل الحاسبة مقيوس (الكل، البث، البرنامج) ومكتوب بأعلى الجدار وبالتشخيص (شكوى ميدانية: «يستهلك طاقة مو طبيعية ويعلق»)
            ld = {}
            for _ in range(30):
                ld = json.load(urllib.request.urlopen(U + '/cameras.json', timeout=8)).get('load') or {}
                if ld.get('sys') is not None: break
                await asyncio.sleep(1)
            await wall.wait_for_function("/%/.test(document.getElementById('ld').textContent)", timeout=15000); await wall.click('#ld'); full = await wall.inner_text('#ld'); await wall.click('#ld')
            res['load'] = isinstance(ld.get('sys'), int) and 0 <= ld['sys'] <= 100 and ld.get('ff', -1) >= 0 and ld.get('other') is not None and 'البث' in full and 'المتصفح' in full
            dg = urllib.request.urlopen(U + '/diag.txt', timeout=8).read().decode('utf-8'); res['diag'] = 'كاميرا 7' in dg and 'فصلات: 0' in dg and 'الحالات بالفهرس' in dg and 'حمل المعالج' in dg   # «🩺»: حالة كل كاميرا وسبب الفصلات
            res['list_light'] = 'data:' not in json.dumps(cj) and os.path.exists(os.path.join(bk, '2026-11-30', 'case_old1.idx')) and im.headers['Content-Type'] == 'image/jpeg' and im.read()[:2] == b'\xff\xd8'
            res['acc_pill'] = bool(await until(lambda: wall.evaluate("/صح 100%/.test(document.getElementById('acc').textContent) && /1 حالة/.test(document.getElementById('acc').textContent)"), 12))
            # (شكوى ميدانية: «أضغط على الإشعارات ويبقى يرسل إشعارات وتنبيهات»): والمستخدم بالقائمة، تنبيه جديد ما يطلع بيها ولا يدگ صوت (الكاميرا نفسها
            # تحمرّ: المراقبة ما وگفت)؛ سطر «ينتظر» يگول العدد وبضغطة يطلع، وأول ما يسكّر القائمة يدگ الصوت
            await wall.hover('#cs'); await wall.mouse.move(1300, 400); await wall.mouse.move(1312, 424); await wall.evaluate("cases()"); await asyncio.sleep(0.6)
            await wall.evaluate("() => { window._bp = 0; const b = window.beep; window.beep = () => { window._bp++; b(); }; }")
            await fr(7).evaluate("() => { const e = { id: 'w2', cam: CAM_ID, zone: S.zones[0].id, kind: 'removal', status: 'incident', t_start: now(), box: { x: .5, y: .2, w: .1, h: .1 } }; S.events.unshift(e); putEvent(e); }")
            fz = bool(await until(lambda: wall.evaluate("(() => { const f = document.getElementById('fresh'); return !!f && /1 تنبيه جديد/.test(f.textContent) && !document.querySelector('#cs .c[data-id=w2]') && document.getElementById('t_c7').classList.contains('a-red'); })()"), 12, 0.4))
            await wall.mouse.move(1305, 410); await asyncio.sleep(2.5); quiet = await wall.evaluate("window._bp === 0 && !document.querySelector('#cs .c[data-id=w2]') && !!document.getElementById('fresh')")
            await wall.click('#fresh'); shown = bool(await until(lambda: wall.evaluate("document.querySelectorAll('#cs .c[data-id=w2] .bt button').length === 2 && !document.getElementById('fresh')"), 12))
            await wall.click('#cb'); rang = bool(await until(lambda: wall.evaluate("window._bp >= 1"), 8, 0.3))
            f7 = await fr(7).evaluate("S.frames"); res['pause_off'] = bool(await until(lambda: held_all(False), 8, 0.5)) and bool(await until(lambda: fr(7).evaluate("S.frames > %d" % f7), 12, 0.5)) and not await wall.evaluate("document.body.classList.contains('paused')")
            # (شكوى ميدانية: «لما أدخل على التفاصيل يظل يراقب ويرسل»): القائمة مسكّرة، والمستخدم داخل الكاميرا المكبّرة فاتح تفاصيل حالة ← الكل ياخذ
            # استراحة (المكبّرة صورتها حية)، والتنبيه اللي يجي بهالوقت ينتظر؛ يرجع لصورة الكاميرا ← الكل يرجع يراقب والتنبيه المنتظر ينرسل
            await wall.evaluate("zoom('c7')"); await until(lambda: fr(7).evaluate("ZOOMED"), 5, 0.25)
            await fr(7).evaluate("() => { window._na = 0; const n = notifyAll; notifyAll = (...a) => { window._na++; }; openEv('w2'); }"); await fr(7).hover('body')
            rv = bool(await until(zoom7, 10, 0.5)); await fr(7).evaluate("alertEv(S.events.find(e => e.id === 'w2'))")
            rv = rv and await fr(7).evaluate("window._na === 0 && HOLD.q.length === 1") and await wall.evaluate("document.body.classList.contains('paused')")
            await fr(7).evaluate("() => { closeModal(); go('mon'); }")
            res['details_pause'] = rv and bool(await until(lambda: held_all(False), 12, 0.5)) and bool(await until(lambda: fr(7).evaluate("window._na === 1 && HOLD.q.length === 0"), 8, 0.5))
            await wall.evaluate("zoom(null)"); await until(lambda: fr(7).evaluate("!ZOOMED"), 5, 0.25)
            await wall.click('#cb')
            res['list_freeze'] = fz and quiet and shown and rang; res['_freeze'] = [fz, quiet, shown, rang]
            await until(lambda: wall.evaluate("document.querySelectorAll('#cs .c[data-id=w2] .bt button').length === 2"), 12); await wall.click('#cs .c[data-id=w2] button[data-ok="0"]')   # ✗ غلط
            # ✗ يسأل «ليش؟» والسبب يوصل للكاميرا ويشتغل: «إعلان أو شاشة أو انعكاس» = المكان ينحفظ (مرتين = ينتجاهل)
            res['why_asked'] = bool(await until(lambda: wall.evaluate("document.querySelectorAll('#cs .c[data-id=w2] button[data-why]').length === 7"), 8, 0.3))
            await wall.click('#cs .c[data-id=w2] button[data-why="notprod"]')
            res['why_sent'] = bool(await until(lambda: fr(7).evaluate("(() => { const e = S.events.find(e => e.id === 'w2'); return e.truth === 'false' && e.why === 'notprod' && (S.zones[0].ign || []).length === 1; })()"), 10, 0.4))
            res['acc_half'] = bool(await until(lambda: wall.evaluate("/صح 50%/.test(document.getElementById('acc').textContent) && /خطأ 50%/.test(document.getElementById('acc').textContent)"), 12))
            # «📤 ملف التصحيحات» (الاتفاق: المستخدم يرسل الملف كل فترة للتحليل): كل الحالات بتصحيحها وأرقامها والتشخيص، ولا صورة وحدة، ومن نفس الحاسبة فقط
            raw = urllib.request.urlopen(U + '/cases/export', timeout=20); disp = raw.headers.get('Content-Disposition', ''); cors = raw.headers.get('Access-Control-Allow-Origin'); raw = raw.read().decode('utf-8'); ex = json.loads(raw)
            try: urllib.request.urlopen(urllib.request.Request(U + '/cases/export', headers={'Origin': 'https://evil.example'}), timeout=8); outside = True
            except Exception: outside = False
            w1x = [c for c in ex['cases'] if str(c.get('id')) == 'w1']
            res['export'] = ('data:' not in raw and 'base64' not in raw and bool(w1x) and w1x[0].get('truth') and 'old1' in [str(c.get('id')) for c in ex['cases']] and ex['images'] is False and 'حمل' in ex['diag']
                             and 'attachment' in disp and cors is None and not outside and await wall.locator('#ex').count() == 1)
            await wall.click('#acc'); res['acc_box'] = await wall.evaluate("document.getElementById('acb').classList.contains('on') && /كاميرا 7/.test(document.getElementById('acb').textContent) && /نقص/.test(document.getElementById('acb').textContent)"); await wall.click('#acx')
            # «🎓 شنو تعلّم من تصحيحك» (شكوى: «أدرّبه 3 أيام وما أحس بفرق»): أرقام حقيقية، وتحذير إذا ملف الشركة (بيه النموذج) مو موجود
            async def learn_ok():
                t = await wall.inner_text('#acb'); return '🎓' in t and 'mirsad.html' in t and 'تنتظر مرة ثانية: 1' in t and 'تصحيحات انحسبت' in t
            res['learn_box'] = bool(await until(learn_ok, 10, 0.5)) and ex.get('learn', {}).get('company') is False
            # حالة ضاعت من الجسر (ما وصلت أو انمسح ملفها): الإطار يعيد إرسالها وحده
            for f in glob.glob(os.path.join(bk, '*', 'case_w1.json')): os.remove(f)
            # ضغطة على بلاطة تكبّرها، وEsc يرجّع
            await wall.mouse.click(1000, 300); res['click_zoom'] = bool(await until(lambda: wall.evaluate("!!document.querySelector('.t.zoom')"), 5, 0.25))
            await wall.keyboard.press('Escape'); await wall.wait_for_timeout(300)
            if await wall.evaluate("!!document.querySelector('.t.zoom')"): await wall.evaluate("zoom(null)")
            # ثبات: بعد 25 ثانية نفس الترتيب ونفس الإطارات (ما انبنت من جديد) وكلهن بعدهن يراقبن، والحجم الكامل انطفى
            await wall.wait_for_timeout(25000)
            res['resync'] = bool(await until(lambda: asyncio.sleep(0, bool(glob.glob(os.path.join(bk, '*', 'case_w1.json')))), 100, 1))
            res['stable'] = await order() == ','.join('t_c%d' % i for i in range(N)) and await wall.evaluate("[...document.querySelectorAll('.t iframe')].every((f, i) => f._mark === i)") and bool(await all_run())
            res['full_off'] = not any(c['full'] for c in cams()); st = cams()
            res['bridge'] = all(c['ok'] and c['quality'] == 'high' and c['hb'] is not None and c['hb'] < 60 for c in st)
            await wall.wait_for_timeout(3500); sj = json.load(open(os.path.join(d, 'store.json'), encoding='utf-8'))
            res['store_file'] = sj['seeded'] and json.loads(sj['d']['haris_cfg'])['site'] == 'فرع جديد' and 'haris_zones_c0' in sj['d']
            # جدار واحد فقط يشتغل: جدار ثاني ينفتح ← القديم يوگف (وإلا تنراقب كل كاميرا مرتين)؛ وتبويب كاميرا قديم يتحوّل للجدار
            w2 = await ctx.new_page(); await w2.goto(U + '/cameras')
            res['one_wall'] = bool(await until(lambda: wall.evaluate("STOP && !document.querySelector('.t')"), 8, 0.25)) and bool(await until(lambda: w2.evaluate("document.querySelectorAll('.t iframe').length === %d" % N), 15))
            tab = await ctx.new_page(); await tab.goto(U + '/app#cam-c0'); res['old_tab_to_wall'] = bool(await until(lambda: tab.evaluate("location.pathname === '/cameras' && !!document.getElementById('wall')"), 8, 0.25))
            res['no_errors'] = not errs
            await b.close()
    finally: br.terminate()
    # (طلب المستخدم: «إذا الحاسبة ما تتحمل أشغّل كاميرا أو كاميرتين وأحصل أعلى دقة وسلاسة ورصد») كاميرتين ببلاطة 1920: المحرك يحلل على 1280 بدل 960.
    # وبنفس التجربة: متصفح يمنع تخزين الإطارات (حظر ملفات الطرف الثالث): الكاميرا تاخذ إعداداتها وعارضاتها من الجسر مباشرة وتكتب عليه
    d2 = tempfile.mkdtemp(); shutil.copy(os.path.join(ROOT, 'bridge', 'mirsad_bridge.py'), d2); shutil.copy(os.path.join(ROOT, 'haris.html'), d2); P2 = PORT + 1; U2 = 'http://127.0.0.1:%d' % P2
    json.dump({'port': P2, 'fps': 6, 'width': 1920, 'cameras': [{'id': 'a', 'name': 'الأولى', 'file': still}, {'id': 'b', 'name': 'الثانية', 'file': still}]}, open(os.path.join(d2, 'cameras.json'), 'w'))
    json.dump({'seeded': True, 'd': {'haris_cfg': json.dumps({'site': 'فرع الذاكرة'}), 'haris_zones_a': json.dumps([{'id': 'zm', 'name': 'عارضة من الجسر', 'section': '', 'x': .1, 'y': .1, 'w': .8, 'h': .8}])}}, open(os.path.join(d2, 'store.json'), 'w'))
    # (ميداني: البلاطات عرضت الواجهة القديمة كاملة) ملف mirsad.html قديم يمّ البرنامج ما ينعرض: الصفحة تجي من إصدار البرنامج نفسه، وشاشة الاختيار تنبّه
    open(os.path.join(d2, 'mirsad.html'), 'w', encoding='utf-8').write('<!doctype html><meta charset="utf-8"><meta name="mirsad-ui" content="3"><title>old</title><body>واجهة قديمة</body>')   # مثل ملف الشركة ليوم 4/12: ما يعرف الاستراحة ولا المقاطع الجديدة
    br = subprocess.Popen([sys.executable, os.path.join(d2, 'mirsad_bridge.py'), os.path.join(d2, 'cameras.json')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.5)
        pv = int(re.search(r'name="mirsad-ui" content="(\d+)"', open(os.path.join(HERE, '..', 'src', 'page.html'), encoding='utf-8').read(4096)).group(1))
        bv = int(re.search(r'^UI_VER, UI_RE, APP = (\d+),', open(os.path.join(HERE, '..', 'bridge', 'mirsad_bridge.py'), encoding='utf-8').read(), re.M).group(1))
        served = urllib.request.urlopen(U2 + '/app').read(4096)
        res['old_page'] = pv == bv and (b'name="mirsad-ui" content="%d"' % bv) in served and b'<title>old</title>' not in served and json.load(urllib.request.urlopen(U2 + '/pick.json'))['old_page'] is True
        async with async_playwright() as p:
            b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(viewport={'width': 1600, 'height': 900}); errs2 = []
            await ctx.route(lambda u: 'jsdelivr' in u or 'googleapis' in u, lambda r: r.abort())
            await ctx.add_init_script("if(location.hostname.endsWith('.localhost')) Object.defineProperty(window, 'localStorage', { get(){ throw new DOMException('denied', 'SecurityError'); }, configurable: true });")
            wall = await ctx.new_page(); wall.on('pageerror', lambda e: errs2.append(str(e))); await wall.goto(U2 + '/cameras')
            fa = lambda k: next(f for f in wall.frames if f.url.endswith('#cam-' + k))
            async def two_run():
                if len(wall.frames) < 3: return False
                return all([await fa(k).evaluate("S.running && S.frames > 1 && !!(S.bridgeImg && S.bridgeImg.naturalWidth)") for k in 'ab'])
            res['few_run'] = bool(await until(two_run, 60, 1))
            res['few_strong'] = await fa('a').evaluate("AW === 1280 && frameCv.width === 1280 && S.bridgeImg.naturalWidth === 1920") and await fa('b').evaluate("AW === 1280")
            res['no_storage'] = await fa('a').evaluate("!!SHARE.mem && S.cfg.site === 'فرع الذاكرة' && S.zones.length === 1 && S.zones[0].name === 'عارضة من الجسر'")
            await fa('b').evaluate("() => { S.cfg.site = 'فرع بلا تخزين'; saveCfg(); }")
            res['no_storage_sync'] = bool(await until(lambda: fa('a').evaluate("S.cfg.site === 'فرع بلا تخزين'"), 6, 0.25))
            res['few_green'] = bool(await until(lambda: wall.evaluate("document.querySelectorAll('.t.a-green').length === 2 && /2 كاميرا · كلها تراقب/.test(document.getElementById('sum').textContent)"), 40, 1))
            await wall.wait_for_timeout(3500); res['no_storage_file'] = json.loads(json.load(open(os.path.join(d2, 'store.json'), encoding='utf-8'))['d']['haris_cfg'])['site'] == 'فرع بلا تخزين'
            # وضع الاختبار السريع (مهلة 10 ث) يتفعّل من الجدار أول مرة ويوصل لكل الكاميرات، وزر الجدار يطفيه ويشغّله
            res['test10'] = bool(await until(lambda: fa('a').evaluate("isTest() && fmtGrace() === '10 ثانية'"), 8, 0.25)) and await fa('b').evaluate("isTest()") and '10' in await wall.inner_text('#tst')
            await wall.click('#tst'); res['test_off'] = bool(await until(lambda: fa('b').evaluate("!isTest() && fmtGrace() === '20 دقيقة'"), 8, 0.25)) and 'المهلة' in await wall.inner_text('#tst')
            await wall.click('#tst'); res['test_on'] = bool(await until(lambda: fa('a').evaluate("isTest()"), 8, 0.25))
            # تغيير الاختيار: من الجدار لشاشة الاختيار، نشيل كاميرا ← الجدار بكاميرا وحدة والثانية ينطفي بثها. وبدء البرنامج (auto=1) يكمل وحده بآخر اختيار
            await wall.click('#pk'); await wall.wait_for_selector('#g .c'); res['pick_keeps'] = await wall.evaluate("document.querySelectorAll('#g .c.on').length === 2")
            await wall.click('#g .c >> nth=1'); await wall.click('#go'); await wall.wait_for_url('**/cameras')
            res['pick_one'] = bool(await until(lambda: wall.evaluate("document.querySelectorAll('.t').length === 1 && !!document.getElementById('t_a')"), 10, 0.5)) and [c['id'] for c in json.load(urllib.request.urlopen(U2 + '/cameras.json'))['cameras']] == ['a']
            await wall.goto(U2 + '/pick?auto=1'); res['auto_note'] = bool(await until(lambda: wall.evaluate("/بعد \\d+ ث/.test(document.getElementById('auto').textContent)"), 5, 0.25))
            try: await wall.wait_for_url('**/cameras', timeout=25000); res['auto_start'] = True
            except Exception: res['auto_start'] = False
            res['no_errors2'] = not errs2; errs += errs2
            await b.close()
    finally: br.terminate()
    ok = all(res.values()); print('PASS' if ok else 'FAIL', 'camera wall', res, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
