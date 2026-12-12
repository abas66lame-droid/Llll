#!/usr/bin/env python3
# (2026-12-10 «المنتجات متغيرة والوضع متغير كامل»، «اريد النظام دقيق للغاية ماريده صعب»)
# معايرة الچنگال بالغرام مرة وحدة، دفتر المنتجات، منتج يتبدّل على نفس الچنگال، ونقص وزن منتج ما نعرفه = ينتظر سبب وإلا تنبيه.
# بلا HTTP: Scales مباشرة + ميزان وهمي. ~70 ث.
import os, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
os.environ['QISTAS_SALE_WAIT'] = '6'
import scale_core
from fake_scale import FakeScale
OK, BAD = [], []
def check(name, cond, info=''):
    (OK if cond else BAD).append(name); print(('✅ ' if cond else '❌ ') + name + (('  ' + str(info)) if info and not cond else ''), flush=True)
def W(f, sec=15):
    end = time.time() + sec
    while time.time() < end:
        v = f()
        if v: return v
        time.sleep(0.3)
tmp = tempfile.mkdtemp(prefix='qistas_p_')
sc = FakeScale(18911, 47911, packs=0, unit=41000, noise=80, drift=2.0)
S = scale_core.Scales(tmp, log=lambda m: None, hosts=lambda: ['127.0.0.1:47911'], tick=0.2)
st = lambda: S.state()['scales'][0]
def step(f):
    time.sleep(3); n0 = len(S.ev); f(); W(lambda: len(S.ev) > n0); return S.ev[-1]
