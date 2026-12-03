"""
Branch and Bound DIDÁCTICO.

No reemplaza al solver: sirve para analizar instancias pequeñas paso a paso
(sección 14 del enunciado). Toma el modelo entero de la fase 1 (máxima
cobertura ponderada) construido por `ModeloDistribucion`, lo pasa a forma
matricial y aplica Branch and Bound "a mano":

  1. Resolver la relajación lineal del nodo (scipy.optimize.linprog / HiGHS).
  2. Si es infactible                      -> poda por infactibilidad.
  3. Si su cota no mejora la incumbente    -> poda por cota.
  4. Si la solución es entera              -> nueva incumbente (poda por integralidad).
  5. Si no, elegir la variable más fraccionaria x_j = f y crear dos hijos:
         x_j ≤ ⌊f⌋     y     x_j ≥ ⌈f⌉

Internamente se MINIMIZA V = Σ ã u (demanda insatisfecha ponderada), pero se
reporta el valor en términos de maximización:  ICP = 1 − V  (o Z = escala·ICP).
Para un nodo, la relajación da una COTA SUPERIOR de ICP; una solución entera
da una COTA INFERIOR (incumbente).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pulp
from scipy.optimize import linprog

from .dominio import Escenario
from .modelo import ModeloDistribucion

EPS = 1e-6


@dataclass
class NodoBB:
    id: int
    padre: Optional[int]
    nivel: int
    rama: str                                   # restricción agregada respecto al padre
    cotas: Dict[int, Tuple[float, float]]
    estado: str = "pendiente"
    z: Optional[float] = None                   # valor (maximización) de la relajación
    x: Optional[np.ndarray] = None
    fraccionarias: List[Tuple[str, float]] = field(default_factory=list)
    var_ramificacion: Optional[str] = None
    valor_ramificacion: Optional[float] = None
    hijos: List[int] = field(default_factory=list)
    orden: int = 0                              # orden en que se exploró


@dataclass
class ArbolBB:
    nodos: List[NodoBB]
    nombres: List[str]
    incumbente: Optional[np.ndarray]
    z_incumbente: Optional[float]
    z_relajacion_raiz: Optional[float]
    log: List[str]
    escala: float
    completo: bool
    formulacion: str


def forma_matricial(prob: pulp.LpProblem):
    """Convierte un LpProblem (minimización) en  min c·x  s.a. A_ub x ≤ b_ub, A_eq x = b_eq."""
    vars_ = prob.variables()
    idx = {v.name: i for i, v in enumerate(vars_)}
    n = len(vars_)
    c = np.zeros(n)
    for v, coef in prob.objective.items():
        c[idx[v.name]] = coef
    A_ub, b_ub, A_eq, b_eq = [], [], [], []
    for nombre, con in prob.constraints.items():
        fila = np.zeros(n)
        for v, coef in con.items():
            fila[idx[v.name]] = coef
        rhs = -con.constant
        if con.sense == pulp.LpConstraintLE:
            A_ub.append(fila); b_ub.append(rhs)
        elif con.sense == pulp.LpConstraintGE:
            A_ub.append(-fila); b_ub.append(-rhs)
        else:
            A_eq.append(fila); b_eq.append(rhs)
    lb = [v.lowBound if v.lowBound is not None else 0 for v in vars_]
    ub = [v.upBound if v.upBound is not None else None for v in vars_]
    entera = [v.cat == pulp.LpInteger for v in vars_]
    return vars_, c, (np.array(A_ub) if A_ub else None), (np.array(b_ub) if b_ub else None), \
        (np.array(A_eq) if A_eq else None), (np.array(b_eq) if b_eq else None), lb, ub, entera


def _formulacion_texto(m: ModeloDistribucion, prob: pulp.LpProblem, nombres: Dict[str, str], escala: float) -> str:
    """Texto legible del problema entero (objetivo en forma de maximización)."""
    lin = []
    terms = []
    for (c, z, k), v in m.x.items():
        coef = m.a_norm[z, k] * escala
        terms.append(f"{coef:g}·{nombres[v.name]}")
    lin.append("max  Z = " + " + ".join(terms))
    lin.append("s.a.")
    for nombre, con in prob.constraints.items():
        if nombre.startswith("R5"):
            continue
        partes = [f"{coef:g}·{nombres[v.name]}" for v, coef in con.items()]
        signo = {pulp.LpConstraintLE: "≤", pulp.LpConstraintGE: "≥", pulp.LpConstraintEQ: "="}[con.sense]
        lin.append(f"   [{nombre}]  " + " + ".join(partes) + f" {signo} {-con.constant:g}")
    for (c, z, k), v in m.x.items():
        lin.append(f"   0 ≤ {nombres[v.name]} ≤ {v.upBound:g},  {'entera' if v.cat == pulp.LpInteger else 'continua'}")
    return "\n".join(lin)


def branch_and_bound(esc: Escenario, max_nodos: int = 60, estrategia: str = "profundidad",
                     escala: Optional[float] = None) -> ArbolBB:
    """
    estrategia: 'profundidad' (DFS, explora primero la rama ≤) o 'mejor_cota'.
    escala: factor para presentar Z = escala·ICP (por defecto 100 -> ICP en %).
    """
    m = ModeloDistribucion(esc)
    prob = m.construir("cobertura")
    vars_, c, A_ub, b_ub, A_eq, b_eq, lb, ub, entera = forma_matricial(prob)
    # nombres legibles
    legible = {}
    for (cc, z, k), v in m.x.items():
        legible[v.name] = f"x[{cc},{z},{k}]"
    for (z, k), v in m.u.items():
        legible[v.name] = f"u[{z},{k}]"
    nombres = [legible.get(v.name, v.name) for v in vars_]
    escala = escala if escala is not None else 100.0
    const = 1.0  # ICP = 1 - V

    def a_max(v):           # convierte V (min) a Z (max)
        return escala * (const - v)

    log: List[str] = []
    form = _formulacion_texto(m, prob, legible, escala)
    raiz = NodoBB(0, None, 0, "raíz (relajación lineal)", {})
    nodos = [raiz]
    pendientes = [0]
    inc_x, inc_V = None, math.inf
    orden = 0
    zr = None

    def resolver_lp(nodo: NodoBB):
        b = [(lb[i], ub[i]) for i in range(len(vars_))]
        for j, (lo, hi) in nodo.cotas.items():
            b[j] = (lo, hi)
        r = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=b, method="highs")
        return r

    while pendientes and orden < max_nodos:
        if estrategia == "mejor_cota":
            # mejor cota: el pendiente cuyo padre tiene mayor Z_LP
            pendientes.sort(key=lambda i: -(nodos[nodos[i].padre].z if nodos[i].padre is not None else 0))
            nid = pendientes.pop(0)
        else:
            nid = pendientes.pop()           # pila -> DFS
        nodo = nodos[nid]
        orden += 1
        nodo.orden = orden
        r = resolver_lp(nodo)
        if r.status != 0:
            nodo.estado = "podado: infactible"
            log.append(f"Nodo {nid} ({nodo.rama}): relajación INFACTIBLE -> poda por infactibilidad.")
            continue
        V = r.fun * m.a_min          # el objetivo del modelo está escalado por 1/ã_min
        nodo.z = a_max(V)
        nodo.x = r.x
        if nid == 0:
            zr = nodo.z
        nodo.fraccionarias = [(nombres[j], r.x[j]) for j in range(len(vars_))
                              if entera[j] and abs(r.x[j] - round(r.x[j])) > EPS]
        desc = ", ".join(f"{nombres[j]}={r.x[j]:.4g}" for j in range(len(vars_))
                         if nombres[j].startswith("x") and abs(r.x[j]) > EPS)
        log.append(f"Nodo {nid} [{nodo.rama}]  Z_LP = {nodo.z:.4f}  ->  {desc}")
        if V >= inc_V - EPS * m.a_min:
            nodo.estado = "podado: cota"
            log.append(f"   Cota {nodo.z:.4f} ≤ incumbente {a_max(inc_V):.4f} -> poda por cota.")
            continue
        if not nodo.fraccionarias:
            nodo.estado = "entera (incumbente)"
            inc_x, inc_V = r.x.copy(), V
            log.append(f"   Solución ENTERA -> nueva incumbente Z = {nodo.z:.4f}. Poda por integralidad.")
            for n2 in nodos:  # marcar incumbentes anteriores
                if n2 is not nodo and n2.estado == "entera (incumbente)":
                    n2.estado = "entera (superada)"
            continue
        # variable más fraccionaria
        j = max((jj for jj in range(len(vars_)) if entera[jj] and abs(r.x[jj] - round(r.x[jj])) > EPS),
                key=lambda jj: (min(r.x[jj] - math.floor(r.x[jj]), math.ceil(r.x[jj]) - r.x[jj]), -jj))
        f = r.x[j]
        nodo.var_ramificacion, nodo.valor_ramificacion = nombres[j], f
        nodo.estado = "ramificado"
        lo_j, hi_j = nodo.cotas.get(j, (lb[j], ub[j]))
        izq = NodoBB(len(nodos), nid, nodo.nivel + 1, f"{nombres[j]} ≤ {math.floor(f)}",
                     {**nodo.cotas, j: (lo_j, math.floor(f))})
        nodos.append(izq)
        der = NodoBB(len(nodos), nid, nodo.nivel + 1, f"{nombres[j]} ≥ {math.ceil(f)}",
                     {**nodo.cotas, j: (math.ceil(f), hi_j)})
        nodos.append(der)
        nodo.hijos = [izq.id, der.id]
        log.append(f"   Fraccionarias: " + ", ".join(f"{n}={v:.4g}" for n, v in nodo.fraccionarias))
        log.append(f"   Se ramifica sobre {nombres[j]} = {f:.4g}:  {izq.rama}  |  {der.rama}")
        if estrategia == "profundidad":
            pendientes += [der.id, izq.id]       # se explora primero la rama izquierda (≤)
        else:
            pendientes += [izq.id, der.id]

    completo = not pendientes
    for i in pendientes:
        nodos[i].estado = "sin explorar"
    log.append("")
    if inc_x is not None:
        log.append(f"Mejor solución entera encontrada: Z = {a_max(inc_V):.4f}")
        log.append(f"Cota de la relajación en la raíz: Z_LP = {zr:.4f}  (brecha = {zr - a_max(inc_V):.4f})")
    log.append("Árbol completo: la incumbente es ÓPTIMA." if completo else
               f"Se alcanzó el máximo de {max_nodos} nodos: árbol incompleto.")
    return ArbolBB(nodos, nombres, inc_x, a_max(inc_V) if inc_x is not None else None, zr, log, escala,
                   completo, form)


# ------------------------------------------------------------------ dibujo
COLORES = {"ramificado": "#dbe7f5", "podado: cota": "#f6d8d2", "podado: infactible": "#e3e3e3",
           "entera (incumbente)": "#cfe9cf", "entera (superada)": "#eef5e0", "sin explorar": "#ffffff"}


def dibujar_arbol(arbol: ArbolBB, ax=None, mostrar_x: bool = True):
    import matplotlib.pyplot as plt
    nodos = arbol.nodos
    # posiciones: hojas consecutivas, padres centrados
    pos = {}
    contador = [0]

    def ubicar(i):
        n = nodos[i]
        if not n.hijos:
            pos[i] = (contador[0], -n.nivel)
            contador[0] += 1
        else:
            for h in n.hijos:
                ubicar(h)
            xs = [pos[h][0] for h in n.hijos]
            pos[i] = (sum(xs) / len(xs), -n.nivel)
    ubicar(0)
    ancho = max(contador[0], 1)
    prof = max(n.nivel for n in nodos) + 1
    if ax is None:
        fig, ax = plt.subplots(figsize=(max(6, 2.6 * ancho), 2.1 * prof + 0.5))
    for n in nodos:
        for h in n.hijos:
            (x0, y0), (x1, y1) = pos[n.id], pos[h]
            ax.plot([x0, x1], [y0 - 0.22, y1 + 0.22], color="#888", lw=1, zorder=1)
            xm, ym = x0 + 0.5 * (x1 - x0), y0 + 0.5 * (y1 - y0)
            izquierda = x1 < x0
            ax.text(xm + (-0.04 if izquierda else 0.04), ym, nodos[h].rama, fontsize=7,
                    ha="right" if izquierda else "left", va="center",
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.9), zorder=2)
    for n in nodos:
        x, y = pos[n.id]
        lineas = [f"N{n.id}" + (f" (#{n.orden})" if n.orden else "")]
        if n.z is not None:
            lineas.append(f"Z = {n.z:.3f}")
        if mostrar_x and n.fraccionarias:
            lineas.append(", ".join(f"{a.split('[')[1].rstrip(']') if '[' in a else a}={v:.2f}"
                                    for a, v in n.fraccionarias[:2]))
        lineas.append(n.estado)
        ax.text(x, y, "\n".join(lineas), ha="center", va="center", fontsize=7.5, zorder=3,
                bbox=dict(boxstyle="round,pad=0.35", fc=COLORES.get(n.estado, "white"), ec="#555"))
    ax.set_xlim(-0.8, ancho - 0.2)
    ax.set_ylim(-prof + 0.4, 0.6)
    ax.axis("off")
    return ax


# ================================================================== modo didáctico
ETIQUETA_ESTADO = {"ramificado": "Se ramifica", "podado: cota": "Poda por cota",
                   "podado: infactible": "Poda por infactibilidad",
                   "entera (incumbente)": "Entera: mejor solución",
                   "entera (superada)": "Entera (luego superada)", "sin explorar": "Sin explorar"}
COLOR_BORDE = {"ramificado": "#2f6db5", "podado: cota": "#c0392b", "podado: infactible": "#7f8c8d",
               "entera (incumbente)": "#1e8449", "entera (superada)": "#7daa57", "sin explorar": "#aaaaaa"}


def _corto(nombre: str) -> str:
    """x[C1,Z1,MERC] -> Z1·MERC (más legible en el dibujo)."""
    if "[" in nombre:
        partes = nombre.split("[")[1].rstrip("]").split(",")
        return "·".join(partes[1:]) if len(partes) == 3 else ",".join(partes)
    return nombre


def pasos_didacticos(arbol: ArbolBB) -> List[dict]:
    """Devuelve, en el orden en que se exploraron los nodos, una explicación en lenguaje
    sencillo de lo que ocurrió en cada paso (incluye la mejor solución conocida en ese momento)."""
    explorados = sorted((n for n in arbol.nodos if n.orden), key=lambda n: n.orden)
    mejor = None
    pasos = []
    for n in explorados:
        antes = mejor
        if n.estado.startswith("entera") and n.z is not None and (mejor is None or n.z > mejor):
            mejor = n.z
        txt = []
        if n.padre is None:
            txt.append("<b>Nodo raíz.</b> Resolvemos el problema <b>permitiendo decimales</b> "
                       "(relajación lineal).")
        else:
            txt.append(f"<b>Nodo N{n.id}</b>: al problema del nodo N{n.padre} le agregamos la "
                       f"restricción <b>{n.rama}</b>.")
        if n.estado == "podado: infactible":
            txt.append("Con esa restricción el problema <b>no tiene solución</b>. "
                       "→ <span style='color:#7f8c8d'><b>Poda por infactibilidad</b></span>: no se sigue por aquí.")
        else:
            txt.append(f"La relajación da <b>Z = {n.z:.3f}</b>. Esto es una <b>cota superior</b>: "
                       "ninguna solución entera de esta rama puede ser mejor.")
            if n.estado == "podado: cota":
                txt.append(f"Ya tenemos una solución entera con Z = {antes:.3f}. Como {n.z:.3f} ≤ {antes:.3f}, "
                           "esta rama <b>no puede mejorarla</b>. → <span style='color:#c0392b'><b>Poda por "
                           "cota</b></span>.")
            elif n.estado.startswith("entera"):
                txt.append("¡Todas las variables salieron <b>enteras</b>! Es una solución válida.")
                if antes is None or n.z > antes:
                    txt.append(f"Es la <b>mejor encontrada hasta ahora</b> (incumbente): Z = {n.z:.3f}. "
                               "→ <span style='color:#1e8449'><b>Poda por integralidad</b></span>: "
                               "no hace falta dividir más.")
            elif n.estado == "ramificado":
                fr = ", ".join(f"{a} = {v:.3f}" for a, v in n.fraccionarias[:4])
                if len(n.fraccionarias) > 4:
                    fr += f" … (+{len(n.fraccionarias) - 4})"
                f = n.valor_ramificacion
                txt.append(f"Pero hay variables con <b>decimales</b>: {fr}.")
                txt.append(f"Elegimos la más fraccionaria, <b>{n.var_ramificacion} = {f:.3f}</b>, y "
                           f"<b>dividimos</b> el problema en dos ramas: <b>≤ {math.floor(f)}</b> y "
                           f"<b>≥ {math.ceil(f)}</b> (entre {math.floor(f)} y {math.ceil(f)} no hay enteros, "
                           "así que no se pierde ninguna solución).")
        txt.append(f"<i>Mejor solución entera conocida: "
                   f"{'ninguna todavía' if mejor is None else f'Z = {mejor:.3f}'}.</i>")
        pasos.append({"nodo": n, "html": "<br>".join(txt), "mejor": mejor})
    return pasos


def resumen_arbol(arbol: ArbolBB) -> dict:
    est = [n.estado for n in arbol.nodos]
    return {"explorados": sum(1 for n in arbol.nodos if n.orden),
            "cota": est.count("podado: cota"), "infactible": est.count("podado: infactible"),
            "enteras": sum(1 for e in est if e.startswith("entera")),
            "sin_explorar": est.count("sin explorar")}


def dibujar_arbol_paso(arbol: ArbolBB, ax, paso: Optional[int] = None):
    """Dibuja el árbol hasta el paso `paso` (orden de exploración). Los nodos creados pero aún no
    explorados se muestran punteados; el nodo del paso actual se resalta."""
    nodos = arbol.nodos
    total = max((n.orden for n in nodos), default=0)
    paso = total if paso is None else paso
    compacto = len(nodos) > 15
    pos, contador = {}, [0]

    def ubicar(i):
        n = nodos[i]
        if not n.hijos:
            pos[i] = (contador[0], -n.nivel)
            contador[0] += 1
        else:
            for h in n.hijos:
                ubicar(h)
            pos[i] = (sum(pos[h][0] for h in n.hijos) / len(n.hijos), -n.nivel)
    ubicar(0)

    def visible(n):
        return (n.orden and n.orden <= paso) or (n.padre is not None and 0 < nodos[n.padre].orden <= paso)

    for n in nodos:
        if not visible(n) or n.padre is None:
            continue
        (x0, y0), (x1, y1) = pos[n.padre], pos[n.id]
        ax.plot([x0, x1], [y0 - 0.25, y1 + 0.25], color="#9aa5b1", lw=1.2, zorder=1)
        if not compacto:
            izq = x1 < x0
            ax.text((x0 + x1) / 2 + (-0.05 if izq else 0.05), (y0 + y1) / 2, _corto(_rama_var(n.rama)) + n.rama[len(_rama_var(n.rama)):], fontsize=7.5,
                    ha="right" if izq else "left", va="center", color="#34495e",
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"), zorder=2)
    for n in nodos:
        if not visible(n):
            continue
        x, y = pos[n.id]
        explorado = n.orden and n.orden <= paso
        actual = n.orden == paso
        if explorado:
            est = n.estado
            if est.startswith("entera") and n.orden < paso:
                est = n.estado
            fc = COLORES.get(est, "white")
            ec = COLOR_BORDE.get(est, "#555")
            lineas = [f"N{n.id}"]
            if n.z is not None:
                lineas.append(f"Z={n.z:.2f}")
            if not compacto:
                if n.estado == "ramificado":
                    lineas.append(f"{_corto(n.var_ramificacion)}={n.valor_ramificacion:.2f}")
                lineas.append(ETIQUETA_ESTADO.get(n.estado, n.estado))
            ls, lw = "-", (3 if actual else 1.2)
        else:
            fc, ec, ls, lw = "white", "#aaaaaa", "--", 1
            lineas = [f"N{n.id}", "pendiente"]
        ax.text(x, y, "\n".join(lineas), ha="center", va="center", fontsize=7 if compacto else 8, zorder=3,
                bbox=dict(boxstyle="round,pad=0.4", fc=fc, ec="#e67e22" if actual else ec, lw=lw, ls=ls))
    ancho = max(contador[0], 1)
    prof = max(n.nivel for n in nodos) + 1
    ax.set_xlim(-0.8, ancho - 0.2)
    ax.set_ylim(-prof + 0.4, 0.6)
    ax.axis("off")
    # posición relativa (0..1) del nodo actual, para centrar la vista en la interfaz
    act = next((n for n in nodos if n.orden == paso), nodos[0])
    x, y = pos[act.id]
    ax.frac_actual = ((x + 0.8) / (ancho + 0.6), (0.6 - y) / (prof + 0.2))
    return ax


def _rama_var(rama: str) -> str:
    for s in (" ≤ ", " ≥ "):
        if s in rama:
            return rama.split(s)[0]
    return rama
