"""
Ejecución del solver.

Usa PuLP como lenguaje de modelado. Solvers soportados:
  * HiGHS (por defecto, paquete `highspy`): LP con simplex dual / MIP con
    branch-and-cut.
  * CBC (COIN-OR Branch and Cut, viene incluido con PuLP).
Si HiGHS no está instalado se usa CBC automáticamente.

Método lexicográfico (por defecto):
   Fase 1: minimizar la demanda insatisfecha ponderada  -> V1*
   Fase 2: entre todas las soluciones con  Σ ã u ≤ V1* + tol,
           minimizar el costo de transporte.
Así la cobertura NUNCA se sacrifica por ahorrar costo, y el costo actúa como
criterio de desempate.

Método ponderado:
   Un solo objetivo  Σ ã u + ε·ã_min·costo/Cmax  con ε < 1, de modo que todo
   el término de costo vale menos que una unidad de la ayuda menos valiosa.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pulp

from .dominio import Escenario
from .modelo import Estadisticas, ModeloDistribucion
from .validacion import ResultadoValidacion, validar

ESTADOS = {1: "Óptimo", 2: "Factible (no se probó optimalidad: límite de tiempo)",
           0: "Sin solución (límite de tiempo)", -1: "Infactible", -2: "No acotado", -3: "Indefinido"}


@dataclass
class Solucion:
    estado: str = "No resuelto"
    codigo: int = 0
    metodo: str = ""
    relajado: bool = False
    x: Dict[Tuple[str, str, str], float] = field(default_factory=dict)
    u: Dict[Tuple[str, str], float] = field(default_factory=dict)
    insatisfecha_ponderada: Optional[float] = None    # V1 = Σ ã u
    icp: Optional[float] = None                       # 1 - V1
    costo: Optional[float] = None
    valor_objetivo: Optional[float] = None            # valor reportado por el solver (último modelo)
    tiempo_construccion: float = 0.0
    tiempo_solver: float = 0.0
    tiempo_fase1: float = 0.0
    tiempo_fase2: float = 0.0
    stats: Estadisticas = field(default_factory=Estadisticas)
    validacion: ResultadoValidacion = field(default_factory=ResultadoValidacion)
    mensajes: List[str] = field(default_factory=list)
    diagnostico: List[str] = field(default_factory=list)
    modelo: Optional[ModeloDistribucion] = None

    @property
    def tiene_solucion(self) -> bool:
        return self.codigo in (1, 2)


def solver_disponible(nombre: str) -> bool:
    if nombre == "HiGHS":
        return pulp.HiGHS(msg=False).available()
    return pulp.PULP_CBC_CMD(msg=False).available()


GAP_FASE2 = 1e-3   # gap relativo aceptado en la fase 2 (costo): criterio secundario


def _cbc(cfg, tiempo=None, gap=None):
    """Crea el objeto solver de PuLP según la configuración (HiGHS o CBC)."""
    kw = dict(msg=False, timeLimit=tiempo or cfg.tiempo_limite,
              gapRel=cfg.gap_relativo if gap is None else gap)
    if cfg.solver == "HiGHS" and solver_disponible("HiGHS"):
        return pulp.HiGHS(**kw)
    return pulp.PULP_CBC_CMD(**kw)


def _resolver(prob, cfg, gap=None) -> Tuple[int, float]:
    t0 = time.perf_counter()
    prob.solve(_cbc(cfg, gap=gap))
    return prob.sol_status, time.perf_counter() - t0


def _val(v):
    return v.varValue if v.varValue is not None else 0.0


def resolver(esc: Escenario) -> Solucion:
    sol = Solucion(metodo=esc.config.metodo, relajado=esc.config.relajar_integralidad)

    # 1. validar
    sol.validacion = validar(esc)
    if not sol.validacion.ok:
        sol.estado = "Datos inválidos"
        sol.codigo = -9
        sol.mensajes.append("Corrija los errores de validación antes de optimizar.")
        return sol

    cfg = esc.config
    m = ModeloDistribucion(esc)
    sol.modelo = m
    relajar = cfg.relajar_integralidad

    # 2-4. generar variables, objetivo y restricciones
    if cfg.metodo == "ponderado":
        prob = m.construir("ponderado", relajar=relajar, epsilon=cfg.epsilon_costo)
    else:
        prob = m.construir("cobertura", relajar=relajar)
    sol.stats = m.stats
    sol.tiempo_construccion = m.stats.tiempo_construccion

    # 5. ejecutar solver (fase 1 o modelo ponderado)
    codigo, t1 = _resolver(prob, cfg)
    sol.tiempo_fase1 = t1
    sol.codigo = codigo
    sol.estado = ESTADOS.get(codigo, str(codigo))

    if codigo not in (1, 2):
        if codigo == -1:
            sol.diagnostico = diagnosticar_infactibilidad(m, cfg)
        sol.tiempo_solver = t1
        return sol

    x1 = {k: _val(v) for k, v in m.x.items()}
    u1 = {k: _val(v) for k, v in m.u.items()}
    V1 = sum(m.a_norm[k] * val for k, val in u1.items())
    sol.valor_objetivo = pulp.value(prob.objective)

    # Fase 2 (solo lexicográfico)
    if cfg.metodo == "lexicografico" and m.arcos:
        tol = 1e-4 * m.a_min + 1e-12
        m2 = ModeloDistribucion(esc)
        prob2 = m2.construir("costo", cota_insatisfecha=V1 + tol, relajar=relajar)
        codigo2, t2 = _resolver(prob2, cfg, gap=max(cfg.gap_relativo, GAP_FASE2))
        sol.tiempo_fase2 = t2
        if codigo2 in (1, 2):
            x1 = {k: _val(v) for k, v in m2.x.items()}
            u1 = {k: _val(v) for k, v in m2.u.items()}
            sol.valor_objetivo = pulp.value(prob2.objective)
            sol.mensajes.append("Fase 1: máxima cobertura ponderada. "
                                "Fase 2: mínimo costo manteniendo esa cobertura.")
            if codigo2 == 2:
                sol.mensajes.append("La fase 2 alcanzó el límite de tiempo: la cobertura es la de la fase 1, "
                                    "pero el costo podría reducirse un poco más con más tiempo.")
        else:
            sol.mensajes.append("La fase 2 (minimizar costo) no terminó; se reporta la solución de la fase 1.")

    sol.tiempo_solver = sol.tiempo_fase1 + sol.tiempo_fase2
    # limpieza numérica
    sol.x = {k: (round(v) if abs(v - round(v)) < 1e-6 else v) for k, v in x1.items() if v > 1e-7}
    sol.u = {k: (round(v) if abs(v - round(v)) < 1e-6 else v) for k, v in u1.items()}
    sol.insatisfecha_ponderada = sum(m.a_norm[k] * val for k, val in sol.u.items())
    sol.icp = 1.0 - sol.insatisfecha_ponderada
    sol.costo = sum(m.rutas[c, z].costo_unitario * m.p[k] * v for (c, z, k), v in sol.x.items())
    if relajar:
        sol.mensajes.append("Se resolvió la RELAJACIÓN LINEAL: las cantidades pueden ser fraccionarias.")
    return sol


def diagnosticar_infactibilidad(m: ModeloDistribucion, cfg) -> List[str]:
    """Resuelve un modelo auxiliar con holguras en las coberturas mínimas para
    identificar qué exigencias no pueden cumplirse."""
    msgs = []
    if not any(z.cobertura_minima > 0 for z in m.esc.zonas):
        return ["El modelo es infactible pero no hay coberturas mínimas; revise los datos."]
    aux = ModeloDistribucion(m.esc)
    prob = aux.construir("cobertura", holgura_cobertura_minima=True, relajar=cfg.relajar_integralidad)
    prob.solve(_cbc(cfg))
    if prob.sol_status not in (1, 2):
        return ["No fue posible diagnosticar la infactibilidad."]
    msgs.append("Las siguientes coberturas mínimas no pueden cumplirse con los recursos, rutas, "
                "capacidades y presupuesto actuales (faltante mínimo en unidades):")
    for (z, k), h in aux.holguras.items():
        if (h.varValue or 0) > 1e-6:
            msgs.append(f"  • Zona '{z}', ayuda '{k}': faltan {h.varValue:g} unidades.")
    msgs.append("Sugerencia: reduzca la cobertura mínima de esas zonas, habilite rutas, "
                "aumente capacidades/presupuesto o inventario.")
    return msgs
