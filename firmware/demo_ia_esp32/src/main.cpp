// ------------------------------------------------------------------
// Demostración de inferencia en el borde - SCARA Perrona 2.1
// El ESP32-S3 crea su punto de acceso (canal 1), recibe latidos por
// POST /heartbeat como lo hace Haru y cada 500 ms clasifica el enlace:
//   0 ESTABLE · 1 DEGRADADO · 2 CORTE (antes de que dispare el watchdog)
// GET /ia devuelve la clase, las probabilidades y el tiempo de cálculo.
// ------------------------------------------------------------------
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <esp_wifi.h>
#include "ia_enlace.hpp"

const char* SSID = "SCARA_IA_DEMO";
const char* PASS = "perrona2026";
const uint8_t LED = 14;                 // opcional: GPIO 14 (MAGNET) solo si el electroimán está DESCONECTADO
const bool USAR_LED = false;

WebServer server(80);
IAEnlace ia;
const char* NOMBRE[3] = {"ESTABLE", "DEGRADADO", "CORTE"};
uint32_t tInferencia = 0, usInferencia = 0, latidos = 0;

float rssiEstacion() {                   // RSSI de la PC conectada al punto de acceso
    wifi_sta_list_t lista;
    if (esp_wifi_ap_get_sta_list(&lista) == ESP_OK && lista.num > 0) return lista.sta[0].rssi;
    return -90.0f;
}

void latidoWeb() {                       // igual que /heartbeat del firmware del robot
    ia.latido(millis()); latidos++;
    server.send(200, "text/plain", "ok");
}

void iaWeb() {
    String j = "{\"clase\":" + String(ia.clase) + ",\"nombre\":\"" + NOMBRE[ia.clase] + "\",\"p\":[" +
               String(ia.prob[0], 3) + "," + String(ia.prob[1], 3) + "," + String(ia.prob[2], 3) +
               "],\"us\":" + String(usInferencia) + ",\"valido\":" + (ia.valido ? "true" : "false") +
               ",\"latidos\":" + String(latidos) + "}";
    server.send(200, "application/json", j);
}

void setup() {
    Serial.begin(115200);
    delay(1500);
    if (USAR_LED) { pinMode(LED, OUTPUT); digitalWrite(LED, LOW); }
    WiFi.softAP(SSID, PASS, 1, 0, 1);                 // canal 1, una sola estación
    server.on("/heartbeat", HTTP_POST, latidoWeb);
    server.on("/ia", HTTP_GET, iaWeb);
    server.begin();
    Serial.printf("IA enlace lista. AP %s en %s\n", SSID, WiFi.softAPIP().toString().c_str());
}

void loop() {
    server.handleClient();
    if (millis() - tInferencia >= 500) {             // inferencia cada 500 ms
        tInferencia += 500;
        ia.rssi(rssiEstacion());
        uint32_t t0 = micros();
        uint8_t c = ia.inferir(millis());
        usInferencia = micros() - t0;
        if (USAR_LED) digitalWrite(LED, c == 2);
        if (ia.valido)
            Serial.printf("t=%7lu ms  %-9s  p=[%.2f %.2f %.2f]  %lu us\n", (unsigned long)millis(), NOMBRE[c],
                          ia.prob[0], ia.prob[1], ia.prob[2], (unsigned long)usInferencia);
    }
}
