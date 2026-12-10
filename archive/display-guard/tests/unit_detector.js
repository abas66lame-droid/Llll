// اختبارات وحدة سريعة لمحرك الكشف بدون متصفح: node tests/unit_detector.js
const D = require('../src/detector.js');
let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
const W = 960, H = 540, zone = { x: 300 / W, y: 180 / H, w: 320 / W, h: 180 / H };
function scene(fn, noise, bright){ const N = W * H, raw = new Float32Array(N), ca = new Float32Array(N), cb = new Float32Array(N);
  for(let y = 0; y < H; y++) for(let x = 0; x < W; x++){ let [R, G, B] = fn(x, y); const n = (rnd() - .5) * 2 * noise; R = R * bright + n; G = G * bright + n; B = B * bright + n;
    const i = y * W + x; raw[i] = .299 * R + .587 * G + .114 * B; ca[i] = R - G; cb[i] = (R + G) / 2 - B; }
  return D.build(raw, ca, cb, W, H); }
const wood = gum => (x, y) => { let R = 150 + 18 * Math.sin(x / 9 + Math.sin(y / 40) * 2) + 8 * Math.sin(y / 3.1);
  if(gum && x >= 430 && x < 476 && y >= 260 && y < 278){ const e = x - 430 < 2 || 476 - x <= 2 || y - 260 < 2 || 278 - y <= 2; return e ? [60, 60, 60] : [225, 230, 235]; } return [R, R * .72, R * .5]; };
