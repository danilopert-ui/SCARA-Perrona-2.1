# Demostración de la IA en el ESP32-S3

Proyecto PlatformIO independiente: crea la red `SCARA_IA_DEMO` (contraseña de demostración `perrona2026`; cámbiala si quieres), recibe latidos en `POST /heartbeat` y cada 500 ms ejecuta la red neuronal. `GET /ia` devuelve la clase, las probabilidades y el tiempo de inferencia en microsegundos.

1. Abre esta carpeta en VS Code con PlatformIO y súbela a la placa (motores apagados).
2. Conecta la PC a `SCARA_IA_DEMO`.
3. Desde `ia/`, ejecuta `python probar_enlace.py`: simula un enlace estable, degradado, un corte y la recuperación, y guarda `resultados_ia_esp32.csv`.
4. El monitor serie (115200 baudios) muestra la clase y los µs de cada inferencia.
