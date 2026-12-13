# IA en el borde: clasificador del enlace Wi-Fi

Red neuronal **6-8-3** (tanh en la capa oculta, softmax en la salida; 83 parámetros, 332 bytes) que corre en el ESP32-S3 cada 500 ms y clasifica el enlace con la PC en:

| Clase | Significado | Acción en el firmware |
|---|---|---|
| 0 | Estable | Ninguna |
| 1 | Degradado | Se reporta en `/status` |
| 2 | Corte en curso | Rechaza órdenes nuevas (`/abs`, `/seq`) con HTTP 409 antes de que dispare el watchdog de 2.5 s |

El watchdog y las demás protecciones no cambian: la IA solo agrega una capa preventiva.

## Entradas (las mide el propio ESP32)

1. Media de los últimos 16 intervalos entre latidos de Haru (ms)
2. Desviación estándar de esos intervalos (ms)
3. Intervalo máximo (ms)
4. Fracción de intervalos mayores a 700 ms
5. Tiempo desde el último latido (ms)
6. RSSI de la PC (dBm, promedio de 2 s)

## Datos de entrenamiento

No había registros de latidos del robot real, así que `entrenar.py` usa un **simulador del enlace** (estados estable, degradado y corte, con transiciones de Markov) calibrado con las mediciones de ping del equipo: canal 1 con 1/12/120 ms y 0 % de pérdida; canal 6 con 4/157/1360 ms y 8.33 % de pérdida. Se usaron sesiones independientes de 10 min para entrenamiento, validación y prueba.

## Resultados (conjunto de prueba, 22 560 muestras)

| Métrica | Red neuronal | Regla de umbrales |
|---|---|---|
| Exactitud | 89.9 % | 86.9 % |
| F1 macro | 0.71 | 0.67 |
| Sensibilidad a "corte" | 75.6 % | 62.2 % |
| Precisión en "corte" | 26.8 % | 24.9 % |
| Cortes avisados antes del watchdog | 96.7 % (151 cortes) | 100 % |
| Anticipación media | 1.42 s | 1.27 s |

La precisión en "corte" es baja (hay falsas alarmas). Se acepta porque la acción solo pospone órdenes y no detiene el robot.

![Matrices de confusión](figuras/fig_ia_confusion.png)
![Ejemplo de operación](figuras/fig_ia_ejemplo.png)

## Archivos

| Archivo | Función |
|---|---|
| `entrenar.py` | Simulador, conjuntos de datos, entrenamiento (scikit-learn) y métricas → `modelo.npz`, `resultados_ia.json` |
| `exportar.py` | Genera `ia_enlace.hpp` con los pesos en C++ |
| `ia_enlace.hpp` | Modelo y cálculo de características para el ESP32, sin bibliotecas externas |
| `figuras_ia.py`, `diag_ia.py` | Figuras de resultados y diagrama de bloques |
| `probar_enlace.py` | Prueba desde la PC contra la demostración en el ESP32 |
| `pruebas/` | Verificación en PC: el C++ da la misma clase que Python en 452 de 452 vectores (diferencia máxima de probabilidad 1×10⁻⁶) |
| `INTEGRACION_FIRMWARE.txt` | Cambios para agregar la IA al `main.cpp` del robot |

```bash
pip install -r requirements.txt
python entrenar.py && python exportar.py && python figuras_ia.py
cd pruebas && g++ -O2 -I.. prueba_host.cpp -o prueba_host && ./prueba_host
```

## Pendiente de medir en la PCB

- Tiempo de inferencia en el ESP32: estimado en **≈ 15 µs** por conteo de operaciones (en una PC: 0.17 µs). Lo reporta la demostración en el campo `us`.
- Resultado de `probar_enlace.py` con la placa real.
