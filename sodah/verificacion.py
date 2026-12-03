"""
Verificación independiente de una solución.

Revisa, directamente sobre los datos del escenario (sin usar el modelo PuLP),
que la distribución propuesta cumpla todas las restricciones. Sirve como
prueba de que el modelo se construyó correctamente.
"""
from __future__ import annotations

from typing import List

from .dominio import Escenario
from .solver import Solucion

TOL = 1e-5


def verificar(esc: Escenario, sol: Solucion) -> List[str]:
    v: List[str] = []
    if not sol.tiene_solucion:
        return v
    p = {t.id: t.peso_unitario for t in esc.tipos}
    x = sol.x
    for (c, z, k), q in x.items():
        if q < -TOL:
            v.append(f"Envío negativo {c}->{z} {k}")
        t = esc.tipo(k)
        if t.indivisible and not sol.relajado and abs(q - round(q)) > TOL:
            v.append(f"Envío fraccionario de ayuda indivisible {c}->{z} {k}: {q}")
        r = esc.ruta(c, z)
        if r is None or not r.disponible:
            v.append(f"Se usó la ruta inexistente o bloqueada {c}->{z}")
        elif k in r.tipos_prohibidos:
            v.append(f"Se envió {k} por la ruta {c}->{z} que lo prohíbe")
        if not esc.centro(c).activo:
            v.append(f"El centro inactivo {c} despachó ayudas")
    for c in esc.centros:
        carga = sum(q * p[k] for (cc, z, k), q in x.items() if cc == c.id)
        if carga > c.capacidad_despacho + TOL:
            v.append(f"Centro {c.id}: despacho {carga} > capacidad {c.capacidad_despacho}")
        for t in esc.tipos:
            env = sum(q for (cc, z, k), q in x.items() if cc == c.id and k == t.id)
            lim = c.inventario.get(t.id, 0) - c.reserva_minima.get(t.id, 0)
            if env > lim + TOL:
                v.append(f"Centro {c.id}: envía {env} de {t.id} > inventario utilizable {lim}")
    for r in esc.rutas:
        carga = sum(q * p[k] for (c, z, k), q in x.items() if c == r.centro and z == r.zona)
        if carga > r.capacidad + TOL:
            v.append(f"Ruta {r.centro}->{r.zona}: carga {carga} > capacidad {r.capacidad}")
    for z in esc.zonas:
        carga_z = 0.0
        for t in esc.tipos:
            rec = sum(q for (c, zz, k), q in x.items() if zz == z.id and k == t.id)
            carga_z += rec * p[t.id]
            d = z.demanda.get(t.id, 0)
            if rec > d + TOL:
                v.append(f"Zona {z.id}: recibe {rec} de {t.id} > demanda {d}")
            if d > 0 and rec + TOL < z.cobertura_minima * d:
                v.append(f"Zona {z.id}: cobertura mínima de {t.id} incumplida ({rec} < {z.cobertura_minima * d})")
        if z.capacidad_recepcion is not None and carga_z > z.capacidad_recepcion + TOL:
            v.append(f"Zona {z.id}: recepción {carga_z} > capacidad {z.capacidad_recepcion}")
    B = esc.config.presupuesto_transporte
    if B is not None and sol.costo is not None and sol.costo > B + 1e-4:
        v.append(f"Costo {sol.costo} > presupuesto {B}")
    return v
