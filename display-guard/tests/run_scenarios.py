# -*- coding: utf-8 -*-
"""
اختبارات شاملة (end-to-end) لـ haris.html على Chrome بكاميرا وهمية.
  1) python tests/make_videos.py
  2) python tests/run_scenarios.py            (كل السيناريوهات)
     python tests/run_scenarios.py focus gum  (سيناريوهات محددة)
يحتاج: pip install playwright && playwright install chromium   (أو ضع مسار Chrome في متغير CHROME)
كل سيناريو يستغرق 30-60 ثانية لأنه يعمل بالزمن الحقيقي (مهلة الاختبار 10 ثوانٍ).
"""
import asyncio, os, sys, time
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = 'file://' + os.path.abspath(os.path.join(HERE, '..', 'haris.html'))
OUT = os.path.join(HERE, 'out')
CHROME = os.environ.get('CHROME')  # مثال: /usr/bin/google-chrome

GUM = {'id': 'gum', 'name': 'العلكة', 'section': '', 'x': 0.1672, 'y': 0.1796, 'w': 0.4554, 'h': 0.2764}
ZL = {'id': 'zl', 'name': 'عارضة يسار', 'section': '', 'x': 0.08, 'y': 0.2, 'w': 0.38, 'h': 0.6}
ZR = {'id': 'zr', 'name': 'عارضة يمين', 'section': '', 'x': 0.54, 'y': 0.2, 'w': 0.38, 'h': 0.6}
ZALL = {'id': 'za', 'name': 'العارضة', 'section': '', 'x': 0.05, 'y': 0.15, 'w': 0.9, 'h': 0.75}
SHELF = {'id': 'sh', 'name': 'رف الشيبس والشوكولا', 'section': 'مواد غذائية', 'mode': 'stock', 'x': 0.0, 'y': 0.17, 'w': 0.66, 'h': 0.75}
ZBOX = {'id': 'zb', 'name': 'علبة الوسط', 'section': '', 'x': 0.40, 'y': 0.30, 'w': 0.24, 'h': 0.45}
MOUSE = {'id': 'mouse', 'name': 'الماوس', 'section': '', 'x': 0.7166, 'y': 0.2577, 'w': 0.2492, 'h': 0.2233}
# كاشف أشخاص وهمي (يحاكي MediaPipe): يعتبر البكسلات الخضراء (كمّ الذراع) شخصاً
MOCK_PERSON = r"""(()=>{MP.state='ready';MP.hand=null;
 MP.obj={detect:c=>{const x=c.getContext('2d').getImageData(0,0,c.width,c.height).data,W=c.width,H=c.height;let l=1e9,t=1e9,r=-1,b=-1,n=0;
  for(let y=0;y<H;y+=3)for(let xx=0;xx<W;xx+=3){const i=(y*W+xx)*4;if(x[i+1]>110&&x[i+1]-x[i]>60&&x[i+1]-x[i+2]>35){n++;l=Math.min(l,xx);r=Math.max(r,xx);t=Math.min(t,y);b=Math.max(b,y);}}
  return {detections:n>30?[{boundingBox:{originX:l,originY:t,width:r-l,height:b-t},categories:[{categoryName:'person',score:.9}]}]:[]};}};})();"""

# كاشف وضعية الجسم وهمي (يحاكي MediaPipe Pose): يقرأ علامات ملونة (الأكتاف والورك يميناً بجانب الرف) — أكتاف صفراء، ورك أزرق، معصم سماوي
MOCK_POSE = r"""(()=>{MP.state='ready';MP.hand=null;MP.obj={detect:()=>({detections:[]})};S.cfg.conceal=true;
 const find=(c,f,x0=0)=>{const x=c.getContext('2d').getImageData(0,0,c.width,c.height).data,W=c.width,H=c.height,P=[];
  for(let y=0;y<H;y+=2)for(let xx=Math.floor(x0*W);xx<W;xx+=2){const i=(y*W+xx)*4;if(f(x[i],x[i+1],x[i+2]))P.push([xx/W,y/H]);}
  if(!P.length)return [];P.sort((a,b)=>a[0]-b[0]);const g=[[P[0]]];for(const p of P.slice(1)){const L=g[g.length-1],q=L[L.length-1];if(p[0]-q[0]>0.03)g.push([p]);else L.push(p);}
  return g.filter(a=>a.length>3).map(a=>({x:a.reduce((s,p)=>s+p[0],0)/a.length,y:a.reduce((s,p)=>s+p[1],0)/a.length}));};
 MP.pose={detect:c=>{const Y=find(c,(r,g,b)=>r>200&&g>180&&b<90,0.68),B=find(c,(r,g,b)=>b>200&&r<70&&g<130,0.68),R=find(c,(r,g,b)=>r<70&&g>200&&b>200);
  if(Y.length<2||B.length<2)return {landmarks:[]};const lm=Array.from({length:33},()=>({x:0,y:0,visibility:0}));
  lm[11]=Object.assign(Y[0],{visibility:1});lm[12]=Object.assign(Y[1],{visibility:1});lm[23]=Object.assign(B[0],{visibility:1});lm[24]=Object.assign(B[1],{visibility:1});
  if(R.length)lm[15]=Object.assign(R[0],{visibility:1});return {landmarks:[lm]};}};})();"""

