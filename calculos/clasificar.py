# Clasifica los sólidos del ensamble STEP del robot y calcula masas e inercias
import json, numpy as np, trimesh

idx = {o["i"]: o for o in json.load(open("step_parts/index.json"))}
EJE_J1 = np.array([42.5, 0.0])          # eje de la base (mm), obtenido de J1 coupler y polea de 110 dientes
EJE_J2 = np.array([261.0, 65.6])        # eje del codo (J2 coupler y polea de 92 dientes)
EJE_J3 = np.array([368.0, -19.5])       # punto del efector (antiguo J3, ahora electroimán)

def cg(i): return np.array(idx[i]["cg"])
def ext(i): b = np.array(idx[i]["bbox"]); return b[3:] - b[:3]

MOTORES = {2: "Motor J1", 68: "Motor Z", 115: "Motor J2"}
VARILLAS = {53, 54, 55, 56}
HUSILLO = {66}
EXCLUIR_ELECTRONICA = {205, 206, 243, 244, 245, 250, 258, 259}   # cajas del Arduino del diseño original
EXCLUIR_J3_MOTOR = {126, 127, 128, 129, 130, 172, 171, 211}       # motor, polea y correa de J3 (no se usan)

grupo, material, nombre = {}, {}, {}
for i, o in idx.items():
    c = cg(i)
    if i in EXCLUIR_ELECTRONICA or i in EXCLUIR_J3_MOTOR:
        grupo[i] = "excluido"; continue
    if c[0] > 300 and c[2] < 152 and i != 199:                         # pinza original y su servo
        grupo[i] = "pinza"; continue
    if i == 199:
        grupo[i] = "pinza"; continue
    r1 = np.hypot(*(c[:2] - EJE_J1)); r2 = np.hypot(*(c[:2] - EJE_J2)); r3 = np.hypot(*(c[:2] - EJE_J3))
    if c[2] < 30 and (r1 > 40 or i in (1, 2, 48, 3, 4, 213, 214, 49, 174)):
        g = "base"
    elif i in (5, 7, 6, 208, 212):                                       # rodamientos axiales y pieza bajo la base
        g = "base"
    elif c[0] > 285 or (r3 < 45 and c[2] < 200) or i in (122, 123, 176):
        g = "brazo2"                                                     # brazo 2 y soporte del electroimán
    elif r2 < 32 and 150 < c[2] < 255:
        g = "brazo2"                                                     # acoplamiento J2, polea 92T y rodamientos giran con el brazo 2
    elif 210 < c[2] < 300 and i not in VARILLAS and i not in HUSILLO:
        g = "carro"                                                      # plataforma Z, motor J2, brazo 1
    else:
        g = "columna"                                                    # gira con J1 pero no sube
    grupo[i] = g
    v = o["vol"]; e = ext(i)
    if i in MOTORES: material[i] = "motor"
    elif i in VARILLAS or i in HUSILLO: material[i] = "acero"
    elif min(e) <= 6.5 and max(e) > 60 and v < 3: material[i] = "correa"
    elif v >= 8 or i in (57, 58, 59, 60, 62, 63, 64, 65): material[i] = "PLA"
    else: material[i] = "acero"                                          # rodamientos, ejes y piezas pequeñas metálicas

# Densidades (g/cm3). PLA impreso: 1.24 x 0.60 de llenado efectivo (perímetros + relleno ~20 %)
RHO = {"PLA": 1.24 * 0.60, "acero": 7.85, "correa": 1.2}
M_MOTOR = 0.28           # kg, NEMA 17 de 40 mm (valor típico de catálogo)
M_IMAN, M_CARGA = 0.06, 0.10
res = []
for i, g in grupo.items():
    if g in ("excluido", "pinza"): continue
    mesh = trimesh.load(f"step_parts/{i:03d}.stl")
    if material[i] == "motor":
        m = M_MOTOR
    else:
        m = idx[i]["vol"] * RHO[material[i]] / 1000          # kg
    res.append(dict(i=i, grupo=g, material=material[i], masa=m, cg=idx[i]["cg"], vol=idx[i]["vol"]))
json.dump(dict(grupo=grupo, material=material, res=res), open("clasificacion.json", "w"))
import collections
tot = collections.defaultdict(float)
for r in res: tot[r["grupo"]] += r["masa"]
print({k: round(v, 3) for k, v in tot.items()}, "total", round(sum(tot.values()), 3))
for g in ("base", "columna", "carro", "brazo2"):
    print(g, sorted([(r["i"], r["material"], round(r["masa"] * 1000)) for r in res if r["grupo"] == g], key=lambda t: -t[2])[:14])
