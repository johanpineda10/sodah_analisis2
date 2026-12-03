
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sodah.dominio import *
from sodah.datos import guardar_json, guardar_excel
from sodah.generador import generar

OUT = Path(__file__).resolve().parents[1] / "escenarios"
OUT.mkdir(exist_ok=True)

def conceptual():
    tipos = [TipoAyuda("MERC", "Kit de mercado", "kit", 12, True, 1.0),
             TipoAyuda("AGUA", "Agua potable (bidón 20 L)", "bidón", 20, True, 1.5),
             TipoAyuda("ASEO", "Kit de aseo", "kit", 3, True, 1.0),
             TipoAyuda("INFA", "Kit primera infancia", "kit", 4, True, 1.2)]
    centros = [Centro("CALI", "Centro logístico Cali", True, 6000,
                      {"MERC": 250, "AGUA": 150, "ASEO": 300, "INFA": 60}),
               Centro("POPA", "Bodega Popayán", True, 4000,
                      {"MERC": 150, "AGUA": 120, "ASEO": 100, "INFA": 40}),
               Centro("PAST", "Bodega Pasto", True, 3000,
                      {"MERC": 100, "AGUA": 80, "ASEO": 150, "INFA": 20}, {"AGUA": 20})]
    zonas = [Zona("MOCOA", "Mocoa casco urbano", 1800, "Crítica",
                  {"MERC": 180, "AGUA": 150, "ASEO": 160, "INFA": 50}, 0.5),
             Zona("VILLA", "Villagarzón", 1200, "Alta", {"MERC": 120, "AGUA": 100, "ASEO": 110, "INFA": 30}),
             Zona("SIBUN", "Sibundoy", 900, "Media", {"MERC": 90, "AGUA": 70, "ASEO": 80, "INFA": 20}),
             Zona("TAMBO", "El Tambo", 1000, "Alta", {"MERC": 100, "AGUA": 90, "ASEO": 100, "INFA": 25}),
             Zona("TIMBI", "Timbío", 600, "Baja", {"MERC": 60, "AGUA": 50, "ASEO": 50, "INFA": 10}, 0.2)]
    R = lambda c, z, cost, cap, disp=True, proh=(): Ruta(c, z, disp, cost, cap, list(proh))
    rutas = [R("CALI", "MOCOA", 2.8, 2500), R("CALI", "VILLA", 3.0, 2000), R("CALI", "SIBUN", 3.5, 1500, proh=["AGUA"]),
             R("CALI", "TAMBO", 1.6, 1800), R("CALI", "TIMBI", 1.4, 1500),
             R("POPA", "MOCOA", 2.2, 2000), R("POPA", "VILLA", 2.4, 1500), R("POPA", "SIBUN", 2.0, 1200, False),
             R("POPA", "TAMBO", 0.8, 1500), R("POPA", "TIMBI", 0.6, 1000),
             R("PAST", "MOCOA", 1.5, 1800), R("PAST", "VILLA", 1.9, 1200), R("PAST", "SIBUN", 0.9, 1500),
             R("PAST", "TAMBO", 2.5, 800, False), R("PAST", "TIMBI", 2.1, 800)]
    return Escenario("Escenario conceptual (3 centros, 5 zonas, 4 ayudas)",
                     "Escenario de referencia de la sección 18 del enunciado: inundación en el sur del país. "
                     "Hay escasez de mercado, agua y kits de infancia; dos rutas bloqueadas y una ruta "
                     "(Cali→Sibundoy) que no admite agua.",
                     tipos, Escenario.prioridades_por_defecto(), centros, zonas, rutas,
                     Configuracion(tiempo_limite=60))

