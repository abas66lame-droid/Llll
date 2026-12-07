// ميزان مِرصاد — علّاگة وحدة (طلب المستخدم 2026-12-07: «لازم نبدي نجرب الميزان»).
// القطعة غبية عن قصد: تقرا الوزن الخام من HX711 عشر مرات بالثانية وتنطيه لمِرصاد على الشبكة. كل الحساب (كم علبة، طلعت/رجعت،
// وزن العلبة) يصير ببرنامج مِرصاد على الحاسبة، فتصليح أي غلط ما يحتاج نعيد برمجة القطعة.
//
// التوصيل (ESP32 DevKit + HX711 + خلية وزن 1 كغم):
//   HX711 VCC → 3V3    HX711 GND → GND    HX711 DT → GPIO16    HX711 SCK → GPIO4
//   خلية الوزن: أحمر E+ ، أسود E- ، أبيض A- ، أخضر A+   (إذا الوزن يطلع بالسالب عادي: مِرصاد يتعامل وياه)
//
// أول تشغيل: القطعة تسوي شبكة واي فاي اسمها «Mirsad-Scale-XXXX» (الرمز 12345678). اتصل بيها من الموبايل، تفتح صفحة،
// اختار واي فاي المحل واكتب رمزه، وتنحفظ. بعدها تتصل وحدها كل مرة. حتى تغيّر الواي فاي: اضغط زر BOOT وخليه 5 ثواني والقطعة تشتغل.
// رمز واي فاي المحل ينحفظ داخل القطعة بس، ما ينرسل لأي مكان ولا ينكتب بالكود.
#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <WiFiUdp.h>
#include <Preferences.h>

#define FW 1
const int PIN_DT = 16, PIN_SCK = 4, PIN_BOOT = 0, UDP_PORT = 47800;
const int RING = 256;   // آخر 25 ثانية من القراءات (مِرصاد يسحبها كل ثلث ثانية، فما تضيع قراءة)

Preferences prefs; WebServer web(80); DNSServer dns; WiFiUDP udp;
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
String devId; bool apMode = false;
uint32_t seqNo = 0; uint32_t rSeq[RING]; uint32_t rMs[RING]; int32_t rRaw[RING];

bool readHX(int32_t &out) {
  uint32_t t0 = millis();
  while (digitalRead(PIN_DT)) { if (millis() - t0 > 300) return false; delay(1); }
  uint32_t v = 0;
  portENTER_CRITICAL(&mux);
  for (int i = 0; i < 24; i++) { digitalWrite(PIN_SCK, HIGH); delayMicroseconds(1); v = (v << 1) | digitalRead(PIN_DT); digitalWrite(PIN_SCK, LOW); delayMicroseconds(1); }
  digitalWrite(PIN_SCK, HIGH); delayMicroseconds(1); digitalWrite(PIN_SCK, LOW); delayMicroseconds(1);   // القناة A بتكبير 128
  portEXIT_CRITICAL(&mux);
  if (v & 0x800000) v |= 0xFF000000;
  out = (int32_t)v; return true;
}

void handleW() {   // GET /w?since=N → القراءات اللي بعد N
  uint32_t since = web.hasArg("since") ? strtoul(web.arg("since").c_str(), nullptr, 10) : 0;
  String s = "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"seq\":" + seqNo + ",\"ms\":" + millis() + ",\"r\":[";
  bool first = true;
  uint32_t from = seqNo > RING ? seqNo - RING : 0; if (since > from) from = since;
  for (uint32_t q = from; q < seqNo; q++) { int k = q % RING; if (!first) s += ","; first = false; s += "[" + String(rSeq[k]) + "," + String(rMs[k]) + "," + String(rRaw[k]) + "]"; }
  s += "]}";
  web.send(200, "application/json", s);
}

const char *PAGE_HEAD = "<!doctype html><html dir=rtl lang=ar><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
  "<style>body{font:18px Tahoma,sans-serif;background:#0b1a36;color:#eaf2ff;padding:16px}input,select,button{font:inherit;width:100%;padding:12px;margin:6px 0;border-radius:10px;border:0}"
  "button{background:#35c8ff;font-weight:bold}</style><h2>⚖️ ميزان مِرصاد</h2>";