# نقل واحد فقط من العارضة اليسرى (المصدر)، بلا أي حالة نقص مفتوحة
ONE_MOVE = lambda ev: [(z, k if k == 'moved' else s) for z, k, s in ev if k == 'moved' or s == 'moved'] == [('عارضة يسار', 'moved')] and NO_ALARM(ev)

# كاشف أيادٍ وهمي (يحاكي MediaPipe GestureRecognizer): العلامة السماوية وسط اليد = يد، بلا أشخاص
MOCK_HAND = r"""(()=>{MP.state='ready';MP.obj={detect:()=>({detections:[]})};
 MP.hand={recognize:c=>{const x=c.getContext('2d').getImageData(0,0,c.width,c.height).data,W=c.width,H=c.height;let sx=0,sy=0,n=0;
  for(let y=0;y<H;y+=2)for(let xx=0;xx<W;xx+=2){const i=(y*W+xx)*4;if(x[i]<70&&x[i+1]>200&&x[i+2]>200){sx+=xx;sy+=y;n++;}}
  if(n<4)return {landmarks:[]};const cx=sx/n/W,cy=sy/n/H;return {landmarks:[[[-.05,-.05],[.05,-.05],[.05,.05],[-.05,.05],[0,0]].map(([a,b])=>({x:cx+a,y:cy+b}))]};}};})();"""

