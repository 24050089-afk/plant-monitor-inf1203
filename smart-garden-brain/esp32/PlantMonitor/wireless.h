#pragma once
#include <WiFi.h>
#include <Preferences.h>
#include <HWCDC.h>
#include <esp_random.h>
#include <mbedtls/md.h>
#include <lwip/sockets.h>

// USB-JTAG is only for local provisioning. UART0 remains available in wired mode.
#if ARDUINO_USB_CDC_ON_BOOT && ARDUINO_USB_MODE
#define setupUSB HWCDCSerial
#else
static HWCDC setupUSB;
#endif

namespace Link {
struct Credentials {
  char ssid[33], password[64], host[16], key[65];
};
Credentials cfg = {};
Preferences store;
WiFiClient client;
String input, usbInput, session;
uint32_t sent = 0, received = 0, lastRx = 0, nextAttempt = 0;
bool online = false, failed = false, enabled = false;
bool usbOverflow = false;
volatile uint8_t disconnectReason = 0;
unsigned long lastJoin = 0;
uint32_t attempts = 0;
void joinNetwork() {
  lastJoin = millis();
  ++attempts;
  WiFi.begin(cfg.ssid, cfg.password);
}

String hexText(const uint8_t *bytes, size_t n) {
  const char *digits = "0123456789abcdef";
  String out;
  out.reserve(2 * n);
  for (size_t i = 0; i < n; ++i) {
    out += digits[bytes[i] >> 4];
    out += digits[bytes[i] & 15];
  }
  return out;
}
bool isHex(const String &s) {
  for (size_t i = 0; i < s.length(); ++i) if (!isxdigit((unsigned char)s[i])) return false;
  return true;
}
bool decode(const String &s, char *out, size_t capacity) {
  if (s.length() % 2 || s.length() / 2 >= capacity || !isHex(s)) return false;
  for (size_t i = 0; i < s.length(); i += 2) {
    out[i/2] = strtol(s.substring(i, i+2).c_str(), nullptr, 16);
    if (!out[i/2]) return false;
  }
  return true;
}
bool save(const String &line) {
  int a = line.indexOf(',', 5), b = line.indexOf(',', a+1), c = line.indexOf(',', b+1);
  if (a <= 5 || b <= a || c <= b || line.length() != c+65) return false;
  Credentials next = {};
  String host = line.substring(b+1,c), key = line.substring(c+1);
  IPAddress ip;
  if (!decode(line.substring(5,a), next.ssid, sizeof(next.ssid)) ||
      !decode(line.substring(a+1,b), next.password, sizeof(next.password)) ||
      strlen(next.password)<8 || !ip.fromString(host) || ip.toString()!=host ||
      host.length()>=sizeof(next.host) || !isHex(key)) return false;
  host.toCharArray(next.host,sizeof(next.host));
  key.toCharArray(next.key,sizeof(next.key));
  return store.putBytes("config", &next, sizeof(next)) == sizeof(next);
}
void begin() {
  setupUSB.begin(115200);
  setupUSB.setTxTimeoutMs(20);
  if (!store.begin("plant-wifi",false)) return;
  enabled = store.getBytesLength("config")==sizeof(cfg) &&
            store.getBytes("config",&cfg,sizeof(cfg))==sizeof(cfg);
  if (!enabled) return;
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t info) {
    disconnectReason = info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  WiFi.setAutoReconnect(false);
  joinNetwork();
}
void provision(bool running) {
  for (int n=0;n<80 && setupUSB.available();++n) {
    char ch = setupUSB.read();
    if (ch == '\r') continue;
    if (ch != '\n') {
      if (usbInput.length()<300) usbInput += ch;
      else usbOverflow = true;
      continue;
    }
    if (!usbOverflow && usbInput == "INFO") {
      setupUSB.printf("PLANT-WIFI/1 %s %s %s status=%d reason=%u attempts=%lu ssid=%s host=%s\n",enabled?"configured":"wired",
                      online?"online":WiFi.status()==WL_CONNECTED?"wifi":"offline",
                      WiFi.localIP().toString().c_str(), (int)WiFi.status(),
                      (unsigned)disconnectReason, (unsigned long)attempts, cfg.ssid, cfg.host);
    } else if (!usbOverflow && !running &&
               (usbInput.startsWith("WIFI,") || usbInput == "WIRED")) {
      bool ok = usbInput == "WIRED" ? store.clear() : save(usbInput);
      setupUSB.println(ok ? "SAVED" : "ERROR");
      if (ok) { delay(250); ESP.restart(); }
    }
    usbInput = "";
    usbOverflow = false;
  }
}
String tag(const String &body) {
  uint8_t digest[32];
  const auto *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  if (!md || mbedtls_md_hmac(md, (const uint8_t*)cfg.key, 64,
           (const uint8_t*)body.c_str(),body.length(),digest)) {
    failed = true;
    return "";
  }
  return hexText(digest,32);
}
void transmit(const String &line) {
  if (failed) return;
  if (::send(client.fd(),line.c_str(),line.length(),MSG_DONTWAIT)!=(int)line.length()) failed = true;
}
void emit(const String &line) {
  if (!enabled) { Serial0.println(line); return; }
  if (!online || failed) return;
  String mac = tag("E|" + session + "|" + String(++sent) + "|" + line);
  transmit(mac + " " + line + "\n");
}
void disconnect() {
  online = false;
  client.stop();
  input = session = "";
  sent = received = 0;
  failed = false;
  nextAttempt = millis()+2000;
}
bool lost() {
  return failed || (client.fd()>=0 && (WiFi.status()!=WL_CONNECTED ||
          millis()-lastRx>2500 || !client.connected()));
}
bool poll(String &command) {
  if (client.fd()<0) {
    if (WiFi.status()!=WL_CONNECTED) {
      if (millis()-lastJoin >= 15000UL) {
        WiFi.disconnect(false, false);
        joinNetwork();
      }
      return false;
    }
    if ((int32_t)(millis()-nextAttempt)<0) return false;
    nextAttempt = millis()+3000;
    IPAddress host;
    if (!host.fromString(cfg.host) || !client.connect(host,8768,450)) return false;
    client.setNoDelay(true);
    lastRx = millis();
  }
  for (int i=0;i<512 && client.available();++i) {
    int ch = client.read();
    if (ch<0) break;
    if (ch!='\n') {
      if (ch<32 || ch>126 || input.length()>=113) { failed=true; return false; }
      input += (char)ch;
      continue;
    }
    String line = input;
    input = "";
    if (!session.length()) {
      if (line.length()!=32 || !isHex(line)) { failed=true; return false; }
      uint8_t nonce[16];
      esp_fill_random(nonce,sizeof(nonce));
      String device = hexText(nonce,sizeof(nonce));
      session = line + "|" + device;
      transmit(device + " " + tag("HELLO|" + session) + "\n");
      continue;
    }
    if (line.length()<66 || line[64]!=' ') { failed=true; return false; }
    String payload = line.substring(65);
    String mac = tag("P|" + session + "|" + String(++received) + "|" + payload);
    if (failed || mac.length()!=64) return false;
    uint8_t diff = 0;
    for (int j=0;j<64;++j) diff |= mac[j]^line[j];
    if (diff || millis()-lastRx>2500) { failed=true; return false; }
    lastRx = millis();
    online = true;
    if (payload == "PING") continue;
    command = payload;
    return true;
  }
  return false;
}
}
