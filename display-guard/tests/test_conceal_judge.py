#!/usr/bin/env python3
# «حركة مشبوهة ← الحكم الذكي يقرر من الصور» (حكم وهمي): اشتباه إخفاء غير مؤكد بالصورة الكاملة يرسل شريط لقطات للحكم؛
# إذا الحكم شاف القطعة تنخفي (concealed، ثقة 90%) يصير إنذار، وإذا قال حركة عادية (no_change) يبقى بالسجل بلا إنذار.
#   CHROME=/usr/bin/google-chrome python3 tests/test_conceal_judge.py
import asyncio, json, os, sys
from playwright.async_api import async_playwright
HTML = 'file://' + os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'haris.html'))
async def main():
    seen = []; verdicts = ['concealed', 'no_change']
    async with async_playwright() as p:
        b = await (p.chromium.launch(executable_path=os.environ['CHROME']) if os.environ.get('CHROME') else p.chromium.launch()); pg = await b.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        async def judge(route):
            h = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'}
            if route.request.method == 'OPTIONS': return await route.fulfill(status=204, headers=h)
            body = json.loads(route.request.post_data); seen.append({'labels': [i['label'] for i in body['images']], 'seq': body['ctx'].get('seq'), 'hand': body['ctx'].get('hand'), 'note': body['ctx']['note'], 'big': max(len(i['data']) for i in body['images'])})
            v = verdicts[len(seen) - 1]
            await route.fulfill(status=200, headers=dict(h, **{'Content-Type': 'application/json'}), body=json.dumps({'verdict': v, 'item': '', 'summary': 'اختبار', 'confidence': 0.9, 'risk': 'high'}))
        await pg.route('https://judge.example/**', judge)
        await pg.goto(HTML); await pg.wait_for_timeout(1500)
        res = await pg.evaluate("""async () => { S.cfg.judge = true; S.cfg.judgeUrl = 'https://judge.example/api/judge'; S.cfg.judgeKey = 'k'; S.running = true; autoZone(); const z = S.zones.find(q => q.auto);
          const c = document.createElement('canvas'); c.width = 640; c.height = 360; c.getContext('2d').fillStyle = '#789'; c.getContext('2d').fillRect(0, 0, 640, 360);
          for(let i = 0; i < 6; i++){ const bl = await new Promise(ok => c.toBlob(ok, 'image/jpeg', 0.8)); CLIP.buf.push({ t: now() - 5 + i, b: bl }); }
          const bd = { x: .3, y: .2, w: .2, h: .5 };
          CONCEAL.raise(c, { zone: z, tTouch: now(), img: ENG.shot(c, bd, '#e0a020') }, bd, now(), 0.88, true, true);
          await new Promise(ok => setTimeout(ok, 2500)); CONCEAL.last = {};
          CONCEAL.raise(c, { zone: z, tTouch: now(), img: ENG.shot(c, bd, '#e0a020') }, bd, now(), 0.86, true, true);
          await new Promise(ok => setTimeout(ok, 2500));
          return S.events.filter(e => e.kind === 'conceal').reverse().map(e => [e.status, e.ai && e.ai.verdict, /أكّده/.test(e.note)]); }""")
        await b.close()
    ok = (res == [['incident', 'concealed', True], ['info', 'no_change', False]] and len(seen) == 2 and seen[0]['labels'] == ['before', 'hand'] and seen[0]['seq'] is True and seen[0]['hand'] is True and len(seen[0]['note']) < 300 and seen[0]['big'] > 2000 and not errs)
    print('PASS' if ok else 'FAIL', 'conceal -> judge', res, [(s['labels'], s['big']) for s in seen], errs[:2]); sys.exit(0 if ok else 1)
asyncio.run(main())
