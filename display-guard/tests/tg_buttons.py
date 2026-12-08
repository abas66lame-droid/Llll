#!/usr/bin/env python3
# أزرار تليكرام باتجاهين مع تليكرام وهمي: التنبيه يطلع بأزرار، المدير يضغط «سرقة مؤكدة» من موبايله ← الحالة تنحسم باسمه ويتعلّم النظام،
# وضغطة من محادثة غريبة تنرفض.   CHROME=/usr/bin/google-chrome python3 tests/tg_buttons.py
import asyncio, json, os, sys
from playwright.async_api import async_playwright
HTML = 'file://' + os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'haris.html'))

async def main():
    sent, ups, down, slow, fail = [], [], [False], [0], []
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch())
        pg = await b.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        async def tg(route):
            if down[0]: return await route.abort('internetdisconnected')
            if slow[0]: await asyncio.sleep(slow[0])
            m = route.request.url.rsplit('/', 1)[1]; body = route.request.post_data or ''
            sent.append((m, body))
            if fail and m.startswith('send'):   # تليكرام يرفض (429 كثير رسائل، 401 رمز غلط)
                return await route.fulfill(status=fail[0]['error_code'], headers={'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json'}, body=json.dumps(fail.pop(0)))
            res = {'ok': True, 'result': ups[:] if m == 'getUpdates' else True}
            if m == 'getUpdates': ups.clear()
            await route.fulfill(status=200, headers={'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json'}, body=json.dumps(res))
        await pg.route('https://api.telegram.org/**', tg)
        await pg.goto(HTML); await pg.wait_for_timeout(1500)
        await pg.evaluate("""() => { S.cfg.tgToken = '123:abc'; S.cfg.tgChat = '777'; S.zones = [{ id: 'z1', name: 'عارضة الموبايلات' }];
          for(const id of ['a1', 'a2']){ const e = { id, zone: 'z1', kind: 'removal', status: 'incident', t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 }, note: '' }; S.events.unshift(e); alertEv(e); } }""")
        await pg.wait_for_timeout(1500)
        res = {'buttons': any('callback_data' in bd and 'ok:a1' in bd for m, bd in sent if m.startswith('send'))}
        q = lambda uid, chat, data: {'update_id': uid, 'callback_query': {'id': 'q%d' % uid, 'data': data, 'from': {'first_name': 'المدير'}, 'message': {'message_id': 5, 'chat': {'id': chat}}}}
        ups += [q(10, 777, 'ok:a1'), q(11, 999, 'no:a2')]
        await pg.wait_for_timeout(9000)
        st = await pg.evaluate("S.events.filter(e => ['a1','a2'].includes(e.id)).map(e => [e.id, e.status, e.resolution || '', e.resolved_by || '', e.truth || ''])")
        res['a1'] = [s for s in st if s[0] == 'a1'][0]; res['a2'] = [s for s in st if s[0] == 'a2'][0]
        res['edited'] = any(m == 'editMessageReplyMarkup' for m, _ in sent)
        await pg.evaluate("dailyReport(true)"); await pg.wait_for_timeout(1500)
        rep = [bd for m, bd in sent if m == 'sendMessage' and 'تقرير' in bd]; res['report'] = bool(rep) and 'سرقة مؤكدة: 1' in rep[0]
        # (مراجعة 2026-12-08) الإنترنت مگطوع لحظة الرسالة: تنحفظ بالصندوق وتنرسل بعدين بوقتها الأصلي وبالترتيب، مو تضيع
        down[0] = True; n0 = len(sent)
        r1 = await pg.evaluate("tgSend('📵 رسالة وقت الانقطاع')")
        r2 = await pg.evaluate("tgSend('رسالة ثانية بعدها')")
        q1 = await pg.evaluate("TGQ.all().map(x => x.text)")
        down[0] = False; await pg.evaluate("TGQ.flush()"); await pg.wait_for_timeout(500)
        late = [bd for m, bd in sent[n0:] if m == 'sendMessage']
        q2 = await pg.evaluate("TGQ.all().length")
        res['outbox'] = [r1, r2, q1, len(late), q2]
        res['outbox_ok'] = (q1 == ['📵 رسالة وقت الانقطاع', 'رسالة ثانية بعدها'] and len(late) == 2 and q2 == 0
          and all('متأخرة' in x for x in late) and late[0].find('وقت الانقطاع') > 0 and 'بعدها' in late[1])
        # رسالة جديدة توصل وهو يرسل القديمة (النت رجع، والكاميرات ترجع بنفس اللحظة) + التخزين ممتلي: ولا وحدة تضيع
        down[0] = True
        for i in range(3): await pg.evaluate("t => tgSend(t)", 'قديمة %d' % i)
        await pg.evaluate("() => { Storage.prototype.setItem = function(){ throw new DOMException('full', 'QuotaExceededError'); }; }")
        down[0] = False; slow[0] = 0.8; n1 = len(sent)
        fl = asyncio.ensure_future(pg.evaluate("TGQ.flush()")); await pg.wait_for_timeout(300)
        await pg.evaluate("tgSend('✅ جديدة وقت الإرسال')"); await fl; slow[0] = 0
        await pg.evaluate("TGQ.flush()"); await pg.wait_for_timeout(500)
        got = [bd for m, bd in sent[n1:] if m == 'sendMessage']
        res['race'] = [any('قديمة %d' % i in x for x in got) for i in range(3)] + [any('جديدة وقت الإرسال' in x for x in got), await pg.evaluate("TGQ.all().length")]
        res['race_ok'] = res['race'] == [True, True, True, True, 0]
        # (مراجعة 2026-12-08) تليكرام يرفض: «كثير رسائل» (429) = الرسالة تبقى بالصندوق وتنرسل بعد المدة اللي گالها؛ رمز غلط (401) = ينعرض السبب، مو «أُرسلت»
        await pg.evaluate("() => { delete Storage.prototype.setItem; }")
        fail.append({'ok': False, 'error_code': 429, 'description': 'Too Many Requests', 'parameters': {'retry_after': 2}}); n2 = len(sent)
        await pg.evaluate("tgSend('رسالة وقت الزحمة')"); await pg.wait_for_timeout(300)
        held = await pg.evaluate("[TGQ.all().map(x => x.text), TGQ.wait > Date.now()]")
        await pg.wait_for_timeout(2300); await pg.evaluate("TGQ.flush()"); await pg.wait_for_timeout(500)
        res['too_many_kept'] = held[0] == ['رسالة وقت الزحمة'] and held[1] and await pg.evaluate("TGQ.all().length") == 0 and any('وقت الزحمة' in bd for m, bd in sent[n2:] if m == 'sendMessage' and 'متأخرة' in bd)
        fail.append({'ok': False, 'error_code': 401, 'description': 'Unauthorized'})
        r401 = await pg.evaluate("tgSend('اختبار', '', 0, true).then(ok => [ok, TG.err])")
        res['bad_token_shown'] = r401 == [False, 'Unauthorized']
        if not res['race_ok']: res['_dbg'] = await pg.evaluate("(async () => { try{ return [await tgSend('x', '', '', true), TGQ.busy, JSON.stringify(TGQ.all().map(x => x.text))]; }catch(e){ return String(e); } })()")
        await b.close()
    ok = res['too_many_kept'] and res['bad_token_shown'] and res['race_ok'] and res['outbox_ok'] and res['buttons'] and res['a1'][1:] == ['resolved', 'theft', 'تليكرام: المدير', 'removal'] and res['a2'][1] == 'incident' and res['edited'] and res['report'] and not errs
    print('PASS' if ok else 'FAIL', 'telegram buttons', res, errs); sys.exit(0 if ok else 1)
asyncio.run(main())
