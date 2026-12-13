# Inercias del robot a partir de los sólidos del CAD (mm, kg)
import json, numpy as np, trimesh
C = json.load(open("clasificacion.json")); idx = {o["i"]: o for o in json.load(open("step_parts/index.json"))}
E1, E2, E3 = np.array([42.5, 0.0]), np.array([261.0, 65.6]), np.array([368.0, -19.5])
ang = lambda v: np.arctan2(v[1], v[0])
TH2_CAD = ang(E3 - E2) - ang(E2 - E1)
L1, L2 = np.linalg.norm(E2 - E1), np.linalg.norm(E3 - E2)

def mallas(grupos, giro_j2=0.0):
    out = []
    for r in C["res"]:
        if r["grupo"] not in grupos: continue
        m = trimesh.load(f"step_parts/{r['i']:03d}.stl")
        m.density = r["masa"] / m.volume                     # kg/mm3 para reproducir la masa asignada
        if r["grupo"] == "brazo2" and giro_j2:
            T = trimesh.transformations.rotation_matrix(giro_j2, [0, 0, 1], [E2[0], E2[1], 0])
            m.apply_transform(T)
        out.append(m)
    return out

def I_eje(meshes, eje, extra=()):
    """Momento de inercia respecto a un eje vertical que pasa por 'eje' (kg·mm²)."""
    I = 0.0
    for m in meshes:
        Ic = m.moment_inertia                                 # respecto al centro de masa, ejes globales
        c = m.center_mass
        I += Ic[2, 2] + m.mass * ((c[0] - eje[0])**2 + (c[1] - eje[1])**2)
    for masa, pos in extra:                                   # masas puntuales (electroimán y pieza)
        I += masa * ((pos[0] - eje[0])**2 + (pos[1] - eje[1])**2)
    return I

def masa(ms): return sum(m.mass for m in ms)

M_IMAN, M_CARGA = 0.06, 0.10
res = {"L1": L1, "L2": L2, "th2_cad_deg": np.degrees(TH2_CAD)}
for nombre, giro in (("cad", 0.0), ("extendido", -TH2_CAD)):
    b2 = mallas(["brazo2"], giro)
    p3 = E3 if giro == 0 else E2 + L2 * (E2 - E1) / L1
    extra = [(M_IMAN, p3), (M_CARGA, p3)]
    I2 = I_eje(b2, E2, extra)
    resto = mallas(["columna", "carro"])
    I1 = I_eje(resto + b2, E1, extra)
    res[nombre] = dict(I_J2=I2, I_J1=I1, p3=list(map(float, p3)))
res["m_brazo2"] = masa(mallas(["brazo2"])) + M_IMAN + M_CARGA
res["m_z"] = masa(mallas(["carro", "brazo2"])) + M_IMAN + M_CARGA
res["m_columna"] = masa(mallas(["columna"]))
res["m_base"] = masa(mallas(["base"]))
res["m_total"] = res["m_base"] + res["m_columna"] + res["m_z"]
# Volumen de PLA (para presupuesto de filamento)
res["vol_PLA_cm3"] = sum(r["vol"] for r in C["res"] if r["material"] == "PLA")
json.dump(res, open("inercias.json", "w"), indent=1)
print(json.dumps(res, indent=1))

# ---- Parámetros para el modelo dinámico (brazo extendido y pose CAD)
b2 = mallas(["brazo2"])
m2 = masa(b2) + M_IMAN + M_CARGA
cg2 = (sum(m.mass * m.center_mass[:2] for m in b2) + (M_IMAN + M_CARGA) * E3) / m2
u = (E3 - E2) / np.linalg.norm(E3 - E2)
lc2 = float(np.dot(cg2 - E2, u))                       # distancia del CG del brazo 2 sobre la línea J2-J3
I2c = I_eje(b2, cg2, [(M_IMAN, E3), (M_CARGA, E3)])     # respecto a su propio CG
Ia = I_eje(mallas(["columna", "carro"]), E1)            # columna + carro (sin brazo 2) respecto a J1
ca = mallas(["carro"])
mz = masa(ca) + m2
# momento de vuelco sobre los rodamientos lineales del eje Z con el brazo extendido
b2e = mallas(["brazo2"], -TH2_CAD); p3e = E2 + L2 * (E2 - E1) / L1
mom = sum(m.mass * np.linalg.norm(m.center_mass[:2] - E1) for m in ca + b2e) + (M_IMAN + M_CARGA) * np.linalg.norm(p3e - E1)
res.update(m2=m2, lc2=lc2, I2c=I2c, Ia=Ia, M_vuelco_Nm=9.81 * mom / 1000)
json.dump(res, open("inercias.json", "w"), indent=1)
print("m2", m2, "lc2", lc2, "I2c", I2c, "Ia", Ia, "Mvuelco N·m", 9.81 * mom / 1000)
