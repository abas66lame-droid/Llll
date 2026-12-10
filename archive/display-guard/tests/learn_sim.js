// اختبار التعلّم الذاتي بكود الصفحة الحقيقي داخل «تبويبات» معزولة تشترك بنفس التخزين (بلا متصفح): node tests/learn_sim.js
//  1) تبويبات الكاميرات على نفس العنوان: تعلّم تبويب لا يمسحه تبويب آخر، و«كثرة الخطأ» لكاميرا لا تنتقل لغيرها، والنموذج مشترك.
//  2) بوابة إعادة التدريب اليومية: لا تقبل «تعلّم الضجيج»، ولا تخسر سرقات مؤكدة، وتتعلّم فعلاً حين يكون النموذج المشحون سيئاً.
const fs = require('fs'), vm = require('vm'), path = require('path');
const SRC = fs.readFileSync(path.join(__dirname, '..', 'src', 'page.html'), 'utf8').split('\n');
const find = re => { const i = SRC.findIndex(l => re.test(l)); if(i < 0) throw new Error('anchor not found: ' + re); return i; };
const block = (a, b) => { const i = find(a); let j = i; while(!b.test(SRC[j])) j++; return SRC.slice(i, j + 1).join('\n'); };
const CODE = block(/^const SCALE = /, /^\};/) + '\n;globalThis.SCALE = SCALE;\n' + block(/^function modelFeats/, /^\}/) + '\n' + block(/^function modelP/, /^\}/) + '\n' + block(/^const FLEET = /, /^\};/) + '\n' + block(/^const LEARN = \{/, /^\};/)
  + '\n;globalThis.LEARN = LEARN;';
function makeTab(store, opt){
  const T = { toasts: [] };
  const ctx = { console, Math, JSON, Date, Number, Array, Object, String, Set, Boolean, isFinite, parseFloat, encodeURIComponent,
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, now: () => 1.8e9, toast: m => T.toasts.push(m), zoneOf: id => ({ name: id }), putEvent: () => {}, render: () => {},
    CAM_ID: opt.cam || '', S: { events: [], cfg: { site: 's' }, zones: [{ id: 'all', auto: true }] }, ACC: { on: () => !!opt.admin, role: () => 'admin' }, confirm: () => true, fetch: async () => ({ ok: false, json: async () => ({}) }) };
  ctx.window = ctx; ctx.globalThis = ctx; vm.createContext(ctx);
  vm.runInContext('const LS = { get(k, d){ try{ const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); }catch(e){ return d; } }, set(k, v){ try{ localStorage.setItem(k, JSON.stringify(v)); }catch(e){} } };', ctx);
  ctx.HARIS_MODEL = JSON.parse(JSON.stringify(opt.model)); vm.runInContext(CODE, ctx); ctx.LEARN.init();
  T.LEARN = ctx.LEARN; T.S = ctx.S; T.M = () => ctx.HARIS_MODEL; T.SCALE = ctx.SCALE; T.p = (e, d) => vm.runInContext('modelP', ctx)(e, d); return T;
}
let fails = 0; const t = (name, cond, info) => { console.log((cond ? 'PASS ' : 'FAIL ') + name + (info ? '  ' + info : '')); if(!cond) fails++; };

