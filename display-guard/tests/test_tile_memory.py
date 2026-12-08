"""(مراجعة 2026-12-08) ذاكرة البلاطة بالتشغيل الطويل: الحالات المحسومة الأقدم من 36 ساعة (بعد أحدث 200) ما تبقى صورها بالذاكرة،
المفتوحة والجديدة تبقى، وحفظ حكم على حالة خفيفة ما يمسح صورها من قاعدة المتصفح، و evFull يرجّعها. CHROME=... python3 tests/test_tile_memory.py"""
import os, sys, json
from playwright.sync_api import sync_playwright
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'haris.html')
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox'])
    pg = b.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto('file://' + p); pg.wait_for_function('typeof evSlim === "function" && DB.db', timeout=30000)
    r = pg.evaluate('''async () => {
      const img = 'data:image/jpeg;base64,' + 'A'.repeat(50000), t = now();
      S.events = [];
      for(let i = 0; i < 260; i++){ const e = { id: 'x' + i, t_start: t - (i < 220 ? 60 : 3 * 86400) - i, status: i === 250 ? 'incident' : 'returned', kind: 'removal', img_a: img, img_c: img, ref: [1,2] };
        S.events.push(e); DB.put('events', e); }
      await new Promise(r => setTimeout(r, 300));
      const n = evSlim();
      const e = S.events[230]; const slim = !e.img_a && e._slim === 1 && e.ref.length === 2;
      const keptOpen = !!S.events[250].img_a, keptNew = !!S.events[210].img_a;
      e.truth = 'false'; putEvent(e); await new Promise(r => setTimeout(r, 300));
      const db = await DB.get('events', e.id);
      const full = await evFull(e);
      return { n, slim, keptOpen, keptNew, dbImg: !!(db && db.img_a && db.img_c), dbTruth: db && db.truth, dbNoSlim: !('_slim' in db), full: !!full.img_c && !('_slim' in full) };
    }''')
    print(r, errs[:3]); b.close()
    assert r == {'n': 39, 'slim': True, 'keptOpen': True, 'keptNew': True, 'dbImg': True, 'dbTruth': 'false', 'dbNoSlim': True, 'full': True}, r
    print('slim OK')
