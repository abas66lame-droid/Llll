#!/usr/bin/env python3
# أزرار تليكرام باتجاهين مع تليكرام وهمي: التنبيه يطلع بأزرار، المدير يضغط «سرقة مؤكدة» من موبايله ← الحالة تنحسم باسمه ويتعلّم النظام،
# وضغطة من محادثة غريبة تنرفض.   CHROME=/usr/bin/google-chrome python3 tests/tg_buttons.py
import asyncio, json, os, sys
from playwright.async_api import async_playwright
HTML = 'file://' + os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'haris.html'))

async def main():
    sent, ups = [], []
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch())
        pg = await b.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        async def tg(route):
            m = route.request.url.rsplit('/', 1)[1]; body = route.request.post_data or ''
            sent.append((m, body))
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
        await b.close()
    ok = res['buttons'] and res['a1'][1:] == ['resolved', 'theft', 'تليكرام: المدير', 'removal'] and res['a2'][1] == 'incident' and res['edited'] and res['report'] and not errs
    print('PASS' if ok else 'FAIL', 'telegram buttons', res, errs); sys.exit(0 if ok else 1)
asyncio.run(main())
