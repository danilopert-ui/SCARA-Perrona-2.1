# Modelos del robot SCARA Perrona 2.1 (3 GDL: J1 rotacional, Z prismático, J2 rotacional)
import json, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
IN = json.load(open("inercias.json"))
R = {}

# ---------------- Parámetros ----------------
L1, L2 = 228.0, 136.5            # mm, CAD (STEP): 228.1 y 136.7
H0 = 250.0                       # mm, altura del efector con Z en HOME (valor de configuración de Haru)
TH1 = (0.0, 320.0); TH2 = (-150.0, 170.0); DZ = (0.0, 250.0)
L1h, L2h = 260.0, 185.0          # valores usados por la interfaz Haru
R["L1"], R["L2"] = L1, L2

def dh(t, d, a, al):
    ct, st, ca, sa = np.cos(t), np.sin(t), np.cos(al), np.sin(al)
    return np.array([[ct, -st*ca, st*sa, a*ct], [st, ct*ca, -ct*sa, a*st], [0, sa, ca, d], [0, 0, 0, 1]])

def fk(t1, dz, t2, l1=L1, l2=L2):
    T = dh(np.radians(t1), H0, 0, 0) @ dh(0, -dz, l1, 0) @ dh(np.radians(t2), 0, l2, 0)
    return T

def ik(x, y, z, codo=-1, l1=L1, l2=L2):
    c2 = (x*x + y*y - l1*l1 - l2*l2) / (2*l1*l2)
    if abs(c2) > 1: return None
    t2 = np.degrees(np.arctan2(codo*np.sqrt(1 - c2*c2), c2))
    t1 = np.degrees(np.arctan2(y, x) - np.arctan2(l2*np.sin(np.radians(t2)), l1 + l2*np.cos(np.radians(t2))))
    return (t1 % 360.0, H0 - z, t2)

# Validación: 5 configuraciones CD -> CI -> CD
pruebas = [(30, 50, -60), (90, 120, -90), (150, 0, 45), (210, 200, -120), (300, 80, 100)]
filas = []
for q in pruebas:
    p = fk(*q)[:3, 3]
    sol = ik(*p, codo=np.sign(q[2]) if q[2] != 0 else -1)
    p2 = fk(*sol)[:3, 3]
    filas.append(dict(q=q, p=p.round(2).tolist(), qi=np.round(sol, 3).tolist(), err=float(np.linalg.norm(p2 - p))))
R["pruebas_cin"] = filas

# ---------------- Espacio de trabajo ----------------
a1 = np.radians(np.arange(TH1[0], TH1[1] + 0.1, 1.0)); a2 = np.radians(np.arange(TH2[0], TH2[1] + 0.1, 1.0))
A1, A2 = np.meshgrid(a1, a2)
X = L1*np.cos(A1) + L2*np.cos(A1 + A2); Y = L1*np.sin(A1) + L2*np.sin(A1 + A2)
Xh = L1h*np.cos(A1) + L2h*np.cos(A1 + A2); Yh = L1h*np.sin(A1) + L2h*np.sin(A1 + A2)
rmin = np.sqrt(L1**2 + L2**2 + 2*L1*L2*np.cos(np.radians(170)))
R.update(r_max=L1 + L2, r_min=float(rmin), r_max_h=L1h + L2h, r_min_h=L1h - L2h)
fig, ax = plt.subplots(1, 2, figsize=(13, 5.6), gridspec_kw={"width_ratios": [1.15, 1]})
ax[0].scatter(Xh.ravel(), Yh.ravel(), s=0.4, c="#F2B8B8", rasterized=True, label="Modelo de Haru (260/185 mm)")
ax[0].scatter(X.ravel(), Y.ravel(), s=0.4, c="#2F6FD0", alpha=0.35, rasterized=True, label="Robot físico (CAD 228/136.5 mm)")
for rr, c, ls in ((L1 + L2, "#2F6FD0", "--"), (rmin, "#2F6FD0", ":"), (L1h + L2h, "#D64545", "--")):
    ax[0].add_patch(plt.Circle((0, 0), rr, fill=False, color=c, ls=ls, lw=1.3))
