// قطعة ميزان «قسطاس» (كان اسمه مرصاد) — علّاگة وحدة (طلب المستخدم 2026-12-07: «لازم نبدي نجرب الميزان»).
// القطعة غبية عن قصد: تقرا الوزن الخام من HX711 وتنطي معدّله لقسطاس 10 مرات بالثانية على الشبكة. كل الحساب (كم علبة، طلعت/رجعت،
// وزن العلبة) يصير ببرنامج قسطاس على الحاسبة، فتصليح أي غلط ما يحتاج نعيد برمجة القطعة.
//
// التوصيل (ESP32 DevKit + HX711 + خلية وزن 5 كغم):
//   HX711 VCC → 3V3    HX711 GND → GND    HX711 DT → GPIO16 (مكتوب عليه RX2 ببعض اللوحات)    HX711 SCK → GPIO4 (D4)
//   أكثر من علّاگة على نفس القطعة (لحد 8، FW 3): كل HX711 ياخذ نفس SCK (GPIO4) ونفس الكهرباء، والـ DT مالته على رجل:
//     علّاگة 1 → 16 · 2 → 17 · 3 → 18 · 4 → 19 · 5 → 21 · 6 → 22 · 7 → 23 · 8 → 25   (القطعة تعرف وحدها كم وحدة موصولة وقت التشغيل)
//   خلية الوزن: أحمر E+ ، أسود E- ، أبيض A- ، أخضر A+   (إذا الوزن يطلع بالسالب عادي: قسطاس يتعامل وياه)
//
// أول تشغيل: القطعة تسوي شبكة واي فاي اسمها «Qistas-Scale-XXXX» (الرمز 12345678). اتصل بيها من الموبايل، تفتح صفحة،
// اختار واي فاي المحل (أو اكتب اسمه) واكتب رمزه، وتنحفظ. بعدها تتصل وحدها كل مرة، وشبكة الإعداد تنطفي أول ما تتصل.
// حتى تغيّر الواي فاي: والقطعة شغّالة، اضغط زر BOOT وخليه 5 ثواني.
// رمز واي فاي المحل ينحفظ داخل القطعة بس، ما ينرسل لأي مكان ولا ينكتب بالكود.
//
// (مراجعة 2026-12-08) القراءة صارت بمهمة لحالها (الشبكة البطيئة ما توگف الوزن)، ومعدّل كل 100 ms (لوحة HX711 بـ 80 قراءة/ث
// تنطي نفس الإيقاع)؛ زر BOOT يشتغل بأي وقت؛ صفحة الإعداد تفحص الشبكات مرة وحدة وتقبل اسم مكتوب؛ شبكة الإعداد تنطفي بعد الاتصال،
// وإذا محد ضبطها 10 دقايق والقطعة عندها واي فاي محفوظ ترجع تحاول (الراوتر ياخذ دقيقتين يشتغل بعد انقطاع الكهرباء).
#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <WiFiUdp.h>
#include <Preferences.h>

#define FW 5
const int PIN_SCK = 4, PIN_BOOT = 0, UDP_PORT = 47800, NMAX = 8;
const int DT_PINS[NMAX] = {16, 17, 18, 19, 21, 22, 23, 25};
const int RING = 256;   // آخر 25 ثانية (معدّل كل 100 ms؛ قسطاس يسحبها كل ثلث ثانية، فما تضيع قراءة)
const int32_t SAT_HI = 8388607, SAT_LO = -8388608, NOREAD = INT32_MIN;   // NOREAD: العلّاگة هاي ما تقرا (سلكها مفصول)

Preferences prefs; WebServer web(80); DNSServer dns; WiFiUDP udp;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED, ringMux = portMUX_INITIALIZER_UNLOCKED;
String devId, apName, scanOpts; bool apMode = false; uint32_t apSince = 0;
volatile uint32_t seqNo = 0, lastHx = 0, hxRate = 0; uint32_t rSeq[RING]; uint32_t rMs[RING]; int32_t rRaw[RING][NMAX];
int nCh = 0, chPin[NMAX];   // الحسّاسات الموصولة فعلاً (نعرفها وقت التشغيل)

