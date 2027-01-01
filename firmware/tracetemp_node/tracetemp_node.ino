// TraceTemp sensor node for ESP32 with an SHT31 temperature and humidity sensor.
//
// Every minute it takes a sample and writes it to flash. Every five minutes it sends what it has.
// A sample is deleted only after the server accepted it, so a trip through a tunnel loses nothing.
//
// Libraries: "Adafruit SHT31 Library". Everything else ships with the ESP32 Arduino core 3.x.
// Copy config.example.h to config.h and fill it in.

#include <Adafruit_SHT31.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <mbedtls/md.h>
#include <time.h>

#include "config.h"

static const char *BUFFER_FILE = "/readings.ndjson";
static const char *REST_FILE = "/rest.ndjson";
static const uint32_t SAMPLE_MS = 60UL * 1000;
static const uint32_t SEND_MS = 5UL * 60 * 1000;
static const size_t MAX_BUFFER_BYTES = 900UL * 1024;  // about six days of samples
static const int BATCH = 100;

Adafruit_SHT31 sensor;
uint32_t lastSample = 0, lastSend = 0;

String hmacHex(const String &key, const String &body) {
  uint8_t out[32];
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), (const uint8_t *)key.c_str(), key.length(),
                  (const uint8_t *)body.c_str(), body.length(), out);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + 2 * i, "%02x", out[i]);
  return String(hex);
}

bool clockIsSet() { return time(nullptr) > 1700000000; }

float batteryPercent() {
  float volts = analogReadMilliVolts(BATTERY_PIN) * 2 / 1000.0;  // 1:2 divider, one lithium cell
  return constrain((volts - 3.3) / (4.2 - 3.3) * 100, 0, 100);
}

void takeSample() {
  float t = sensor.readTemperature(), h = sensor.readHumidity();
  // No reading is better than an invented one: the server reports the gap.
  if (isnan(t) || !clockIsSet()) return;
  File f = LittleFS.open(BUFFER_FILE, FILE_APPEND);
  if (!f) return;
  if (f.size() < MAX_BUFFER_BYTES) {
    time_t now = time(nullptr);
    char ts[25], line[160];
    strftime(ts, sizeof ts, "%Y-%m-%dT%H:%M:%SZ", gmtime(&now));
    if (isnan(h)) {
      snprintf(line, sizeof line, "{\"ts\":\"%s\",\"temperature\":%.2f,\"battery\":%.0f}", ts, t, batteryPercent());
    } else {
      snprintf(line, sizeof line, "{\"ts\":\"%s\",\"temperature\":%.2f,\"humidity\":%.1f,\"battery\":%.0f}", ts, t,
               constrain(h, 0.0f, 100.0f), batteryPercent());
    }
    f.println(line);
  }
  f.close();
}

// Sends the oldest samples. Returns true when there may be more.
bool sendBatch() {
  File f = LittleFS.open(BUFFER_FILE, FILE_READ);
  if (!f || f.size() == 0) return false;
  String body = String("{\"device\":\"") + DEVICE_SERIAL + "\",\"readings\":[";
  int count = 0;
  while (f.available() && count < BATCH) {
    String line = f.readStringUntil('\n');
    line.trim();
    if (!line.startsWith("{") || !line.endsWith("}")) continue;  // cut off by a power loss
    if (count++) body += ",";
    body += line;
  }
  body += "]}";
  size_t position = f.position();
  bool more = f.available();

  int status = 200;
  if (count) {
    WiFiClientSecure tls;
    tls.setCACert(ROOT_CA);
    HTTPClient http;
    http.begin(tls, String(SERVER_URL) + "/api/v1/ingest");
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device", DEVICE_SERIAL);
    http.addHeader("X-Signature", hmacHex(DEVICE_KEY, body));
    status = http.POST(body);
    http.end();
  }
  // 422 means these samples will never be accepted, so keeping them would block all later ones.
  if (status != 202 && status != 200 && status != 422) {
    f.close();
    return false;
  }
  f.seek(position);
  File rest = LittleFS.open(REST_FILE, FILE_WRITE);
  uint8_t chunk[256];
  while (size_t n = f.read(chunk, sizeof chunk)) rest.write(chunk, n);
  rest.close();
  f.close();
  LittleFS.remove(BUFFER_FILE);
  LittleFS.rename(REST_FILE, BUFFER_FILE);
  return more;
}

void setup() {
  Serial.begin(115200);
  LittleFS.begin(true);
  // Power was lost between remove and rename: the rest file is the buffer.
  if (!LittleFS.exists(BUFFER_FILE) && LittleFS.exists(REST_FILE)) LittleFS.rename(REST_FILE, BUFFER_FILE);
  Wire.begin();
  if (!sensor.begin(0x44)) Serial.println("SHT31 not found, check the wiring");
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, "pool.ntp.org", "time.google.com");
}

void loop() {
  uint32_t now = millis();
  if (now - lastSample >= SAMPLE_MS || lastSample == 0) {
    lastSample = now;
    takeSample();
  }
  if (now - lastSend >= SEND_MS || lastSend == 0) {
    lastSend = now;
    for (int i = 0; i < 10 && WiFi.status() == WL_CONNECTED && sendBatch(); i++) delay(50);
  }
  delay(200);
}