ax[0].plot(0, 0, "k+", ms=12)
ax[0].set_aspect("equal"); ax[0].grid(alpha=0.3); ax[0].set_xlabel("X (mm)"); ax[0].set_ylabel("Y (mm)")
ax[0].set_title("Vista superior: θ₁ 0–320°, θ₂ −150–170°", fontsize=11)
ax[0].legend(loc="lower left", fontsize=8, markerscale=12)
ax[1].add_patch(plt.Rectangle((rmin, H0 - DZ[1]), L1 + L2 - rmin, DZ[1], color="#2E9E5B", alpha=0.25, label="Alcance del efector"))
ax[1].plot([0, 0], [-20, H0 + 160], color="#888", lw=8, alpha=0.6)
ax[1].axhline(0, color="k", lw=1)
ax[1].annotate("", xy=(L1 + L2, H0 + 20), xytext=(rmin, H0 + 20), arrowprops=dict(arrowstyle="<->", color="#2F6FD0"))
ax[1].text((L1 + L2 + rmin)/2, H0 + 28, f"{rmin:.0f} – {L1 + L2:.1f} mm", ha="center", color="#2F6FD0")
ax[1].annotate("", xy=(L1 + L2 + 25, H0), xytext=(L1 + L2 + 25, H0 - DZ[1]), arrowprops=dict(arrowstyle="<->", color="#2E9E5B"))
ax[1].text(L1 + L2 + 32, H0 - DZ[1]/2, "carrera Z\n250 mm", color="#2E9E5B", va="center")
ax[1].set_xlim(-30, 470); ax[1].set_ylim(-30, 450); ax[1].set_aspect("equal"); ax[1].grid(alpha=0.3)
ax[1].set_xlabel("Distancia radial (mm)"); ax[1].set_ylabel("Altura del efector (mm)"); ax[1].set_title("Vista lateral", fontsize=11)
ax[1].legend(loc="upper right", fontsize=8)
plt.tight_layout(); plt.savefig("fig_espacio.png", dpi=170); plt.close()

# Error de la posición mostrada por Haru (260/185) frente al robot físico
E = np.hypot(Xh - X, Yh - Y)
R.update(err_haru_min=float(E.min()), err_haru_max=float(E.max()), err_haru_med=float(E.mean()))
fig, ax = plt.subplots(figsize=(8, 4.6))
im = ax.imshow(E, origin="lower", aspect="auto", cmap="inferno",
               extent=[TH1[0], TH1[1], TH2[0], TH2[1]])
plt.colorbar(im, label="Diferencia de posición en el plano (mm)")
ax.set_xlabel("θ₁ (°)"); ax.set_ylabel("θ₂ (°)")
ax.set_title("Diferencia entre la posición estimada por Haru (260/185 mm)\ny la geometría del CAD (228/136.5 mm)", fontsize=11)
plt.tight_layout(); plt.savefig("fig_error_haru.png", dpi=170); plt.close()

# ---------------- Jacobiano ----------------
def jac(t1, t2):
    t1, t2 = np.radians(t1), np.radians(t2)
    s1, c1, s12, c12 = np.sin(t1), np.cos(t1), np.sin(t1 + t2), np.cos(t1 + t2)
    return np.array([[-L1*s1 - L2*s12, 0, -L2*s12], [L1*c1 + L2*c12, 0, L2*c12], [0, -1, 0]])
