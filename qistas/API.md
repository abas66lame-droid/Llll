# ربط قسطاس ببرامج ثانية (API)

هذا الشرح موجّه لمبرمج الكاشير أو برنامج الكاميرات. قسطاس يشتغل على حاسبة المحل، وكل البرامج تحچي وياه على نفس الشبكة.

- **العنوان:** `http://<عنوان حاسبة المحل>:8780/api/v1`. يطلع بشاشة البرنامج، وبالهاتف بصفحة ⚙️ الإعدادات ← 🔌 الربط.
- **الشرح نفسه:** `GET /api/v1/docs`، وما يحتاج مفتاح.
- **كل الأجوبة JSON بـUTF-8.** الخطأ يرجع `{"error": "..."}` ويّا رقم الحالة: `400` طلب غلط، `401` المفتاح غلط، `404` مو موجود، `429` غلطت بالمفتاح 5 مرات (انتظر 5 دقايق).

## 1. المفتاح

1. بالهاتف: ⚙️ الإعدادات ← 🔌 الربط ← «➕ مفتاح جديد»، واكتب اسمه (مثلاً «الكاشير»).
2. المفتاح يبين **مرة وحدة بس** (يبدي بـ `qk_`). انسخه وحطه بالبرنامج الثاني. قسطاس يحفظ بصمته بس، فإذا ضاع اعمل مفتاح جديد واحذف القديم.
3. كل طلب يحمل المفتاح بهذا الرأس:

```
Authorization: Bearer qk_xxxxxxxxxxxxxxxxxxxxxxxx
```

أو `X-Api-Key: qk_...`. لا تحط المفتاح بالرابط.

⚠ الاتصال `http` على شبكة المحل الداخلية. لا تفتح المنفذ 8780 للإنترنت.

## 2. الكاشير: ابعث المبيعات

```
POST /api/v1/sales
Content-Type: application/json

{"items": [
  {"code": "6291041500213", "qty": 2, "t": "2026-12-10 14:03:22", "ref": "INV-10045"},
  {"code": "6291041500999", "qty": 1, "ref": "INV-10045"}
]}
```

| الحقل | لازم؟ | الشرح |
|---|---|---|
| `code` | ✓ | باركود المنتج. نفس «رمز المنتج» المكتوب على العلّاگة بقسطاس. |
| `qty` | | العدد (افتراضي 1). |
| `t` | | وقت البيع: نص مثل `2026-12-10 14:03:22` بتوقيت الحاسبة، أو ثواني/ملي ثانية من 1970. افتراضي: هسه. |
| `ref` | | رقم الفاتورة. **ننصح بيه:** إذا نفس الفاتورة انبعثت مرتين (إعادة محاولة)، ما تنحسب مرتين. |

- **سطر واحد** يگدر ينبعث بدون `items`: `{"code": "...", "qty": 1}`.
- **CSV:** ابعث الملف كما هو بـ `Content-Type: text/csv`. السطر الأول أسماء الأعمدة (باركود/code، عدد/qty، وقت/time، فاتورة/ref)، والفاصل `,` أو `;` أو Tab.
- **الحد:** 5000 سطر و8 ميگا بالطلب الواحد.

**شنو يصير:** كل علبة انباعت تغطي أقدم علبة طلعت من علّاگة بنفس الباركود وتنتظر البيع، قبل وقت البيع أو بعده بمهلة البيع (`sale_wait_s` بـ `/ping`، افتراضي 30 دقيقة). العلبة المغطاة ما يطلع عليها تنبيه.

**الجواب:**

```json
{"ok": true, "lines": 2, "covered": 2, "dup": 0, "unknown_codes": ["6291041500999"],
 "results": [{"code": "6291041500213", "qty": 2, "covered": 2, "ref": "INV-10045", "events": ["e1765364602123"]},
             {"code": "6291041500999", "qty": 1, "covered": 0, "ref": "INV-10045", "unknown_code": true}]}
```

- `covered`: كم علبة انطابقت ويّا علب طالعة.
- `unknown_code`: الباركود مو مربوط بأي علّاگة. هذا طبيعي للمنتجات اللي مو على علّاگة موزونة.
- `dup`: سطر انبعث قبل بنفس `ref` و`code`، فما انحسب مرة ثانية.

**أحسن طريقة:** ابعث كل فاتورة لحظة ما تنسد، أو كل دقيقة دفعة. إذا الحاسبة ما ترد، أعد المحاولة بنفس `ref`.

## 3. العلّاگات

```
GET /api/v1/hooks
```

```json
{"hooks": [{"id": "ms-A1B2C3D4E5F6:h2", "name": "شاحن سامسونگ 25W", "code": "6291041500213", "cam": "c1",
            "online": true, "sensor_ok": true, "calibrated": true, "now": 14, "taken": 6, "back": 1, "out": 5, "fill": 0,
            "wait": 1, "alerts": 0, "staff": null, "board": "ms-A1B2C3D4E5F6", "hook": 2}]}
```

