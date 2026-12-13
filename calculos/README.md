# Cálculos del informe técnico final

Scripts que generan los modelos y las figuras del informe U4A1 (cinemática, Jacobiano, dinámica, calibración y enlace Wi-Fi). Las figuras ya generadas están en `figuras/`.

| Script | Entrada → salida |
|---|---|
| `leer_step2.py` | Modelo STEP del robot → `step_parts/` (un STL por sólido) e `index.json` |
| `clasificar.py` | Agrupa los sólidos por eslabón → `clasificacion.json` |
| `inercias.py` | Masas, centros de masa e inercias por eslabón → `inercias.json` |
| `modelos.py` | Espacio de trabajo, error de geometría de Haru, Jacobiano, dinámica, calibración y Wi-Fi → `modelos.json` y figuras |
| `diagramas.py`, `plano.py` | Diagrama DH, diagrama de bloques, lazo de control y plano |

Los tres primeros necesitan el archivo STEP del diseño original de HowToMechatronics, que no se incluye por ser de terceros. `modelos.py` se puede ejecutar directamente con el `inercias.json` incluido.

```bash
pip install numpy matplotlib trimesh cadquery-ocp
python modelos.py
```

## Datos clave

- Brazos medidos en el CAD: L1 = 228 mm, L2 = 136.5 mm. Haru y el cartel usan 260/185 mm, lo que produce un error de visualización de 18 a 81 mm.
- Reducciones: J1 23.91:1, J2 16:1. El firmware calcula J1 como 1.98:1 por tener las etapas invertidas.
- Recorrido Z: 250 mm. Masa total estimada: 4.73 kg.