# لا حالة نقص مفتوحة أو منبَّه عليها (النقل أو التدوير ليس شيلاً)
Z4 = [{'id': 'q%d' % i, 'name': 'ربع %d' % i, 'section': '', 'x': 0.04 + 0.48 * (i % 2), 'y': 0.1 + 0.44 * (i // 2), 'w': 0.28, 'h': 0.36} for i in range(4)]
NIGHT = {'test': False, 'night': True, 'open': '00:00', 'close': '00:01'}
NO_ALARM = lambda ev: not [1 for _, k, st in ev if k in ('removal', 'night') and st in ('pending', 'incident')]

# لا حدث إطلاقاً على القطع (لا شيل ولا إضافة ولا نقل)
NO_EVENT = lambda ev: not [1 for _, k, _ in ev if k in ('removal', 'night', 'weak', 'added', 'moved', 'swap', 'major')]

# نموذج وهمي يحكم بالحجم فقط (كما تعلّم نموذج المحل الحقيقي): تغيّر بحجم كرة الاختبار (≈ 0.9% من الصورة) = «غير مؤكد» ما لم يُقَس نسبةً لعارضته
FAR_MODEL = "window.HARIS_MODEL={th:0.5,b:0,w:[0,0,0,0,0,0,0,3,0],mu:[0,0,0,0,0,0,0,-3.9,0],sd:[1,1,1,1,1,1,1,1,1]};"

# (اسم، فيديو، مناطق، مدة بالثواني، دالة تحقق على قائمة [اسم_المنطقة، النوع، الحالة]، كاشف وهمي)
SCENARIOS = {
    'live':  ('live.y4m',  [{'id': 'z1', 'name': 'عارضة', 'section': '', 'x': .03, 'y': .07, 'w': .47, 'h': .38}], 45,
              lambda ev: any(s in ('incident', 'resolved') for _, k, s in ev if k == 'removal'), None),
    'gum':   ('gum.y4m',   [{'id': 'g', 'name': 'علكة', 'section': '', 'x': .35, 'y': .35, 'w': .3, 'h': .3}], 32,
              lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], None),
    # بدون رسم عارضة: المراقبة على كل الصورة — نفس سرقة العلكة والماوس لازم تنكشف
    'user_whole': ('user.y4m', [], 40, lambda ev: sum(1 for _, k, s in ev if k == 'removal' and s == 'incident') >= 1, None),
    'user':  ('user.y4m',  [GUM, MOUSE], 40,  # 40ث: يتسع لأجهزة أبطأ (MediaPipe على CPU يبطئ القراءات)
              lambda ev: {z for z, k, s in ev if k == 'removal' and s == 'incident'} == {'العلكة', 'الماوس'}, None),
    'focus': ('focus.y4m', [{'id': 'k', 'name': 'ك', 'section': '', 'x': .149, 'y': .27, 'w': .52, 'h': .17}], 40,
              lambda ev: not [1 for _, k, _ in ev if k == 'removal'], None),
    'arm':   ('arm.y4m',   [GUM], 40, lambda ev: not [1 for _, k, _ in ev if k == 'removal'], MOCK_PERSON),
    'nudge': ('nudge.y4m', [GUM, MOUSE], 32,
              lambda ev: {z for z, k, _ in ev if k == 'removal'} == {'العلكة'}, None),
    'nudge2': ('nudge2.y4m', [GUM, MOUSE], 20, lambda ev: not [1 for _, k, _ in ev if k == 'removal'], None),
    # السرقة لا تُخفى داخل «حركة الكاميرا»: ذراع تملأ الصورة، أو دفع الموبايل مع الأخذ
    'reach': ('reach.y4m', [GUM, MOUSE], 32, lambda ev: {z for z, k, _ in ev if k == 'removal'} == {'العلكة'}, None),
    'bumpsteal': ('bumpsteal.y4m', [GUM, MOUSE], 32, lambda ev: {z for z, k, _ in ev if k == 'removal'} == {'العلكة'}, None),
    # العبث بالكاميرا: تغطية العدسة مع أخذ قطعة تحتها، أو توجيهها لمكان آخر
    'cover': ('cover.y4m', [GUM, MOUSE], 44, lambda ev: any(k == 'tamper' for _, k, _ in ev) and {z for z, k, _ in ev if k == 'removal'} == {'العلكة'}, None, {'mp': False, 'open': '00:00', 'close': '23:59'}),
    # نقل القطعة لرف تحته (نفس العارضة، أو من عارضة لأخرى) أو إدارة زاويتها: لا إنذار
    'move': ('move.y4m', [{'id': 'all', 'name': 'الستاند', 'section': '', 'x': .08, 'y': .2, 'w': .62, 'h': .65}], 32, NO_ALARM, None),
    'move2': ('move.y4m', [{'id': 'up', 'name': 'الرف العلوي', 'section': '', 'x': .1, 'y': .2, 'w': .45, 'h': .33}, {'id': 'dn', 'name': 'الرف السفلي', 'section': '', 'x': .1, 'y': .56, 'w': .55, 'h': .3}], 32, NO_ALARM, None),
    'rotate': ('rotate.y4m', [GUM, MOUSE], 32, NO_ALARM, None),
    'movelate': ('movelate.y4m', [{'id': 'up', 'name': 'الرف العلوي', 'section': '', 'x': .1, 'y': .2, 'w': .45, 'h': .33}, {'id': 'dn', 'name': 'الرف السفلي', 'section': '', 'x': .1, 'y': .56, 'w': .55, 'h': .3}], 36, NO_ALARM, None),
    # النقل لا يُخفي السرقة: أُخذت العلكة ووُضعت قطعة مختلفة في الأسفل — يجب أن يبقى الإنذار
    'stealadd': ('stealadd.y4m', [{'id': 'all', 'name': 'الستاند', 'section': '', 'x': .08, 'y': .2, 'w': .62, 'h': .65}], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'] and not [1 for _, k, _ in ev if k == 'moved'], None),
    # رف بضاعة متكررة (شيبس، رافايلو) مع وجود بيع (noSales=False): سحب القطعة الأمامية = «التقاط»، والتعبئة = «تعبئة»، والثبات = لا شيء
    'stockpick': ('stockpick.y4m', [SHELF], 34, lambda ev: [k for _, k, _ in ev if k in ('pick', 'restock')] == ['pick', 'pick'] and NO_ALARM(ev), None, {'noSales': False}),
    'restock': ('restock.y4m', [SHELF], 26, lambda ev: [k for _, k, _ in ev if k in ('pick', 'restock')] == ['restock'] and NO_ALARM(ev), None, {'noSales': False}),
    'stockidle': ('stockidle.y4m', [SHELF], 30, lambda ev: not ev, None, {'noSales': False}),
    # وضع «لا يوجد بيع حالياً»: كل التقاط = حالة شيل بمهلة؛ لم ترجع = تنبيه سرقة، رجعت لنفس الصف = تُغلق بلا إنذار
    'stocksteal': ('stockpick.y4m', [SHELF], 34, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident', 'incident'], None, {'noSales': True, 'mp': False}),
    # تدوير كيس في مكانه أو دفعه جانباً قليلاً (ترتيب الرف) في وضع «لا بيع»: لا حالة شيل ولا إنذار
    'stockturn': ('stockturn.y4m', [SHELF], 30, NO_ALARM, None, {'noSales': True}),
    'stocknudge': ('stocknudge.y4m', [SHELF], 30, NO_ALARM, None, {'noSales': True}),
    # بلا ذكاء اصطناعي: MediaPipe الحقيقي قد يرى «شخصاً» في الرسم فيؤجّل الحكم حتى ترجع القطعة (لا شيء يُسجَّل) فيصبح الاختبار متذبذباً
    'stockret': ('stockret.y4m', [SHELF], 30, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['returned'], None, {'noSales': True, 'ai': False}),
    # إخفاء قطعة في الجيب بعد لمس الرف = «اشتباه إخفاء»؛ وضعها في السلة بعيداً عن الجسم = لا اشتباه
    'conceal': ('conceal.y4m', [SHELF], 36, lambda ev: [k for _, k, _ in ev if k == 'conceal'] == ['conceal'], MOCK_POSE, {'noSales': False}),
    'basket': ('basket.y4m', [SHELF], 36, lambda ev: not [1 for _, k, _ in ev if k == 'conceal'], MOCK_POSE, {'noSales': False}),
    # تتبّع الأيدي: الترتيب حسب اليد لا حسب الملمس (موبايل أملس على سطح مزخرف، أو قطعة تكشف ما وراءها)
    'handmove': ('handmove.y4m', [ZL, ZR], 34, ONE_MOVE, MOCK_HAND),
    'handmove2': ('handmove2.y4m', [ZL, ZR], 34, ONE_MOVE, MOCK_HAND),
    'movenohand': ('movenohand.y4m', [ZL, ZR], 34, ONE_MOVE, None, {'ai': False}),
    'handtake': ('handtake.y4m', [ZL, ZR], 30, lambda ev: [(z, s) for z, k, s in ev if k == 'removal'] == [('عارضة يسار', 'incident')], MOCK_HAND),
    # وضع الوزن (قرار المستخدم 2026-12-10): نفس الشيل باليد، والكاميرا الذكية طافية = ولا حدث
    'weightonly': ('handtake.y4m', [ZL, ZR], 30, lambda ev: not ev, MOCK_HAND, {'weightOnly': True}),
    'reveal': ('reveal.y4m', [ZL, ZR], 30, lambda ev: [(z, s) for z, k, s in ev if k == 'removal'] == [('عارضة يسار', 'incident')], MOCK_HAND),
    'handswap': ('handswap.y4m', [ZL, ZR], 34, lambda ev: [(z, s) for z, k, s in ev if k == 'removal'] == [('عارضة يسار', 'incident')] and not [1 for _, k, s in ev if k == 'moved' or s == 'moved'], MOCK_HAND),
    'putthentake': ('putthentake.y4m', [ZL, ZR], 34, lambda ev: [(z, s) for z, k, s in ev if k == 'removal'] == [('عارضة يمين', 'incident')] and not [1 for _, k, s in ev if k == 'moved' or s == 'moved'], MOCK_HAND),
    # عارضة مزدحمة: إضافة قطعة تغطي جزءاً مما خلفها ≠ سرقة، ونقل قطعة = نقل واحد لا سرقتان (بيد وبدونها)
    # «شي واقف قدام المنتج»: ما نقدر نفرّقه بأمان عن سرقة حقيقية (الفيديوهات الحقيقية تعطي نفس الأرقام)، فيبقى إنذار، بس بتلميح «محجوب» ليحسمه الموظف بزر
    'blockfront': ('blockfront.y4m', [ZALL], 32, lambda ev: [k for _, k, _ in ev] == ['removal'], MOCK_HAND),
    'blockfront_nohand': ('blockfront_nohand.y4m', [ZALL], 32, lambda ev: [k for _, k, _ in ev] == ['removal'], None, {'ai': False}),
    'blockgone': ('blockgone.y4m', [ZALL], 50, NO_ALARM, MOCK_HAND),
    'blockgone_nohand': ('blockgone_nohand.y4m', [ZALL], 50, NO_ALARM, None, {'ai': False}),
    'addfront': ('addfront.y4m', [ZALL], 32, lambda ev: NO_ALARM(ev) and [k for _, k, _ in ev] == ['added'], MOCK_HAND),
    'addfront_nohand': ('addfront_nohand.y4m', [ZALL], 32, NO_ALARM, None, {'ai': False}),
    'moveclutter': ('moveclutter.y4m', [ZALL], 36, lambda ev: NO_ALARM(ev) and len([1 for _, k, s in ev if k == 'moved' or s == 'moved']) == 1, MOCK_HAND),
    'moveclutter_nohand': ('moveclutter_nohand.y4m', [ZALL], 36, lambda ev: NO_ALARM(ev) and len([1 for _, k, s in ev if k == 'moved' or s == 'moved']) == 1, None, {'ai': False}),
    'addfront2': ('addfront2.y4m', [ZALL], 32, NO_ALARM, MOCK_HAND),
    'addfront2_nohand': ('addfront2_nohand.y4m', [ZALL], 32, NO_ALARM, None, {'ai': False}),
    # بيد: نقل واحد بلا إنذار. بلا يد لا دليل على أنها نفس القطعة؛ المطلوب على الأقل ألا تصبح سرقتين (مكان الوضع ليس سرقة)
    'moveclutter2': ('moveclutter2.y4m', [ZALL], 36, lambda ev: NO_ALARM(ev) and len([1 for _, k, s in ev if k == 'moved' or s == 'moved']) == 1, MOCK_HAND),
    'moveclutter2_nohand': ('moveclutter2_nohand.y4m', [ZALL], 36, lambda ev: len([1 for _, k, s in ev if k == 'removal' and s in ('pending', 'incident')]) <= 1, None, {'ai': False}),
    # إزاحة القطعة قليلاً في مكانها ≠ سرقة
    'nudgeitem': ('nudgeitem.y4m', [ZL, ZR], 30, NO_ALARM, MOCK_HAND),
    'nudgeitem_nohand': ('nudgeitem_nohand.y4m', [ZL, ZR], 30, NO_ALARM, None, {'ai': False}),
    'nudgeitem2': ('nudgeitem2.y4m', [ZL, ZR], 30, NO_ALARM, MOCK_HAND),
    # تتبّع ما تحمله اليد على عارضة بيضاء: الأخذ سرقة، والإرجاع والإضافة ليستا سرقة
    'carrytake': ('carrytake.y4m', [ZALL], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND),
    'carryback': ('carryback.y4m', [ZALL], 32, NO_ALARM, MOCK_HAND),
    'carryadd': ('carryadd.y4m', [ZALL], 32, NO_ALARM, MOCK_HAND),
    # أخذ كل القطع من المكتب واحدة تلو الأخرى: كلها شيل، لا «نقل»
    'takeall': ('takeall.y4m', [ZALL], 40, lambda ev: not [1 for _, k, s in ev if k == 'moved' or s == 'moved'] and len([1 for _, k, s in ev if k == 'removal' and s == 'incident']) >= 3, MOCK_HAND),
    'takeall_nohand': ('takeall_nohand.y4m', [ZALL], 40, lambda ev: not [1 for _, k, s in ev if k == 'moved' or s == 'moved'] and len([1 for _, k, s in ev if k == 'removal' and s == 'incident']) >= 3, None, {'ai': False}),
    'turn': ('turn.y4m', [GUM, MOUSE], 28, lambda ev: any(k == 'tamper' for _, k, _ in ev) and not [1 for _, k, _ in ev if k == 'removal'], None),
    # الجلسة الميدانية 7
    # كاميرا بعيدة (تجربة 30 مقطع، 2026-12): نموذج تعلّم على كاميرات قريبة أن «التغيّر الصغير = إنذار غلط» (وزن الحجم هو الأكبر) كان يكتم كل شيل
    # حقيقي في كاميرا قطعها صغيرة. بلا تاريخ للعارضة يبقى الحكم كما كان («غير مؤكد»)، وفي عارضة وسيط تغيّراتها صغير (≈ -6.4) يُقاس الحجم نسبةً لها فتُنذر
    # شخص غير مرصود يقف أمام العارضة ثم يمشي: «انضاف ثم راح» = رجوع للمرجع القديم، لا شيل. والضابطان: يأخذ قطعة وهو واقف = شيل؛ قطعة نُقلت ثم اختفت = شيل
    'standleave': ('standleave.y4m', [ZALL], 46, lambda ev: NO_ALARM(ev) and not [1 for _, k, _ in ev if k in ('removal', 'weak')], None, {'ai': False, 'mp': False}),
    'standtake': ('standtake.y4m', [ZALL], 46, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], None, {'ai': False, 'mp': False}),
    'standfidget': ('standfidget.y4m', [ZALL], 48, lambda ev: NO_ALARM(ev) and not [1 for _, k, _ in ev if k in ('removal', 'weak')] and len([1 for _, k, _ in ev if k == 'added']) <= 2, None, {'ai': False, 'mp': False}),
    'movesteal': ('movesteal.y4m', [ZALL], 46, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'farcam_new': ('farcam.y4m', [ZALL], 24, lambda ev: NO_ALARM(ev) and [k for _, k, _ in ev if k in ('removal', 'weak')] == ['weak'], FAR_MODEL),
    'farcam': ('farcam.y4m', [ZALL], 24, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'] and not [1 for _, k, _ in ev if k == 'weak'], FAR_MODEL + "SCALE.st = { za: Array(12).fill(-6.4) };"),
    'smallreturn': ('smallreturn.y4m', [ZALL], 50, lambda ev: len([1 for _, k, s in ev if k == 'removal' and s == 'incident']) >= 2 and not [1 for _, k, s in ev if k == 'removal' and s in ('returned', 'resolved')], MOCK_HAND, {'fine': True}),
    # (طلب المستخدم 2026-12: «نخلص من الاشتباه مع البشر والإعلان والانعكاس») زبون يرجع يتفرّج على القطعة قدّام مكانها وقت ما تخلص المهلة ثم يرجّعها:
    # لا تنبيه أبداً (CB = حالة نبّهت). شاشة إعلان تتحرك داخل العارضة ومعلَّمة «مو منتج»: العارضة تبقى تنفحص والشيل يطلع تنبيه
    'comeback': ('comeback.y4m', [ZALL], 45, lambda ev: [(k, s) for _, k, s in ev if k in ('removal', 'weak')] == [('removal', 'returned')] and not [1 for _, k, _ in ev if k == 'CB'], MOCK_HAND),
    'adscreen': ('adscreen.y4m', [dict(ZALL, ign=[{'x': .8, 'y': .17, 'w': .15, 'h': .2, 'n': 2}])], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND),
    # (مراجعة المحرك 2026-12-08) «مو منتج» ما يعمي: مكان متعلَّم بحجم العارضة كلها (جواب على إنذار كبير) يُهمل، ومكان صغير داخل مربع
    # العلبة (المربع يحتوي المكان، مو العكس) ما يبلع شيلها — كانوا يبلعون الشيل بصمت
    # (مراجعة المحرك 2026-12-08) ساعة الحاسبة ترجع ساعة لورا (تصحيح الوقت) بعد 3 ث: التحليل كان يوگف ساعة كاملة والجدار أخضر
    # (مراجعة المحرك 2026-12-08) علبة مثلها ترجع لمكان سرقة قديمة (40 ث بالاختبار، نص ساعة عادي): الإنذار يبقى
    'restock': ('restock.y4m', [ZALL], 75, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND),
    'clockback': ('adscreen.y4m', [dict(ZALL, ign=[{'x': .8, 'y': .17, 'w': .15, 'h': .2, 'n': 2}])], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND + "setTimeout(()=>{const o=Date.now.bind(Date);Date.now=()=>o()-3600e3;},3000);"),
    'adscreen_unmarked': ('adscreen2.y4m', [ZALL], 72, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'] and not [1 for _, k, _ in ev if k in ('added', 'swap', 'weak', 'night')], MOCK_HAND),
    'adscreen_big': ('adscreen.y4m', [dict(ZALL, ign=[{'x': .8, 'y': .17, 'w': .15, 'h': .2, 'n': 2}, {'x': .05, 'y': .15, 'w': .9, 'h': .75, 'n': 2}])], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND),
    'adscreen_inbox': ('adscreen.y4m', [dict(ZALL, ign=[{'x': .8, 'y': .17, 'w': .15, 'h': .2, 'n': 2}, {'x': .34, 'y': .48, 'w': .06, 'h': .1, 'n': 2}])], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'], MOCK_HAND),
    # ذاكرة الأغلاط: الانعكاس الأول ينعلّم «✗ ظل أو ضوء» (تلقائياً بالاختبار)، الثاني بنفس الشكل = «غير مؤكد» مو تنبيه، والشيل الحقيقي بعده ينبّه
    'repeatfalse': ('repeatfalse.y4m', [ZALL], 85, lambda ev: [(k, s) for _, k, s in ev if k in ('removal', 'weak')] == [('removal', 'incident'), ('weak', 'info'), ('removal', 'resolved')] and len([1 for _, k, _ in ev if k == 'FM']) == 1,
                    "setInterval(() => { const e = S.events.find(e => ['removal', 'weak'].includes(e.kind) && !e.truth && !e.fmem); if(e && !window._taught){ window._taught = 1; teach(e.id, false, 'light'); } if(window._taught) ENG.pre.length = 0; }, 500);", {'ai': False, 'mp': False}),
    'personbase': ('personbase.y4m', [ZALL], 50, lambda ev: any(k == 'tamper' for _, k, _ in ev) and not [1 for _, k, _ in ev if k in ('removal', 'night')], MOCK_PERSON, {'open': '00:00', 'close': '23:59'}),
    'swallow': ('swallow.y4m', [ZALL], 50, lambda ev: len([1 for _, k, s in ev if k == 'removal' and s == 'incident']) >= 2, MOCK_HAND),
    # الجلسة الميدانية 8: المقطع يجب أن يحتوي لحظة الأخذ (يبدأ قبل أول ظهور لليد) حتى لو بقيت اليد عند العارضة طويلاً
    # الجلسة الميدانية 9: يد أخذت القطعة (دليل اليد «أخذ») لكن النموذج الخاص القديم (HARIS_MODEL، مدرَّب على أمثلة الجلسة الأولى) خفّضه «غير مؤكد».
    # النموذج الوهمي هنا يعطي دائماً احتمالاً منخفضاً — يُفترض: دليل اليد يغلب ويبقى إنذاراً
    'handtake_model': ('carrytake.y4m', [ZALL], 32, lambda ev: [s for _, k, s in ev if k == 'removal'] == ['incident'] and not [1 for _, k, _ in ev if k == 'weak'], MOCK_HAND + "window.HARIS_MODEL={th:0.5,b:-6,w:[0,0,0,0,0,0,0,0,0],mu:[0,0,0,0,0,0,0,0,0],sd:[1,1,1,1,1,1,1,1,1]};"),
    'lingerclip': ('lingerclip.y4m', [ZALL], 75, lambda ev: ev and ev[0] == 'CLIPOK', MOCK_HAND),
    # (فيديوهات حقيقية theft2 / normal3) شخص واقف من أول صورة عند فتح الكاميرا ثم يمشي (الصورة كاملة، بلا رسم): ما خلفه لم يُرَ أصلاً،
    # فظهوره ليس شيلاً ولا إضافة. _late: كاشف الأشخاص يكتمل تحميله بعد 4 ثوانٍ من أول صورة (كما في الواقع) فيُفحص المرجع لاحقاً
    'personstart': ('personstart.y4m', [], 46, NO_EVENT, MOCK_PERSON),
    'personstart_late': ('personstart.y4m', [], 46, NO_EVENT, "MP.state='loading';setTimeout(()=>{" + MOCK_PERSON + "},4000);"),
    # _quick: الشخص يمشي قبل اكتمال تحميل الكاشف: ما فُتح في تلك الثواني يُغلق تلقائياً بلا إنذار
    'personstart_quick': ('personquick.y4m', [], 30, lambda ev: NO_ALARM(ev) and all(s == 'resolved' for _, k, s in ev if k in ('removal', 'weak', 'added', 'moved', 'swap')), "MP.state='loading';setTimeout(()=>{" + MOCK_PERSON + "},4000);"),
    # _take (ضابط إيجابي): بعد أكثر من نصف دقيقة يقف شخص ثانٍ بنفس المكان ويأخذ العلبة ثم يمشي: يجب أن يُفتح شيل واحد
    'personstart_take': ('persontake.y4m', [], 67, lambda ev: len([1 for _, k, s in ev if k == 'removal' and s in ('pending', 'incident')]) == 1, MOCK_PERSON),
    # (طلب ميداني) العارضة عليها ناس دائماً: قطعة بعيدة عن الشخص تختفي وهو ما زال واقفاً يتحرك — يُفترض شيل واحد؛ وبلا اختفاء لا حدث
    'crowdtake': ('crowdtake.y4m', [], 40, lambda ev: len([1 for _, k, s in ev if k == 'removal' and s in ('pending', 'incident')]) == 1 and len(ev) == 1, MOCK_PERSON),
    # (مراجعة 2026-12-08) وكت السكر الضوء ينطفي والكاميرا تتحول للرؤية الليلية (أبيض وأسود)، والصبح بالعكس: بالليل التنبيه فوري، فلازم
    # التحوّل نفسه ما يطلع شيل ولا «عبث»، والشيل الحقيقي بعد التحوّل يطلع. NIGHT = ليل طول اليوم (بلا وضع الاختبار)
    'creep': ('creep.y4m', [ZBOX], 85, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'] and [1 for _, k, s in ev if k == 'tamper' and s == 'info'], None, {'ai': False, 'mp': False}),
    'creepok': ('creepok.y4m', [ZBOX], 70, lambda ev: NO_ALARM(ev) and [1 for _, k, s in ev if k == 'tamper' and s == 'info'] and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'mp': False}),
    # سحب كيبل الكاميرا دقيقة (الصورة تتجمّد)، شيل، رجوع الكيبل (إطارات رمادية + ضبط إضاءة): شيل؛ وبلا شيل: لا إنذار
    'cablesteal': ('cablesteal.y4m', [ZBOX], 95, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'cable': ('cable.y4m', [ZBOX], 95, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'mp': False}),
    # جنطة تنحط قدّام العلبة دقيقة وتنشال العلبة من وراها: شيل؛ والجنطة بلا شيل: لا إنذار
    'bagsteal': ('bagsteal.y4m', [ZBOX], 95, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'bag': ('bag.y4m', [ZBOX], 95, lambda ev: NO_ALARM(ev), None, {'ai': False, 'mp': False}),
    # تبديل العلبة بقطعة رخيصة بنفس المكان: الأصلية راحت = شيل
    'swapsteal': ('swapsteal.y4m', [ZBOX], 46, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'swapbox': ('swapbox.y4m', [ZBOX], 60, lambda ev: [s for _, k, s in ev if k in ('removal', 'swap') and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'swapback': ('swapback.y4m', [ZBOX], 60, lambda ev: NO_ALARM(ev), None, {'ai': False, 'mp': False}),
    'glaresteal': ('glaresteal.y4m', [ZALL], 46, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'glarelong': ('glarelong.y4m', [ZALL], 45, lambda ev: NO_ALARM(ev) and [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'mp': False}),
    'glare': ('glare.y4m', [ZALL], 46, NO_ALARM, None, {'ai': False, 'mp': False}),
    'cutsteal': ('cutsteal.y4m', [ZALL], 44, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'cut': ('cut.y4m', [ZALL], 44, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'mp': False}),
    'brownsteal': ('brownsteal.y4m', [ZALL], 49, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'dimsteal': ('dimsteal.y4m', [ZALL], 45, lambda ev: [s for _, k, s in ev if k == 'removal' and s == 'incident'] == ['incident'], None, {'ai': False, 'mp': False}),
    'irtake': ('irtake.y4m', [ZALL], 46, lambda ev: [s for _, k, s in ev if k in ('removal', 'night') and s == 'incident'][:1] == ['incident'], None, dict(NIGHT, ai=False)),
    'lightsoff': ('lightsoff.y4m', [ZALL], 45, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, dict(NIGHT, ai=False)),
    'irsteal': ('irsteal.y4m', [ZALL], 45, lambda ev: [s for _, k, s in ev if k in ('removal', 'night') and s == 'incident'] == ['incident'], None, dict(NIGHT, ai=False)),
    'nightempty': ('nightempty.y4m', [ZALL], 40, lambda ev: [s for _, k, s in ev if k == 'night'][:1] == ['incident'], None, dict(NIGHT, ai=False)),
    'irempty': ('irempty.y4m', [ZALL], 40, lambda ev: [s for _, k, s in ev if k == 'night'][:1] == ['incident'], None, dict(NIGHT, ai=False)),
    'lightson': ('lightson.y4m', [ZALL], 45, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False}),
    # (مراجعة المحرك 2026-12-08) الصورة الكاملة التلقائية بالدقة العالية (مثل المحل)، الأشعة → ألوان بلا ظلام بالنص
    'lightson_auto': ('lightson2.y4m', [], 45, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'fine': True}),
    # ضوء أشعة يخفت بالزوايا + 4 مربعات صغيرة، بالليل وبالنهار (إعداد المحل: إنذار الليل مطفي)
    'lightsoff_vig': ('lightsoffv.y4m', Z4, 45, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, dict(NIGHT, ai=False, fine=True)),
    'lightsoff_vig_day': ('lightsoffv.y4m', Z4, 45, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'fine': True}),
    # ظلام 20 ث بعد السكرة بإعداد المحل (وضع الاختبار، إنذار الليل مطفي): لا «عبث»
    'lightsdark': ('lightsdark.y4m', [ZALL], 50, lambda ev: NO_ALARM(ev) and not [1 for _, k, s in ev if k == 'tamper' and s == 'incident'], None, {'ai': False, 'open': '00:00', 'close': '00:01'}),
    # نفس الظلام وقت الدوام: «عبث» (أحد غطّى الكاميرا أو گطع الضوء)
    'lightsdark_open': ('lightsdark.y4m', [ZALL], 50, lambda ev: [1 for _, k, s in ev if k == 'tamper' and s == 'incident'] and NO_ALARM(ev), None, {'ai': False, 'open': '00:00', 'close': '23:59'}),
    'crowdstill': ('crowdstill.y4m', [], 40, NO_EVENT, MOCK_PERSON),
}


async def run_one(p, name):
    vid, zones, secs, check, mock, *rest = SCENARIOS[name]; cfg = dict(rest[0]) if rest else {}; mp = cfg.pop('mp', True)
    args = ['--no-sandbox', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--use-file-for-fake-video-capture=' + os.path.join(OUT, vid)]
    b = await p.chromium.launch(executable_path=CHROME, args=args) if CHROME else await p.chromium.launch(args=args)
    pg = await (await b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)).new_page()
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    if os.environ.get('AW'): await pg.add_init_script('window.FORCE_AW = %d' % int(os.environ['AW']))   # AW=1280: نفس تحليل كاميرات الجدار القليلة
    await pg.goto(HTML); await pg.wait_for_timeout(600)
    import json
    await pg.evaluate("([z, c]) => { S.zones = z; S.cfg.test = true; S.cfg.testSec = 10; Object.assign(S.cfg, c); saveZones(); saveCfg(); }", [zones, cfg])
    # {'mp': False}: مشهد مرسوم لا يرى فيه MediaPipe الحقيقي شيئاً، لكن تحميله من الشبكة وتشغيله بلا كرت شاشة يجمّد المحرك ثوانيَ في القراءة
    # فتتأخر المهل ويفشل السيناريو تحت الضغط (cover, stocksteal). السيناريوهات المصوّرة فعلاً (مثل gum) تبقى على الكاشف الحقيقي
    if mock or not mp:
        await pg.evaluate("window.loadMP = async () => {}; window.loadPose = async () => {};")
    if mock:  # الكاشف الوهمي بدل MediaPipe: يُحقن قبل تشغيل الكاميرا
        await pg.evaluate(mock)
    await pg.click('text=تشغيل الكاميرا')
    if os.environ.get('DBGTEX'):
        for k in range(secs // 2):
            await pg.wait_for_timeout(2000); print(k*2, await pg.evaluate("(() => { const F = DET.frameFromCanvas(frameCv), h = DET.health(F), b = ENG.hb; return [S.camState, b && b.cells.map(v => +v.toFixed(1)).join(' '), h.cells.map(v => +v.toFixed(1)).join(' '), DET.coverFrac(b, h)]; })()"))
    else: await pg.wait_for_timeout(secs * 1000)
    ev = await pg.evaluate("S.events.map(e => [zoneOf(e.zone).name, e.kind, e.status])")
    if name == 'repeatfalse': ev = [x for x in ev] + [['', 'FM', '']] * await pg.evaluate("S.events.filter(e => e.fmem).length")
    if name == 'comeback': ev = [x for x in ev] + [['', 'CB', 'alerted']] * await pg.evaluate("S.events.filter(e => e.alerted).length")
    if os.environ.get('DBGRT'): print('  rt', await pg.evaluate("JSON.stringify((window.__rt||[]).filter((x,i,a)=>x[0]!=='f'||!a[i-1]||a[i-1][2]!==x[2]||a[i-1][3]!==x[3]||a[i-1][4]!==x[4]))"))
    if os.environ.get('DBGEV'): print('  dbg', await pg.evaluate("JSON.stringify(S.events.map(e => [e.kind, e.status, e.resolution, e.resolved_by, e.dbg, e.note, e.box && +(e.box.w * e.box.h).toFixed(5), e.box && [e.box.x, e.box.y, e.box.w, e.box.h].map(v => +v.toFixed(3)), e.t_start]))"))
    if name == 'lingerclip':  # أول ظهور لليد مقابل بداية مقطع الشيل
        ck = await pg.evaluate("(() => { const h = (S.handLog || [])[0], e = S.events.filter(e => e.kind === 'removal').pop(); return { h: h && h.t, c: e && e.clip }; })()")
        print('  clip', ck)
        ev = ['CLIPOK'] if ck['h'] and ck['c'] and ck['c'].get('from') is not None and ck['c']['from'] <= ck['h'] + 0.5 else ev
    await b.close()
    ok = check(ev) and not errs
    print(('PASS' if ok else 'FAIL'), name, ev, errs if errs else '')
    return ok


async def main():
    names = sys.argv[1:] or list(SCENARIOS)
    async with async_playwright() as p:
        res = [await run_one(p, n) for n in names]
    print('%d/%d passed' % (sum(res), len(res)))
    sys.exit(0 if all(res) else 1)

asyncio.run(main())
