r"""
Construcción automática del modelo de optimización (PuLP).

Resumen del modelo (ver el informe para la explicación completa)
-----------------------------------------------------------------
Conjuntos
  C  centros activos            Z  zonas            K  tipos de ayuda
  A  ⊆ C×Z×K  arcos válidos: ruta (c,z) disponible, ayuda k no prohibida en
               la ruta, el centro tiene inventario utilizable de k y la zona
               demanda k.

Parámetros
  I_ck inventario, S_ck reserva mínima, D_c capacidad de despacho,
  U_cz capacidad de la ruta, c_cz costo por unidad de carga,
  d_zk demanda, p_k peso unitario, w_z peso de la prioridad de la zona,
  β_k importancia del tipo, m_z cobertura mínima, R_z capacidad de recepción,
  B presupuesto de transporte.

  Coeficiente de valor de una unidad atendida:
        a_zk = w_z · β_k / Dtot_k ,   Dtot_k = Σ_z d_zk
  y su versión normalizada  ã_zk = a_zk / Σ_{z,k} a_zk d_zk .

Variables
  x_czk ≥ 0  (entera si k es indivisible)  unidades de k enviadas de c a z
  u_zk  ≥ 0                                 demanda de k NO atendida en z

Objetivo (fase 1)      min  Σ ã_zk u_zk     (= 1 − ICP, índice de cobertura ponderada)
Objetivo (fase 2)      min  Σ c_cz p_k x_czk   s.a.  Σ ã u ≤ V1*   (lexicográfico)
Objetivo (ponderado)   min  Σ ã u + ε·ã_min·(Σ c p x)/Cmax   (se resuelve dividido por ã_min)

Restricciones
  (R1) Σ_z x_czk ≤ I_ck − S_ck                   inventario (+ reserva mínima)
  (R2) Σ_{z,k} p_k x_czk ≤ D_c                   capacidad de despacho
  (R3) Σ_k p_k x_czk ≤ U_cz                      capacidad de la ruta
  (R4) rutas bloqueadas: la variable no existe (equivale a x = 0)
  (R5) Σ_c x_czk + u_zk = d_zk                   balance de demanda (atendido ≤ demanda)
  (R6) u_zk ≥ 0 permite demanda parcialmente insatisfecha
  (A1) Σ_c x_czk ≥ m_z d_zk                      cobertura mínima por zona
  (A2) Σ c_cz p_k x_czk ≤ B                      presupuesto global de transporte
  (A3) Σ_{c,k} p_k x_czk ≤ R_z                   capacidad de recepción de la zona
  (A4) incompatibilidad ayuda–ruta: variable no creada
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pulp

from .dominio import Escenario

TOL = 1e-9


@dataclass
class Estadisticas:
    variables: int = 0
    variables_enteras: int = 0
    variables_continuas: int = 0
    restricciones: int = 0
    por_familia: Dict[str, int] = field(default_factory=dict)
    tiempo_construccion: float = 0.0


class ModeloDistribucion:
    """Traduce un Escenario a un problema PuLP. No resuelve nada por sí mismo."""

    def __init__(self, esc: Escenario):
        self.esc = esc
        t0 = time.perf_counter()
        self._preparar_parametros()
        self.tiempo_preparacion = time.perf_counter() - t0

    # ------------------------------------------------------------------ datos
    def _preparar_parametros(self):
        esc = self.esc
        self.C = [c.id for c in esc.centros if c.activo]
        self.Z = [z.id for z in esc.zonas]
        self.K = [t.id for t in esc.tipos]
        self.p = {t.id: t.peso_unitario for t in esc.tipos}
        self.beta = {t.id: t.importancia for t in esc.tipos}
        self.entera = {t.id: t.indivisible for t in esc.tipos}
        self.w = {z.id: esc.peso_prioridad(z.prioridad) for z in esc.zonas}
        self.d = {(z.id, k): float(z.demanda.get(k, 0.0)) for z in esc.zonas for k in self.K}
        self.disp = {}   # inventario utilizable I - S
        for c in esc.centros:
            if c.activo:
                for k in self.K:
                    self.disp[c.id, k] = max(0.0, c.inventario.get(k, 0.0) - c.reserva_minima.get(k, 0.0))
        self.D = {c.id: c.capacidad_despacho for c in esc.centros if c.activo}

        # Rutas utilizables (R4: bloqueadas o de centros inactivos se descartan)
        self.rutas = {}
        for r in esc.rutas:
            if r.disponible and r.centro in self.D and r.capacidad > 0:
                self.rutas[r.centro, r.zona] = r

        # Coeficientes de la función objetivo
        Dtot = {k: sum(self.d[z, k] for z in self.Z) for k in self.K}
        self.a = {(z, k): (self.w[z] * self.beta[k] / Dtot[k]) if Dtot[k] > 0 else 0.0
                  for z in self.Z for k in self.K}
        self.N = sum(self.a[z, k] * self.d[z, k] for z in self.Z for k in self.K) or 1.0
        self.a_norm = {zk: v / self.N for zk, v in self.a.items()}
        positivos = [v for zk, v in self.a_norm.items() if v > 0 and self.d[zk] > 0]
        self.a_min = min(positivos) if positivos else 1.0

        # Arcos válidos (c,z,k) -> preprocesamiento que reduce variables
        self.arcos: List[Tuple[str, str, str]] = []
        for (c, z), r in self.rutas.items():
            for k in self.K:
                if k in r.tipos_prohibidos:          # A4 incompatibilidad
                    continue
                if self.disp[c, k] <= TOL or self.d[z, k] <= TOL:
                    continue
                self.arcos.append((c, z, k))

        # Cota superior de costo total (para el método ponderado)
        self.Cmax = sum(self.D[c] * max((r.costo_unitario for (cc, _), r in self.rutas.items() if cc == c),
                                        default=0.0) for c in self.D) or 1.0

    # ---------------------------------------------------------------- modelo
    def construir(self, objetivo: str = "cobertura", cota_insatisfecha: Optional[float] = None,
                  relajar: bool = False, epsilon: float = 1e-3,
                  holgura_cobertura_minima: bool = False) -> pulp.LpProblem:
        """
        objetivo:
          'cobertura' -> fase 1: min demanda insatisfecha ponderada
          'costo'     -> fase 2: min costo con Σ ã u ≤ cota_insatisfecha
          'ponderado' -> un solo objetivo: insatisfecha + ε·costo normalizado
        relajar: True = todas las variables continuas (relajación lineal).
        holgura_cobertura_minima: añade variables de holgura a (A1) para
          diagnosticar infactibilidad (se usa solo en el diagnóstico).
        """
        t0 = time.perf_counter()
        esc = self.esc
        prob = pulp.LpProblem("Distribucion_Ayudas", pulp.LpMinimize)
        ic = {c: i for i, c in enumerate(self.C)}
        iz = {z: i for i, z in enumerate(self.Z)}
        ik = {k: i for i, k in enumerate(self.K)}
        self.ic, self.iz, self.ik = ic, iz, ik
        fam: Dict[str, int] = {}

        def add(expr, nombre, familia):
            prob.addConstraint(expr, nombre)
            fam[familia] = fam.get(familia, 0) + 1

        # ---------------- variables
        x = {}
        for (c, z, k) in self.arcos:
            cota = min(self.disp[c, k], self.d[z, k])
            cat = pulp.LpInteger if (self.entera[k] and not relajar) else pulp.LpContinuous
            if cat == pulp.LpInteger:
                cota = math.floor(cota + TOL)
            x[c, z, k] = pulp.LpVariable(f"x_{ic[c]}_{iz[z]}_{ik[k]}", lowBound=0, upBound=cota, cat=cat)
        u = {}
        for z in self.Z:
            for k in self.K:
                if self.d[z, k] > TOL:
                    u[z, k] = pulp.LpVariable(f"u_{iz[z]}_{ik[k]}", lowBound=0, upBound=self.d[z, k])
        self.x, self.u = x, u

        costo = pulp.lpSum(self.rutas[c, z].costo_unitario * self.p[k] * v for (c, z, k), v in x.items())
        insatisf = pulp.lpSum(self.a_norm[z, k] * v for (z, k), v in u.items())
        self.expr_costo, self.expr_insatisf = costo, insatisf

        # ---------------- función objetivo
        holguras = {}
        # ESCALADO NUMÉRICO: los coeficientes ã pueden ser muy pequeños (~1e-6) y quedar por
        # debajo de las tolerancias del solver (~1e-7), que terminaría antes del óptimo. Por eso
        # se optimiza  V/ã_min  (el coeficiente más pequeño vale 1). Dividir el objetivo por una
        # constante positiva no cambia la solución óptima.
        insatisf_esc = pulp.lpSum((self.a_norm[z, k] / self.a_min) * v for (z, k), v in u.items())
        if objetivo == "cobertura":
            obj = insatisf_esc
        elif objetivo == "costo":
            obj = costo
        elif objetivo == "ponderado":
            obj = insatisf_esc + epsilon * costo / self.Cmax
        else:
            raise ValueError(objetivo)
        if not holgura_cobertura_minima:   # el diagnóstico solo minimiza holguras (abajo)
            prob += obj

        # ---------------- restricciones obligatorias
        # (R1) inventario utilizable (incluye A-reserva mínima: I - S)
        for c in self.C:
            for k in self.K:
                vs = [x[c, z, k] for z in self.Z if (c, z, k) in x]
                if vs:
                    add(pulp.lpSum(vs) <= self.disp[c, k], f"R1_inv_{ic[c]}_{ik[k]}", "R1 Inventario")
        # (R2) capacidad de despacho del centro
        for c in self.C:
            vs = [self.p[k] * v for (cc, z, k), v in x.items() if cc == c]
            if vs:
                add(pulp.lpSum(vs) <= self.D[c], f"R2_desp_{ic[c]}", "R2 Despacho")
        # (R3) capacidad de la ruta
        for (c, z), r in self.rutas.items():
            vs = [self.p[k] * x[c, z, k] for k in self.K if (c, z, k) in x]
            if vs:
                add(pulp.lpSum(vs) <= r.capacidad, f"R3_ruta_{ic[c]}_{iz[z]}", "R3 Ruta")
        # (R5) balance de demanda: atendido + no atendido = demanda
        for (z, k), uv in u.items():
            vs = [x[c, z, k] for c in self.C if (c, z, k) in x]
            add(pulp.lpSum(vs) + uv == self.d[z, k], f"R5_dem_{iz[z]}_{ik[k]}", "R5 Demanda")

        # ---------------- restricciones adicionales
        # (A1) cobertura mínima por zona y tipo
        for zona in esc.zonas:
            if zona.cobertura_minima > TOL:
                for k in self.K:
                    if (zona.id, k) in u:
                        lhs = pulp.lpSum(x[c, zona.id, k] for c in self.C if (c, zona.id, k) in x)
                        rhs = zona.cobertura_minima * self.d[zona.id, k]
                        if holgura_cobertura_minima:
                            h = pulp.LpVariable(f"h_{iz[zona.id]}_{ik[k]}", lowBound=0)
                            holguras[zona.id, k] = h
                            lhs = lhs + h
                        add(lhs >= rhs, f"A1_min_{iz[zona.id]}_{ik[k]}", "A1 Cobertura mínima")
        # (A2) presupuesto de transporte
        B = esc.config.presupuesto_transporte
        if B is not None and x:
            add(costo <= B, "A2_presupuesto", "A2 Presupuesto")
        # (A3) capacidad de recepción de la zona
        for zona in esc.zonas:
            if zona.capacidad_recepcion is not None:
                vs = [self.p[k] * v for (c, z, k), v in x.items() if z == zona.id]
                if vs:
                    add(pulp.lpSum(vs) <= zona.capacidad_recepcion, f"A3_recep_{iz[zona.id]}",
                        "A3 Recepción zona")
        # fase 2 del método lexicográfico
        if objetivo == "costo" and cota_insatisfecha is not None:
            # se escala por 1/ã_min para que la fila quede bien condicionada numéricamente
            add(pulp.lpSum((self.a_norm[z, k] / self.a_min) * v for (z, k), v in u.items())
                <= cota_insatisfecha / self.a_min, "LEX_cobertura", "Lexicográfica (fase 2)")

        if holgura_cobertura_minima:
            prob.setObjective(pulp.lpSum(holguras.values()) if holguras else pulp.lpSum([]))
        self.holguras = holguras

        n_ent = sum(1 for v in prob.variables() if v.cat == pulp.LpInteger)
        n_var = len(x) + len(u) + len(holguras)
        self.stats = Estadisticas(variables=n_var, variables_enteras=n_ent,
                                  variables_continuas=n_var - n_ent,
                                  restricciones=len(prob.constraints), por_familia=fam,
                                  tiempo_construccion=time.perf_counter() - t0 + self.tiempo_preparacion)
        self.prob = prob
        return prob