// (FW 4، مراجعة 2026-12-08) علّاگة سلكها انفصل (رجل DT تبقى HIGH) كانت توگف كل العلّاگات بالقطعة: الانتظار «كلهم جاهزين» ما يخلص أبد.
// هسة اللي ما تجهز 300 ms تطلع من الانتظار (وتنكتب NOREAD حتى قسطاس يگول «ما يقرا» لهاي العلّاگة بس)، وكل 5 ثواني نشوف إذا رجعت.
bool alive[NMAX]; uint32_t lastRecheck = 0; bool staPaused = false;
bool allReady() { for (int c = 0; c < nCh; c++) if (alive[c] && digitalRead(chPin[c])) return false; return true; }
// كل الحسّاسات ياخذون نفس الساعة (SCK): ننتظر لحد ما كلهم جاهزين، وبعدين نقرا 24 بت من كل واحد بنفس النبضات
bool readHX(int32_t *out) {
  uint32_t t0 = millis();
  if (millis() - lastRecheck > 5000) {   // علّاگة طالعة رجعت تشتغل؟ (DT نزل LOW = عندها قراءة جاهزة)
    lastRecheck = millis();
    for (int c = 0; c < nCh; c++) if (!alive[c] && !digitalRead(chPin[c])) alive[c] = true;
  }
  while (!allReady()) {
    if (millis() - t0 > 300) {
      bool any = false;
      for (int c = 0; c < nCh; c++) { if (alive[c] && digitalRead(chPin[c])) alive[c] = false; if (alive[c]) any = true; }
      if (!any) return false;
      t0 = millis();
    }
    vTaskDelay(1);
  }
  bool any = false; for (int c = 0; c < nCh; c++) if (alive[c]) any = true;
  if (!any) { vTaskDelay(10); return false; }
  uint32_t v[NMAX] = {0};
  portENTER_CRITICAL(&mux);
  for (int i = 0; i < 24; i++) {
    digitalWrite(PIN_SCK, HIGH); delayMicroseconds(1);
    for (int c = 0; c < nCh; c++) v[c] = (v[c] << 1) | digitalRead(chPin[c]);
    digitalWrite(PIN_SCK, LOW); delayMicroseconds(1);
  }
  digitalWrite(PIN_SCK, HIGH); delayMicroseconds(1); digitalWrite(PIN_SCK, LOW); delayMicroseconds(1);   // القناة A بتكبير 128
  portEXIT_CRITICAL(&mux);
  for (int c = 0; c < nCh; c++) { if (v[c] & 0x800000) v[c] |= 0xFF000000; out[c] = alive[c] ? (int32_t)v[c] : NOREAD; }
  vTaskDelay(1);   // رجل DT لازگة LOW (قصر) كانت تخلي هالحلقة تدور بلا راحة وتجوّع الشبكة
  return true;
}
void detectChannels() {   // رجل DT بيها HX711 تنزل LOW كل ~100 ms؛ رجل فارغة (مسحوبة لفوگ) تبقى HIGH
  nCh = 0;
  for (int i = 0; i < NMAX; i++) pinMode(DT_PINS[i], INPUT_PULLUP);
  delay(50);
  bool seen[NMAX] = {false}; uint32_t t0 = millis();
  while (millis() - t0 < 700) { for (int i = 0; i < NMAX; i++) if (!digitalRead(DT_PINS[i])) seen[i] = true; delay(1); }
  for (int i = 0; i < NMAX; i++) if (seen[i]) chPin[nCh++] = DT_PINS[i];
  if (!nCh) chPin[nCh++] = DT_PINS[0];   // ماكو ولا وحدة: نبقى على الأولى حتى قسطاس يكول «الحسّاس ما يقرا»
  for (int c = 0; c < NMAX; c++) alive[c] = true;
}