// ---------- 1) تبويبان على نفس العنوان ----------
const M0 = { th: 0.5, mu: [0, 0, 0, 0, 0, 0, 0, -4, 0], sd: [1, 1, 1, 1, 1, 1, 1, 1, 1], w: [-1.0, 0, 0.5, 0.3, 0.2, 0.5, -0.5, 0.2, -0.3], b: 0.4 };
const ev = id => ({ id, zone: 'all', kind: 'removal', status: 'incident', t_start: 1.8e9, box: { x: .3, y: .3, w: .08, h: .08 }, note: '', dbg: { pol: -0.5, self: 0.3, hand: false, type: 'rem' } });
{ const store = {}, A = makeTab(store, { cam: 'A', model: M0 }), B = makeTab(store, { cam: 'B', model: M0 });
  for(let i = 0; i < 3; i++){ const e = ev('a' + i); e.truth = 'false'; A.S.events.push(e); A.LEARN.label(e, 'false'); }
  const bA = A.M().b;
  B.LEARN.refit(false);                                   // مؤقّت التدريب اليومي بتبويب آخر: كان يكتب نسخته القديمة فوق ما تعلّمه A
  const A2 = makeTab(store, { cam: 'A', model: M0 }), B2 = makeTab(store, { cam: 'B', model: M0 });   // إعادة فتح التبويبات (الحارس / إعادة تشغيل الحاسبة)
  t('labels of tab A survive another tab saving', A2.LEARN.st.n === 3 && Math.abs(A2.M().b - bA) < 1e-9 && bA < 0.4, 'n=' + A2.LEARN.st.n + ' b=' + A2.M().b.toFixed(3));
  t('"too many false alarms" stays with its own camera', A2.LEARN.cautious('all') === true && B2.LEARN.cautious('all') === false);
  t('the learned model is shared with the other tabs', Math.abs(B2.M().b - bA) < 1e-9 && Math.abs(B.M().b - bA) < 1e-9);
  const e = ev('b0'); e.truth = 'removal'; B.S.events.push(e); B.LEARN.label(e, 'removal');   // B يتعلّم فوق نموذج A، لا فوق نسخته القديمة
  t('a later label in tab B builds on tab A (n = 4)', B.LEARN.st.n === 4 && JSON.parse(store.haris_learn).zones['A:all'].fp.length === 3);
  // زر التصفير (للمالك) يرجّع النموذج الأصلي في كل التبويبات، ولا يعيده أول تعليم لاحق في تبويب آخر
  const AD = makeTab(store, { cam: 'A', model: M0, admin: true }); AD.LEARN.reset(); B.LEARN.sync();
  const e2 = ev('b1'); e2.truth = 'removal'; B.S.events.push(e2); B.LEARN.label(e2, 'removal');
  t('reset restores the shipped model in every tab', Math.abs(AD.M().b - 0.4) < 1e-9 && B.LEARN.st.n === 1 && Math.abs(B.M().b - 0.4) < 0.1, 'b after reset + 1 label = ' + B.M().b.toFixed(3) + ' (learned was ' + bA.toFixed(3) + ')');
}

// ---------- 2) بوابة إعادة التدريب ----------
let seed = 7; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
const gauss = () => { let u = 0; while(!u) u = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rnd()); }, clip = (v, a, b) => Math.max(a, Math.min(b, v));
const rawFeat = () => { const hand = rnd() < 0.3 ? 1 : 0; return [+clip(-0.25 + 0.3 * gauss(), -1, 1).toFixed(2), +(0.6 * rnd()).toFixed(2), hand, rnd() < 0.8 ? 1 : 0, rnd() < 0.4 ? 1 : 0,
  hand ? +(0.05 + 0.15 * gauss()).toFixed(2) : 0, hand ? +(0.1 * gauss()).toFixed(2) : 0, clip(-5 + 0.9 * gauss(), -8.5, -1.5), rnd() < 0.1 ? 1 : 0]; };
const score = (M, f) => 1 / (1 + Math.exp(-(M.b + f.reduce((s, v, i) => s + M.w[i] * (v - M.mu[i]) / M.sd[i], 0))));
const toEvent = (id, f, y) => { const area = Math.exp(f[7]) - 1e-6, el = f[8], h = el ? Math.sqrt(area / 4) : Math.sqrt(area), w = el ? 4 * h : h;   // حدث تعيد modelFeats منه نفس الخصائص
  return { id, zone: 'all', kind: 'removal', status: 'resolved', t_start: 1.8e9 - 1000, box: { x: 0.2, y: 0.2, w, h }, note: f[4] ? 'رُصد شخص عند العارضة قبل الشيل.' : '', truth: y ? 'removal' : 'false',
    dbg: { pol: f[0], self: f[1], hand: !!f[2], type: f[3] ? 'rem' : 'chg', ...(f[2] ? { carry: { v: null, take: f[5], put: f[6] } } : {}) } }; };
