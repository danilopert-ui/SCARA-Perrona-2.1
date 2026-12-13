import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
plt.rcParams["font.family"] = "DejaVu Sans"
ROJO, NAR, AZUL, VERDE, MOR, GRIS = "#D64545", "#E08A1E", "#2F6FD0", "#2E9E5B", "#8A4FC7", "#666666"

def caja(ax, x, y, w, h, t, fc, ec, fs=9.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2", fc=fc, ec=ec, lw=2))
    ax.text(x + w/2, y + h/2, t, ha="center", va="center", fontsize=fs, linespacing=1.35)
def flecha(ax, x1, y1, x2, y2, c, t=None, tx=None, ty=None, both=False):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="<|-|>" if both else "-|>", color=c, lw=2.2, mutation_scale=14))
    if t: ax.text(tx, ty, t, fontsize=8.5, color=c, weight="bold", ha="center", bbox=dict(fc="white", ec="none", pad=0.5))

# ---------- 1. Marcos DH (vista frontal) ----------
fig, ax = plt.subplots(figsize=(12, 6.2), dpi=160)
L1, L2, H0, dz = 228, 136.5, 250, 70
zc = H0 - dz
ax.add_patch(Rectangle((-80, -14), 160, 14, color="#9A9A9A"))
ax.plot([0, 0], [0, 330], color="#B0B0B0", lw=12)
ax.plot([0, L1], [zc + 40, zc + 40], color="#9AA3AD", lw=11, solid_capstyle="round")
ax.plot([L1, L1 + L2], [zc + 15, zc + 15], color=NAR, lw=11, solid_capstyle="round")
ax.plot([L1 + L2, L1 + L2], [zc + 15, zc], color="k", lw=4)
ax.add_patch(Rectangle((L1 + L2 - 14, zc - 12), 28, 12, color="#8C8C96"))
ax.text(L1 + L2 + 20, zc - 26, "electroimán", fontsize=8.5, color="#444")
def marco(o, n, dx=-38, dy=8, t=45):
    ax.annotate("", xy=(o[0] + t, o[1]), xytext=o, arrowprops=dict(arrowstyle="-|>", color="#D62728", lw=2.2))
    ax.annotate("", xy=(o[0], o[1] + t), xytext=o, arrowprops=dict(arrowstyle="-|>", color="#1F55C9", lw=2.2))
    ax.plot(*o, marker="o", ms=8, mfc="white", mec="#2CA02C", mew=2); ax.plot(*o, marker="x", ms=5, color="#2CA02C", mew=2)
    ax.text(o[0] + t + 3, o[1] - 3, f"x{n}", color="#D62728", fontsize=10, weight="bold", va="top")
    ax.text(o[0] - 4, o[1] + t + 2, f"z{n}", color="#1F55C9", fontsize=10, weight="bold", ha="right")
    ax.text(o[0] + dx, o[1] + dy, "{" + n + "}", fontsize=12, weight="bold")
marco((0, 0), "0", -45, 12); marco((0, H0), "1", -45, 10); marco((L1, zc + 40), "2", -40, 14); marco((L1 + L2, zc), "3", 12, -24)
def cota_h(x1, x2, y, t, c):
    ax.annotate("", xy=(x2, y), xytext=(x1, y), arrowprops=dict(arrowstyle="<->", color=c)); ax.text((x1 + x2)/2, y + 6, t, ha="center", color=c, weight="bold", fontsize=10)
def cota_v(x, y1, y2, t, c):
    ax.annotate("", xy=(x, y2), xytext=(x, y1), arrowprops=dict(arrowstyle="<->", color=c)); ax.text(x - 8, (y1 + y2)/2, t, ha="right", va="center", color=c, weight="bold", fontsize=10)
cota_h(0, L1, 330, "L₁ = a₂ = 228 mm", "#5A6470"); cota_h(L1, L1 + L2, 330, "L₂ = a₃ = 136.5 mm", NAR)
cota_v(-95, 0, H0, "d₁ = H₀ = 250 mm\n(efector con Z en HOME)", GRIS); cota_v(-95, H0, zc + 40, "d₂ = −d_Z\n(variable)", VERDE)
ax.text(0, -40, "θ₁: giro de toda la columna (J1)", ha="center", color="#B22222", style="italic")
ax.text(L1, zc - 40, "θ₂ (J2)", ha="center", color="#B22222", style="italic")
ax.text(-180, -75, "Todos los ejes z son verticales (α = 0). y entra a la página. Las alturas de los marcos {2} y {3} se dibujan separadas solo para claridad.", fontsize=8.5, color="#333")
ax.set_xlim(-240, 470); ax.set_ylim(-90, 370); ax.set_aspect("equal"); ax.axis("off")
ax.set_title("Asignación de marcos Denavit-Hartenberg del SCARA Perrona 2.1 (θ₁ = θ₂ = 0)", fontsize=12, weight="bold", color="#1A1A1A")
plt.savefig("fig_dh.png", bbox_inches="tight", facecolor="white"); plt.close()