// مهمة القراءة: تجمع كل قراءات 100 ms وتحط معدّلها بالحلقة. قراءة واصلة حدّ الحسّاس تنحط كما هي حتى قسطاس يحذّر
void hxTask(void *) {
  int64_t sum[NMAX] = {0}; int cnt[NMAX] = {0}; bool sat[NMAX] = {false}; int32_t satV[NMAX] = {0};
  uint32_t win = millis(), rateWin = millis(), rateCnt = 0;
  for (;;) {
    int32_t v[NMAX];
    if (readHX(v)) {
      lastHx = millis(); rateCnt++;
      for (int c = 0; c < nCh; c++) { if (v[c] == NOREAD) continue; if (v[c] == SAT_HI || v[c] == SAT_LO) { sat[c] = true; satV[c] = v[c]; } else { sum[c] += v[c]; cnt[c]++; } }
    }
    uint32_t now = millis();
    if (now - win >= 100) {
      bool any = false; for (int c = 0; c < nCh; c++) if (cnt[c] || sat[c]) any = true;
      if (any) {
        portENTER_CRITICAL(&ringMux);
        int k = seqNo % RING; rSeq[k] = seqNo; rMs[k] = now;
        for (int c = 0; c < nCh; c++) rRaw[k][c] = sat[c] ? satV[c] : cnt[c] ? (int32_t)(sum[c] / cnt[c]) : NOREAD;
        seqNo++;
        portEXIT_CRITICAL(&ringMux);
      }
      for (int c = 0; c < nCh; c++) { sum[c] = 0; cnt[c] = 0; sat[c] = false; }
      win = now;
    }
    if (now - rateWin >= 5000) { hxRate = rateCnt * 1000 / (now - rateWin); rateCnt = 0; rateWin = now; }
  }
}

void handleW() {   // GET /w?since=N → القراءات اللي بعد N
  uint32_t since = web.hasArg("since") ? strtoul(web.arg("since").c_str(), nullptr, 10) : 0;
  static uint32_t cs[RING], cm[RING]; static int32_t cr[RING][NMAX]; uint32_t sq, n = 0;
  portENTER_CRITICAL(&ringMux);
  sq = seqNo; uint32_t from = sq > RING ? sq - RING : 0; if (since > from) from = since;
  for (uint32_t q = from; q < sq; q++) { int k = q % RING; cs[n] = rSeq[k]; cm[n] = rMs[k]; for (int c = 0; c < nCh; c++) cr[n][c] = rRaw[k][c]; n++; }
  portEXIT_CRITICAL(&ringMux);
  String s; s.reserve(60 + n * (20 + 10 * nCh));
  s = "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"ch\":" + nCh + ",\"seq\":" + sq + ",\"ms\":" + millis() + ",\"hx\":" + (millis() - lastHx) + ",\"r\":[";
  for (uint32_t i = 0; i < n; i++) {   // كل سطر: [رقم، وقت، خام علّاگة 1، خام علّاگة 2، …]
    if (i) s += ","; s += "[" + String(cs[i]) + "," + String(cm[i]);
    for (int c = 0; c < nCh; c++) s += "," + String(cr[i][c]);
    s += "]";
  }
  s += "]}";
  web.send(200, "application/json", s);
}

const char *PAGE_HEAD = "<!doctype html><html dir=rtl lang=ar><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
  "<style>body{font:18px Tahoma,sans-serif;background:#0b1a36;color:#eaf2ff;padding:16px}input,select,button{font:inherit;width:100%;padding:12px;margin:6px 0;border-radius:10px;border:0;box-sizing:border-box}"
  "button{background:#35c8ff;font-weight:bold}a{color:#35c8ff}</style><h2>⚖️ قسطاس</h2>";

String esc(const String &x) { String o; for (size_t i = 0; i < x.length(); i++) { char c = x[i]; if (c == '<') o += "&lt;"; else if (c == '>') o += "&gt;"; else if (c == '&') o += "&amp;"; else if (c == '"') o += "&quot;"; else if (c == '\'') o += "&#39;"; else o += c; } return o; }