const F = []; for(let i = 0; i < 20000; i++) F.push(rawFeat());
const mu = F[0].map((_, j) => F.reduce((a, f) => a + f[j], 0) / F.length), sd = F[0].map((_, j) => Math.sqrt(F.reduce((a, f) => a + (f[j] - mu[j]) ** 2, 0) / F.length) || 1);
const TRUE = { th: 0.5, mu, sd, w: [-0.8, -0.3, 0.6, 0.4, 0.3, 0.5, -0.4, 0.3, -0.3], b: 0.1 };
const TEST = F.slice(0, 8000).map(f => ({ f, y: rnd() < score(TRUE, f) ? 1 : 0 }));
const evalM = M => { let ok = 0, pos = 0, hit = 0; for(const d of TEST){ const p = score(M, d.f); ok += ((p >= 0.5) === !!d.y); if(d.y){ pos++; if(p >= M.th) hit++; } } return { acc: ok / TEST.length, recall: hit / pos }; };
function world(ship, n, T){ const E0 = evalM(ship); let took = 0, dAcc = 0, worstRec = 0;
  for(let k = 0; k < T; k++){ const tab = makeTab({}, { cam: 'c', model: ship });
    for(let i = 0; i < n; i++){ const f = rawFeat(); tab.S.events.push(toEvent('e' + i, f, rnd() < score(TRUE, f) ? 1 : 0)); }
    const r = tab.LEARN.refit(true); if(r && r.took){ took++; const E = evalM(tab.M()); dAcc += E.acc - E0.acc; worstRec = Math.min(worstRec, E.recall - E0.recall); } }
  return { accept: took / T, gain: took ? dAcc / took : 0, worstRec }; }
// تبويب كاميرا بلا تعليم يدقّ مؤقّته أولاً: لا يحرق تدريب اليوم، والتبويب الآخر (120 تعليماً) يتدرّب، وأي تبويب يرى تعليم كل الكاميرات
{ const store = {}, BAD = Object.assign({}, TRUE, { w: TRUE.w.map((v, i) => i < 3 ? -v : v) }), A = makeTab(store, { cam: 'A', model: BAD }), B = makeTab(store, { cam: 'B', model: BAD });
  const r0 = B.LEARN.refit(false);
  for(let i = 0; i < 120; i++){ const f = rawFeat(), e = toEvent('e' + i, f, rnd() < score(TRUE, f) ? 1 : 0); A.S.events.push(e); A.LEARN.label(e, e.truth); }
  const rB = B.LEARN.refit(false), rA = A.LEARN.refit(false);
  t('a tab without labels does not burn the daily refit, and it sees the other camera\'s labels', r0 && r0.skipped && rB && !rB.skipped && rB.n >= 120 && rA === null, 'empty tab first: ' + JSON.stringify(r0) + ' -> then n=' + (rB && rB.n) + ' took=' + (rB && rB.took));
}
const NUL = world(TRUE, 60, 120);                                                   // النموذج المشحون هو الصحيح: أي تدريب مقبول = تعلّم ضجيج
t('noise is rarely accepted (model already right, 60 labels)', NUL.accept <= 0.25, 'accepted ' + Math.round(NUL.accept * 100) + '% (old gate: 83%)');
const ZERO = world(Object.assign({}, TRUE, { w: TRUE.w.map(() => 0), b: 0 }), 60, 80); // نموذج ينبّه على كل شيء: البوابة القديمة قبلت 100% وخسرت ثلث السرقات
t('a refit never throws away confirmed thefts', ZERO.worstRec > -0.05, 'accepted ' + Math.round(ZERO.accept * 100) + '%, worst recall change ' + (100 * ZERO.worstRec).toFixed(1) + ' pts (old gate: -34)');
const FLIP = world(Object.assign({}, TRUE, { w: TRUE.w.map((v, i) => i < 3 ? -v : v) }), 120, 80); // نموذج مشحون سيئ فعلاً: يجب أن يتعلّم
t('a really bad shipped model does learn (120 labels)', FLIP.accept >= 0.6 && FLIP.gain > 0.05, 'accepted ' + Math.round(FLIP.accept * 100) + '%, true accuracy +' + (100 * FLIP.gain).toFixed(1) + ' pts');

