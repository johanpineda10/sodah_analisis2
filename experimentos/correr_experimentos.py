"""
Experimentos computacionales del informe.
   python experimentos/correr_experimentos.py
Genera CSV y gráficas en experimentos/resultados/.
"""
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pulp

from sodah.datos import cargar
from sodah.generador import generar
from sodah.modelo import ModeloDistribucion
from sodah.resultados import interpretar
from sodah.solver import resolver
from sodah.verificacion import verificar

OUT = RAIZ / "experimentos" / "resultados"
OUT.mkdir(parents=True, exist_ok=True)
INST = [("Pequeña", "01_pequena"), ("Conceptual", "02_conceptual"), ("Mediana", "03_mediana"),
        ("Grande", "04_grande"), ("Muy grande", "05_muy_grande")]


def fase1(esc, solver="HiGHS", relajar=False, limite=60, gap=1e-4):
    m = ModeloDistribucion(esc)
    p = m.construir("cobertura", relajar=relajar)
    s = pulp.HiGHS(msg=False, timeLimit=limite, gapRel=gap) if solver == "HiGHS" else \
        pulp.PULP_CBC_CMD(msg=False, timeLimit=limite, gapRel=gap)
    t = time.perf_counter()
    p.solve(s)
    return {"tiempo": time.perf_counter() - t, "estado": p.sol_status,
            "icp": 1 - pulp.value(m.expr_insatisf), "vars": m.stats.variables, "restr": m.stats.restricciones}


def exp_instancias():
    filas = []
    for nombre, f in INST:
        esc = cargar(RAIZ / "escenarios" / f"{f}.json")
        sol = resolver(esc)
        res = interpretar(esc, sol)
        r = res.resumen
        lp = fase1(esc, relajar=True)
        viol = verificar(esc, sol)
        pz = res.por_zona
        cob_prio = pz.groupby("Prioridad")["Cobertura %"].mean().to_dict()
        filas.append({"Instancia": nombre, "Centros": len(esc.centros), "Zonas": len(esc.zonas),
                      "Tipos": len(esc.tipos), "Rutas disp.": sum(r_.disponible for r_ in esc.rutas),
                      "Variables": sol.stats.variables, "Enteras": sol.stats.variables_enteras,
                      "Restricciones": sol.stats.restricciones, "Estado": sol.estado.split(" (")[0],
                      "T. construcción (s)": round(sol.tiempo_construccion, 4),
                      "T. fase 1 (s)": round(sol.tiempo_fase1, 3), "T. fase 2 (s)": round(sol.tiempo_fase2, 3),
                      "F.O. (insatisf. pond.)": round(sol.insatisfecha_ponderada, 5),
                      "ICP %": round(100 * sol.icp, 3), "ICP LP %": round(100 * lp["icp"], 3),
                      "Cobertura global %": r["Cobertura global (unidades) (%)"],
                      "Demanda total": r["Demanda total (u)"], "No atendida": r["Demanda no atendida (u)"],
                      "Costo": r["Costo total de transporte"], "Violaciones": len(viol),
                      **{f"Cob. {k} %": round(v, 1) for k, v in cob_prio.items()},
                      "Mensajes": " ".join(sol.mensajes[1:])})
        print(nombre, "ok", filas[-1]["Estado"], filas[-1]["T. fase 1 (s)"], filas[-1]["T. fase 2 (s)"])
    df = pd.DataFrame(filas)
    df.to_csv(OUT / "instancias.csv", index=False)
    return df


def exp_solvers():
    filas = []
    for nombre, f in INST[:4]:
        esc = cargar(RAIZ / "escenarios" / f"{f}.json")
        for sv in ("HiGHS", "CBC"):
            r = fase1(esc, solver=sv, limite=60)
            filas.append({"Instancia": nombre, "Solver": sv, "Tiempo fase 1 (s)": round(r["tiempo"], 3),
                          "Probó optimalidad": "Sí" if r["estado"] == 1 else "No (límite 60 s)",
                          "ICP %": round(100 * r["icp"], 4)})
            print(nombre, sv, filas[-1])
    df = pd.DataFrame(filas)
    df.to_csv(OUT / "solvers.csv", index=False)
    return df