RPG = 41000 / 120.0   # علبة A = 120 غرام
def hang(raw): sc.hand(2); time.sleep(1); sc.extra += raw; time.sleep(1.2)
try:
    check('الميزان انلگى', W(lambda: S.state()['scales'] and st()['online'], 20)); sid = st()['id']; time.sleep(4)
    S.set({'id': sid, 'gcal': 1000}); check('معايرة الغرام: ينتظر الوزن', st()['gcal'] == 'hang')
    hang(1000 * RPG); check('علّگ 1000 غرام: انعاير', W(lambda: st()['gpr'] and st()['gcal'] == 'off'))
    hang(-1000 * RPG); check('شال الوزن: الچنگال فارغ 0 غرام', W(lambda: st()['gcal'] == '') and st()['load_g'] is not None and abs(st()['load_g']) <= 3, st()['load_g'])
    check('أحداث المعايرة ما تنحسب شيل', not any(e['kind'] in ('taken', 'returned', 'restock') for e in S.ev))
    S.set({'id': sid, 'code': 'A', 'name_p': 'شاحن A'})
    e = step(lambda: sc.put(10)); check('منتج مختار وزنه مو معروف: التعليق تعبئة بلا سؤال', e['kind'] in ('restock', 'returned') and not st()['chk'], (e['kind'], st()['chk']))
    e = step(lambda: sc.take(1)); check('شيل منتج وزنه مو معروف: نقص 120 غرام وينتظر سبب', e['kind'] == 'unsure' and e.get('g') == 120 and e.get('sale') == 'wait', e)
    S.fix({'eid': e['id'], 'n': 1}); check('«كم علبة؟ 1»: تعلّم وزن العلبة وانحفظ بالدفتر', st()['box_g'] == 120 and abs(S.prods['A']['g'] - 120) <= 2, (st()['box_g'], S.prods))
    e = step(lambda: sc.take(2)); check('بعدها: طلعت 2 والعدد بالعلّاگة 7 بلا عدّ', e['kind'] == 'taken' and e['n'] == 2 and st()['now'] == 7, (e['kind'], e['n'], st()['now']))
    step(lambda: sc.take(7)); e = step(lambda: sc.put(6)); check('فرغ وتعبّى بنفس المنتج: تعبئة 6 بلا سؤال', e['kind'] == 'restock' and e['n'] == -6 and not st()['chk'], (e['kind'], e['n'], st()['chk']))
    step(lambda: sc.take(6))
    S.products({'items': [{'code': 'B', 'name': 'كيبل B', 'g': 88}]}); sc.unit = 88 * RPG
    e = step(lambda: sc.put(5)); ch = st()['chk']
    check('انعلّگ منتج ثاني: يسأل، ويخمّن «كيبل B ×5» من الدفتر', e['kind'] == 'newprod' and ch and ch['cand'] and ch['cand'][0]['code'] == 'B' and ch['cand'][0]['n'] == 5, (e['kind'], ch))
    S.set({'id': sid, 'code': 'B'}); e2 = S.find(e['id'])
    check('دوسة وحدة: صار كيبل B، وزن العلبة 88، والتعليق تعبئة 5', st()['box_g'] == 88 and e2['kind'] == 'restock' and e2['n'] == -5 and st()['now'] == 5 and not st()['chk'], (st()['box_g'], e2['kind'], e2['n'], st()['now']))
    e = step(lambda: sc.take(1)); check('شيل كيبل B: طلعت 1 بلا معايرة', e['kind'] == 'taken' and e['n'] == 1 and e.get('g') == 88, e)
    S.products({'items': [{'code': 'C', 'name': 'سماعة C', 'g': 182}]})
    check('دفتر المنتجات', [p['code'] for p in S.prod_list()] == ['A', 'B', 'C'] or len(S.prod_list()) == 3)
    try: S.products({'items': [{'code': 'X', 'g': 0}]}); check('وزن غلط مرفوض', False)
    except ValueError: check('وزن غلط مرفوض', True)
    time.sleep(8)
    al = [x for x in S.ev if x.get('sale') == 'alert']
    check('كل نقص بلا سبب نبّه (حتى اللي ما كنا نعرف وزنه)', len(al) >= 5, [(x['kind'], x.get('n')) for x in al])
    # حساب IT: أقل وزن لكل عارضة (2026-12-12). هنا الچنگال معاير بالغرام، كيبل B = 88 غرام، وعليه 4 علب
    n0 = len(S.ev); S.set_min({'board': sid, 'min_g': 200}); check('IT: أقل وزن 200 غرام انحفظ وشغّال', st()['min_g'] == 200 and st()['min_on'] and abs(S.det[sid].min_raw - 200 * RPG) < 0.05 * 200 * RPG, (st()['min_g'], S.det[sid].min_raw))
    sc.take(1); time.sleep(7); check('أقل من الحد (علبة 88 غرام) ما تنحسب', len(S.ev) == n0, S.ev[n0:])
    e = step(lambda: sc.take(3)); check('أكثر من الحد (264 غرام) تنحسب: طلعت 3', e['kind'] == 'taken' and e['n'] == 3, (e['kind'], e.get('n'), e.get('g')))
    S.set_min({'board': 'all', 'min_g': 0}); n0 = len(S.ev); check('رجع تلقائي', st()['min_g'] is None and not st()['min_on'] and S.det[sid].min_raw is None)
    hang(22 * RPG); time.sleep(7); check('تلقائي: 22 غرام (أقل من ثلث العلبة) ما تنحسب', len(S.ev) == n0, S.ev[n0:])
    S.set_min({'board': sid, 'min_g': 15}); e = step(lambda: hang(-22 * RPG))
    check('IT نزّل الحد لـ15 غرام: نقص 22 غرام ينحسب', abs(abs(e['d']) - 22 * RPG) < 5 * RPG, (e['kind'], e['d'] / RPG))
    for bad in ({'board': sid, 'min_g': 5000}, {'board': sid, 'min_g': 'x'}, {'board': 'zz', 'min_g': 5}):
        try: S.set_min(bad); check('أقل وزن غلط مرفوض', False, bad)
        except ValueError: check('أقل وزن غلط مرفوض', True)
    S2 = scale_core.Scales(tmp, log=lambda m: None, hosts=lambda: [], tick=0.2); S2.ensure(sid)
    # العارضة اسم يجمع أكثر من لوحة: لوحتين (وحدة بيها چنگالين) بنفس العارضة، وثالثة تدخل بعدين
    for h in ('bA', 'bB', 'bB:h2', 'bC'): S2.ensure(h); S2.cfg[h]['gpr'] = 0.004
    S2.set_stand({'board': 'bA', 'stand': 'عارضة السماعات'}); S2.set_stand({'board': 'bB', 'stand': ' عارضة  السماعات '})
    r = S2.set_min({'stand': 'عارضة السماعات', 'min_g': 40})
    check('عارضة من لوحتين: أقل وزن ينضبط لكل چنگالاتها', r['boards'] == 2 and all(S2.min_g(h) == 40 and abs(S2.det[h].min_raw - 40 / 0.004) < 1 for h in ('bA', 'bB', 'bB:h2')) and S2.det['bC'].min_raw is None and S2.min_g(sid) == 15, r)
    S2.set_stand({'board': 'bC', 'stand': 'عارضة السماعات'}); check('لوحة تدخل العارضة تاخذ أقل وزنها', S2.min_g('bC') == 40 and S2.det['bC'].min_raw and S2.state()['scales'][-1]['stand'] in ('عارضة السماعات', '') and S2.stand('bB:h2') == 'عارضة السماعات')
    S2.set_stand({'board': 'bA', 'stand': ''}); S2.set_min({'stand': 'عارضة السماعات', 'min_g': ''})
    check('لوحة طلعت من العارضة تبقى على رقمها، والعارضة رجعت تلقائي', S2.stand('bA') == '' and S2.min_g('bA') == 40 and S2.min_g('bB') is None and S2.det['bB:h2'].min_raw is None)
    # القسم يجمع أكثر من عارضة
    S2.set_stand({'board': 'bA', 'stand': 'عارضة الكيبلات'}); S2.set_sect({'stand': 'عارضة السماعات', 'section': 'الإكسسوارات'}); S2.set_sect({'stand': 'عارضة الكيبلات', 'section': ' الإكسسوارات '})
    r = S2.set_min({'section': 'الإكسسوارات', 'min_g': 25})
    check('قسم من عارضتين: أقل وزن ينضبط للقسم كله', r['boards'] == 3 and all(S2.sect(h) == 'الإكسسوارات' and S2.min_g(h) == 25 for h in ('bA', 'bB', 'bB:h2', 'bC')) and S2.sect(sid) == '' and S2.min_g(sid) == 15, (r, [S2.sect(h) for h in ('bA', 'bB', 'bC', sid)]))
    S2.ensure('bD'); S2.set_stand({'board': 'bD', 'stand': 'عارضة الكيبلات'}); check('لوحة تدخل عارضة تاخذ قسمها', S2.sect('bD') == 'الإكسسوارات' and S2.min_g('bD') == 25)
    S2.set_sect({'board': 'bD', 'section': ''}); check('لوحة تطلع من القسم', S2.sect('bD') == '' and S2.sect('bA') == 'الإكسسوارات')
    S.set_sect({'board': sid, 'section': 'الهواتف'}); rp = S.report(time.time() - 3600, time.time() + 5)
    check('التقرير يجمع حسب القسم', len(rp['sections']) == 1 and rp['sections'][0]['name'] == 'الهواتف' and rp['sections'][0]['taken'] == rp['total']['taken'] > 0 and all(h['sect'] == 'الهواتف' for h in rp['hooks']), rp['sections'])
    for bad in ({'section': 'ماكو', 'min_g': 5}, {'stand': 'ماكو', 'section': 'x'}, {'board': 'bB:h2', 'section': 'x'}):
        try: (S2.set_min if 'min_g' in bad else S2.set_sect)(bad); check('قسم أو عارضة مو موجودة = مرفوض', False, bad)
        except ValueError: check('قسم أو عارضة مو موجودة = مرفوض', True)
    for bad in ({'stand': 'ماكو', 'min_g': 5}, {'board': 'bB:h2', 'min_g': 5}):
        try: S2.set_min(bad); check('عارضة مو موجودة أو چنگال بدل لوحة = مرفوض', False, bad)
        except ValueError: check('عارضة مو موجودة أو چنگال بدل لوحة = مرفوض', True)
    try: S2.set_stand({'board': 'bB:h2', 'stand': 'x'}); check('تسمية چنگال بدل لوحة مرفوضة', False)
    except ValueError: check('تسمية چنگال بدل لوحة مرفوضة', True)
    check('أقل وزن يبقى بعد إعادة التشغيل', S2.min_g(sid) == 15 and S2.det[sid].min_raw and abs(S2.det[sid].min_raw - S.det[sid].min_raw) < 1e-6, (S2.min_g(sid), S2.det[sid].min_raw))
finally:
    sc.http.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print('\nالنتيجة: %d نجح، %d فشل' % (len(OK), len(BAD)))
if BAD: print('فشل:', BAD); os._exit(1)
print('PASS'); os._exit(0)
