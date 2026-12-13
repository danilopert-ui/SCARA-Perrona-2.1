"""
Modelo de IA ligera para el ESP32 del SCARA Perrona 2.1:
clasificación del estado del enlace Wi-Fi (estable / degradado / corte en curso)
antes de que dispare el watchdog de 2.5 s,
a partir de los intervalos entre latidos de Haru y el RSSI que mide el propio ESP32.

Los datos se generan con un simulador del enlace calibrado con las mediciones reales
de ping del equipo (canal 1: 1/12/120 ms, 0 % de pérdida; canal 6: 4/157/1360 ms, 8.33 %).
"""
import json, numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score, roc_auc_score, accuracy_score

WATCHDOG, HORIZONTE, PASO_INF, VENTANA = 2.5, 5.0, 0.5, 16
P_LATIDO, TIMEOUT = 0.35, 0.85                          # Haru: latido cada 0.35 s; timeout de petición 0.85 s

def latencia(estado, rng):
    """RTT en segundos o None si el paquete se pierde."""
    if estado == "C": return None
    if estado == "B":
        if rng.random() < 0.02: return rng.uniform(0.06, 0.15)
        return rng.lognormal(np.log(0.0087), 0.8)
    if rng.random() < 0.0833: return None               # pérdida medida en canal 6
    if rng.random() < 0.05: return rng.uniform(0.5, 1.4)
    return rng.lognormal(np.log(0.060), 1.2)

def sesion(dur, rng):
    """Simula estados del enlace, llegadas de latidos al ESP32 y RSSI por segundo."""
    est, t_c, estados = "B", 0.0, []
    for s in range(int(dur) + 10):
        if est == "B":
            r = rng.random(); est = "D" if r < 0.015 else "C" if r < 0.017 else "B"
            if est == "C": t_c = rng.uniform(1.0, 6.0)
        elif est == "D":
            r = rng.random(); est = "B" if r < 0.06 else "C" if r < 0.09 else "D"
            if est == "C": t_c = rng.uniform(1.0, 6.0)
        else:
            t_c -= 1.0
            if t_c <= 0: est = "D"
        estados.append(est)
    rssi = np.array([rng.normal({"B": -24, "D": -29, "C": -33}[e], {"B": 3, "D": 5, "C": 6}[e]) for e in estados])
    llegadas, t = [], 0.0
    while t < dur:
        L = latencia(estados[int(t)], rng)
        if L is None or L > TIMEOUT:
            t += TIMEOUT + P_LATIDO + rng.uniform(0, 0.035)
        else:
            llegadas.append(t + L / 2)
            t += max(L, 0) + P_LATIDO + rng.uniform(0, 0.035)
    return np.array(llegadas), rssi, estados

def caracteristicas(lleg, rssi, t0):
    """Lo que el ESP32 puede calcular en el instante t0 (solo datos pasados)."""
    a = lleg[lleg <= t0]
    if len(a) < VENTANA + 1: return None
    iv = np.diff(a[-(VENTANA + 1):]) * 1000.0                    # ms
    desde = (t0 - a[-1]) * 1000.0
    r = rssi[max(0, int(t0) - 1):int(t0) + 1].mean()
    return [iv.mean(), iv.std(), iv.max(), (iv > 700).mean(), desde, r]

def disparos(lleg, dur):
    """Instantes en que el watchdog cortaría la sesión (2.5 s sin latido)."""
    a = np.append(lleg, dur + 100)
    return np.array([a[i] + WATCHDOG for i in range(len(a) - 1) if a[i + 1] - a[i] > WATCHDOG])

