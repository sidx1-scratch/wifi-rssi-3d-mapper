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

static const unsigned long SCAN_INTERVAL_MS = 7000;

unsigned long lastScan = 0;

void setup() {
  Serial.begin(115200);
  delay(250);

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);

  // Start the first scan immediately.
  lastScan = millis() - SCAN_INTERVAL_MS;

  Serial.println("READY,ESP8266_WIFI_SCANNER");
}

void loop() {
  const unsigned long now = millis();

  if (now - lastScan >= SCAN_INTERVAL_MS) {
    lastScan = now;

    // Synchronous passive scan.
    const int16_t found = WiFi.scanNetworks(
      false,  // synchronous scan
      false,  // exclude hidden networks
      true    // passive scan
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

        yield();
      }
    }

    Serial.println("SCAN_END");

    WiFi.scanDelete();
  }

  delay(10);
}