// ---------- 3) حجم التغيّر نسبةً لعارضته (كاميرا بعيدة: القطعة 0.2% من الصورة بدل 0.8%) ----------
// نموذج المحل الفعلي (v6، 117 حالة): وزن الحجم هو الأكبر (+1.89)، فكل شيل في كاميرا بعيدة كان يُخفَّض «غير مؤكد»
{ const SHOP = { mu: [-0.14043, 0.33658, 0.5812, 0.79487, 0.55556, -0.01761, -0.01658, -4.82853, 0.2906, 0.4823], sd: [0.14226, 0.3117, 0.49336, 0.4038, 0.4969, 0.19493, 0.07992, 1.87045, 0.45404, 0.23241],
    w: [-0.4568, -0.74127, -0.20482, 0.1459, 0.8777, -0.18134, 0.4801, 1.89026, 0.01113, -0.28571], b: -0.24407, th: 0.15 };
  const far = (w, h) => ({ id: 'x', zone: 'z', kind: 'removal', status: 'pending', t_start: 1.8e9, box: { x: .5, y: .45, w, h }, note: '' });
  const dbg = sc => Object.assign({ pol: -0.05, self: 0.56, hand: false, type: 'rem', emb: 0.51 }, sc ? { sc } : {});   // أرقام الكيس البرتقالي المسروق (مقطع T08): 1498 بكسل من 704×576
  const bag = far(0.052, 0.071), store = {}, A = makeTab(store, { cam: 'far', model: SHOP });
  const p0 = A.p(bag, dbg(0));
  t('before: the shop model mutes a clear take on a far camera', p0 < SHOP.th, 'p=' + p0.toFixed(2));
  t('no history = no shift (a new camera behaves exactly as before)', A.SCALE.shift('z') === 0);
  for(let i = 0; i < 5; i++) A.SCALE.add('z', { w: 0.03, h: 0.062 });
  t('a few samples only move the scale part of the way', A.SCALE.shift('z') > -1.0 && A.SCALE.shift('z') <= 0, 'shift=' + A.SCALE.shift('z'));
  for(let i = 0; i < 9; i++) A.SCALE.add('z', { w: 0.03, h: 0.062 });   // وسيط هذه العارضة ≈ -6.3 (كما قيس على الكاميرا البعيدة)
  const sh = A.SCALE.shift('z'), p1 = A.p(bag, dbg(sh));
  t('with its own history the same take is no longer muted', sh < -1.2 && p1 >= SHOP.th, 'shift=' + sh + ' p=' + p1.toFixed(2));
  const dust = far(0.012, 0.02), pd = A.p(dust, Object.assign(dbg(sh), { self: 0, emb: 0.76 }));   // تغيّر 97 بكسل (ضجيج) يبقى مكتوماً حتى بعد الإزاحة
  t('tiny noise on the same far stand stays muted', pd < SHOP.th, 'p=' + pd.toFixed(2));
  t('an event keeps the shift it was judged with', Math.abs(A.p(bag, dbg(sh)) - p1) < 1e-12 && Math.abs(A.p(bag, dbg(0)) - p0) < 1e-12);
  const B = makeTab(store, { cam: 'near', model: SHOP }); for(let i = 0; i < 20; i++) B.SCALE.add('z', { w: 0.2, h: 0.2 });
  t('a close camera is never shifted (alarms are not reduced)', B.SCALE.shift('z') === 0);
  t('the scale is kept per camera and per stand', makeTab(store, { cam: 'far', model: SHOP }).SCALE.shift('z') === sh && A.SCALE.shift('other') === 0 && JSON.parse(store.haris_scale_near).z.length === 20);
  for(let i = 0; i < 60; i++) A.SCALE.add('z', { w: 0.001, h: 0.001 });
  t('the shift is bounded and the history is capped', A.SCALE.shift('z') === A.SCALE.LO && JSON.parse(store.haris_scale_far).z.length === A.SCALE.MAX);
}
console.log(fails ? fails + ' FAILED' : 'ALL PASS'); process.exit(fails ? 1 : 0);