t2s = np.linspace(-150, 170, 641)
det = np.array([np.linalg.det(jac(0, t)) for t in t2s])
cond = np.array([np.linalg.cond(jac(0, t)[:2, [0, 2]]) for t in t2s])
# Velocidad máxima del efector con los límites del firmware: J1 26 °/s, J2 33.83 °/s
w1, w2 = np.radians(26.0), np.radians(33.83)
vmax = []
for t in t2s:
    Jp = jac(0, t)[:2, [0, 2]]
    vs = [np.linalg.norm(Jp @ np.array([w1*a, w2*b])) for a in (-1, 1) for b in (-1, 1)]
    vmax.append(max(vs))
R.update(v_tcp_max=float(max(vmax)), v_tcp_j1=float(w1*(L1 + L2)), v_tcp_j2=float(w2*L2), det_max=L1*L2)
fig, ax = plt.subplots(1, 2, figsize=(13, 4.4))
ax[0].plot(t2s, np.abs(det), color="#2F6FD0", lw=2.2, label="|det J| = L₁·L₂·|sen θ₂| (mm²)")
ax[0].axvspan(-10, 10, color="#D64545", alpha=0.15, label="Zona cercana a la singularidad")
ax[0].axvline(0, color="#D64545", ls="--"); ax[0].grid(alpha=0.3)
ax[0].set_xlabel("θ₂ (°)"); ax[0].set_ylabel("|det J| (mm²)"); ax[0].legend(fontsize=8)
ax[0].set_title("Manipulabilidad (no depende de θ₁ ni de Z)", fontsize=11)
ax[1].plot(t2s, vmax, color="#2E9E5B", lw=2.2)
ax[1].set_xlabel("θ₂ (°)"); ax[1].set_ylabel("Velocidad máxima en el plano (mm/s)"); ax[1].grid(alpha=0.3)
ax[1].set_title("Velocidad del efector con los límites del firmware\n(J1 26 °/s, J2 33.83 °/s)", fontsize=11)
plt.tight_layout(); plt.savefig("fig_jacobiano.png", dpi=170); plt.close()

# ---------------- Dinámica (Lagrange) ----------------
m2, lc2, I2c, Ia = IN["m2"], IN["lc2"], IN["I2c"], IN["Ia"]    # kg, mm, kg·mm²
mz = IN["m_z"]; g = 9.81
def M(t2):
    c = np.cos(np.radians(t2))
    m11 = Ia + I2c + m2*(L1**2 + lc2**2 + 2*L1*lc2*c); m12 = I2c + m2*(lc2**2 + L1*lc2*c); m22 = I2c + m2*lc2**2
    return np.array([[m11, m12], [m12, m22]]) * 1e-6                 # kg·m²
def hcoef(t2): return m2*L1*lc2*np.sin(np.radians(t2))*1e-6            # kg·m²

def perfil(dq, vmax, amax, dt=0.005):
    """Perfil trapezoidal (o triangular) de un movimiento; devuelve pos, vel, acel relativas."""
    s = np.sign(dq); D = abs(dq)
    ta = vmax/amax
    if amax*ta**2 > D: ta = np.sqrt(D/amax); vp = amax*ta; tc = 0
    else: vp = vmax; tc = (D - amax*ta**2)/vmax
    T = 2*ta + tc; t = np.arange(0, T + dt, dt)
    a = np.where(t < ta, amax, np.where(t < ta + tc, 0, np.where(t <= T, -amax, 0)))
    v = np.cumsum(a)*dt; p = np.cumsum(v)*dt
    if p[-1] > 0: p *= D/p[-1]
    return t, s*p, s*v, s*a

LIM = {"J1": (26.0, 64.0), "J2": (33.83, 32.0), "Z": (4.0, 16.0)}
HOME = np.array([20.0, 0.0, -90.0]); PICK = np.array([110.0, 40.0, -60.0]); PLACE = np.array([200.0, 40.0, -40.0])
# Fases con las reglas de AUTO: Z primero, J1 y J2 nunca juntos (J2 siempre solo)
fases = [("J2", PICK), ("J1", PICK), ("Z", PICK), ("IMAN", 0.5), ("Zup", HOME), ("J1", PLACE), ("J2", PLACE),
         ("Z", PLACE), ("IMAN", 0.5), ("Zup", HOME), ("J1", HOME), ("J2", HOME)]
