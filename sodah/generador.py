"""
Generador de instancias de prueba aleatorias (reproducibles con semilla).

Permite construir escenarios de cualquier tamaño para las pruebas
computacionales. Los datos se generan de forma coherente:
  * la oferta total de cada ayuda es aprox. `oferta_relativa` × demanda total,
    (por defecto 0.75 -> escasez: recursos < necesidades),
  * cada ruta existe con probabilidad `p_ruta` y queda bloqueada con `p_bloqueo`,
  * las capacidades de despacho y de las rutas son limitantes.
"""
from __future__ import annotations

import random

from .dominio import (Centro, Configuracion, Escenario, Prioridad, Ruta,
                      TipoAyuda, Zona)

CATALOGO = [("MERC", "Kit de mercado", "kit", 12.0), ("AGUA", "Agua potable (bidón 20 L)", "bidón", 20.0),
            ("ASEO", "Kit de aseo", "kit", 3.0), ("COCI", "Kit de cocina", "kit", 5.0),
            ("DESC", "Kit de descanso", "kit", 6.0), ("INFA", "Kit primera infancia", "kit", 4.0),
            ("MEDI", "Botiquín", "botiquín", 2.5), ("ABRI", "Kit de abrigo", "kit", 4.5),
            ("CARP", "Carpa familiar", "carpa", 15.0), ("LAMP", "Lámpara solar", "unidad", 0.8),
            ("FILT", "Filtro de agua", "unidad", 1.5), ("HIGI", "Kit higiene femenina", "kit", 1.2)]


def generar(n_centros: int, n_zonas: int, n_tipos: int, semilla: int = 1,
            oferta_relativa: float = 0.75, p_ruta: float = 0.85, p_bloqueo: float = 0.12,
            frac_divisibles: float = 0.0, nombre: str | None = None) -> Escenario:
    rnd = random.Random(semilla)
    tipos = []
    for i in range(n_tipos):
        if i < len(CATALOGO):
            tid, nom, uni, peso = CATALOGO[i]
        else:
            tid, nom, uni, peso = f"T{i+1}", f"Ayuda {i+1}", "unidad", round(rnd.uniform(1, 15), 1)
        divisible = rnd.random() < frac_divisibles
        tipos.append(TipoAyuda(tid, nom, uni, peso, indivisible=not divisible,
                               importancia=1.5 if tid in ("AGUA", "MEDI") else 1.0))

    prioridades = Escenario.prioridades_por_defecto()
    nombres_p = [p.nombre for p in prioridades]
    zonas = []
    for j in range(n_zonas):
        pobl = rnd.randint(300, 3000)
        prio = rnd.choices(nombres_p, weights=[1, 2, 3, 2])[0]
        dem = {}
        for t in tipos:
            if rnd.random() < 0.9:
                dem[t.id] = max(1, round(pobl / 4 * rnd.uniform(0.2, 1.0) * (10 / max(t.peso_unitario, 1)) / 3))
        zonas.append(Zona(f"Z{j+1:02d}", f"Zona {j+1}", pobl, prio, dem,
                          cobertura_minima=0.1 if prio == "Crítica" else 0.0))

    dem_tot = {t.id: sum(z.demanda.get(t.id, 0) for z in zonas) for t in tipos}
    centros = []
    reparto = [rnd.uniform(0.5, 1.5) for _ in range(n_centros)]
    s = sum(reparto)
    for i in range(n_centros):
        inv = {}
        for t in tipos:
            if rnd.random() < 0.85:
                inv[t.id] = round(dem_tot[t.id] * oferta_relativa * reparto[i] / s * rnd.uniform(0.7, 1.3))
        carga = sum(inv[k] * next(t.peso_unitario for t in tipos if t.id == k) for k in inv)
        centros.append(Centro(f"C{i+1:02d}", f"Centro {i+1}", True,
                              capacidad_despacho=round(carga * rnd.uniform(0.6, 0.95)), inventario=inv))

    rutas = []
    for c in centros:
        for z in zonas:
            if rnd.random() < p_ruta:
                carga_z = sum(z.demanda[k] * next(t.peso_unitario for t in tipos if t.id == k) for k in z.demanda)
                rutas.append(Ruta(c.id, z.id, disponible=rnd.random() >= p_bloqueo,
                                  costo_unitario=round(rnd.uniform(0.5, 6.0), 2),
                                  capacidad=round(carga_z * rnd.uniform(0.3, 0.9))))
    esc = Escenario(nombre or f"Aleatorio {n_centros}x{n_zonas}x{n_tipos} (semilla {semilla})",
                    f"Instancia generada: {n_centros} centros, {n_zonas} zonas, {n_tipos} tipos de ayuda.",
                    tipos, prioridades, centros, zonas, rutas, Configuracion(tiempo_limite=120))
    # si una cobertura mínima es imposible por falta de rutas/inventario, se elimina
    from .validacion import validar
    for adv in validar(esc).advertencias:
        if "cobertura mínima" in adv:
            zid = adv.split("'")[1]
            esc.zona(zid).cobertura_minima = 0.0
    return esc