void scanOnce() {   // فحص الشبكات مرة وحدة (مو بكل طلب من الموبايل) والقطعة موقّفة محاولة الاتصال، وإلا الفحص يفشل والقائمة تطلع فارغة
  WiFi.disconnect(false, false); delay(100);
  int n = WiFi.scanNetworks(); scanOpts = "";
  for (int i = 0; i < n; i++) { String e = esc(WiFi.SSID(i)); if (e.length()) scanOpts += "<option value=\"" + e + "\">" + e + "</option>"; }
  WiFi.scanDelete();
  String ssid = prefs.getString("ssid", ""), pass = prefs.getString("pass", "");
  if (ssid.length()) WiFi.begin(ssid.c_str(), pass.c_str());   // نكمّل نحاول ويّا الراوتر المحفوظ
}
void handleSetup() {
  String s = PAGE_HEAD; s += "<p>اختار واي فاي المحل واكتب رمزه:</p><form method=post action=/save><select name=s><option value=''>— اختار —</option>" + scanOpts + "</select>"
    "<input name=m placeholder='أو اكتب اسم الواي فاي (إذا مخفي أو مو بالقائمة)'><input name=p type=password placeholder='رمز الواي فاي'><button>حفظ واتصال</button></form>"
    "<p><a href=/rescan>🔄 دوّر على الشبكات مرة ثانية</a></p><p style='color:#8fa6c8'>رقم القطعة: " + devId + "<br>الواي فاي لازم يكون 2.4 GHz.</p>";
  web.send(200, "text/html; charset=utf-8", s);
}
void handleSave() {
  String ss = web.arg("m"); if (!ss.length()) ss = web.arg("s");
  if (!ss.length()) { web.send(200, "text/html; charset=utf-8", String(PAGE_HEAD) + "<p>❌ اختار الواي فاي أو اكتب اسمه.</p><p><a href=/>رجوع</a></p>"); return; }
  prefs.putString("ssid", ss); prefs.putString("pass", web.arg("p"));
  web.send(200, "text/html; charset=utf-8", String(PAGE_HEAD) + "<p>✓ انحفظ. القطعة تعيد تشغيل نفسها وتتصل بالواي فاي. ارجع لقسطاس على الحاسبة.</p>");
  delay(1500); ESP.restart();
}
void captive() {   // الموبايل يفحص «هل اكو انترنت؟» بعناوين مختلفة: نحوّله لصفحة الإعداد بسرعة بدل ما نفحص الشبكات كل مرة
  web.sendHeader("Location", "http://" + WiFi.softAPIP().toString() + "/", true); web.send(302, "text/plain", "");
}

void startAP() {
  apMode = true; apSince = millis(); WiFi.mode(WIFI_AP_STA);
  WiFi.softAP(apName.c_str(), "12345678");
  dns.start(53, "*", WiFi.softAPIP());
  scanOnce();
}
void stopAP() {   // اتصلنا بواي فاي المحل: شبكة الإعداد (رمزها معروف) تنطفي حتى محد يغيّر إعداد القطعة
  dns.stop(); WiFi.softAPdisconnect(true); WiFi.mode(WIFI_STA); apMode = false;
  Serial.printf("connected, setup AP off, ip %s\n", WiFi.localIP().toString().c_str());
}

