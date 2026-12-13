# Firmware del robot (ESP32-S3)

Firmware de la PCB Perrona 2.1 (PlatformIO, framework Arduino, FreeRTOS). Es la versión **46.10**, la que se usó en el Foro de Mecatrónica 2026 con el punto de acceso en el canal 1.

## Credenciales Wi-Fi

El nombre y la contraseña de la red **no están en el repositorio**. Para compilar:

1. Copia `src/secretos_ejemplo.h` como `src/secretos.h`.
2. Escribe ahí el SSID y la contraseña (mínimo 8 caracteres).

`secretos.h` está en `.gitignore`, así que no se sube aunque hagas `git add .`.

## Estado de esta carpeta

Este código viene del **respaldo de recuperación** del proyecto, no de una copia completa de la instalación. `main.cpp` y `smooth_core.hpp` son los archivos reales; faltan los demás encabezados que `main.cpp` incluye:

`permiso_fisico.hpp`, `config_recorrido.hpp`, `regla_auto.hpp`, `regla_auto_467.hpp`, `auto_j2_468.hpp`, `config_auto.hpp`, `recuperacion_nc.hpp`, `comision_arranque.hpp`, `mantenimiento_local.hpp`, `movimiento_continuo.hpp`, `retirada_manual.hpp`, `velocidad_web.hpp`, `retirada_web.hpp`, `iman_web.hpp`.

Para compilar hay que copiarlos a `src/` desde la instalación real del equipo. No se fabricaron sustitutos. El `platformio.ini` se reconstruyó a partir de una captura y debe compararse con el original.

## Pines principales

| Señal | GPIO |
|---|---|
| STEP J1 / J2 / Z | 4 / 6 / 17 |
| DIR J1 / J2 / Z | 5 / 7 / 18 |
| ENABLE (bajo = habilitado) | 8 |
| Finales NC J1 / J2 / Z | 11 / 10 / 9 |
| Electroimán | 14 |

## Integración de la IA

Los cambios para agregar el clasificador del enlace están en [`../../ia/INTEGRACION_FIRMWARE.txt`](../../ia/INTEGRACION_FIRMWARE.txt). Para probar la IA sin tocar este firmware, usa [`../demo_ia_esp32`](../demo_ia_esp32).

> No operar con carga suspendida, sin soporte en Z o sin una parada física independiente. No insertar drivers con la alimentación conectada.
