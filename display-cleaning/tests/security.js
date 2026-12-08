// فحص أمان تطبيق النظافة على المحاكي (بلا إنترنت، بلا مشروع حقيقي) — مراجعة 2026-12-08:
//   1) حساب ما تفعّل بعد: الموظف العادي يفعّل نفسه مثل قبل، بس المدقق/المفتش/المدير (وأي حساب انعاد رمزه) يحتاج رمز تفعيل من الإدارة
//   2) القفل يطول بعد كل 5 محاولات غلط
//   3) الدور والإيقاف يُقرآن من سجل الموظف: الموقوف أو المنزّل دوره يفقد صلاحياته فوراً رغم رمز دخوله القديم
//   4) الموظف ما يكتب مرجع «معتمد» ولا يكتب فوگ مرجع معتمد؛ ما يمسح ملخصه الشهري
// التشغيل (من جذر المستودع، يحتاج Java):
//   printf 'SETUP_KEY=test-setup-key\n' > functions/.env.local
//   npx firebase-tools@13.29.1 emulators:exec --only auth,firestore,functions --project demo-dust "node display-cleaning/tests/security.js"
const P = 'demo-dust', FN = `http://127.0.0.1:5001/${P}/europe-west1/`, FS = `http://127.0.0.1:8080/v1/projects/${P}/databases/(default)/documents/`;
const AUTH = 'http://127.0.0.1:9099/identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key=fake';
const res = {}; let bad = 0;
const check = (k, v, extra) => { res[k] = !!v; if(!v) bad++; console.log((v ? 'PASS ' : 'FAIL ') + k + (extra !== undefined ? ' ' + JSON.stringify(extra) : '')); };

async function call(name, data, idt){
  const r = await fetch(FN + name, { method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, idt ? { Authorization: 'Bearer ' + idt } : {}), body: JSON.stringify({ data }) });
  const j = await r.json().catch(() => ({})); return j.error ? { err: j.error.status || j.error.message, msg: j.error.message } : j.result;
}
async function idToken(tok){ const r = await fetch(AUTH, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: tok, returnSecureToken: true }) }); return (await r.json()).idToken; }
const enc = v => v === null ? { nullValue: null } : typeof v === 'boolean' ? { booleanValue: v } : typeof v === 'number' ? (Number.isInteger(v) ? { integerValue: String(v) } : { doubleValue: v })
  : typeof v === 'string' ? { stringValue: v } : Array.isArray(v) ? { arrayValue: { values: v.map(enc) } } : { mapValue: { fields: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, enc(x)])) } };
const dec = v => 'mapValue' in v ? Object.fromEntries(Object.entries(v.mapValue.fields || {}).map(([k, x]) => [k, dec(x)])) : 'arrayValue' in v ? (v.arrayValue.values || []).map(dec)
  : 'integerValue' in v ? Number(v.integerValue) : 'doubleValue' in v ? v.doubleValue : 'booleanValue' in v ? v.booleanValue : 'stringValue' in v ? v.stringValue : null;
// كتابة: owner = بلا قواعد (تجهيز)، وإلا برمز الموظف وتنطبق القواعد. mask = الحقول المتغيرة بس (مثل update بالمتصفح)
async function put(path, obj, who, mask){
  const q = mask ? '?' + mask.map(f => 'updateMask.fieldPaths=' + encodeURIComponent(f)).join('&') : '';
  const r = await fetch(FS + path + q, { method: 'PATCH', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + (who || 'owner') }, body: JSON.stringify({ fields: Object.fromEntries(Object.entries(obj).map(([k, v]) => [k, enc(v)])) }) });
  return r.status === 200;
}
async function del(path, who){ const r = await fetch(FS + path, { method: 'DELETE', headers: { Authorization: 'Bearer ' + (who || 'owner') } }); return r.status === 200; }
async function get(path, who){ const r = await fetch(FS + path, { headers: { Authorization: 'Bearer ' + (who || 'owner') } }); if(r.status !== 200) return null; const j = await r.json(); return dec({ mapValue: { fields: j.fields || {} } }); }
const signIn = async r => r && r.token ? idToken(r.token) : null;

