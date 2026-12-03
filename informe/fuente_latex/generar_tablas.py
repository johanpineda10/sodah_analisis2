import sys
from pathlib import Path
import pandas as pd
P = Path("/home/sodah_proyecto"); sys.path.insert(0, str(P))
R = P / "experimentos/resultados"; T = Path("/home/informe/tablas")

def num(v, d=2):
    if isinstance(v, (int,)) or (isinstance(v, float) and v.is_integer() and d == 0): return f"{int(v):,}".replace(",", "\\,")
    if isinstance(v, float): return f"{v:,.{d}f}".replace(",", "X").replace(".", "{,}").replace("X", "\\,")
    return str(v)

def tabla(df, fmt, caption, label, cols=None, size="\\small"):
    cols = cols or list(df.columns)
    al = "l" + "r" * (len(cols) - 1)
    lin = [f"\\begin{{table}}[H]\\centering{size}", f"\\caption{{{caption}}}\\label{{{label}}}",
           f"\\begin{{adjustbox}}{{max width=\\textwidth}}\\begin{{tabular}}{{{al}}}\\toprule",
           " & ".join(c.replace("%", "\\%").replace("_", "\\_") for c in cols) + "\\\\\\midrule"]
    for _, r in df.iterrows():
        lin.append(" & ".join(fmt.get(c, lambda v: num(v) if isinstance(v, float) else str(v).replace("%","\\%"))(r[c]) for c in cols) + "\\\\")
    lin += ["\\bottomrule\\end{tabular}\\end{adjustbox}", "\\end{table}"]
    return "\n".join(lin)

i = pd.read_csv(R / "instancias.csv")
i["T. total solver (s)"] = i["T. fase 1 (s)"] + i["T. fase 2 (s)"]
f0 = lambda v: num(float(v), 0)
t1 = tabla(i, {"Variables": f0, "Enteras": f0, "Restricciones": f0, "Demanda total": f0, "No atendida": f0,
               "T. construcción (s)": lambda v: num(v, 3), "T. fase 1 (s)": lambda v: num(v, 3),
               "T. fase 2 (s)": lambda v: num(v, 3), "F.O. (insatisf. pond.)": lambda v: num(v, 5),
               "ICP %": lambda v: num(v, 3), "ICP LP %": lambda v: num(v, 3)},
           "Resultados por instancia (método lexicográfico, HiGHS). F.O. = valor de la función objetivo de la fase 1 (demanda insatisfecha ponderada $V=1-\\ICP$).",
           "tab:inst", ["Instancia", "Variables", "Enteras", "Restricciones", "T. construcción (s)", "T. fase 1 (s)",
                        "T. fase 2 (s)", "F.O. (insatisf. pond.)"])
t1 += "\n" + tabla(i, {"Demanda total": f0, "No atendida": f0, "ICP %": lambda v: num(v, 3), "ICP LP %": lambda v: num(v, 3)},
           "Resultados por instancia: cobertura, demanda no satisfecha y costo. ICP LP = valor de la relajación lineal (cota superior).",
           "tab:inst1b", ["Instancia", "ICP %", "ICP LP %", "Cobertura global %", "Demanda total", "No atendida", "Costo"])
cob = [c for c in i.columns if c.startswith("Cob. ")]
t1b = tabla(i, {}, "Cobertura promedio por nivel de prioridad (\\%) y observaciones.", "tab:inst2",
            ["Instancia", "Estado"] + [c for c in ["Cob. Crítica %", "Cob. Alta %", "Cob. Media %", "Cob. Baja %"] if c in cob] + ["Violaciones"])
obs = """\\textbf{Observaciones por instancia.}
\\begin{itemize}[nosep]
\\item \\textbf{Pequeña:} la zona crítica y la alta quedan al 100\\,\\%; el albergue (baja) recibe poco porque además tiene capacidad de recepción de 600\\,kg. El centro inactivo C3 no despacha y la ruta bloqueada C1$\\to$Z3 no se usa.
\\item \\textbf{Conceptual:} ver la sección siguiente.
\\item \\textbf{Mediana y Grande:} oferta $\\approx75\\,\\%$ de la demanda pero cobertura global $\\approx45\\,\\%$: las capacidades de despacho y de rutas limitan más que el inventario. Las zonas de prioridad baja quedan en 0\\,\\% (efecto descrito en la Sección~\\ref{sec:prioridades}).
\\item \\textbf{Muy grande:} la fase 1 se resuelve en """ + num(float(i.loc[4, "T. fase 1 (s)"]), 1) + """\\,s y la fase 2 en """ + num(float(i.loc[4, "T. fase 2 (s)"]), 1) + """\\,s: minimizar el costo es claramente la parte más costosa. Con 7\\,461 variables la solución sigue siendo cuestión de minutos en un computador personal.
\\end{itemize}"""
(T / "instancias.tex").write_text(t1 + "\n" + t1b + "\n" + obs)

