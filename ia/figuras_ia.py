import json, numpy as np, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams["font.family"] = "DejaVu Sans"
R = json.load(open("resultados_ia.json")); m = np.load("modelo.npz")
src = open("entrenar.py").read(); src = src[:src.index("Xtr, ytr, _ = dataset")]; g = {}; exec(src, g)
import pickle
CL = ["Estable", "Degradado", "Corte"]
# Matrices de confusión (normalizadas por fila)
fig, ax = plt.subplots(1, 2, figsize=(11, 4.4))
for a, k, tit in ((ax[0], "modelo", "Red neuronal 6-8-3 (ESP32)"), (ax[1], "regla", "Regla manual de umbrales")):
    M = np.array(R[k]["matriz"], float); Mn = M / M.sum(1, keepdims=True)
    im = a.imshow(Mn, cmap="viridis", vmin=0, vmax=1)
    for i in range(3):
        for j in range(3):
            a.text(j, i, f"{Mn[i,j]*100:.0f} %\n({int(M[i,j])})", ha="center", va="center", fontsize=9, color="white" if Mn[i, j] < 0.6 else "black")
    a.set_xticks(range(3)); a.set_xticklabels(CL); a.set_yticks(range(3)); a.set_yticklabels(CL)
    a.set_xlabel("Clase predicha"); a.set_ylabel("Estado real del enlace" if k == "modelo" else "")
    a.set_title(f"{tit}\nexactitud {R[k]['exactitud']*100:.1f} % · F1 macro {R[k]['f1_macro']:.2f}", fontsize=10)
plt.colorbar(im, ax=ax, fraction=0.025)
plt.savefig("fig_ia_confusion.png", dpi=170, bbox_inches="tight"); plt.close()

# Ejemplo temporal en una sesión de prueba: reproduce el clasificador entrenado con los pesos exportados
W1, b1, W2, b2, mu, sd = m["W1"], m["b1"], m["W2"], m["b2"], m["mean"], m["scale"]
def clasif(f):
    x = np.array(f, float); x[[0, 1, 2, 4]] = np.log1p(x[[0, 1, 2, 4]]); x = (x - mu) / sd
    z = np.tanh(x @ W1 + b1) @ W2 + b2; p = np.exp(z - z.max()); return p / p.sum()
rng = np.random.default_rng(207); lleg, rssi, est = g["sesion"](600, rng)
tr = g["disparos"](lleg, 600)
ini = tr[(tr > 120) & (tr < 560)][0] - 70 if np.any((tr > 120) & (tr < 560)) else 200
T, P, E, D = [], [], [], []
for t0 in np.arange(ini, ini + 110, 0.5):
    f = g["caracteristicas"](lleg, rssi, t0)
    if f is None: continue
    T.append(t0 - ini); P.append(clasif(f)); E.append({"B": 0, "D": 1, "C": 2}[est[int(t0)]]); D.append(f[4])
T, P, E = np.array(T), np.array(P), np.array(E)
fig, ax = plt.subplots(3, 1, figsize=(12, 6.6), sharex=True, gridspec_kw={"height_ratios": [1, 1.3, 1]})
cols = ["#2E9E5B", "#E08A1E", "#D64545"]
for k in range(3):
    ax[0].fill_between(T, 0, 1, where=E == k, step="mid", color=cols[k], alpha=0.85, label=CL[k])
ax[0].set_yticks([]); ax[0].set_title("Estado real del enlace (simulación de prueba)", fontsize=10); ax[0].legend(ncol=3, fontsize=8, loc="upper right")
ax[1].stackplot(T, P.T, colors=cols, alpha=0.85, labels=[f"p({c})" for c in CL])
ax[1].set_ylabel("Probabilidad"); ax[1].set_title("Salida de la red neuronal en el ESP32 (cada 0.5 s)", fontsize=10); ax[1].legend(ncol=3, fontsize=8, loc="upper right")
lleg_v = lleg[(lleg >= ini) & (lleg <= ini + 110)] - ini
ax[2].vlines(lleg_v, 0, 1, color="#2F6FD0", lw=0.8)
for n_, t in enumerate(tr[(tr > ini) & (tr < ini + 110)] - ini):
    ax[2].axvline(t, color="#D64545", lw=2.2)
    if n_ == 0: ax[2].text(t - 1, 0.55, "disparos del watchdog", color="#D64545", fontsize=8, ha="right", bbox=dict(fc="white", ec="none"))
ax[2].set_yticks([]); ax[2].set_xlabel("Tiempo (s)"); ax[2].set_title("Latidos recibidos por el ESP32 (líneas azules)", fontsize=10)
plt.tight_layout(); plt.savefig("fig_ia_ejemplo.png", dpi=170); plt.close()
print("ok", ini)
