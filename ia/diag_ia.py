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

# ---------- 2. Diagrama de bloques electrónico ----------
fig, ax = plt.subplots(figsize=(13, 7.2), dpi=160); ax.set_xlim(0, 130); ax.set_ylim(0, 72); ax.axis("off")
caja(ax, 2, 55, 22, 13, "Fuente 12 V\nJack J1", "#FDE3E3", ROJO)
caja(ax, 34, 55, 24, 13, "LM2596 (PS1)\n12 V → 5 V", "#FFEBD2", NAR)
caja(ax, 34, 28, 24, 20, "ESP32-S3 · 240 MHz\nFreeRTOS · Wi-Fi AP\nIA: red 6-8-3\n(estado del enlace)", "#DDF3E6", VERDE)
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
plt.savefig("fig_bloques_ia.png", bbox_inches="tight", facecolor="white"); plt.close()