const light = gum => (x, y) => (gum && x >= 440 && x < 470 && y >= 270 && y < 282) ? ((x < 442 || x > 467 || y < 272 || y > 279) ? [170, 168, 160] : [238, 236, 230]) : [205, 200, 192];
let fails = 0; const t = (name, cond) => { console.log((cond ? 'PASS ' : 'FAIL ') + name); if(!cond) fails++; };
for(const fine of [false, true]) for(const [nm, f, nz] of [['wood', wood, 5], ['white-on-light', light, 7]]){
  const a = scene(f(true), nz, 1); let fp = 0;
  for(let k = 0; k < 8; k++){ const b = scene(f(true), nz, .96 + .08 * rnd()); fp += D.compareZone(a, b, zone, [0, 0], { fine }).regions.length; }
  const r = D.compareZone(a, scene(f(false), nz, 1), zone, [0, 0], { fine });
  t(`${nm} ${fine ? 'fine' : 'normal'}: no false regions under noise/exposure`, fp === 0);
  t(`${nm} ${fine ? 'fine' : 'normal'}: small item removal detected`, r.regions.some(g => g.type === 'rem'));
}
// إعادة ضبط العارضة تحدّث الصورة التكاملية أيضاً: بعدها لا فرق بين المرجع والصورة الحالية (كانت تبقى فروق وهمية تتراكم طول اليوم)
{
  const FULL = { x: 0, y: 0, w: 1, h: 1 }, big = on => (x, y) => (on && x >= 400 && x < 620 && y >= 300 && y < 460) ? [60 + 40 * Math.sin(x / 5), 90, 160] : wood(false)(x, y);
  const A = scene(big(true), 4, 1), B = scene(big(false), 4, 1), base = D.clone(A), before = D.motion(base, B, FULL)[0];
  D.rebase(base, B, { x: 0.01, y: 0.01, w: 0.98, h: 0.98 });
  const after = D.motion(base, B, FULL)[0];
  t(`rebase refreshes the integral image (global difference ${before.toFixed(3)} -> ${after.toFixed(3)})`, before > 0.03 && after < 0.005);
}
// حركة الكاميرا: تقدير التحويل الأفيني (إزاحة + دوران + تقريب) على مشهد بنمط متكرر (مثل الكيبورد) وقطعة مشالة
{
  const tex = (x, y) => { const k = (Math.floor(x / 14) + Math.floor(y / 14)) % 2 ? 40 : 0; const v = 120 + 50 * Math.sin(x / 23 + Math.sin(y / 37) * 3) + 30 * Math.sin(y / 17 - x / 51) + (y > 380 ? k : 0); return [v, v * .9, v * .8]; };
  const th = 1.5 * Math.PI / 180, sc = 1.01, A = { a: sc * Math.cos(th), b: sc * Math.sin(th), c: -sc * Math.sin(th), d: sc * Math.cos(th) }; A.e = 14 - (A.a - 1) * 480 - A.c * 270; A.f = 9 - A.b * 480 - (A.d - 1) * 270;
  const det = A.a * A.d - A.b * A.c, inv = (u, v) => { u -= A.e; v -= A.f; return [(A.d * u - A.c * v) / det, (-A.b * u + A.a * v) / det]; };
  const ref = scene(tex, 4, 1), cur = scene((u, v) => { const [x, y] = inv(u, v); return (x >= 430 && x < 520 && y >= 250 && y < 300) ? [200, 60, 60] : tex(x, y); }, 4, 1);
  const t0 = Date.now(), T = D.estimateAffine(ref, cur, D.estimateShift(ref, cur)), ms = Date.now() - t0;
  const err = T ? Math.max(...[[100, 100], [860, 100], [100, 440], [860, 440], [480, 270]].map(([x, y]) => Math.hypot(T.a * x + T.c * y + T.e - (A.a * x + A.c * y + A.e), T.b * x + T.d * y + T.f - (A.b * x + A.d * y + A.f)))) : 1e9;
  t(`camera affine: recovered within 1.5px (max err ${err.toFixed(2)}px, ${ms}ms)`, err < 1.5);
}
// العارضة المحفوظة في لقطة جديدة (الموبايل أبعد ومزاح): المناطق تُنقل لمكانها الجديد
{
  const RW = 96, RH = 170, pat = (x, y) => 120 + 60 * Math.sin(x / 5) * Math.cos(y / 7) + (y > 40 && y < 60 ? 50 : 0) + (x > 20 && x < 35 ? -40 : 0);
  const R = new Float32Array(RW * RH); for(let y = 0; y < RH; y++) for(let x = 0; x < RW; x++) R[y * RW + x] = pat(x, y);
  const s = 0.85, tx = 9, ty = 14, C = new Float32Array(RW * RH);
  for(let y = 0; y < RH; y++) for(let x = 0; x < RW; x++) C[y * RW + x] = pat((x - tx) / s, (y - ty) / s);
  const T = D.alignThumb(R, RW, RH, C, RW, RH), z = D.mapZone({ x: 0.2, y: 0.3, w: 0.5, h: 0.1 }, T, RW, RH, RW, RH);
  const want = { x: (0.2 * RW * s + tx) / RW, y: (0.3 * RH * s + ty) / RH };
  t(`stand re-located after phone moved (scale ${T.s.toFixed(2)}, score ${T.score.toFixed(2)})`, Math.abs(z.x - want.x) < 0.02 && Math.abs(z.y - want.y) < 0.02 && Math.abs(T.s - s) < 0.04);
}
// نموذج الإخفاء: ميزات JS مطابقة لـ Python (feats.py) واحتمال الأشجار مطابق لـ sklearn (عينات من MNNIT)
{
  const C = require('./fixtures/conceal_parity.json'), M = require('../src/models/conceal_model.json'); let fd = 0, pd = 0;
  for(const c of C){ const f = D.poseWindowFeats(c.k.map(D.poseNorm).filter(Boolean)); f.forEach((v, i) => { fd = Math.max(fd, Math.abs(v - c.f[i])); }); pd = Math.max(pd, Math.abs(D.treeProb(M, f) - c.p)); }
  t(`conceal model: JS features = Python (max diff ${fd.toExponential(1)}), probability = sklearn (diff ${pd.toExponential(1)})`, fd < 1e-9 && pd < 1e-9);
}
// فلتر السقف بالرؤية: إسقاط PCA + الأشجار في JS = sklearn (عينات من RetailAction test، البصمة محسوبة بـ MobileNet نفسه)
{
  const C = require('./fixtures/ra_vision_parity.json'), M = require('../src/models/ra_vision.json'); let pd = 0;
  for(const c of C) pd = Math.max(pd, Math.abs(D.visProb(M, c.x.slice(0, 16), c.b, c.a) - c.p));
  t(`ceiling vision filter: probability = sklearn (max diff ${pd.toExponential(1)}, PCA stored at 4 decimals)`, pd < 0.01);
}
// «اليد تحمل قطعة»: الانحدار اللوجستي في JS = sklearn (البصمة مقرّبة لـ3 منازل كما في الصفحة)
{
  const C = require('./fixtures/hand_hold_parity.json'), M = require('../src/models/hand_hold.json'); let pd = 0;
  for(const c of C){ let z = M.b; c.e.forEach((v, i) => { z += M.w[i] * v; }); pd = Math.max(pd, Math.abs(1 / (1 + Math.exp(-z)) - c.p)); }
  t(`hand-holding model: probability = sklearn (max diff ${pd.toExponential(1)})`, pd < 0.02);
}
{
  const C = require('./fixtures/hand_hide_parity.json'), M = require('../src/models/hand_hide.json'); let pd = 0;
  for(const c of C){ let z = M.b; c.e.forEach((v, i) => { z += M.w[i] * v; }); pd = Math.max(pd, Math.abs(1 / (1 + Math.exp(-z)) - c.p)); }
  t(`hand-hiding model: probability = sklearn (max diff ${pd.toExponential(1)})`, pd < 0.02);
}
// (مراجعة المحرك 2026-12-08) عارضة لاصگة بحافة الصورة + الكاميرا تنزاح 6 بكسل صوب الحافة بنفس لحظة الشيل: كل الإزاحات «تطلع برّا»
// فكانت المقارنة ترجع «ماكو تغيّر» والمحرك يعتمد الصورة مرجعاً = السرقة تضيع. هسه الخانات اللي تطلع برّا بس تنترك
{
  let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const W = 640, H = 360, tex = (x, y) => { const v = 120 + 50 * Math.sin(x / 23 + Math.sin(y / 37) * 3) + 30 * Math.sin(y / 17 - x / 51); return [v, v * .9, v * .8]; };
  const scene = (fn, dx) => { const N = W * H, raw = new Float32Array(N), ca = new Float32Array(N), cb = new Float32Array(N);
    for(let y = 0; y < H; y++) for(let x = 0; x < W; x++){ let [R, G, B] = fn(x - dx, y); const n = (rnd() - .5) * 8; R += n; G += n; B += n; const i = y * W + x; raw[i] = .299 * R + .587 * G + .114 * B; ca[i] = R - G; cb[i] = (R + G) / 2 - B; }
    return D.build(raw, ca, cb, W, H); };
  const item = (x, y) => (x >= 40 && x < 95 && y >= 130 && y < 185) ? ((Math.floor(x / 6) + Math.floor(y / 6)) % 2 ? [230, 60, 60] : [40, 20, 20]) : tex(x, y);
  const A = scene(item, 0), zone = { x: 0, y: 0.2, w: 0.25, h: 0.5 };
  for(const dx of [-6, -8]){ const B = scene(tex, dx), r = D.compareZone(A, B, zone, D.estimateShift(A, B), { fine: false });
    t(`stand at the picture edge, camera nudged ${dx}px while an item is taken: removal still seen (changed ${r.changed.toFixed(2)})`, r.regions.some(g => g.type === 'rem')); }
  const B0 = scene(item, -6), r0 = D.compareZone(A, B0, zone, D.estimateShift(A, B0), { fine: false });
  t('same nudge with nothing taken: no change', !r0.regions.length);
}
process.exit(fails ? 1 : 0);
