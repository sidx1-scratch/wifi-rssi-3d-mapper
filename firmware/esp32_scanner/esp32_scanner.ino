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

static const unsigned long SCAN_INTERVAL_MS = 7000;

unsigned long lastScan = 0;

void setup() {
  Serial.begin(115200);
  delay(250);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);

  // Start the first scan immediately.
  lastScan = millis() - SCAN_INTERVAL_MS;

  Serial.println("READY,ESP32_WIFI_SCANNER");
}

void loop() {
  const unsigned long now = millis();

  if (now - lastScan >= SCAN_INTERVAL_MS) {
    lastScan = now;

    // Synchronous scan (all channels, passive).
    const int found = WiFi.scanNetworks(
      false,  // synchronous scan
      false   // exclude hidden networks
    );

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
      }
    }

    Serial.println("SCAN_END");

    WiFi.scanDelete();
  }

  delay(10);
}
