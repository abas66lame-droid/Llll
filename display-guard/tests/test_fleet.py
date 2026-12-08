#!/usr/bin/env python3
# التعلّم الجماعي + مقطع تليكرام، مع Supabase وتليكرام وهميين:
# 1) حاسبة ترفع خصائص حالاتها المصنّفة (أرقام بس) لملف يومي؛ 2) تسحب ملفات حاسبة ثانية (60 حالة) وتتعلّم منها وتصير أدق؛
# 3) تنبيه عليه مقطع ← المقطع يوصل تليكرام (sendVideo).   CHROME=/usr/bin/google-chrome python3 tests/test_fleet.py
import asyncio, json, os, sys
from playwright.async_api import async_playwright
HTML = 'file://' + os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'haris.html'))
async def main():
    store, tg = {}, []
    other = [{'id': 'pc2-%d' % i, 'f': [(-0.7 if i % 2 else 0.5), 0.3, i % 2, 1, 0, 0, 0, -4, 0], 'y': i % 2, 'w': 1} for i in range(60)]
    store['feats/2026-11-30_branch2_pc2_c4.json'] = json.dumps(other)
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        async def sb(route):
            u, m, h = route.request.url, route.request.method, {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': '*'}
            if m == 'OPTIONS': return await route.fulfill(status=204, headers=h)
            if '/object/list/samples' in u: return await route.fulfill(status=200, headers=h, body=json.dumps([{'name': k.split('/', 1)[1]} for k in sorted(store, reverse=True)]))
            key = u.split('/object/samples/', 1)[1].split('?')[0]; from urllib.parse import unquote; key = unquote(key)
            if m == 'POST': store[key] = route.request.post_data; return await route.fulfill(status=200, headers=h, body='{}')
            return await route.fulfill(status=200 if key in store else 404, headers=dict(h, **{'Content-Type': 'application/json'}), body=store.get(key, '{}'))
        async def tgr(route):
            tg.append(route.request.url.rsplit('/', 1)[1]); await route.fulfill(status=200, headers={'Access-Control-Allow-Origin': '*'}, body='{"ok":true}')
        await pg.route('https://sb.example/**', sb); await pg.route('https://api.telegram.org/**', tgr)
        await pg.goto(HTML); await pg.wait_for_timeout(1500)
        res = await pg.evaluate("""async () => { window.SB_URL = 'https://sb.example'; window.SB_KEY = 'k'; S.cfg.site = 'branch1';
          window.HARIS_MODEL = { mu: [0,0,0,0,0,0,0,-4,0], sd: [1,1,1,1,1,1,1,1,1], w: [0,0,0,0,0,0,0,0,0], b: 0 }; LEARN.base = null;
          for(let i = 0; i < 6; i++) S.events.push({ id: 'M' + i, zone: 'z', kind: 'removal', status: 'resolved', t_start: now() - i * 60, box: { x: .1, y: .1, w: .1, h: .1 }, dbg: { pol: i % 2 ? -0.6 : 0.5, self: 0.3, hand: !!(i % 2), type: 'rem' }, truth: i % 2 ? 'removal' : 'false' });
          const pushed = await FLEET.push(); const R = await FLEET.pull(); const r = LEARN.refit(true, R);
          return { pushed, pulled: R.length, n: r.n, before: r.before, after: r.after, took: r.took }; }""")
        import re; mine = [k for k in store if re.fullmatch(r'feats/\d{4}-\d\d-\d\d_branch1_[\w-]+_web\.json', k)]; res['uploaded_rows'] = len(json.loads(store[mine[0]])) if mine else 0
        res['no_images'] = mine and 'data:image' not in store[mine[0]]
        # (مراجعة 2026-12-08) اسم المحل بالعربي: الملف لازم ينرفع باسم إنگليزي (Supabase يرفض العربي)، وحاسبة ثانية بنفس الاسم ما تمسح ملفه
        k1 = await pg.evaluate("S.cfg.site = 'الفرع الرئيسي'; FLEET.key()"); res['ascii_key'] = k1.isascii() and k1.startswith('feats/20')
        k2 = await pg.evaluate("localStorage.removeItem('mirsad_inst'); FLEET.key()"); res['other_pc_other_file'] = k1 != k2
        await pg.evaluate("""() => { S.cfg.tgToken = '1:x'; S.cfg.tgChat = '7'; S.zones = [{ id: 'z', name: 'عارضة' }];
          const e = { id: 'V1', zone: 'z', kind: 'removal', status: 'incident', t_start: now(), box: { x: .2, y: .2, w: .1, h: .1 } };
          CLIP.urls['V1'] = URL.createObjectURL(new Blob([new Uint8Array(2000)], { type: 'video/webm' })); S.events.unshift(e); alertEv(e); }""")
        await pg.wait_for_timeout(3500); res['tg'] = tg
        await b.close()
    ok = (res['pushed'] and res['pulled'] >= 60 and res['took'] and res['after'] > res['before'] and res['uploaded_rows'] == 6 and res['no_images'] and res['ascii_key'] and res['other_pc_other_file'] and 'sendVideo' in res['tg'] and not errs)
    print('PASS' if ok else 'FAIL', 'fleet learning + telegram clip', res, errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
