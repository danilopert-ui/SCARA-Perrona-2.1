"""
Prueba de la IA embebida desde la PC (solo biblioteca estándar de Python).
1) Flashear demo_ia_esp32 en el ESP32-S3.
2) Conectar la PC a la red Wi-Fi SCARA_IA_DEMO (contraseña perrona2026).
3) Ejecutar:  python probar_enlace.py
Envía latidos como Haru en cuatro fases (estable, degradado, corte, estable),
consulta GET /ia cada 0.5 s y guarda los resultados en resultados_ia_esp32.csv.
"""
import csv, json, random, threading, time, urllib.request

IP = "http://192.168.4.1"
FASES = [("estable", 20), ("degradado", 25), ("corte", 4), ("estable", 15)]
fase_actual = "inicio"; fin = False

def post(ruta):
    try:
        urllib.request.urlopen(urllib.request.Request(IP + ruta, data=b"", method="POST"), timeout=0.85).read()
    except Exception:
        pass

def emisor():
    global fase_actual, fin
    for nombre, dur in FASES:
        fase_actual = nombre; t_fin = time.time() + dur
        while time.time() < t_fin:
            if nombre == "corte":
                time.sleep(0.05); continue                              # no se envía nada
            if nombre == "degradado":
                if random.random() < 0.0833: time.sleep(0.85 + 0.35); continue   # pérdida
                retraso = random.uniform(0.5, 1.4) if random.random() < 0.05 else random.lognormvariate(-2.81, 1.2)
                time.sleep(min(retraso, 0.85))
            post("/heartbeat")
            time.sleep(0.35 + random.uniform(0, 0.035))
    fin = True

def main():
    threading.Thread(target=emisor, daemon=True).start()
    with open("resultados_ia_esp32.csv", "w", newline="") as fo:
        w = csv.writer(fo); w.writerow(["t_s", "fase_real", "clase_ia", "p_estable", "p_degradado", "p_corte", "us_inferencia"])
        t0 = time.time()
        while not fin:
            try:
                d = json.loads(urllib.request.urlopen(IP + "/ia", timeout=0.5).read())
                if d["valido"]:
                    w.writerow([round(time.time() - t0, 2), fase_actual, d["nombre"], *d["p"], d["us"]])
                    print(f"{time.time()-t0:6.1f} s  fase real: {fase_actual:9s}  IA: {d['nombre']:9s}  p={d['p']}  {d['us']} us")
            except Exception as e:
                print("sin respuesta de /ia:", e)
            time.sleep(0.5)
    print("Listo: resultados_ia_esp32.csv")

if __name__ == "__main__":
    main()
