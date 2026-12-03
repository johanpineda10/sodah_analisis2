"""
Validación del escenario antes de construir el modelo.

Se separan dos niveles:
  * errores      -> datos incoherentes; el modelo NO se construye.
  * advertencias -> datos válidos pero que conviene revisar (p. ej. una zona
                    sin rutas: su demanda quedará sin atender).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import List

from .dominio import Escenario

TOL = 1e-9


@dataclass
class ResultadoValidacion:
    errores: List[str] = field(default_factory=list)
    advertencias: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errores

    def texto(self) -> str:
        partes = []
        if self.errores:
            partes.append("ERRORES (deben corregirse):\n" + "\n".join(f"  • {e}" for e in self.errores))
        if self.advertencias:
            partes.append("ADVERTENCIAS:\n" + "\n".join(f"  • {a}" for a in self.advertencias))
        return "\n\n".join(partes) if partes else "El escenario es válido."


def _duplicados(ids):
    return [k for k, n in Counter(ids).items() if n > 1]


def validar(esc: Escenario) -> ResultadoValidacion:
    r = ResultadoValidacion()
    E, A = r.errores.append, r.advertencias.append

    # ---------------- estructura mínima
    if not esc.tipos:
        E("Debe registrar al menos un tipo de ayuda.")
    if not esc.centros:
        E("Debe registrar al menos un centro de almacenamiento.")
    if not esc.zonas:
        E("Debe registrar al menos una zona afectada.")
    if not esc.prioridades:
        E("Debe definir al menos una prioridad.")

    for nombre, ids in (("tipos de ayuda", [t.id for t in esc.tipos]),
                        ("centros", [c.id for c in esc.centros]),
                        ("zonas", [z.id for z in esc.zonas]),
                        ("prioridades", [p.nombre for p in esc.prioridades])):
        if any(not str(i).strip() for i in ids):
            E(f"Hay {nombre} con identificador vacío.")
        for d in _duplicados(ids):
            E(f"El identificador '{d}' está repetido en {nombre}.")

    tipos = {t.id for t in esc.tipos}
    centros = {c.id for c in esc.centros}
    zonas = {z.id for z in esc.zonas}
    prios = {p.nombre for p in esc.prioridades}

    # ---------------- prioridades y tipos
    for p in esc.prioridades:
        if p.peso <= 0:
            E(f"La prioridad '{p.nombre}' debe tener un peso positivo (tiene {p.peso}).")
    for t in esc.tipos:
        if t.peso_unitario <= 0:
            E(f"El tipo de ayuda '{t.id}' debe tener peso unitario positivo.")
        if t.importancia < 0:
            E(f"La importancia del tipo '{t.id}' no puede ser negativa.")

    # ---------------- centros
    for c in esc.centros:
        if c.capacidad_despacho < 0:
            E(f"Centro '{c.id}': la capacidad de despacho no puede ser negativa.")
        for k, v in c.inventario.items():
            if k not in tipos:
                E(f"Centro '{c.id}': el inventario hace referencia al tipo inexistente '{k}'.")
            if v < 0:
                E(f"Centro '{c.id}': el inventario de '{k}' no puede ser negativo.")
            t = esc.tipo(k)
            if t and t.indivisible and abs(v - round(v)) > TOL:
                A(f"Centro '{c.id}': el inventario de '{k}' ({v}) no es entero y la ayuda es indivisible; "
                  f"solo se podrán enviar unidades completas.")
        for k, v in c.reserva_minima.items():
            if k not in tipos:
                E(f"Centro '{c.id}': la reserva mínima hace referencia al tipo inexistente '{k}'.")
            if v < 0:
                E(f"Centro '{c.id}': la reserva mínima de '{k}' no puede ser negativa.")
            if v > c.inventario.get(k, 0) + TOL:
                E(f"Centro '{c.id}': la reserva mínima de '{k}' ({v}) supera su inventario "
                  f"({c.inventario.get(k, 0)}).")
        if not c.activo:
            A(f"El centro '{c.id}' está inactivo: no despachará ayudas.")

    # ---------------- zonas
    for z in esc.zonas:
        if z.prioridad not in prios:
            E(f"Zona '{z.id}': la prioridad '{z.prioridad}' no está definida.")
        if z.poblacion < 0:
            E(f"Zona '{z.id}': la población no puede ser negativa.")
        if not (0 <= z.cobertura_minima <= 1):
            E(f"Zona '{z.id}': la cobertura mínima debe estar entre 0 y 1 (tiene {z.cobertura_minima}).")
        if z.capacidad_recepcion is not None and z.capacidad_recepcion < 0:
            E(f"Zona '{z.id}': la capacidad de recepción no puede ser negativa.")
        for k, v in z.demanda.items():
            if k not in tipos:
                E(f"Zona '{z.id}': la demanda hace referencia al tipo inexistente '{k}'.")
            if v < 0:
                E(f"Zona '{z.id}': la demanda de '{k}' no puede ser negativa.")
        if sum(z.demanda.values()) <= 0:
            A(f"La zona '{z.id}' no registra demanda.")

    # ---------------- rutas
    pares = [(ru.centro, ru.zona) for ru in esc.rutas]
    for d in _duplicados(pares):
        E(f"La ruta {d[0]} → {d[1]} está registrada más de una vez.")
    for ru in esc.rutas:
        nom = f"Ruta {ru.centro} → {ru.zona}"
        if ru.centro not in centros:
            E(f"{nom}: el centro '{ru.centro}' no existe.")
        if ru.zona not in zonas:
            E(f"{nom}: la zona '{ru.zona}' no existe.")
        if ru.capacidad < 0:
            E(f"{nom}: la capacidad no puede ser negativa.")
        if ru.costo_unitario < 0:
            E(f"{nom}: el costo no puede ser negativo.")
        for k in ru.tipos_prohibidos:
            if k not in tipos:
                E(f"{nom}: el tipo prohibido '{k}' no existe.")

    # ---------------- configuración
    cfg = esc.config
    if cfg.metodo not in ("lexicografico", "ponderado"):
        E(f"Método '{cfg.metodo}' no reconocido. Use 'lexicografico' o 'ponderado'.")
    if cfg.presupuesto_transporte is not None and cfg.presupuesto_transporte < 0:
        E("El presupuesto de transporte no puede ser negativo.")
    if cfg.solver not in ("HiGHS", "CBC"):
        E(f"Solver '{cfg.solver}' no reconocido. Use 'HiGHS' o 'CBC'.")
    if not (0 <= cfg.gap_relativo < 1):
        E("El gap relativo debe estar en [0, 1).")
    if cfg.tiempo_limite <= 0:
        E("El tiempo límite del solver debe ser positivo.")

    if r.errores:
        return r

    # ---------------- advertencias de factibilidad / interpretación
    activos = {c.id for c in esc.centros if c.activo}
    for z in esc.zonas:
        utiles = [ru for ru in esc.rutas if ru.zona == z.id and ru.disponible
                  and ru.centro in activos and ru.capacidad > 0]
        if not utiles and sum(z.demanda.values()) > 0:
            A(f"La zona '{z.id}' no tiene rutas disponibles desde centros activos: "
              f"toda su demanda quedará sin atender.")
        if z.cobertura_minima > 0:
            for k, d in z.demanda.items():
                if d <= 0:
                    continue
                alcanzable = sum(max(0.0, esc.centro(ru.centro).inventario.get(k, 0)
                                     - esc.centro(ru.centro).reserva_minima.get(k, 0))
                                 for ru in utiles if k not in ru.tipos_prohibidos)
                if alcanzable + TOL < z.cobertura_minima * d:
                    A(f"Zona '{z.id}', ayuda '{k}': la cobertura mínima exigida "
                      f"({z.cobertura_minima:.0%} de {d:g}) supera lo que pueden aportar los centros "
                      f"conectados ({alcanzable:g}). El modelo será infactible.")
    for t in esc.tipos:
        oferta = sum(c.inventario.get(t.id, 0) - c.reserva_minima.get(t.id, 0)
                     for c in esc.centros if c.activo)
        demanda = sum(z.demanda.get(t.id, 0) for z in esc.zonas)
        if demanda > oferta + TOL:
            A(f"Escasez de '{t.id}': la demanda total ({demanda:g}) supera el inventario utilizable "
              f"({oferta:g}). Habrá demanda no satisfecha.")
    return r