def exp_escalabilidad():
    tam = [(2, 5, 3), (3, 8, 3), (4, 12, 4), (6, 20, 5), (8, 30, 6), (10, 40, 7), (12, 60, 8), (15, 80, 10),
           (20, 100, 12)]
    filas = []
    for (c, z, k) in tam:
        for semilla in (1, 2, 3):
            esc = generar(c, z, k, semilla=semilla)
            ent = fase1(esc, limite=60)
            lp = fase1(esc, relajar=True)
            filas.append({"Tamaño": f"{c}×{z}×{k}", "c·z·k": c * z * k, "Semilla": semilla,
                          "Variables": ent["vars"], "Restricciones": ent["restr"],
                          "T. MILP (s)": ent["tiempo"], "T. LP (s)": lp["tiempo"],
                          "Óptimo probado": ent["estado"] == 1, "ICP MILP %": 100 * ent["icp"],
                          "ICP LP %": 100 * lp["icp"], "Brecha LP-MILP (p.p.)": 100 * (lp["icp"] - ent["icp"])})
        print(c, z, k, filas[-1]["Variables"], round(filas[-1]["T. MILP (s)"], 3))
    df = pd.DataFrame(filas)
    df.to_csv(OUT / "escalabilidad.csv", index=False)
    g = df.groupby(["Tamaño", "c·z·k"], sort=False).agg(
        {"Variables": "mean", "Restricciones": "mean", "T. MILP (s)": "mean", "T. LP (s)": "mean",
         "Brecha LP-MILP (p.p.)": "mean", "Óptimo probado": "sum"}).reset_index()
    g.to_csv(OUT / "escalabilidad_resumen.csv", index=False)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].plot(g["Variables"], g["T. MILP (s)"], "o-", label="MILP (entero)")
    ax[0].plot(g["Variables"], g["T. LP (s)"], "s--", label="Relajación LP")
    ax[0].set_xlabel("Número de variables")
    ax[0].set_ylabel("Tiempo promedio fase 1 (s)")
    ax[0].set_yscale("log")
    ax[0].set_xscale("log")
    ax[0].legend()
    ax[0].grid(alpha=.3)
    ax[0].set_title("Tiempo de solución vs. tamaño")
    ax[1].plot(g["c·z·k"], g["Variables"], "o-", label="Variables")
    ax[1].plot(g["c·z·k"], g["Restricciones"], "s--", label="Restricciones")
    ax[1].set_xlabel("|C|·|Z|·|K|")
    ax[1].legend()
    ax[1].grid(alpha=.3)
    ax[1].set_title("Crecimiento del modelo")
    fig.tight_layout()
    fig.savefig(OUT / "escalabilidad.png", dpi=150)
    return g


def exp_escasez():
    filas = []
    for o in [0.3, 0.5, 0.7, 0.9, 1.1, 1.3, 1.6, 2.0]:
        esc = generar(5, 12, 5, semilla=7, oferta_relativa=o)
        sol = resolver(esc)
        res = interpretar(esc, sol)
        pz = res.por_zona.groupby("Prioridad")["Cobertura %"].mean()
        filas.append({"Oferta/Demanda": o, "ICP %": 100 * sol.icp,
                      "Cobertura global %": res.resumen["Cobertura global (unidades) (%)"],
                      "Costo": sol.costo, **{f"{p}": pz.get(p, float("nan")) for p in ["Crítica", "Alta", "Media", "Baja"]}})
        print("escasez", o, round(100 * sol.icp, 2))
    df = pd.DataFrame(filas)
    df.to_csv(OUT / "escasez.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 4))
    for p, c in zip(["Crítica", "Alta", "Media", "Baja"], ["#b8323b", "#e07b39", "#e8b93a", "#6c9a4a"]):
        ax.plot(df["Oferta/Demanda"], df[p], "o-", color=c, label=f"Zonas {p.lower()}")
    ax.plot(df["Oferta/Demanda"], df["ICP %"], "k--", label="ICP global")
    ax.set_xlabel("Oferta total / demanda total")
    ax.set_ylabel("Cobertura promedio (%)")
    ax.set_title("Efecto de la escasez y de las prioridades (instancia mediana)")
    ax.grid(alpha=.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "escasez.png", dpi=150)
    return df


def exp_metodos():
    filas = []
    for nombre, f in INST[:4]:
        for met in ("lexicografico", "ponderado"):
            esc = cargar(RAIZ / "escenarios" / f"{f}.json")
            esc.config.metodo = met
            sol = resolver(esc)
            filas.append({"Instancia": nombre, "Método": met, "ICP %": round(100 * sol.icp, 4),
                          "Costo": round(sol.costo, 2), "Tiempo total (s)": round(sol.tiempo_solver, 3)})
    df = pd.DataFrame(filas)
    df.to_csv(OUT / "metodos.csv", index=False)
    return df


if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print(exp_instancias().to_string())
    print(exp_metodos().to_string())
    print(exp_solvers().to_string())
    print(exp_escasez().to_string())
    print(exp_escalabilidad().to_string())