void setup() {
  pinMode(PIN_SCK, OUTPUT); digitalWrite(PIN_SCK, LOW); pinMode(PIN_BOOT, INPUT_PULLUP);
  Serial.begin(115200);
  uint64_t mac = ESP.getEfuseMac(); char b[13];   // البايتات بنفس ترتيب العنوان المطبوع: آخرها تختلف من قطعة لقطعة
  snprintf(b, sizeof b, "%02X%02X%02X%02X%02X%02X", (uint8_t)mac, (uint8_t)(mac >> 8), (uint8_t)(mac >> 16), (uint8_t)(mac >> 24), (uint8_t)(mac >> 32), (uint8_t)(mac >> 40));
  devId = String("ms-") + b; apName = "Qistas-Scale-" + devId.substring(devId.length() - 4);
  prefs.begin("mirsad", false);
  detectChannels(); Serial.printf("hooks: %d\n", nCh);
  xTaskCreatePinnedToCore(hxTask, "hx", 4096, nullptr, 2, nullptr, 1);
  String ssid = prefs.getString("ssid", ""), pass = prefs.getString("pass", "");
  if (ssid.length()) {
    WiFi.mode(WIFI_STA); WiFi.setSleep(false); WiFi.begin(ssid.c_str(), pass.c_str());
    // (FW 5) بعد انقطاع الكهرباء الراوتر ياخذ دقيقة أو ثنتين حتى يشتغل: كانت القطعة تنتظر 30 ث بس وتروح لشبكة الإعداد
    for (int i = 0; i < 240 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  }
  if (WiFi.status() != WL_CONNECTED) startAP();
  web.on("/", []() { if (apMode) handleSetup(); else web.send(200, "text/plain; charset=utf-8", "qistas scale " + devId); });
  web.on("/save", HTTP_POST, []() { if (apMode) handleSave(); else web.send(403, "text/plain", "setup is off"); });
  web.on("/rescan", []() { if (apMode) scanOnce(); captive(); });
  web.onNotFound([]() { if (apMode) captive(); else web.send(404, "text/plain", "not found"); });
  web.on("/w", handleW);
  web.on("/info", []() { web.send(200, "application/json", "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"ap\":" + (apMode ? "true" : "false") + ",\"rssi\":" + WiFi.RSSI() +
                                   ",\"hx\":" + (millis() - lastHx) + ",\"rate\":" + hxRate + ",\"ch\":" + nCh + "}"); });
  web.begin(); udp.begin(UDP_PORT);
  Serial.printf("qistas scale %s fw %d ip %s ap %d\n", devId.c_str(), FW, (apMode ? WiFi.softAPIP() : WiFi.localIP()).toString().c_str(), apMode);
}

uint32_t lastWifi = 0, bootDown = 0;
void loop() {
  web.handleClient();
  if (apMode) {
    dns.processNextRequest();
    if (WiFi.status() == WL_CONNECTED) stopAP();
    else if (millis() - apSince > 600000 && WiFi.softAPgetStationNum() == 0 && prefs.getString("ssid", "").length()) ESP.restart();   // 10 دقايق ومحد يضبط: نرجع نحاول بالمحفوظ
    // (FW 4) موبايل متصل بشبكة الإعداد: نوگف محاولة الراوتر المحفوظ (كانت تبدّل القناة فالموبايل ينفصل كل شوية)، وترجع أول ما يطلع
    bool phone = WiFi.softAPgetStationNum() > 0;
    if (phone && !staPaused) { staPaused = true; WiFi.disconnect(false, false); }
    else if (!phone && staPaused) { staPaused = false; String ss = prefs.getString("ssid", ""), pw = prefs.getString("pass", ""); if (ss.length()) WiFi.begin(ss.c_str(), pw.c_str()); }
    // (FW 5) ماكو موبايل بشبكة الإعداد: نرجع نجرّب الراوتر المحفوظ كل 20 ث (ما ننتظر 10 دقايق إذا الراوتر رجع متأخر)
    if (!phone && WiFi.status() != WL_CONNECTED && millis() - lastWifi > 20000) {
      lastWifi = millis(); String ss = prefs.getString("ssid", ""), pw = prefs.getString("pass", "");
      if (ss.length()) { WiFi.disconnect(false, false); WiFi.begin(ss.c_str(), pw.c_str()); }
    }
  }
  int n = udp.parsePacket();   // قسطاس يدوّر على القطع بالشبكة: «MIRSAD_SCALE?» ← نجاوبه برقمنا
  if (n > 0) {
    char buf[32] = {0}; udp.read(buf, sizeof buf - 1);
    if (!strncmp(buf, "MIRSAD_SCALE?", 13)) {
      String r = "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"port\":80}";
      udp.beginPacket(udp.remoteIP(), udp.remotePort()); udp.print(r); udp.endPacket();
    }
  }
  if (!digitalRead(PIN_BOOT)) {   // زر BOOT ماسوك 5 ثواني (والقطعة شغّالة) = ننسى الواي فاي ونرجع للإعداد
    if (!bootDown) bootDown = millis();
    else if (millis() - bootDown > 5000) { prefs.remove("ssid"); prefs.remove("pass"); Serial.println("wifi cleared"); delay(200); ESP.restart(); }
  } else bootDown = 0;
  if (!apMode && WiFi.status() != WL_CONNECTED && millis() - lastWifi > 10000) { lastWifi = millis(); WiFi.reconnect(); }   // الواي فاي قطع: يرجع وحده
  delay(2);
}