void handleSetup() {
  int n = WiFi.scanNetworks();
  String s = PAGE_HEAD; s += "<p>اختار واي فاي المحل واكتب رمزه:</p><form method=post action=/save><select name=s>";
  for (int i = 0; i < n; i++) s += "<option>" + WiFi.SSID(i) + "</option>";
  s += "</select><input name=p type=password placeholder='رمز الواي فاي'><button>حفظ واتصال</button></form><p style='color:#8fa6c8'>رقم القطعة: " + devId + "</p>";
  web.send(200, "text/html; charset=utf-8", s);
}
void handleSave() {
  prefs.putString("ssid", web.arg("s")); prefs.putString("pass", web.arg("p"));
  web.send(200, "text/html; charset=utf-8", String(PAGE_HEAD) + "<p>✓ انحفظ. القطعة تعيد تشغيل نفسها وتتصل بالواي فاي. ارجع لمِرصاد على الحاسبة.</p>");
  delay(1500); ESP.restart();
}

void startAP() {
  apMode = true; WiFi.mode(WIFI_AP_STA);
  WiFi.softAP(("Mirsad-Scale-" + devId.substring(devId.length() - 4)).c_str(), "12345678");
  dns.start(53, "*", WiFi.softAPIP());
  web.on("/", handleSetup); web.on("/save", HTTP_POST, handleSave); web.onNotFound(handleSetup);
}

void setup() {
  pinMode(PIN_SCK, OUTPUT); digitalWrite(PIN_SCK, LOW); pinMode(PIN_DT, INPUT); pinMode(PIN_BOOT, INPUT_PULLUP);
  Serial.begin(115200);
  uint64_t mac = ESP.getEfuseMac(); char b[13]; snprintf(b, sizeof b, "%04X%08X", (uint16_t)(mac >> 32), (uint32_t)mac); devId = String("ms-") + b;
  prefs.begin("mirsad", false);
  delay(200);
  bool reset = true;   // زر BOOT ماسوك 5 ثواني وقت التشغيل = نرجع لإعداد الواي فاي
  for (int i = 0; i < 50 && reset; i++) { if (digitalRead(PIN_BOOT)) reset = false; delay(100); }
  if (reset) { prefs.remove("ssid"); prefs.remove("pass"); }
  String ssid = prefs.getString("ssid", ""), pass = prefs.getString("pass", "");
  if (ssid.length()) {
    WiFi.mode(WIFI_STA); WiFi.setSleep(false); WiFi.begin(ssid.c_str(), pass.c_str());
    for (int i = 0; i < 60 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  }
  if (WiFi.status() != WL_CONNECTED) startAP();
  web.on("/w", handleW);
  web.on("/info", []() { web.send(200, "application/json", "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"ap\":" + (apMode ? "true" : "false") + ",\"rssi\":" + WiFi.RSSI() + "}"); });
  web.begin(); udp.begin(UDP_PORT);
  Serial.printf("mirsad scale %s fw %d ip %s ap %d\n", devId.c_str(), FW, (apMode ? WiFi.softAPIP() : WiFi.localIP()).toString().c_str(), apMode);
}

uint32_t lastWifi = 0;
void loop() {
  int32_t v;
  if (readHX(v)) { int k = seqNo % RING; rSeq[k] = seqNo; rMs[k] = millis(); rRaw[k] = v; seqNo++; }
  web.handleClient();
  if (apMode) dns.processNextRequest();
  int n = udp.parsePacket();   // مِرصاد يدوّر على القطع بالشبكة: «MIRSAD_SCALE?» ← نجاوبه برقمنا
  if (n > 0) {
    char buf[32] = {0}; udp.read(buf, sizeof buf - 1);
    if (!strncmp(buf, "MIRSAD_SCALE?", 13)) {
      String r = "{\"id\":\"" + devId + "\",\"fw\":" + FW + ",\"port\":80}";
      udp.beginPacket(udp.remoteIP(), udp.remotePort()); udp.print(r); udp.endPacket();
    }
  }
  if (!apMode && WiFi.status() != WL_CONNECTED && millis() - lastWifi > 10000) { lastWifi = millis(); WiFi.reconnect(); }   // الواي فاي قطع: يرجع وحده
}
