# Genera ia_enlace.hpp con los pesos del modelo entrenado
import numpy as np
m = np.load("modelo.npz")
def arr(a, fmt="{:.8f}f"):
    return ", ".join(fmt.format(float(x)) for x in np.ravel(a))
W1 = m["W1"]          # 6 x 8
W2 = m["W2"]          # 8 x 3
h = f'''#pragma once
// ------------------------------------------------------------------
// IA embebida del SCARA Perrona 2.1: clasificación del estado del
// enlace Wi-Fi (0 Estable, 1 Degradado, 2 Corte en curso) a partir de
// los intervalos entre latidos de Haru y el RSSI de la estación.
// Red neuronal 6-8-3 (tanh + softmax), 83 parámetros, sin bibliotecas.
// Generado automáticamente por exportar.py; no editar los pesos a mano.
// ------------------------------------------------------------------
#include <math.h>
#include <stdint.h>

namespace IAModelo {{
constexpr int N_ENT = 6, N_OCULTA = 8, N_CLASES = 3, VENTANA = 16;
constexpr float UMBRAL_TARDE_MS = 700.0f;
// Normalización (StandardScaler sobre log1p de las latencias)
constexpr float MEDIA[N_ENT] = {{ {arr(m["mean"])} }};
constexpr float ESCALA[N_ENT] = {{ {arr(m["scale"])} }};
// Capa oculta: W1[entrada][neurona]
constexpr float W1[N_ENT][N_OCULTA] = {{ {", ".join("{" + arr(r) + "}" for r in W1)} }};
constexpr float B1[N_OCULTA] = {{ {arr(m["b1"])} }};
// Capa de salida: W2[neurona][clase]
constexpr float W2[N_OCULTA][N_CLASES] = {{ {", ".join("{" + arr(r) + "}" for r in W2)} }};
constexpr float B2[N_CLASES] = {{ {arr(m["b2"])} }};
}}

// Clasifica un vector de características ya calculado.
// f = {{media_ms, desv_ms, max_ms, fraccion_tarde, desde_ultimo_ms, rssi_dbm}}
inline uint8_t clasificarEnlace(const float f[6], float prob[3]) {{
    using namespace IAModelo;
    float x[N_ENT];
    for (int i = 0; i < N_ENT; i++) {{
        float v = f[i];
        if (i == 0 || i == 1 || i == 2 || i == 4) v = log1pf(v);       // mismas transformaciones que en Python
        x[i] = (v - MEDIA[i]) / ESCALA[i];
    }}
    float h[N_OCULTA];
    for (int j = 0; j < N_OCULTA; j++) {{
        float s = B1[j];
        for (int i = 0; i < N_ENT; i++) s += x[i] * W1[i][j];
        h[j] = tanhf(s);
    }}
    float z[N_CLASES], zmax = -1e30f;
    for (int k = 0; k < N_CLASES; k++) {{
        float s = B2[k];
        for (int j = 0; j < N_OCULTA; j++) s += h[j] * W2[j][k];
        z[k] = s; if (s > zmax) zmax = s;
    }}
    float suma = 0; uint8_t mejor = 0;
    for (int k = 0; k < N_CLASES; k++) {{ prob[k] = expf(z[k] - zmax); suma += prob[k]; }}
    for (int k = 0; k < N_CLASES; k++) {{ prob[k] /= suma; if (prob[k] > prob[mejor]) mejor = k; }}
    return mejor;
}}

// Lleva el registro de latidos y calcula las características en el ESP32.
class IAEnlace {{
public:
    // Llamar cada vez que llega un latido válido (/heartbeat o /exchange).
    void latido(uint32_t ms) {{ t[i_] = ms; i_ = (i_ + 1) % (IAModelo::VENTANA + 1); if (n_ < IAModelo::VENTANA + 1) n_++; }}
    // Registrar el RSSI de la estación (dBm) cada vez que se infiere; se promedian las últimas 4 lecturas (2 s).
    void rssi(float dbm) {{ r[j_] = dbm; j_ = (j_ + 1) % 4; if (m_ < 4) m_++; }}
    bool listo() const {{ return n_ == IAModelo::VENTANA + 1; }}
    // Calcula las 6 características en el instante 'ahora' (ms). Devuelve false si aún no hay ventana completa.
    bool caracteristicas(uint32_t ahora, float f[6]) const {{
        if (!listo()) return false;
        const int N = IAModelo::VENTANA;
        float iv[IAModelo::VENTANA], suma = 0, maximo = 0; int tarde = 0;
        int k0 = i_;                                         // el más antiguo
        for (int k = 0; k < N; k++) {{
            uint32_t a = t[(k0 + k) % (N + 1)], b = t[(k0 + k + 1) % (N + 1)];
            iv[k] = float(b - a);
            suma += iv[k]; if (iv[k] > maximo) maximo = iv[k]; if (iv[k] > IAModelo::UMBRAL_TARDE_MS) tarde++;
        }}
        float media = suma / N, var = 0;
        for (int k = 0; k < N; k++) var += (iv[k] - media) * (iv[k] - media);   // dos pasadas: más precisa en float
        var /= N;
        uint32_t ultimo = t[(i_ + N) % (N + 1)];
        float rs = 0; for (int k = 0; k < m_; k++) rs += r[k];
        f[0] = media; f[1] = sqrtf(var > 0 ? var : 0); f[2] = maximo; f[3] = float(tarde) / N;
        f[4] = float(ahora - ultimo); f[5] = m_ ? rs / m_ : -30.0f;
        return true;
    }}
    // Ejecuta la inferencia; guarda clase, probabilidades y tiempo de cálculo.
    uint8_t inferir(uint32_t ahora) {{
        float f[6];
        if (!caracteristicas(ahora, f)) {{ clase = 0; valido = false; return clase; }}
        clase = clasificarEnlace(f, prob); valido = true;
        return clase;
    }}
    uint8_t clase = 0; bool valido = false; float prob[3] = {{1, 0, 0}};
private:
    uint32_t t[IAModelo::VENTANA + 1] = {{0}}; int i_ = 0, n_ = 0;
    float r[4] = {{0}}; int j_ = 0, m_ = 0;
}};
'''
open("ia_enlace.hpp", "w").write(h)
print("ok", W1.shape, W2.shape)