- `now`: كم علبة بالعلّاگة هسه (إذا انعرف عدد البداية).
- `taken` / `back` / `out`: طلعت / رجعت / الصافي اليوم.
- `wait` / `alerts`: علب تنتظر البيع / نبّهت.
- `product` / `box_grams`: اسم المنتج المعلّگ ووزن علبته بالغرام (من دفتر المنتجات).
- `load_grams`: كم غرام معلّگ هسه (إذا الچنگال معاير بالغرام). `grams_calibrated`: انعاير لو لا.
- `product_check`: `true` إذا انعلّگ شي جديد وقسطاس ينتظر أحد يگلّه شنو هو.

**دفتر المنتجات (وزن علبة كل منتج):**

```
GET  /api/v1/products
POST /api/v1/products
{"items": [{"code": "6291041500213", "name": "شاحن سامسونگ 25W", "g": 118}]}
```

أو CSV (`Content-Type: text/csv`): `باركود,اسم,وزن العلبة` والوزن اختياري. قسطاس يتعلّم الوزن وحده من الشيل.
لما تغيّر `code` لعلّاگة، وزن علبتها ينعرف من الدفتر بلا معايرة.

**تعديل علّاگة:**

```
POST /api/v1/hooks/{id}
{"name": "شاحن سامسونگ 25W", "code": "6291041500213", "cam": "c1"}
```

هنا تربط العلّاگة بالباركود وبالكاميرا. `cam` رقم كاميرا من `/cameras`، أو `""` بلا كاميرا.

**موظف راح يشيل للنقل أو الصيانة:**

```
POST /api/v1/hooks/{id}/staff
{"why": "move", "min": 3}
```

`why` تكون `move` أو `service` أو `off`. أي علبة تطلع خلال الدقايق المحددة تنحسب لهذا السبب وما تنتظر بيع.

## 4. الأحداث والتنبيهات

```
GET /api/v1/events?since=1765364000&limit=200
GET /api/v1/events?pending=1        ← العلب اللي تنتظر البيع أو نبّهت هسه
GET /api/v1/events?hook={id}
GET /api/v1/events/{id}
```

```json
{"events": [{"id": "e1765364602123", "hook": "ms-A1B2C3D4E5F6:h2", "hook_name": "شاحن سامسونگ 25W", "code": "6291041500213", "camera": "c1",
             "kind": "taken", "n": 5, "sale": "alert", "left": 1, "why": {"sold": 2, "move": 1, "back": 1}, "by": "الكاشير", "staff": null,
             "after_hours": false, "t": 1765364602.12, "time": "2026-12-10T14:03:22", "due": 1765366402.12, "alert_time": "2026-12-10T14:33:25",
             "img": "/api/v1/media/e1765364602123.jpg", "img_after": "/api/v1/media/e1765364602123_a.jpg",
             "clip": "/api/v1/media/e1765364602123.mp4", "clip_ready": true}],
 "next_since": 1765364602.12}
```

| الحقل | القيم |
|---|---|
| `kind` | `taken` طلعت، `returned` رجعت، `restock` تعبئة، `unsure` الوزن محيّر (يحتاج تصحيح من الهاتف) |
| `sale` | `wait` تنتظر البيع، `alert` ما انباعت (تنبيه)، `sold` كل العلب انحسبت، `null` ما يخص البيع |
| `left` | كم علبة بعدها بلا سبب |
| `why` | `sold` انباعت، `move` نقل، `service` صيانة، `back` رجعت للعلّاگة |
| `violation` | مخالفة محتملة: `restock` تعبئة بدون زر، `move` / `service` نقل أو صيانة بدون زر، أو `null` |
| `violation_seen` | `true` إذا المدير شاف المخالفة («✓ شفتها») |

- **للمتابعة:** حط `since` = `next_since` من الجواب السابق. هيچ تجيك الأحداث الجديدة بس، من الأقدم للأحدث.
- **تغيّر الحالة** (مثلاً `wait` ← `alert`) ما يغيّر وقت الحدث. فإما تستعمل `pending=1`، أو تطلب `/events/{id}`، أو الأحسن الـWebhook (القسم 6).

**تسجيل سبب لعلب طالعة**، نفس أزرار الهاتف:

```
POST /api/v1/events/{id}/reason
{"why": "sold", "qty": 2}
```

`why`: `sold` / `move` / `service` / `back`. و`qty` افتراضيها كل الباقي.

## 5. الكاميرات والمقاطع

```
GET  /api/v1/cameras                     ← بدون كلمات السر
POST /api/v1/cameras                     ← إضافة أو تعديل
GET  /api/v1/cameras/{id}/snapshot.jpg   ← صورة هسه
GET  /api/v1/media/{file}                ← صورة الإيد، صورة بعد، مقطع الحدث (يدعم Range)
```

**إضافة كاميرا هكفيجن** (جهاز التسجيل + القناة):

```json
{"name": "عارضة الشواحن", "host": "192.168.1.64", "user": "admin", "password": "...", "channel": 3}
```