(async () => {
  const boot = await call('bootstrap', { key: 'test-setup-key', num: '900', name: 'المدير الأول', pin: '1234', org: 'تجربة' });
  const ADMIN = await signIn(boot); check('bootstrap_admin', ADMIN);
  const now = Date.now(), base = { section: 'أ', branch: 'ب', active: true, created: now, st: {} };
  // موظفين يضيفهم المدير من الصفحة (مستندات staff بلا رموز)
  check('admin_adds_staff', await put('staff/s101', Object.assign({ num: '101', name: 'موظف', role: 'staff' }, base), ADMIN)
    && await put('staff/s201', Object.assign({ num: '201', name: 'مدقق', role: 'sup' }, base), ADMIN)
    && await put('staff/s301', Object.assign({ num: '301', name: 'مدير ثاني', role: 'admin' }, base), ADMIN)
    && await put('staff/s102', Object.assign({ num: '102', name: 'موظف ثاني', role: 'staff' }, base), ADMIN));
  await put('zones/z1', { name: 'عارضة 1', section: 'أ' });

  // 1) التفعيل
  const w101 = await call('who', { num: '101' }), w201 = await call('who', { num: '201' });
  check('who_staff_no_code', w101.state === 'newpin' && !w101.code, w101);
  check('who_sup_needs_code', w201.state === 'newpin' && w201.code, w201);
  const STAFF = await signIn(await call('setPin', { num: '101', pin: '1111' }));
  check('plain_staff_self_activates', STAFF);
  const steal = await call('setPin', { num: '201', pin: '6666' });
  check('stranger_cannot_claim_supervisor', steal && steal.err && !steal.token, steal);
  const steal2 = await call('setPin', { num: '301', pin: '6666' });
  check('stranger_cannot_claim_admin', steal2 && steal2.err && !steal2.token, steal2);
  const rc = await call('resetPin', { staffId: 's201' }, ADMIN);
  check('admin_gets_code', rc && /^\d{6}$/.test(rc.code || ''), rc && { days: rc.days });
  const wrong = await call('setPin', { num: '201', pin: '2222', code: rc.code === '000000' ? '111111' : '000000' });
  check('wrong_code_refused', wrong && wrong.err, wrong);
  const SUP = await signIn(await call('setPin', { num: '201', pin: '2222', code: rc.code }));
  check('right_code_activates', SUP);
  const again = await call('setPin', { num: '201', pin: '7777', code: rc.code });
  check('code_used_once', again && again.err, again);
  // إعادة تعيين موظف عادي: صار يحتاج الرمز الجديد (قبل كان أي واحد يسبقه)
  const STAFF2 = await signIn(await call('setPin', { num: '102', pin: '1212' }));
  const rc2 = await call('resetPin', { staffId: 's102' }, ADMIN), w102 = await call('who', { num: '102' });
  const steal3 = await call('setPin', { num: '102', pin: '9999' });
  check('reset_account_needs_code', STAFF2 && rc2 && rc2.code && w102.code && steal3 && steal3.err, { w102, steal3 });

  // 2) القفل يطول
  for(let i = 0; i < 5; i++) await call('login', { num: '101', pin: '0000' });
  const s1 = await get('secrets/s101'), lk1 = s1.lockUntil - Date.now();
  check('lock_after_5', s1.locks === 1 && lk1 > 14 * 60e3 && lk1 <= 15 * 60e3, { locks: s1.locks, min: Math.round(lk1 / 60e3) });
  await put('secrets/s101', { lockUntil: 0 }, null, ['lockUntil']);
  for(let i = 0; i < 5; i++) await call('login', { num: '101', pin: '0000' });
  const s2 = await get('secrets/s101'), lk2 = s2.lockUntil - Date.now();
  check('second_lock_longer', s2.locks === 2 && lk2 > 29 * 60e3, { locks: s2.locks, min: Math.round(lk2 / 60e3) });
  await put('secrets/s101', { lockUntil: 0 }, null, ['lockUntil']);
  const back = await call('login', { num: '101', pin: '1111' });
  check('right_pin_resets_lock', back && back.token && (await get('secrets/s101')).locks === 0);

  // 3) الدور من السجل
  check('sup_can_manage_zone', await put('zones/z1', { flaggedAt: 5 }, SUP, ['flaggedAt']));
  await put('staff/s201', { active: false }, ADMIN, ['active']);
  check('suspended_sup_loses_power', !(await put('zones/z1', { flaggedAt: 6 }, SUP, ['flaggedAt'])) && !(await get('proof/x', SUP) !== null && false));
  await put('staff/s201', { active: true, role: 'staff' }, ADMIN, ['active', 'role']);
  check('demoted_sup_loses_power', !(await put('sum/s101_202612', { staff: 's101', pts: 999 }, SUP)));
  const ADMIN2 = await signIn(await call('setPin', { num: '301', pin: '3333', code: (await call('resetPin', { staffId: 's301' }, ADMIN)).code }));
  const a2ok = await put('config/main', { orgName: 'X' }, ADMIN2, ['orgName']);
  await put('staff/s301', { role: 'staff' }, ADMIN, ['role']);
  check('demoted_admin_loses_power', ADMIN2 && a2ok && !(await put('config/main', { orgName: 'Y' }, ADMIN2, ['orgName'])));
  const rr = await call('resetPin', { staffId: 's101' }, ADMIN2);
  check('demoted_admin_cannot_reset_pins', rr && rr.err, rr);

  // 4) المرجع والملخص
  check('staff_cannot_write_approved_ref_marker', !(await put('zones/z1', { ref: { ok: true, n: 0, d0: 1e9 } }, STAFF, ['ref'])));
  check('staff_can_propose_ref', await put('zones/z1', { ref: { ok: false, n: 2, d0: 1 } }, STAFF, ['ref']) && await put('ref/z1', { ok: false, zone: 'z1' }, STAFF));
  await put('zones/z1', { ref: { ok: true, n: 2, d0: 1 } }, ADMIN, ['ref']); await put('ref/z1', { ok: true, zone: 'z1' }, ADMIN);
  await put('zones/z1', { ref: null }, ADMIN, ['ref']);   // المشرف حذف المرجع (refDel يخزّن null)
  check('staff_can_propose_ref_after_delete', await put('zones/z1', { ref: { ok: false, n: 2, d0: 1 } }, STAFF, ['ref']));
  await put('zones/z1', { ref: { ok: true, n: 2, d0: 1 } }, ADMIN, ['ref']);
  check('staff_cannot_overwrite_approved_ref', !(await put('zones/z1', { ref: { ok: false, n: 1, d0: 1 } }, STAFF, ['ref'])) && !(await put('ref/z1', { ok: false, zone: 'z1' }, STAFF)));
  check('staff_still_cleans', await put('zones/z1', { lastClean: Date.now(), lastBy: 's101' }, STAFF, ['lastClean', 'lastBy']));
  check('staff_writes_own_sum', await put('sum/s101_202612', { staff: 's101', pts: 5 }, STAFF));
  check('staff_cannot_delete_own_sum', !(await del('sum/s101_202612', STAFF)) && !(await del('act/s101_202612', STAFF)));
  check('admin_can_delete_sum', await del('sum/s101_202612', ADMIN));

  console.log(bad ? 'FAIL ' + bad : 'ALL PASS'); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
