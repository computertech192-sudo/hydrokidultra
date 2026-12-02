#include <WiFi.h>
#include <HTTPClient.h>
#include "HX711.h"

// Update Wi-Fi credentials and match your Flask server IP
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* SERVER_SIP_URL = "http://192.168.68.109:5000/api/sip";

// HX711 pins connected to ESP32
#define DT_PIN 21
#define SCK_PIN 22

HX711 scale;

// Adjust after testing with a known water weight (1 g ≈ 1 ml)
float calibrationFactor = 420.0f;
float lastStableGrams = 0.0f;
const float MIN_SIP_GRAMS = 15.0f;
const float MIN_REFILL_GRAMS = 80.0f;

void connectWiFi() {
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nConnected! IP: " + WiFi.localIP().toString());
}

void sendEventToFlask(const char* eventType, float deltaMl, float currentWeightGrams) {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }
  HTTPClient http;
  http.begin(SERVER_SIP_URL);
  http.addHeader("Content-Type", "application/json");

  String payload = "{\"event\":\"" + String(eventType) +
                   "\",\"volume_ml\":" + String(deltaMl, 1) +
                   ",\"weight_g\":" + String(currentWeightGrams, 1) + "}";

  int httpCode = http.POST(payload);
  Serial.printf("POST %s -> HTTP %d\n", payload.c_str(), httpCode);
  http.end();
}

void setup() {
  Serial.begin(115200);
  connectWiFi();

  scale.begin(DT_PIN, SCK_PIN);
  scale.set_scale(calibrationFactor);
  delay(1000);
  scale.tare();
  lastStableGrams = 0.0f;
  Serial.println("Coaster scale ready.");
}

void loop() {
  if (scale.is_ready()) {
    float currentGrams = scale.get_units(5);
    if (currentGrams < 0) currentGrams = 0.0f;

    float sipDiff = lastStableGrams - currentGrams;
    float refillGain = currentGrams - lastStableGrams;

    if (sipDiff >= MIN_SIP_GRAMS) {
      sendEventToFlask("SIP", sipDiff, currentGrams);
      lastStableGrams = currentGrams;
    } else if (refillGain >= MIN_REFILL_GRAMS) {
      sendEventToFlask("REFILL", refillGain, currentGrams);
      lastStableGrams = currentGrams;
    } else if (fabs(currentGrams - lastStableGrams) < MIN_SIP_GRAMS) {
      lastStableGrams = currentGrams;
    }
  }
  delay(1000);
}