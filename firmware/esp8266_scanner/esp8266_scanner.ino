/*
  ESP8266 NodeMCU (ESP-12E) — Wi-Fi beacon scanner
  Board: "NodeMCU 1.0 (ESP-12E Module)"

  Serial output protocol:
    SCAN_BEGIN,millis,count
    AP,bssid,channel,rssi
    SCAN_END

  Does NOT connect to any access point and does NOT capture data traffic.
  ESP8266 supports 2.4 GHz Wi-Fi only.
*/

#include <ESP8266WiFi.h>
#include <WiFiUdp.h>

// Optional wireless mode. USB serial remains the default and its output is unchanged.
static const bool ENABLE_WIFI = false;
static const bool SINGLE_CHANNEL_SCAN = false;
static const uint8_t SCAN_CHANNEL = 1;
static const unsigned long SCAN_INTERVAL_MS = 200; // gap after a sweep; the radio time dominates
static const char WIFI_SSID[] = "CHANGE_ME";
static const char WIFI_PASSWORD[] = "CHANGE_ME";
static const char DEVICE_ID[] = "ESP8266-01";
static const char DESTINATION_PC[] = "192.168.1.100";
static const uint16_t DESTINATION_PORT = 5005;

unsigned long lastScan = 0;
unsigned long sequence = 0;
WiFiUDP udp;

void setup() {
  Serial.begin(115200);
  delay(250);

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
  delay(100);

  if (ENABLE_WIFI) {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    unsigned long started = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - started < 15000) delay(100);
    if (WiFi.status() == WL_CONNECTED) udp.begin(DESTINATION_PORT);
  }

  // Start the first scan immediately.
  lastScan = millis() - SCAN_INTERVAL_MS;

  Serial.println("READY,ESP8266_WIFI_SCANNER");
}

void loop() {
  const unsigned long now = millis();

  if (now - lastScan >= SCAN_INTERVAL_MS) {
    lastScan = now;

    // Synchronous passive scan.
    int16_t found;
    if (SINGLE_CHANNEL_SCAN) {
      found = WiFi.scanNetworks(false, false, SCAN_CHANNEL);
    } else {
      found = WiFi.scanNetworks(false, false, 0);
    }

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

        yield();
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
