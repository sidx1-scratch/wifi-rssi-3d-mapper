/*
  ESP32 — Wi-Fi beacon scanner
  Board: "ESP32 Dev Module" (or any ESP32 variant)

  Serial output protocol (identical to ESP8266 version):
    SCAN_BEGIN,millis,count
    AP,bssid,channel,rssi
    SCAN_END

  Does NOT connect to any access point and does NOT capture data traffic.
  ESP32 supports 2.4 GHz Wi-Fi (and 5 GHz on some modules).
*/

#include <WiFi.h>
#include <WiFiUdp.h>

// Optional wireless mode. USB serial remains the default and its output is unchanged.
static const bool ENABLE_WIFI = false;
static const bool SINGLE_CHANNEL_SCAN = false;
static const uint8_t SCAN_CHANNEL = 1;
static const unsigned long SCAN_INTERVAL_MS = 200; // gap after a sweep; the radio time dominates
static const uint32_t DWELL_MS_PER_CHANNEL = 120;
static const char WIFI_SSID[] = "CHANGE_ME";
static const char WIFI_PASSWORD[] = "CHANGE_ME";
static const char DEVICE_ID[] = "ESP32-01";
static const char DESTINATION_PC[] = "192.168.1.100";
static const uint16_t DESTINATION_PORT = 5005;

unsigned long lastScan = 0;
unsigned long sequence = 0;
WiFiUDP udp;

void setup() {
  Serial.begin(115200);
  delay(250);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  WiFi.setSleep(false);
  delay(100);

  if (ENABLE_WIFI) {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    unsigned long started = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - started < 15000) delay(100);
    if (WiFi.status() == WL_CONNECTED) udp.begin(DESTINATION_PORT);
  }

  // Start the first scan immediately.
  lastScan = millis() - SCAN_INTERVAL_MS;

  Serial.println("READY,ESP32_WIFI_SCANNER");
}

void loop() {
  const unsigned long now = millis();

  if (now - lastScan >= SCAN_INTERVAL_MS) {
    lastScan = now;

    // Active scan. 120 ms/channel hears typical 100 ms beacons without the old 300 ms dwell.
    int found = SINGLE_CHANNEL_SCAN
      ? WiFi.scanNetworks(false, false, false, DWELL_MS_PER_CHANNEL, SCAN_CHANNEL)
      : WiFi.scanNetworks(false, false, false, DWELL_MS_PER_CHANNEL);

    if (ENABLE_WIFI && WiFi.status() == WL_CONNECTED) {
      udp.beginPacket(DESTINATION_PC, DESTINATION_PORT);
      udp.printf("{\"v\":1,\"type\":\"SCAN_DATA\",\"device_id\":\"%s\",\"seq\":%lu,\"ts_ms\":%lu,\"mode\":\"mobile\",\"aps\":[", DEVICE_ID, sequence++, millis());
    }

    Serial.printf("SCAN_BEGIN,%lu,%d\n", millis(), found);

    if (found > 0) {
      for (int i = 0; i < found; i++) {
        String bssid = WiFi.BSSIDstr(i);
        const int channel = WiFi.channel(i);
        const int rssi = WiFi.RSSI(i);

        Serial.printf(
          "AP,%s,%d,%d\n",
          bssid.c_str(),
          channel,
          rssi
        );
        if (ENABLE_WIFI && WiFi.status() == WL_CONNECTED) {
          if (i > 0) udp.print(",");
          udp.printf("{\"bssid\":\"%s\",\"channel\":%d,\"rssi\":%d}", bssid.c_str(), channel, rssi);
        }
      }
    }

    Serial.println("SCAN_END");
    if (ENABLE_WIFI && WiFi.status() == WL_CONNECTED) {
      udp.println("]}");
      udp.endPacket();
    }

    WiFi.scanDelete();
  }

  delay(10);
}
