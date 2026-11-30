#!/usr/bin/env python3
# تبويبين لكاميرتين: إنذار بالكاميرا الأولى يظهر بشريط التبويب الثاني مع زر يفتحها.  CHROME=... python3 tests/xcam_alerts.py
import asyncio, os, sys
from playwright.async_api import async_playwright
HTML = 'file://' + os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'haris.html'))
async def main():
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); ctx = await b.new_context(); errs = []
        a, c = await ctx.new_page(), await ctx.new_page()
        for pg in (a, c): pg.on('pageerror', lambda e: errs.append(str(e)))
        await a.goto(HTML + '#cam-c1'); await c.goto(HTML + '#cam-c2'); await a.wait_for_timeout(1500)
        await a.evaluate("() => { XCAM.name = 'مدخل المحل'; S.zones = [{ id: 'z1', name: 'عارضة الموبايلات' }]; const e = { id: 'x1', zone: 'z1', kind: 'removal', status: 'incident', t_start: now() }; S.events.unshift(e); alertEv(e); }")
        await c.wait_for_timeout(800)
        bar = await c.evaluate("(document.querySelector('#xcam') || {}).innerText || ''"); own = await a.evaluate("!!document.querySelector('#xcam')")
        await b.close()
    ok = 'مدخل المحل' in bar and 'عارضة الموبايلات' in bar and not own and not errs
    print('PASS' if ok else 'FAIL', 'cross-camera alerts', repr(bar[:120]), own, errs); sys.exit(0 if ok else 1)
asyncio.run(main())
