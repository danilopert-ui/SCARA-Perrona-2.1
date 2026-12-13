# Robot SCARA Perrona 2.1

Robot SCARA de tres grados de libertad controlado por una **PCB propia con ESP32-S3**. Mueve piezas de acero con un electroimán, se opera por Wi-Fi desde la interfaz **Haru** en la PC y ejecuta en el microcontrolador una **red neuronal que vigila el enlace inalámbrico** (inferencia en el borde).

Proyecto final de *Microcomputadora, microprocesador y microcontrolador*, Ingeniería Mecatrónica, Instituto Tecnológico Superior de la Región de los Llanos (TecNM). Presentado en el Foro de Mecatrónica 2026.

<p align="center">
  <img src="docs/img/foro_robot.jpg" width="48%">
  <img src="docs/img/pcb_montada.jpg" width="42%">
</p>

## Equipo

- Ruben Alvarez Duran
- Samantha Elena Camacho Badillo
- Juan David Castruita Castañeda
- Angel Daniel Cisneros Perez

Docente: Osbaldo Aragón Banderas

## Características

| | |
|---|---|
| Configuración | R-P-R: J1 gira la columna, Z (husillo T8) sube y baja el carro, J2 es el codo |
| Brazos | L1 = 228 mm, L2 = 136.5 mm; carrera Z de 250 mm |
| Rangos | θ1 de 0 a 320°, θ2 de −150 a 170° |
| Reducciones | J1 23.91:1, J2 16:1 (poleas y bandas GT2) |
| Actuadores | 3 motores NEMA 17 con A4988 (CNC Shield V3) y electroimán de 5 V |
| Sensores | 3 finales de carrera NC, temperatura interna del ESP32, RSSI Wi-Fi |
| Controlador | ESP32-S3-DevKitC-1 a 240 MHz, FreeRTOS, punto de acceso Wi-Fi en el canal 1 |
| Alimentación | 12 V / 5 A; LM2596 para 5 V; consumo típico estimado de ≈ 7.6 W |
| Protecciones | Watchdog de 2.5 s sin latido, finales NC, corte a 75 °C, caída de tensión, STOP sin rearme automático |
| IA | Red 6-8-3 que clasifica el enlace en estable, degradado o corte y pospone órdenes antes de que dispare el watchdog |

## Diagrama de bloques

![Diagrama de bloques](ia/figuras/fig_bloques_ia.png)

## Estructura del repositorio

```
firmware/
  perrona_2.1/      Firmware del robot (PlatformIO); credenciales fuera del repositorio
  demo_ia_esp32/    Demostración independiente de la IA en la PCB
haru/               Interfaz de control en Python
ia/                 Entrenamiento, exportación a C++, pruebas y resultados del modelo
calculos/           Cinemática, Jacobiano, dinámica, calibración y figuras del informe
docs/               Informe técnico final, ficha técnica, memoria técnica y fotos
  actividades/      Memoria de cálculo de la PCB (U2A2) y comunicación serie (U3A4)
```

Cada carpeta tiene su propio README con instrucciones.

## Resultados principales

- PCB verificada: 11 salidas y 4 entradas hasta el encabezado del shield, sin cortos; 5.03 V en el riel lógico y 12.89 V en VMOT.
- Homing de doble aproximación en los tres ejes y secuencia automática de recogida y entrega con el electroimán, demostrada en el foro.
- Al cambiar el punto de acceso del canal 6 al canal 1, el ping pasó de 157 ms de promedio con 8.33 % de pérdida a 12 ms con 0 % de pérdida.
- IA: 89.9 % de exactitud en el conjunto de prueba (86.9 % con una regla manual). Avisa del 96.7 % de los cortes, en promedio 1.42 s antes del watchdog. El código C++ coincide con el modelo de Python en 452 de 452 casos. Detalles en [`ia/`](ia/).

## Documentos

- [Informe técnico final (U4A1)](docs/Informe_Tecnico_Final_SCARA_Perrona_2.1.docx)
- [Ficha técnica del sistema embebido (U4A3)](docs/Ficha_Tecnica_SCARA_Perrona_2.1_IA.docx)
- [Memoria técnica de Perrona 2.1 Haru Edition](docs/Memoria_Tecnica_Perrona_2.1_Haru_Edition.pdf)

## Estado y pendientes

- El firmware y Haru provienen del respaldo de recuperación del proyecto. Faltan algunos encabezados y módulos de la instalación real, listados en sus README.
- Falta medir en la PCB el tiempo de inferencia (estimado en ≈ 15 µs) y el consumo real.
- Hay que corregir en Haru la geometría (usa 260/185 mm en lugar de 228/136.5 mm) y la fórmula de reducción de J1 en el firmware.

## Créditos

El diseño mecánico base es el robot SCARA de [HowToMechatronics](https://howtomechatronics.com/projects/scara-robot-how-to-build-your-own-arduino-based-robot/) (Dejan Nedelkovski). Sus archivos CAD no se incluyen en este repositorio. El equipo sustituyó la pinza original por un electroimán y diseñó la electrónica, el firmware, la interfaz y el modelo de IA.