def pequena():
    tipos = [TipoAyuda("MERC", "Kit de mercado", "kit", 10, True, 1.0),
             TipoAyuda("AGUA", "Agua (bidón)", "bidón", 20, True, 1.0),
             TipoAyuda("ASEO", "Kit de aseo", "kit", 2, True, 1.0)]
    centros = [Centro("C1", "Centro Norte", True, 2500, {"MERC": 120, "AGUA": 60, "ASEO": 100}),
               Centro("C2", "Centro Sur", True, 2000, {"MERC": 80, "AGUA": 50, "ASEO": 60}, {"ASEO": 10}),
               Centro("C3", "Centro Oriente", False, 1500, {"MERC": 50, "AGUA": 30, "ASEO": 40})]
    zonas = [Zona("Z1", "Barrio La Ribera", 900, "Crítica", {"MERC": 90, "AGUA": 50, "ASEO": 60}, 0.6),
             Zona("Z2", "Vereda El Alto", 500, "Alta", {"MERC": 60, "AGUA": 40, "ASEO": 40}),
             Zona("Z3", "Corregimiento Las Palmas", 700, "Media", {"MERC": 70, "AGUA": 45, "ASEO": 50}),
             Zona("Z4", "Albergue escolar", 300, "Baja", {"MERC": 30, "AGUA": 20, "ASEO": 30}, 0, 600)]
    rutas = [Ruta("C1", "Z1", True, 1.0, 1500), Ruta("C1", "Z2", True, 1.5, 800),
             Ruta("C1", "Z3", False, 1.2, 1000), Ruta("C1", "Z4", True, 2.0, 600),
             Ruta("C2", "Z1", True, 2.5, 1000), Ruta("C2", "Z2", True, 1.0, 900),
             Ruta("C2", "Z3", True, 0.8, 1200), Ruta("C2", "Z4", True, 1.1, 500, ["AGUA"]),
             Ruta("C3", "Z3", True, 0.5, 900)]
    return Escenario("Instancia pequeña (3 centros, 4 zonas, 3 ayudas)",
                     "Instancia pequeña: un centro inactivo, una ruta bloqueada, una ruta que no admite agua, "
                     "zona crítica con cobertura mínima del 60 % y albergue con capacidad de recepción limitada.",
                     tipos, Escenario.prioridades_por_defecto(), centros, zonas, rutas,
                     Configuracion(presupuesto_transporte=None))

def reducida_bb():
    # instancia pequeña para el análisis manual de Branch and Bound
    tipos = [TipoAyuda("MERC", "Kit de mercado", "kit", 3, True, 1.0),
             TipoAyuda("AGUA", "Agua (bidón)", "bidón", 2, True, 1.0)]
    centros = [Centro("C1", "Centro único", True, 17, {"MERC": 4, "AGUA": 5})]
    zonas = [Zona("Z1", "Zona crítica", 100, "Crítica", {"MERC": 3, "AGUA": 3}),
             Zona("Z2", "Zona media", 80, "Media", {"MERC": 3, "AGUA": 3})]
    rutas = [Ruta("C1", "Z1", True, 1.0, 10), Ruta("C1", "Z2", True, 1.0, 10)]
    return Escenario("Instancia reducida para Branch and Bound",
                     "1 centro, 2 zonas, 2 tipos de ayuda. Capacidades en kg hacen fraccionaria la relajación.",
                     tipos, Escenario.prioridades_por_defecto(), centros, zonas, rutas,
                     Configuracion())

if __name__ == "__main__":
    escs = {"01_pequena": pequena(), "02_conceptual": conceptual(),
            "03_mediana": generar(5, 12, 5, semilla=7, nombre="Instancia mediana (5 centros, 12 zonas, 5 ayudas)"),
            "04_grande": generar(10, 25, 7, semilla=11, nombre="Instancia grande (10 centros, 25 zonas, 7 ayudas)"),
            "05_muy_grande": generar(20, 60, 10, semilla=13, nombre="Instancia muy grande (20 centros, 60 zonas, 10 ayudas)"),
            "06_reducida_bb": reducida_bb()}
    for nombre, e in escs.items():
        guardar_json(e, OUT / f"{nombre}.json")
    guardar_excel(escs["02_conceptual"], OUT / "02_conceptual.xlsx")
    print("ok", list(escs))