- **أو** رابط RTSP كامل: `{"name": "...", "rtsp": "rtsp://..."}`.
- **للتعديل:** أضف `"id": "c2"`.
- **للحذف:** `{"id": "c2", "delete": true}`.
- كلمة السر ما ترجع أبداً بالأجوبة.

قسطاس هو اللي يسحب البث من الكاميرا، ويقص 5 ثواني قبل الإيد لحد 10 ثواني بعدها لكل علبة تطلع. برنامج الكاميرات ما يحتاج يسوي شي، إلا إذا يريد يستلم الأحداث (القسم 6) حتى يعلّم اللحظة بتسجيله.

## 5.1 المخالفات

```
GET /api/v1/events?violations=1
```

يرجع بس الأحداث اللي بيها `violation`: تعبئة، أو نقل أو صيانة، بدون ضغط الزر. قسطاس يعلّمها ويبلّغ المدير بس. الغرامة تسويها الشركة برّا التطبيق.

## 6. Webhook: قسطاس يبعثلك كل حدث

1. بالهاتف: 🔌 الربط ← «➕ عنوان جديد». اكتب عنوان برنامجك، مثلاً `http://192.168.1.20:5000/qistas`.
2. يطلعلك **سر التوقيع** (`qs_...`) مرة وحدة. احفظه.
3. قسطاس يبعث `POST` بـJSON لكل حدث:

```json
{"type": "alert", "seq": 42, "site": "فرع الكرادة", "at": 1765366405.2, "event": { ...نفس شكل الحدث بالقسم 4... }}
```

| `type` | متى |
|---|---|
| `event` | حدث جديد: طلعت / رجعت / تعبئة / محيّر |
| `alert` | علب ما انباعت بالمهلة (أو طلعت بعد الدوام) |
| `update` | انحسب سبب لقسم من العلب، أو انصحّح الحدث |
| `settled` | كل العلب انحسبت (انباعت / نقل / صيانة / رجعت) |
| `media` | مقطع الحدث صار جاهز (`clip`) |
| `violation` | مخالفة محتملة (تعبئة أو نقل بدون ضغط الزر) |
| `ping` | تجربة من زر «جرّب» |

**الرؤوس:**
- `X-Qistas-Event: alert`
- `X-Qistas-Signature: sha256=<hex>`: هذا HMAC-SHA256 لجسم الطلب كما هو، بسر التوقيع.

**تأكّد من التوقيع** قبل ما تصدّق الرسالة (Python):

```python
import hmac, hashlib
ok = hmac.compare_digest(request.headers['X-Qistas-Signature'],
                         'sha256=' + hmac.new(SECRET.encode(), request.body, hashlib.sha256).hexdigest())
```

- **رد بـ `2xx` خلال 8 ثواني.** إذا ما رديت، قسطاس يعيد بعد 10 ث، 30 ث، دقيقة، 2، 5، 10، 15، 20 دقيقة، ثم يترك الحدث.
- **الترتيب مو مضمون** بالإعادة، فرتّب حسب `seq` أو `event.t`.
- **إذا البرنامج انطفى أكثر من ساعة:** أكمل من `GET /api/v1/events?since=`.

## 7. أمثلة جاهزة

**curl:**

```bash
K="qk_..."; Q="http://192.168.1.10:8780/api/v1"
curl -H "Authorization: Bearer $K" $Q/ping
curl -H "Authorization: Bearer $K" -H "Content-Type: application/json" \
     -d '{"items":[{"code":"6291041500213","qty":1,"ref":"INV-10046"}]}' $Q/sales
curl -H "Authorization: Bearer $K" -H "Content-Type: text/csv" --data-binary @sales.csv $Q/sales
curl -H "Authorization: Bearer $K" "$Q/events?pending=1"
```

**Python (بدون مكتبات):**

```python
import json, urllib.request
Q, K = 'http://192.168.1.10:8780/api/v1', 'qk_...'
def call(path, body=None):
    rq = urllib.request.Request(Q + path, data=None if body is None else json.dumps(body).encode(),
                                headers={'Authorization': 'Bearer ' + K, 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(rq, timeout=10))
print(call('/sales', {'items': [{'code': '6291041500213', 'qty': 1, 'ref': 'INV-10046'}]}))
```

**C# (برامج الكاشير على ويندوز):**

```csharp
var http = new HttpClient();
http.DefaultRequestHeaders.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", "qk_...");
var body = new StringContent("{\"items\":[{\"code\":\"6291041500213\",\"qty\":1,\"ref\":\"INV-10046\"}]}", System.Text.Encoding.UTF8, "application/json");
var r = await http.PostAsync("http://192.168.1.10:8780/api/v1/sales", body);
Console.WriteLine(await r.Content.ReadAsStringAsync());
```

## 8. فحص سريع

`GET /api/v1/ping` يرجع اسم الفرع، ووقت الحاسبة، وهل المحل فاتح، ومهلة البيع بالثواني. إذا رجع `401`، المفتاح غلط.
