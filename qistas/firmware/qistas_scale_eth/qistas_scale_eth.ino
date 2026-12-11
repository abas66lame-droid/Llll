// قطعة ميزان «قسطاس» بالكيبل (طلب المستخدم 2026-12-11: «ميصير بأسلاك؟ الانترنت راح يكون حيل صعب ربطه ل600 عارضة»).
// لوحة WT32-ETH01 (ESP32 + منفذ شبكة RJ45، بالعراق باسم «ESP32-ETH01 Ethernet Module»). بلا واي فاي وبلا إعداد:
// تشبك الكيبل بسويچ شبكة المحل (نفس شبكة حاسبة قسطاس) وتاخذ عنوان وحدها (DHCP)، وقسطاس يلگاها وحده بنفس الطريقة («MIRSAD_SCALE?»).
// نفس كلام القطعة اللاسلكية بالضبط (GET /w و /info)، فبرنامج قسطاس ما تغيّر.
//
// الكهرباء: 5 فولت على رجل 5V و GND (شاحن موبايل كيبله مقصوص، أو مقسّم PoE يطلّع 5 فولت). اللوحة ما تاخذ كهرباء من كيبل الشبكة وحدها.
// التوصيل (لحد 5 علّاگات على اللوحة؛ الرجول الباقية مشغولة بالشبكة أو ما تصلح):
//   كل HX711: VCC → 3V3   GND → GND   SCK → IO4 (كلهم نفس الرجل)
//   DT: علّاگة 1 → IO14 · 2 → IO15 · 3 → IO32 (مكتوب CFG) · 4 → IO33 (مكتوب 485_EN) · 5 → IO2
//   خلية الوزن: أحمر E+ ، أسود E- ، أبيض A- ، أخضر A+
// تنزيل البرنامج (اللوحة ما بيها USB): وصلة USB-TTL (CP2102 أو CH340): TX الوصلة → RX0 ، RX → TX0 ، GND → GND ، 5V → 5V،
//   ورجل IO0 توصلها بـ GND وقت تشغيل الكهرباء (وضع التنزيل)، وبعد التنزيل تشيلها وتطفي وتشغّل.
#include <ETH.h>
#include <WebServer.h>
#include <WiFiUdp.h>

#define FW 6
const int PIN_SCK = 4, UDP_PORT = 47800, NMAX = 5;
const int DT_PINS[NMAX] = {14, 15, 32, 33, 2};
const int RING = 256;
const int32_t SAT_HI = 8388607, SAT_LO = -8388608, NOREAD = INT32_MIN;

WebServer web(80); WiFiUDP udp;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED, ringMux = portMUX_INITIALIZER_UNLOCKED;
String devId; volatile bool ethUp = false;
volatile uint32_t seqNo = 0, lastHx = 0, hxRate = 0; uint32_t rSeq[RING]; uint32_t rMs[RING]; int32_t rRaw[RING][NMAX];
int nCh = 0, chPin[NMAX];

// (FW 4، مراجعة 2026-12-08) علّاگة سلكها انفصل (رجل DT تبقى HIGH) كانت توگف كل العلّاگات بالقطعة: الانتظار «كلهم جاهزين» ما يخلص أبد.
// هسة اللي ما تجهز 300 ms تطلع من الانتظار (وتنكتب NOREAD حتى قسطاس يگول «ما يقرا» لهاي العلّاگة بس)، وكل 5 ثواني نشوف إذا رجعت.
bool alive[NMAX]; uint32_t lastRecheck = 0;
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


void onNet(arduino_event_id_t ev) {
  if (ev == ARDUINO_EVENT_ETH_GOT_IP) { ethUp = true; Serial.printf("eth ip %s\n", ETH.localIP().toString().c_str()); }
  else if (ev == ARDUINO_EVENT_ETH_DISCONNECTED || ev == ARDUINO_EVENT_ETH_STOP || ev == ARDUINO_EVENT_ETH_LOST_IP) { ethUp = false; Serial.println("eth down"); }
}
void setup() {
  pinMode(PIN_SCK, OUTPUT); digitalWrite(PIN_SCK, LOW);
  Serial.begin(115200);
  uint64_t mac = ESP.getEfuseMac(); char b[13];
  snprintf(b, sizeof b, "%02X%02X%02X%02X%02X%02X", (uint8_t)mac, (uint8_t)(mac >> 8), (uint8_t)(mac >> 16), (uint8_t)(mac >> 24), (uint8_t)(mac >> 32), (uint8_t)(mac >> 40));
  devId = String("ms-") + b;
  detectChannels(); Serial.printf("hooks: %d\n", nCh);
  xTaskCreatePinnedToCore(hxTask, "hx", 4096, nullptr, 2, nullptr, 1);
  Network.onEvent(onNet);
  ETH.begin(ETH_PHY_LAN8720, 1, 23, 18, 16, ETH_CLOCK_GPIO0_IN);   // WT32-ETH01: عنوان الـPHY 1، MDC 23، MDIO 18، كهرباء الـPHY 16، الساعة على IO0
  web.on("/", []() { web.send(200, "text/plain; charset=utf-8", "qistas scale (cable) " + devId); });
  web.on("/w", handleW);
  web.on("/info", []() { web.send(200, "application/json", "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"ap\":false,\"eth\":true,\"link\":" + (ETH.linkUp() ? ETH.linkSpeed() : 0) +
                                   ",\"hx\":" + (millis() - lastHx) + ",\"rate\":" + hxRate + ",\"ch\":" + nCh + "}"); });
  web.onNotFound([]() { web.send(404, "text/plain", "not found"); });
  web.begin(); udp.begin(UDP_PORT);
  Serial.printf("qistas scale (cable) %s fw %d\n", devId.c_str(), FW);
}

uint32_t downSince = 0;
void loop() {
  web.handleClient();
  int n = udp.parsePacket();   // قسطاس يدوّر على القطع بالشبكة: «MIRSAD_SCALE?» ← نجاوبه برقمنا
  if (n > 0) {
    char buf[32] = {0}; udp.read(buf, sizeof buf - 1);
    if (!strncmp(buf, "MIRSAD_SCALE?", 13)) {
      String r = "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"port\":80}";
      udp.beginPacket(udp.remoteIP(), udp.remotePort()); udp.print(r); udp.endPacket();
    }
  }
  // الكيبل انفصل أو السويچ انطفى أكثر من 10 دقايق: نعيد تشغيل القطعة (الوزن ما يضيع: قسطاس يعرف آخر قراءة ويكمّل)
  if (ethUp) downSince = 0; else if (!downSince) downSince = millis(); else if (millis() - downSince > 600000) ESP.restart();
  delay(2);
}