q = HOME.copy(); T, Q, QD, QDD, ev = [], [], [], [], []; t0 = 0.0
for eje, obj in fases:
    if eje == "IMAN":
        n = int(obj/0.005); T += list(t0 + np.arange(n)*0.005); Q += [q.copy()]*n; QD += [np.zeros(3)]*n; QDD += [np.zeros(3)]*n
        ev.append((t0, "Electroimán")); t0 += obj; continue
    k = {"J1": 0, "Z": 1, "Zup": 1, "J2": 2}[eje]
    meta = obj[k] if eje != "Zup" else HOME[1]
    tt, p, v, a = perfil(meta - q[k], *LIM["Z" if k == 1 else eje])
    for j in range(len(tt)):
        qq = q.copy(); qq[k] += p[j]; vv = np.zeros(3); vv[k] = v[j]; aa = np.zeros(3); aa[k] = a[j]
        T.append(t0 + tt[j]); Q.append(qq); QD.append(vv); QDD.append(aa)
    ev.append((t0, eje)); q[k] = meta; t0 += tt[-1]
T = np.array(T); Q = np.array(Q); QD = np.radians(np.array(QD)); QDD = np.radians(np.array(QDD))
tau1, tau2, Fz = [], [], []
for qi, vi, ai in zip(Q, QD, QDD):
    Mi = M(qi[2]); h = hcoef(qi[2])
    th = np.array([ai[0], ai[2]]); w = np.array([vi[0], vi[2]])
    t_ = Mi @ th + np.array([-h*(2*w[0]*w[1] + w[1]**2), h*w[0]**2])
    tau1.append(t_[0]); tau2.append(t_[1])
    Fz.append(mz*(g + np.degrees(ai[1])*1e-3))                         # N (aceleración Z en m/s²)
tau1, tau2, Fz = np.array(tau1), np.array(tau2), np.array(Fz)
N1, N2, ETA = (80/16)*(110/23), (80/20)*(92/23), 0.81
R.update(t_ciclo=float(T[-1]), tau1_max=float(np.abs(tau1).max()), tau2_max=float(np.abs(tau2).max()),
         Fz_max=float(Fz.max()), N1=N1, N2=N2,
         tm1=float(np.abs(tau1).max()/(N1*ETA)), tm2=float(np.abs(tau2).max()/(N2*ETA)),
         Tz_2mm=float(Fz.max()*0.002/(2*np.pi*0.30)), Tz_8mm=float(Fz.max()*0.008/(2*np.pi*0.30)),
         M11_ext=float(M(0)[0, 0]), M22=float(M(0)[1, 1]))
fig, ax = plt.subplots(3, 1, figsize=(12, 7.6), sharex=True)
cols = ["#2F6FD0", "#2E9E5B", "#E08A1E"]
ax[0].plot(T, Q[:, 0], color=cols[0], lw=2, label="θ₁ (°)"); ax[0].plot(T, Q[:, 2], color=cols[2], lw=2, label="θ₂ (°)")
a0 = ax[0].twinx(); a0.plot(T, Q[:, 1], color=cols[1], lw=2, ls="--", label="d_Z (mm)"); a0.set_ylabel("d_Z (mm)", color=cols[1])
ax[0].set_ylabel("Ángulo (°)"); ax[0].legend(loc="upper left", fontsize=8); a0.legend(loc="upper right", fontsize=8)
ax[0].set_title(f"Ciclo de recogida y entrega simulado con los límites del firmware (duración {T[-1]:.1f} s)", fontsize=11)
ax[1].plot(T, tau1*1000, color=cols[0], lw=1.8, label="τ₁ en J1"); ax[1].plot(T, tau2*1000, color=cols[2], lw=1.8, label="τ₂ en J2")
ax[1].set_ylabel("Par articular (mN·m)"); ax[1].legend(fontsize=8, loc="upper right")
ax[2].plot(T, Fz, color=cols[1], lw=1.8); ax[2].set_ylabel("Fuerza en husillo Z (N)"); ax[2].set_xlabel("Tiempo (s)")
ax[2].set_ylim(Fz.min() - 0.05, Fz.max() + 0.05)
for a in ax:
    a.grid(alpha=0.3)
    for te, nombre in ev:
        a.axvline(te, color="#999", lw=0.6, ls=":")