# ---------- 2. Diagrama de bloques electrónico ----------
fig, ax = plt.subplots(figsize=(13, 7.2), dpi=160); ax.set_xlim(0, 130); ax.set_ylim(0, 72); ax.axis("off")
caja(ax, 2, 55, 22, 13, "Fuente 12 V\nJack J1", "#FDE3E3", ROJO)
caja(ax, 34, 55, 24, 13, "LM2596 (PS1)\n12 V → 5 V", "#FFEBD2", NAR)
caja(ax, 34, 28, 24, 20, "ESP32-S3\nDevKitC-1\n240 MHz · FreeRTOS\nPunto de acceso Wi-Fi", "#DDF3E6", VERDE)
caja(ax, 72, 40, 26, 28, "CNC Shield V3\nA4988 X (J1): 0.49 V\nA4988 Y (J2): 0.50 V\nA4988 A (Z): 0.75 V\nPull-up 5.5 kΩ RST/SLP", "#DFE9FB", AZUL, 9)
caja(ax, 106, 40, 22, 28, "3 × NEMA 17\nJ1 · J2 · Z\npaso completo", "#EDE2F8", MOR)
caja(ax, 72, 8, 26, 18, "Electroimán\nIRLZ44N (Q1)\nR1 100 Ω · R2 10 kΩ\nD1 1N5819", "#E7E7E7", GRIS, 9)
caja(ax, 106, 8, 22, 18, "Finales de carrera\nNC · J1, J2, Z\nGPIO 11 / 10 / 9", "#D8F1F2", "#1E9AA0", 9)
caja(ax, 2, 22, 24, 22, "PC · Haru\nPython (Tkinter,\nMatplotlib, pygame)\n+ control de\nvideojuego", "#F3F3F3", GRIS, 9)
flecha(ax, 24, 61.5, 34, 61.5, ROJO, "12 V", 29, 63.5)
ax.plot([13, 13, 85], [68.4, 71, 71], color=ROJO, lw=2.2); flecha(ax, 85, 71, 85, 68.6, ROJO)
ax.text(52, 71.6, "12 V potencia (JP1 → bornera del shield)", color=ROJO, fontsize=8.5, weight="bold")
flecha(ax, 46, 55, 46, 48.6, NAR, "5 V", 49, 51)
flecha(ax, 58, 60, 72, 60, NAR, "5 V lógica", 65, 62)
flecha(ax, 58, 42, 72, 48, VERDE, "STEP/DIR/EN", 65, 46.5)
flecha(ax, 98, 54, 106, 54, MOR)
flecha(ax, 58, 33, 72, 20, VERDE, "GPIO 14", 66, 27.5)
ax.plot([117, 117, 62], [26.6, 34, 34], color="#1E9AA0", lw=2.2); flecha(ax, 62, 34, 58.6, 34, "#1E9AA0"); ax.text(100, 35, "NC", color="#1E9AA0", fontsize=8.5, weight="bold")
flecha(ax, 26.4, 33, 33.6, 36, GRIS, both=True); ax.text(14, 46.5, "Wi-Fi HTTP\n192.168.4.1 · canal 1", fontsize=8.5, color=GRIS, weight="bold", ha="center")
ax.text(65, 2, "GND común entre la etapa de 12 V (GND2) y la de 5 V. STEP/DIR: J1 GPIO 4/5 · J2 GPIO 6/7 · Z GPIO 17/18 · ENABLE GPIO 8 (bajo = habilitado)",
        ha="center", fontsize=8.5, color="#444", style="italic")
plt.savefig("fig_bloques.png", bbox_inches="tight", facecolor="white"); plt.close()

# ---------- 3. Arquitectura de control y secuencia ----------
fig, ax = plt.subplots(figsize=(13, 6.4), dpi=160); ax.set_xlim(0, 130); ax.set_ylim(0, 64); ax.axis("off")
capas = [("PC · Haru (Python)", "Mando con joystick, poses HOME/recogida/entrega,\nplanificador por fases, gráfica 3D y registro", "#F3F3F3", GRIS),
         ("Wi-Fi / HTTP", "Sesión, latido (/heartbeat), órdenes /abs /seq /jog /home,\n/magnet, /stop, estado por GET /status", "#FFEBD2", NAR),
         ("ESP32-S3 · FreeRTOS", "Validación de órdenes, supervisor (watchdog 2.5 s, NC,\ntemperatura 75 °C, brownout), rampas y generación de pulsos", "#DDF3E6", VERDE),
         ("A4988 + motores", "Regulación de corriente por chopper;\npulsos STEP/DIR a paso completo", "#DFE9FB", AZUL)]
for k, (t, d, fc, ec) in enumerate(capas):
    y = 50 - k*14
    caja(ax, 2, y, 22, 10, t, fc, ec, 9.5); ax.text(28, y + 5, d, fontsize=8.8, va="center")
    if k < 3: flecha(ax, 13, y, 13, y - 3.6, ec)
x0 = 80
ax.text(x0 + 24, 62, "Secuencia de operación", ha="center", fontsize=11, weight="bold", color="#1A1A1A")
pasos = ["Conectar a la red del robot y armar", "HOMING Z → J1 → J2\n(doble aproximación a los NC)", "Guardar poses con el joystick\n(HOME, recogida, entrega)",
         "AUTO: planificación por fases\n(Z primero; J2 siempre solo)", "Recogida: bajar Z, electroimán ON, subir", "Entrega: bajar Z, electroimán OFF, subir → HOME"]
for k, p in enumerate(pasos):
    y = 52 - k*9.3
    caja(ax, x0, y, 48, 6.8, p, "#EDE2F8" if k in (4, 5) else "#FFFFFF", MOR if k in (4, 5) else "#888", 8.6)
    if k < 5: flecha(ax, x0 + 24, y, x0 + 24, y - 2.3, "#888")
ax.annotate("", xy=(x0 + 48.6, 27.5), xytext=(x0 + 48.6, 8.6), arrowprops=dict(arrowstyle="-|>", color=MOR, lw=1.8, connectionstyle="arc3,rad=-0.5"))
ax.text(x0 + 52, 20, "ciclo", color=MOR, fontsize=8.5, weight="bold")
plt.savefig("fig_control.png", bbox_inches="tight", facecolor="white"); plt.close()