CLASES = ["Estable", "Degradado", "Corte"]
def dataset(semillas, dur=600):
    X, y, meta = [], [], []
    for sd in semillas:
        rng = np.random.default_rng(sd)
        lleg, rssi, est = sesion(dur, rng)
        for t0 in np.arange(20, dur - 1, PASO_INF):
            a = lleg[lleg <= t0]
            if len(a) and t0 - a[-1] >= WATCHDOG: continue           # ya cortado por watchdog: robot detenido
            f = caracteristicas(lleg, rssi, t0)
            if f is None: continue
            X.append(f); y.append({"B": 0, "D": 1, "C": 2}[est[int(t0)]]); meta.append((sd, t0))
    return np.array(X), np.array(y), meta

def transformar(X):
    Z = X.copy()
    for k in (0, 1, 2, 4): Z[:, k] = np.log1p(Z[:, k])                  # latencias con cola larga
    return Z

Xtr, ytr, _ = dataset(range(1, 61))
Xva, yva, _ = dataset(range(101, 116))
Xte, yte, mte = dataset(range(201, 221))
sc = StandardScaler().fit(transformar(Xtr))
mlp = MLPClassifier(hidden_layer_sizes=(8,), activation="tanh", alpha=1e-3, max_iter=2000, random_state=0)
# Balanceo: se replican las clases poco frecuentes (degradado ×3, corte ×25) solo en entrenamiento
rep = np.concatenate([np.where(ytr == 0)[0]] + [np.repeat(np.where(ytr == 1)[0], 3)] + [np.repeat(np.where(ytr == 2)[0], 25)])
mlp.fit(sc.transform(transformar(Xtr[rep])), ytr[rep])

pte = mlp.predict_proba(sc.transform(transformar(Xte)))
yhat = pte.argmax(1)
def regla(X):
    """Regla manual de referencia: umbrales sobre los mismos datos."""
    return np.where(X[:, 4] >= 1000, 2, np.where((X[:, 0] > 450) | (X[:, 3] > 0), 1, 0))
base = regla(Xte)
def met(y, h):
    return dict(exactitud=accuracy_score(y, h), f1_macro=f1_score(y, h, average="macro"),
                precision=precision_score(y, h, average=None).tolist(), sensibilidad=recall_score(y, h, average=None).tolist(),
                matriz=confusion_matrix(y, h).tolist())

# Anticipación del watchdog: tiempo entre la primera clasificación "Corte" continua y el disparo
def anticipacion(pred):
    res = []
    for sd in range(201, 221):
        rng = np.random.default_rng(sd); lleg, rssi, _ = sesion(600, rng)
        for tr in disparos(lleg, 600):
            if tr < 30 or tr > 595: continue
            idx = sorted([i for i, (s_, t0) in enumerate(mte) if s_ == sd and tr - WATCHDOG <= t0 < tr], key=lambda i: -mte[i][1])
            ant = 0.0
            for i in idx:
                if pred[i] == 2: ant = tr - mte[i][1]
                else: break
            res.append(ant)
    return np.array(res)
ant_m, ant_b = anticipacion(yhat), anticipacion(base)
R = dict(n_train=len(ytr), n_val=len(yva), n_test=len(yte), dist_test=np.bincount(yte).tolist(),
         modelo=met(yte, yhat), regla=met(yte, base),
         anticipacion_modelo=dict(media=float(ant_m.mean()), detectados=float((ant_m > 0).mean()), n=len(ant_m)),
         anticipacion_regla=dict(media=float(ant_b.mean()), detectados=float((ant_b > 0).mean()), n=len(ant_b)),
         parametros=int(sum(w.size for w in mlp.coefs_) + sum(b.size for b in mlp.intercepts_)))
json.dump(R, open("resultados_ia.json", "w"), indent=1, default=float)
np.savez("modelo.npz", mean=sc.mean_, scale=sc.scale_, W1=mlp.coefs_[0], b1=mlp.intercepts_[0], W2=mlp.coefs_[1], b2=mlp.intercepts_[1],
         Xte=Xte[::50], pte=pte[::50], yte=yte, yhat=yhat, base=base)
print(json.dumps(R, indent=1, default=float))
