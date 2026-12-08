"""فحص صيانة الجسر للتشغيل 24/7 (مراجعة 2026-12-08)، بلا متصفح وبلا شبكة:
- «نسخة مرصاد» تنمسح أيامها القديمة (أو إذا القرص امتلى) والسرقات المؤكدة تنحفظ بمجلد «مؤكدة».
- cameras.json و store.json: كتابة آمنة مع نسخة احتياطية، والملف التالف ما يوگف البرنامج.
- حفظ store الفاشل يرجع يحاول بدل ما يضيع.
- الذكاء المحلي: بعد ما يجهز يبقى يراقب، وإذا Ollama طفى يرجّعه؛ و«أعد المحاولة» تشغّله إذا وقف.
- مواقع غريبة يفتحها المتصفح ما تگدر تسكّت إنذار الجدار ولا تاخذ تعليمات العدّاد، ورقم غريب أو طول سالب ما يعلّگ البرنامج."""
import sys, os, json, time, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bridge'))
import mirsad_bridge as B

def archive():
    h = tempfile.mkdtemp(); B.HERE = h; root = os.path.join(h, 'نسخة مرصاد')
    now = time.time(); day = lambda n: time.strftime('%Y-%m-%d', time.localtime(now - n * 86400))
    old, mid, new = day(100), day(30), day(5)
    for d in (old, mid, new, 'vid'): os.makedirs(os.path.join(root, d))
    # ساعة الحاسبة راحت لسنة جاية (بطارية اللوحة): ثلاث أيام بس مسجّلة = ولا يوم ينمسح، حتى لو القرص ممتلي
    real = B.shutil.disk_usage; B.shutil.disk_usage = lambda p: type('u', (), {'free': 1e9})()
    try: g = B.archive_prune(now + 400 * 86400); assert g == [], g
    finally: B.shutil.disk_usage = real
    for n in range(14): os.makedirs(os.path.join(root, day(n)), exist_ok=True)   # أيام عادية بعدها (المحل يشتغل كل يوم)
    def case(d, cid, truth):
        json.dump({'id': cid, 'truth': truth, 'cam': 'c1'}, open(os.path.join(root, d, 'case_%s.json' % cid), 'w'))
        open(os.path.join(root, d, 'clip_%s.mp4' % cid), 'wb').write(b'x')
    case(old, 'a1', 'removal'); case(old, 'a12', None); case(old, 'a2', 'false'); case(new, 'b', None); case(mid, 'm', None)
    real = B.shutil.disk_usage
    try:
        B.shutil.disk_usage = lambda p: type('u', (), {'free': 50e9})()
        B.CASEF[os.path.join(root, old, 'case_a12.json')] = {}
        B.GONE['d'] = None
        g = B.archive_prune(now); assert g == [old], g
        assert set(B.gone_ids()) == {'a1', 'a12', 'a2'} and B.gone_ids()['a12'] == [old, 'c1'], B.gone_ids()
        assert os.path.exists(os.path.join(root, 'gone.json'))
        # الكاميرا تعيد إرسال حالة مفتوحة انمسحت: الجسر يقول «انمسحت» وما يكتبها بمجلد اليوم
        import urllib.request
        srv = B.Srv(('127.0.0.1', 0), B.H); port = srv.server_address[1]; threading.Thread(target=srv.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        r = json.loads(op.open(urllib.request.Request('http://127.0.0.1:%d/backup?name=case_a12.json' % port, data=b'{"id":"a12","cam":"c1"}', method='POST'), timeout=5).read())
        assert r == {'ok': True, 'gone': True}, r
        assert not os.path.exists(os.path.join(root, time.strftime('%Y-%m-%d'), 'case_a12.json'))
        B.IDX['ready'] = True
        hv = json.loads(op.open('http://127.0.0.1:%d/cases/have?cam=c1' % port, timeout=5).read())['have']
        assert hv.get('a12') == '*' and hv.get('a1') == '*', hv
        srv.shutdown()
        assert not os.path.exists(os.path.join(root, old))
        k = os.path.join(root, 'مؤكدة', old)
        assert sorted(os.listdir(k)) == ['case_a1.json', 'clip_a1.mp4'], os.listdir(k)   # a12 (بلا حكم) ما ينسحب وياها
        assert all(os.path.exists(os.path.join(root, x)) for x in (new, mid, 'vid', day(13)))
        assert not B.CASEF
        B.shutil.disk_usage = lambda p: type('u', (), {'free': 1e9})()   # القرص امتلى: كل شي أقدم من 14 يوم يروح
        g = B.archive_prune(now); assert g == [mid], g
        assert os.path.exists(os.path.join(root, new)) and os.path.exists(os.path.join(root, 'مؤكدة'))
    finally: B.shutil.disk_usage = real
    print('✓ الأرشيف: القديم ينمسح، المؤكدة تنحفظ، القرص الممتلي ينظّف وآخر 14 يوم يبقى، والساعة الغلط ما تمسح شي')

def safe_json():
    h = tempfile.mkdtemp(); B.HERE = h; B.CFG_PATH = os.path.join(h, 'cameras.json')
    assert B.cfg_read() == {}
    B.cfg_write({'nvr': {'host': 'a'}}); B.cfg_write({'nvr': {'host': 'b'}})
    assert B.cfg_read()['nvr']['host'] == 'b'
    assert json.load(open(B.CFG_PATH + '.bak'))['nvr']['host'] == 'a'
    open(B.CFG_PATH, 'w').write('{"nvr": {"ho')   # انطفت الحاسبة وهو ينكتب
    assert B.cfg_read()['nvr']['host'] == 'a'
    B.cfg_write({'nvr': {'host': 'c'}})            # التالف ما يصير نسخة احتياطية
    assert json.load(open(B.CFG_PATH + '.bak'))['nvr']['host'] == 'a' and B.cfg_read()['nvr']['host'] == 'c'
    # store
    B.STORE['d'] = {'haris_cfg': '{"x":1}'}; B.STORE['seeded'] = True; B.STORE['dirty'] = True
    real = B.json_write; calls = []
    def flaky(p, o, *a, **k):
        calls.append(p)
        if len(calls) == 1: raise PermissionError('locked')
        return real(p, o, *a, **k)
    B.json_write = flaky; real_sleep = B.time.sleep
    try:
        t = threading.Thread(target=B.store_saver, daemon=True); t.start()
        for _ in range(100):
            if os.path.exists(B.store_path()): break
            real_sleep(0.1)
    finally: B.json_write = real
    assert len(calls) >= 2, calls
    assert json.load(open(B.store_path()))['d']['haris_cfg'] == '{"x":1}'
    B.json_write(B.store_path(), json.dumps({'seeded': True, 'd': {'haris_cfg': '{"x":2}'}}))   # الحفظ الثاني يخلي الأول احتياط
    open(B.store_path(), 'w').write('{broken')
    B.STORE['d'] = {}; B.store_load(); assert B.STORE['d'] == {'haris_cfg': '{"x":1}'}, B.STORE['d']
    print('✓ الحفظ الآمن: نسخة احتياطية، التالف ينقرا من الاحتياط، الحفظ الفاشل ينعاد')

def ai_recover():
    st = {'up': True, 'model': 'qwen3.5:4b', 'starts': 0}
    B.local_model = lambda: (st['model'] if st['up'] else '', [])
    B.ollama_up = lambda: st['up']
    def start():
        st['starts'] += 1; st['up'] = True; return True
    B.start_ollama = start
    B.AUTO.update(state='', on=False, err=''); B.AUTO_WAKE.clear()
    th = threading.Thread(target=B.auto_ai, args=(0, 0.3), daemon=True); th.start()
    time.sleep(0.5); assert B.AUTO['state'] == 'ready' and B.AUTO['on'], B.AUTO
    st['up'] = False   # Ollama طفى (تحديث، نقص ذاكرة)
    for _ in range(40):
        if st['starts']: break
        time.sleep(0.1)
    time.sleep(0.5)
    assert st['starts'] == 1 and B.AUTO['state'] == 'ready', (st, B.AUTO)
    # وقف لأي سبب → on يرجع False حتى «أعد المحاولة» تشغّله
    B.local_model = lambda: (_ for _ in ()).throw(SystemExit)
    B.AUTO_WAKE.set(); time.sleep(0.6)
    assert not B.AUTO['on'], B.AUTO
    print('✓ الذكاء المحلي: يراقب بعد ما يجهز، يرجّع Ollama إذا طفى، ويقبل «أعد المحاولة» إذا وقف')

def health():
    h = B.health()
    assert set(h) >= {'cams', 'ok', 'down', 'drops', 'up_h', 'disk_gb', 'ai', 'tz'} and h['cams'] == 0 and h['disk_gb'] is not None, h
    print('✓ صحة النظام للتقرير اليومي')

def autostart():
    """التشغيل التلقائي بسجل ويندوز (يقبل مسار عربي)، والملف القديم Mirsad.cmd ينشال؛ سجل وهمي."""
    reg = type('R', (), {})(); reg.vals = {}
    reg.HKEY_CURRENT_USER, reg.KEY_SET_VALUE, reg.REG_SZ = 1, 2, 1
    reg.CreateKeyEx = lambda root, path, z, acc: path   # (CI ويندوز) مفتاح Run ممكن ما موجود بحساب جديد: لازم ينسوّى، مو OpenKey
    reg.SetValueEx = lambda k, n, z, t, v: reg.vals.__setitem__((k, n), v)
    def dele(k, n):
        if (k, n) not in reg.vals: raise OSError('missing')
        del reg.vals[(k, n)]
    reg.DeleteValue = dele; reg.CloseKey = lambda k: None
    st = tempfile.mkdtemp(); old = os.path.join(st, 'Mirsad.cmd'); open(old, 'w').write('x')
    exe = r'C:\Users\عباس\Desktop\مرصاد\Mirsad.exe'
    B.autostart_set(True, exe=exe, startup=st, reg=reg)
    assert reg.vals == {(B.RUN_KEY, 'Mirsad'): '"%s"' % exe}, reg.vals
    assert not os.path.exists(old)
    B.autostart_set(False, exe=exe, startup=st, reg=reg); assert not reg.vals
    B.autostart_set(False, exe=exe, startup=st, reg=reg)   # مرة ثانية: ما يوگع
    print('✓ التشغيل التلقائي بالسجل (مسار عربي)، والملف القديم ينشال')

def one_copy():
    """نسخة ثانية من الجسر على نفس المنفذ ما تشتغل: تطلع وحدها والأولى تبقى."""
    import subprocess, socket as so
    s = so.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    d = tempfile.mkdtemp(); cfg = os.path.join(d, 'cameras.json'); json.dump({'cameras': [], 'port': port}, open(cfg, 'w'))
    br = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bridge', 'mirsad_bridge.py')
    env = dict(os.environ, MIRSAD_AUTO_AI='')
    p1 = subprocess.Popen([sys.executable, br, cfg], cwd=d, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if B.running_already(port): break
            time.sleep(0.2)
        assert B.running_already(port)
        t = time.time(); r = subprocess.run([sys.executable, br, cfg], cwd=d, env=env, capture_output=True, text=True, timeout=30)
        assert r.returncode == 0 and 'شغّال من قبل' in r.stdout and time.time() - t < 15, (r.returncode, r.stdout[-300:], r.stderr[-300:])
        assert p1.poll() is None and B.running_already(port)
    finally: p1.kill(); p1.wait()
    # المنفذ محجوز شوية بعد التشغيلة السابقة (برنامج ثاني ماسكه 5 ثواني): مِرصاد ينتظره ويشتغل، مو يطلع
    hold = so.socket(); hold.setsockopt(so.SOL_SOCKET, so.SO_REUSEADDR, 1); hold.bind(('127.0.0.1', port)); hold.listen(1)
    p2 = subprocess.Popen([sys.executable, br, cfg], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        time.sleep(5); assert p2.poll() is None, 'exited while the port was busy'
        hold.close()
        for _ in range(50):
            if B.running_already(port): break
            time.sleep(0.2)
        assert B.running_already(port), 'did not start after the port was free'
    finally: p2.kill(); p2.wait()
    print('✓ نسخة ثانية من مِرصاد تطلع وحدها والأولى تبقى شغّالة، والمنفذ المحجوز شوية ينتظره')

def foreign_sites():
    """(مراجعة 2026-12-08) GET اللي يغيّر شي لازم من صفحات مِرصاد: صورة <img> من موقع ثاني كانت ترسل نبضة «أخضر» برقم كبير وتسكّت الجدار."""
    import subprocess, socket as so, urllib.request, urllib.error, http.client
    s = so.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    d = tempfile.mkdtemp(); cfg = os.path.join(d, 'cameras.json'); vid = os.path.join(d, 'x.y4m'); open(vid, 'wb').close()
    json.dump({'cameras': [{'id': 'c0', 'name': 'ك', 'file': vid}], 'port': port, 'wall': ['c0']}, open(cfg, 'w'))
    br = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bridge', 'mirsad_bridge.py')
    p = subprocess.Popen([sys.executable, br, cfg], cwd=d, env=dict(os.environ, MIRSAD_AUTO_AI=''), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    U = 'http://127.0.0.1:%d' % port
    def get(path, **h):
        try:
            r = urllib.request.urlopen(urllib.request.Request(U + path, headers=h), timeout=10); return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, b''
    try:
        for _ in range(50):
            if B.running_already(port): break
            time.sleep(0.2)
        ms = int(time.time() * 1000)
        assert get('/hb?cam=c0&st=green&seq=99999999999999', **{'Sec-Fetch-Site': 'cross-site'})[0] == 403   # <img> من موقع غريب
        assert get('/hb?cam=c0&st=green&seq=%d' % ms, Origin='https://evil.example')[0] == 403
        assert get('/hb?wall=1', **{'Sec-Fetch-Site': 'cross-site'})[0] == 403   # ما يرجّع جدار وقّفه المستخدم
        assert get('/cases?teach=1', **{'Sec-Fetch-Site': 'cross-site'})[0] == 403
        assert get('/discover', **{'Sec-Fetch-Site': 'cross-site'})[0] == 403 and get('/thumb?ch=1', **{'Sec-Fetch-Site': 'cross-site'})[0] == 403
        st, b = get('/hb?cam=c0&st=red&seq=%d' % ms, Origin='http://kabc.localhost:%d' % port); assert st == 200 and json.loads(b)['ok'], b   # البلاطة نفسها
        st, b = get('/hb?cam=c0&st=green&seq=%d' % (ms + 3600000), **{'Sec-Fetch-Site': 'same-origin'}); assert st == 200 and not json.loads(b)['ok'], b   # نبضة «من المستقبل»
        st, b = get('/hb?cam=c0&st=red&seq=%d' % (ms + 1000)); assert st == 200 and json.loads(b)['ok'], 'real heartbeat after a future one was refused'
        assert get('/cases?teach=1', **{'Sec-Fetch-Site': 'same-origin'})[0] == 200 and get('/cases?days=%C2%B2')[0] == 200   # «²» رقم بس int ما يقبله
        assert get('/hb?cam=c0&st=red&inc=%C2%B2&seq=%C2%B2')[0] == 200
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=10); c.putrequest('POST', '/hb'); c.putheader('Content-Length', '-1'); c.endheaders()
        assert c.getresponse().status == 413; c.close()
        for path in ('/store', '/scale/set', '/count/shelf_n'):   # جسم مو كائن («[]») = 400، مو طلب يطيح بلا جواب
            try: st = urllib.request.urlopen(urllib.request.Request(U + path, b'[]', {'Content-Type': 'application/json'}, method='POST'), timeout=10).status
            except urllib.error.HTTPError as e: st = e.code
            assert st in (400, 503), (path, st)
    finally: p.kill(); p.wait()
    print('✓ مواقع غريبة ما تگدر تسكّت الجدار ولا تاخذ تعليمات العدّاد ولا تشغّل فحص الشبكة، والأرقام الغريبة والطول السالب ما تعلّگ البرنامج')

if __name__ == '__main__':
    foreign_sites(); archive(); safe_json(); ai_recover(); health(); autostart(); one_copy(); print('كل فحوص صيانة الجسر نجحت')
