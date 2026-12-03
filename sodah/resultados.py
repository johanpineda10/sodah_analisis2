"""
Interpretación de la solución: convierte los valores de las variables en
indicadores y tablas comprensibles para el usuario (pandas DataFrames).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict

import pandas as pd

from .dominio import Escenario
from .solver import Solucion


def _pct(a, b):
    return 100.0 * a / b if b > 0 else 100.0


@dataclass
class Resultados:
    resumen: Dict[str, object] = field(default_factory=dict)
    por_zona: pd.DataFrame = field(default_factory=pd.DataFrame)
    por_tipo: pd.DataFrame = field(default_factory=pd.DataFrame)
    detalle_demanda: pd.DataFrame = field(default_factory=pd.DataFrame)
    envios: pd.DataFrame = field(default_factory=pd.DataFrame)
    por_centro: pd.DataFrame = field(default_factory=pd.DataFrame)
    inventario_restante: pd.DataFrame = field(default_factory=pd.DataFrame)
    rutas_usadas: pd.DataFrame = field(default_factory=pd.DataFrame)
    recibido_zona: pd.DataFrame = field(default_factory=pd.DataFrame)

    def tablas(self) -> Dict[str, pd.DataFrame]:
        return {"Cobertura por zona": self.por_zona, "Cobertura por tipo": self.por_tipo,
                "Demanda atendida y no atendida": self.detalle_demanda, "Envíos": self.envios,
                "Despachos por centro": self.por_centro, "Recibido por zona": self.recibido_zona,
                "Inventario restante": self.inventario_restante, "Rutas utilizadas": self.rutas_usadas}

    def exportar_excel(self, ruta):
        with pd.ExcelWriter(ruta, engine="openpyxl") as w:
            pd.DataFrame(list(self.resumen.items()), columns=["Indicador", "Valor"]).to_excel(
                w, sheet_name="Resumen", index=False)
            for nombre, df in self.tablas().items():
                df.to_excel(w, sheet_name=nombre[:31], index=False)


def interpretar(esc: Escenario, sol: Solucion) -> Resultados:
    res = Resultados()
    st = sol.stats
    res.resumen = {
        "Estado de la solución": sol.estado,
        "Método": "Lexicográfico (cobertura → costo)" if sol.metodo == "lexicografico" else "Ponderado (ε)",
        "Relajación lineal": "Sí" if sol.relajado else "No",
        "Variables": st.variables, "Variables enteras": st.variables_enteras,
        "Restricciones": st.restricciones,
        "Tiempo de construcción (s)": round(sol.tiempo_construccion, 4),
        "Tiempo de solución (s)": round(sol.tiempo_solver, 4),
    }
    if not sol.tiene_solucion:
        return res

    K = [t.id for t in esc.tipos]
    unidad = {t.id: t.unidad for t in esc.tipos}
    p = {t.id: t.peso_unitario for t in esc.tipos}
    recibido = {(z.id, k): 0.0 for z in esc.zonas for k in K}
    for (c, z, k), v in sol.x.items():
        recibido[z, k] += v

    # ---------------- detalle zona × tipo
    filas = []
    for z in esc.zonas:
        for k in K:
            d = z.demanda.get(k, 0.0)
            if d <= 0:
                continue
            at = recibido[z.id, k]
            filas.append({"Zona": z.id, "Prioridad": z.prioridad, "Ayuda": k, "Unidad": unidad[k],
                          "Demanda": d, "Atendida": at, "No atendida": d - at,
                          "Cobertura %": round(_pct(at, d), 2)})
    res.detalle_demanda = pd.DataFrame(filas)

    # ---------------- por zona
    filas = []
    for z in esc.zonas:
        dem = sum(v for v in z.demanda.values() if v > 0)
        at = sum(recibido[z.id, k] for k in K if z.demanda.get(k, 0) > 0)
        cob_tipos = [_pct(recibido[z.id, k], z.demanda[k]) for k in K if z.demanda.get(k, 0) > 0]
        filas.append({"Zona": z.id, "Nombre": z.nombre, "Población": z.poblacion, "Prioridad": z.prioridad,
                      "Peso w": esc.peso_prioridad(z.prioridad), "Demanda (u)": dem, "Atendida (u)": at,
                      "No atendida (u)": dem - at, "Cobertura %": round(_pct(at, dem), 2),
                      "Cobertura promedio por tipo %": round(sum(cob_tipos) / len(cob_tipos), 2) if cob_tipos else 100.0,
                      "Carga recibida": sum(recibido[z.id, k] * p[k] for k in K),
                      "Cobertura mínima %": 100 * z.cobertura_minima})
    res.por_zona = pd.DataFrame(filas)

    # ---------------- por tipo
    filas = []
    for t in esc.tipos:
        dem = sum(z.demanda.get(t.id, 0) for z in esc.zonas)
        at = sum(recibido[z.id, t.id] for z in esc.zonas)
        inv = sum(c.inventario.get(t.id, 0) for c in esc.centros)
        filas.append({"Ayuda": t.id, "Nombre": t.nombre, "Unidad": t.unidad, "Inventario total": inv,
                      "Demanda": dem, "Atendida": at, "No atendida": dem - at,
                      "Cobertura %": round(_pct(at, dem), 2)})
    res.por_tipo = pd.DataFrame(filas)

    # ---------------- envíos
    filas = []
    m = sol.modelo
    for (c, z, k), v in sorted(sol.x.items()):
        r = m.rutas[c, z]
        filas.append({"Centro": c, "Zona": z, "Ayuda": k, "Cantidad": v, "Carga": v * p[k],
                      "Costo": v * p[k] * r.costo_unitario})
    res.envios = pd.DataFrame(filas, columns=["Centro", "Zona", "Ayuda", "Cantidad", "Carga", "Costo"])

    # ---------------- por centro e inventario restante
    filas, filas_inv = [], []
    for c in esc.centros:
        env = {k: sum(v for (cc, z, kk), v in sol.x.items() if cc == c.id and kk == k) for k in K}
        carga = sum(env[k] * p[k] for k in K)
        fila = {"Centro": c.id, "Activo": "Sí" if c.activo else "No"}
        fila.update({f"Enviado {k}": env[k] for k in K})
        fila.update({"Carga despachada": carga, "Capacidad despacho": c.capacidad_despacho,
                     "Uso despacho %": round(_pct(carga, c.capacidad_despacho), 2) if c.capacidad_despacho else 0.0,
                     "Costo": sum(v * p[k] * m.rutas[cc, z].costo_unitario
                                  for (cc, z, k), v in sol.x.items() if cc == c.id)})
        filas.append(fila)
        for k in K:
            ini = c.inventario.get(k, 0.0)
            filas_inv.append({"Centro": c.id, "Ayuda": k, "Inventario inicial": ini, "Enviado": env[k],
                              "Restante": ini - env[k], "Reserva mínima": c.reserva_minima.get(k, 0.0)})
    res.por_centro = pd.DataFrame(filas)
    res.inventario_restante = pd.DataFrame(filas_inv)

    # ---------------- recibido por zona (matriz zona × tipo)
    res.recibido_zona = pd.DataFrame([{"Zona": z.id, **{k: recibido[z.id, k] for k in K}} for z in esc.zonas])

    # ---------------- rutas utilizadas
    filas = []
    for (c, z), r in m.rutas.items():
        carga = sum(v * p[k] for (cc, zz, k), v in sol.x.items() if cc == c and zz == z)
        if carga > 1e-9:
            filas.append({"Centro": c, "Zona": z, "Carga": carga, "Capacidad": r.capacidad,
                          "Uso %": round(_pct(carga, r.capacidad), 2), "Costo unitario": r.costo_unitario,
                          "Costo": carga * r.costo_unitario})
    res.rutas_usadas = pd.DataFrame(filas, columns=["Centro", "Zona", "Carga", "Capacidad", "Uso %",
                                                    "Costo unitario", "Costo"])

    dem_total = res.por_tipo["Demanda"].sum()
    at_total = res.por_tipo["Atendida"].sum()
    res.resumen.update({
        "Índice de cobertura ponderada ICP (%)": round(100 * sol.icp, 3),
        "Valor función objetivo (demanda insatisfecha ponderada)": round(sol.insatisfecha_ponderada, 6),
        "Cobertura global (unidades) (%)": round(_pct(at_total, dem_total), 2),
        "Cobertura promedio por tipo (%)": round(res.por_tipo["Cobertura %"].mean(), 2),
        "Demanda total (u)": dem_total, "Demanda atendida (u)": at_total,
        "Demanda no atendida (u)": dem_total - at_total,
        "Costo total de transporte": round(sol.costo, 2),
        "Rutas utilizadas": len(res.rutas_usadas),
    })
    return res
