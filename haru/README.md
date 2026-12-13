# Haru: interfaz de control en la PC

Aplicación en Python (Tkinter, Matplotlib y pygame) para operar el robot por Wi-Fi: movimiento manual con control de videojuego, poses enseñadas, rutina automática de recogida y entrega, y monitoreo de `/status`. Envía un latido a `/heartbeat` cada 0.35 s como mínimo.

| Archivo | Contenido |
|---|---|
| `control_fisico.py` | Ventana principal y lógica de operación (punto de entrada) |
| `api38.py` | Cliente HTTP del ESP32 (sesión, latido, órdenes) |
| `plan_haru_4610.py` | Planificador AUTO: Z sube antes de mover J2 |

## Estado

Igual que el firmware, viene del respaldo de recuperación. Para ejecutarlo faltan los módulos `plan_fisico.py`, `plan_haru_469.py` y `recuperar_nc.py` de la instalación real del equipo. La configuración (`config_33B.json`) se genera localmente y no se sube.

```bash
pip install -r requirements.txt
python control_fisico.py
```

Conecta la PC a la red del robot; la IP por defecto es `192.168.4.1`.
