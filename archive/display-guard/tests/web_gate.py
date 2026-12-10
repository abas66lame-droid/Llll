#!/usr/bin/env python3
# بوابة مِرصاد على رابط برنامج الشركة (web/mirsad.html) مع خادم Supabase وهمي:
# حساب بالقائمة ← تنزل نسخة مِرصاد وتشتغل؛ حساب مو بالقائمة ← «ما عنده صلاحية»؛ كلمة سر غلط ← رسالة؛ الزيارة الثانية تدخل وحدها.
#   CHROME=/usr/bin/google-chrome python3 tests/web_gate.py
import asyncio, json, os, sys, threading, http.server, functools
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
APP = open(os.path.join(ROOT, 'haris.html'), encoding='utf-8').read()

async def main():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 8833), functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.join(ROOT, 'web')))
    srv.RequestHandlerClass.log_message = lambda *a: None; threading.Thread(target=srv.serve_forever, daemon=True).start()
    users = {'restamani1+boss@gmail.com': ('pw1', True), 'restamani1+staff3@gmail.com': ('pw3', False)}; res = {}; store = {}
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch())
        ctx = await b.new_context(); errs = []
        async def sb(route):
            u, h = route.request.url, {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'}
            if route.request.method == 'OPTIONS': return await route.fulfill(status=204, headers=h)
            if '/auth/v1/token' in u:
                d = json.loads(route.request.post_data or '{}')
                if 'refresh_token' in d: ok, who = d['refresh_token'].startswith('rt-'), d['refresh_token'][3:]
                else: who = d.get('email'); ok = who in users and users[who][0] == d.get('password')
                return await route.fulfill(status=200 if ok else 400, headers=h, body=json.dumps({'access_token': 'at-' + who, 'refresh_token': 'rt-' + who} if ok else {'error_description': 'Invalid login credentials'}))
            who = route.request.headers.get('authorization', '')[10:]; allowed = users.get(who, ('', False))[1]
            if '/rest/v1/mirsad_allow' in u: return await route.fulfill(status=200, headers=h, body=json.dumps([{'user_id': 'x'}] if allowed else []))
            if '/storage/v1/object/mirsad/mirsad.html' in u and route.request.method == 'POST':
                if not allowed: return await route.fulfill(status=403, headers=h, body='{}')
                store['f'] = route.request.post_data; return await route.fulfill(status=200, headers=h, body='{}')
            if '/storage/v1/object/authenticated/mirsad/mirsad.html' in u:
                return await route.fulfill(status=200, headers=dict(h, **{'Content-Type': 'text/html'}), body=APP) if allowed and 'f' in store else await route.fulfill(status=400, headers=h, body='{}')
            await route.continue_()
        await ctx.route('**/*.supabase.co/**', sb)
        pg = await ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        URL = 'http://127.0.0.1:8833/mirsad/'
        await pg.goto(URL); await pg.fill('#u', 'boss'); await pg.fill('#p', 'bad'); await pg.click('#b'); await pg.wait_for_timeout(800); res['bad'] = await pg.inner_text('#m')
        await pg.fill('#u', 'staff3'); await pg.fill('#p', 'pw3'); await pg.click('#b'); await pg.wait_for_timeout(800); res['denied'] = await pg.inner_text('#m')
        await pg.fill('#u', 'boss'); await pg.fill('#p', 'pw1'); await pg.click('#b'); await pg.wait_for_timeout(800)
        tmp = os.path.join(HERE, 'out', 'gate_app.html'); open(tmp, 'w', encoding='utf-8').write(APP)
        await pg.set_input_files('input[type=file]', tmp); await pg.wait_for_timeout(3500)
        res['app'] = await pg.evaluate("typeof S === 'object' && !!document.querySelector('#nav')")
        pg2 = await ctx.new_page(); await pg2.goto(URL); await pg2.wait_for_timeout(3000); res['auto'] = await pg2.evaluate("typeof S === 'object'")
        await b.close()
    srv.shutdown()
    ok = 'غلط' in res['bad'] and 'صلاحية' in res['denied'] and res['app'] and res['auto']
    print('PASS' if ok else 'FAIL', 'web gate', res, errs[:3]); sys.exit(0 if ok else 1)
asyncio.run(main())