for te, nombre in ev:
    ax[0].text(te + 0.3, ax[0].get_ylim()[1]*0.93, "Z" if nombre == "Zup" else nombre, fontsize=7, color="#555", rotation=90, va="top")
plt.tight_layout(); plt.savefig("fig_dinamica.png", dpi=170); plt.close()

# ---------------- Calibración J1/J2 ----------------
ang = np.array([0, 90, 180, 270]); cal1 = np.array([0, 1138, 2403, 3560]); cal2 = np.array([0, 798, 1695, 2502])
teo1 = ang/360*200*N1; teo2 = ang/360*200*N2
R.update(cal_j1=(cal1[1:]/teo1[1:]*100 - 100).round(1).tolist(), cal_j2=(cal2[1:]/teo2[1:]*100 - 100).round(1).tolist())
fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
for a, cal, teo, n, c in ((ax[0], cal1, teo1, f"J1 (teórico {N1:.2f}:1)", "#2F6FD0"), (ax[1], cal2, teo2, f"J2 (teórico {N2:.0f}:1)", "#E08A1E")):
    a.plot(ang, teo, color="#888", lw=2, ls="--", label="Teórico a paso completo")
    a.plot(ang, cal, "o-", color=c, lw=2, ms=7, label="Calibración del firmware")
    for x_, y_, t_ in zip(ang[1:], cal[1:], teo[1:]):
        a.annotate(f"{(y_/t_ - 1)*100:+.1f} %", (x_, y_), textcoords="offset points", xytext=(-36, 8), fontsize=8, color=c)
    a.set_xlabel("Ángulo de la articulación (°)"); a.set_ylabel("Pulsos"); a.set_title(n, fontsize=11); a.grid(alpha=0.3); a.legend(fontsize=8)
plt.tight_layout(); plt.savefig("fig_calibracion.png", dpi=170); plt.close()

# ---------------- Wi-Fi ----------------
ind = ["Mínimo", "Promedio", "Máximo"]; c6 = [4, 157, 1360]; c1 = [1, 12, 120]
fig, ax = plt.subplots(figsize=(8, 3.8)); x = np.arange(3)
ax.bar(x - 0.2, c6, 0.4, color="#D64545", label="Canal 6 (55/60 paquetes)")
ax.bar(x + 0.2, c1, 0.4, color="#2E9E5B", label="Canal 1 (60/60 paquetes)")
for xi, a, b in zip(x, c6, c1):
    ax.text(xi - 0.2, a*1.15, f"{a} ms", ha="center", fontsize=8); ax.text(xi + 0.2, b*1.15, f"{b} ms", ha="center", fontsize=8)
ax.set_yscale("log"); ax.set_xticks(x); ax.set_xticklabels(ind); ax.set_ylabel("Latencia de ping (ms)")
ax.set_ylim(0.5, 5000); ax.legend(fontsize=8); ax.grid(axis="y", alpha=0.3)
ax.set_title("Latencia PC – ESP32 antes y después del cambio de canal", fontsize=11)
plt.tight_layout(); plt.savefig("fig_wifi.png", dpi=170); plt.close()

json.dump(R, open("modelos.json", "w"), indent=1, default=float)
print(json.dumps({k: v for k, v in R.items() if k != "pruebas_cin"}, indent=1, default=float))
for f in R["pruebas_cin"]: print(f)
