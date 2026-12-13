// Verificación en PC: compara la inferencia en C++ con la de Python
#include <cstdio>
#include <vector>
#include <chrono>
#include "ia_enlace.hpp"
int main() {
    FILE* fi = fopen("vectores.txt", "r"); int n; if (!fi || fscanf(fi, "%d", &n) != 1) return 1;
    double maxdif = 0; int iguales = 0;
    for (int k = 0; k < n; k++) {
        float f[6], pp[3], p[3];
        for (int i = 0; i < 6; i++) if (fscanf(fi, "%f", &f[i]) != 1) return 1;
        for (int i = 0; i < 3; i++) if (fscanf(fi, "%f", &pp[i]) != 1) return 1;
        uint8_t c = clasificarEnlace(f, p);
        int cpy = (pp[1] > pp[0] ? (pp[2] > pp[1] ? 2 : 1) : (pp[2] > pp[0] ? 2 : 0));
        for (int i = 0; i < 3; i++) { double d = p[i] - pp[i]; if (d < 0) d = -d; if (d > maxdif) maxdif = d; }
        iguales += (c == cpy);
    }
    // Prueba del registro de latidos: 17 latidos cada 350 ms, luego 1.2 s sin latido
    IAEnlace ia; uint32_t t = 0;
    for (int k = 0; k < 17; k++) { ia.latido(t); t += 350; }
    ia.rssi(-24);
    float f[6]; ia.caracteristicas(t - 350 + 200, f);
    printf("features estable: media %.1f desv %.1f max %.1f tarde %.2f desde %.0f rssi %.0f -> clase %d\n", f[0], f[1], f[2], f[3], f[4], f[5], ia.inferir(t - 350 + 200));
    uint8_t cc = ia.inferir(t - 350 + 1800);  // primero inferir, luego leer prob
    printf("1.8 s sin latido -> clase %d (p_corte %.2f)\n", cc, ia.prob[2]);
    // Tiempo de inferencia en esta PC
    float g[6] = {600, 300, 1300, 0.1f, 400, -29}, p[3]; volatile uint8_t c = 0;
    auto t0 = std::chrono::high_resolution_clock::now();
    for (int k = 0; k < 1000000; k++) { g[4] = 400 + (k % 100); c = clasificarEnlace(g, p); }
    auto t1 = std::chrono::high_resolution_clock::now();
    printf("vectores %d, misma clase %d, max |dif prob| %.2e, %.0f ns por inferencia (PC)\n", n, iguales, maxdif,
           std::chrono::duration<double, std::nano>(t1 - t0).count() / 1e6);
}