m = pd.read_csv(R / "metodos.csv")
m["Método"] = m["Método"].map({"lexicografico": "Lexicográfico", "ponderado": "Ponderado ($\\varepsilon=10^{-3}$)"})
(T / "metodos.tex").write_text(tabla(m, {"Método": str, "ICP %": lambda v: num(v, 4), "Tiempo total (s)": lambda v: num(v, 3)},
                                     "Método lexicográfico vs.\\ ponderado.", "tab:met"))
s = pd.read_csv(R / "solvers.csv")
(T / "solvers.tex").write_text(tabla(s, {"Tiempo fase 1 (s)": lambda v: num(v, 3), "ICP %": lambda v: num(v, 4)},
                                     "HiGHS vs.\\ CBC en la fase 1 (gap $10^{-4}$, límite 60\\,s).", "tab:solvers"))
e = pd.read_csv(R / "escasez.csv")
(T / "escasez.tex").write_text(tabla(e, {"Oferta/Demanda": lambda v: num(v, 1)},
                                     "Sensibilidad a la escasez (instancia mediana, cobertura promedio por prioridad en \\%).", "tab:esc"))
g = pd.read_csv(R / "escalabilidad_resumen.csv")
g["Brecha LP-MILP (p.p.)"] = g["Brecha LP-MILP (p.p.)"]
(T / "escalabilidad.tex").write_text(tabla(g.rename(columns={"Óptimo probado": "Óptimo probado (de 3)"}),
    {"c·z·k": f0, "Variables": f0, "Restricciones": f0, "T. MILP (s)": lambda v: num(v, 3), "T. LP (s)": lambda v: num(v, 3),
     "Brecha LP-MILP (p.p.)": lambda v: num(v, 4), "Óptimo probado (de 3)": lambda v: str(int(v))},
    "Escalabilidad de la fase 1 (promedio de 3 semillas, límite 60\\,s, gap $10^{-4}$).", "tab:escal"))

# escenario conceptual
from sodah.datos import cargar
from sodah.solver import resolver
from sodah.resultados import interpretar
es = cargar(P / "escenarios/02_conceptual.json"); so = resolver(es); re_ = interpretar(es, so)
pz = re_.por_zona[["Zona", "Prioridad", "Población", "Demanda (u)", "Atendida (u)", "No atendida (u)", "Cobertura %"]]
piv = re_.detalle_demanda.pivot(index="Zona", columns="Ayuda", values="Cobertura %").reindex(pz["Zona"]).reset_index()
pz = pz.merge(piv, on="Zona")
txt = tabla(pz, {"Población": f0, "Demanda (u)": f0, "Atendida (u)": f0, "No atendida (u)": f0},
            "Escenario conceptual: cobertura por zona (total y por tipo de ayuda, \\%).", "tab:conc1")
txt += "\n" + tabla(re_.por_tipo[["Ayuda", "Nombre", "Inventario total", "Demanda", "Atendida", "No atendida", "Cobertura %"]],
                    {"Inventario total": f0, "Demanda": f0, "Atendida": f0, "No atendida": f0},
                    "Escenario conceptual: cobertura por tipo de ayuda.", "tab:conc2")
pc = re_.por_centro.drop(columns=["Activo"])
txt += "\n" + tabla(pc, {c: f0 for c in pc.columns if c.startswith("Enviado")} | {"Carga despachada": f0, "Capacidad despacho": f0},
                    "Escenario conceptual: despachos por centro (unidades), uso de capacidad y costo.", "tab:conc3")
txt += "\n" + tabla(re_.rutas_usadas, {"Carga": f0, "Capacidad": f0}, "Escenario conceptual: rutas utilizadas.", "tab:conc4")
inv = re_.inventario_restante.pivot(index="Centro", columns="Ayuda", values="Restante").reset_index()
txt += "\n" + tabla(inv, {c: f0 for c in inv.columns if c != "Centro"}, "Escenario conceptual: inventario restante (unidades).", "tab:conc5")
txt += f"\n\nResumen: estado {so.estado}; $\\ICP={100*so.icp:.3f}\\,\\%$; cobertura global {re_.resumen['Cobertura global (unidades) (%)']}\\,\\%; demanda no atendida {re_.resumen['Demanda no atendida (u)']:.0f} unidades; costo total de transporte {so.costo:,.2f}; {so.stats.variables} variables ({so.stats.variables_enteras} enteras) y {so.stats.restricciones} restricciones (" + ", ".join(f"{k}: {v}" for k, v in so.stats.por_familia.items()) + ")."
(T / "conceptual.tex").write_text(txt.replace("%)", "\\%)") if False else txt)
print("ok")
