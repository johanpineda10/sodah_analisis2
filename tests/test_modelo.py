"""Pruebas automáticas del sistema:   python -m pytest -q tests"""
import copy
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from sodah.bb import branch_and_bound
from sodah.datos import ErrorDatos, cargar, escenario_desde_dict, guardar
from sodah.dominio import *
from sodah.resultados import interpretar
from sodah.solver import resolver
from sodah.validacion import validar
from sodah.verificacion import verificar

ESC = RAIZ / "escenarios"


def base():
    """Dos zonas idénticas salvo la prioridad, un solo centro con escasez."""
    return Escenario("test", "", [TipoAyuda("A", peso_unitario=1)], Escenario.prioridades_por_defecto(),
                     [Centro("C", capacidad_despacho=1000, inventario={"A": 10})],
                     [Zona("Z1", prioridad="Baja", demanda={"A": 10}), Zona("Z2", prioridad="Crítica", demanda={"A": 10})],
                     [Ruta("C", "Z1", True, 1, 1000), Ruta("C", "Z2", True, 5, 1000)])


@pytest.mark.parametrize("nombre", ["01_pequena", "02_conceptual", "03_mediana", "06_reducida_bb"])
def test_instancias_resuelven_y_cumplen_restricciones(nombre):
    esc = cargar(ESC / f"{nombre}.json")
    sol = resolver(esc)
    assert sol.codigo == 1, sol.estado
    assert verificar(esc, sol) == []
    res = interpretar(esc, sol)
    assert 0 <= res.resumen["Índice de cobertura ponderada ICP (%)"] <= 100


def test_prioridad_mayor_recibe_primero():
    esc = base()
    sol = resolver(esc)
    assert sol.x.get(("C", "Z2", "A"), 0) == 10      # crítica cubierta aunque su ruta sea más cara
    assert sol.x.get(("C", "Z1", "A"), 0) == 0


def test_ruta_bloqueada_no_se_usa():
    esc = base()
    esc.ruta("C", "Z2").disponible = False
    sol = resolver(esc)
    assert ("C", "Z2", "A") not in sol.x
    assert sol.x[("C", "Z1", "A")] == 10
    assert verificar(esc, sol) == []


def test_abundancia_cobertura_total_y_costo_minimo():
    esc = base()
    esc.centros[0].inventario["A"] = 100
    esc.centros.append(Centro("C2", capacidad_despacho=1000, inventario={"A": 100}))
    esc.rutas += [Ruta("C2", "Z1", True, 0.5, 1000), Ruta("C2", "Z2", True, 0.5, 1000)]
    sol = resolver(esc)
    assert abs(sol.icp - 1) < 1e-9
    assert abs(sol.costo - 10) < 1e-6          # todo sale del centro barato (0.5 * 20)


def test_cobertura_minima_infactible_con_diagnostico():
    esc = base()
    esc.zona("Z1").cobertura_minima = 0.6
    esc.zona("Z2").cobertura_minima = 0.6        # exige 12 > 10 disponibles
    sol = resolver(esc)
    assert sol.codigo == -1
    assert any("faltan" in d for d in sol.diagnostico)


def test_cobertura_minima_reparte():
    esc = base()
    esc.zona("Z1").cobertura_minima = 0.3
    sol = resolver(esc)
    assert sol.x[("C", "Z1", "A")] == 3 and sol.x[("C", "Z2", "A")] == 7


def test_presupuesto_limita():
    esc = base()
    esc.config.presupuesto_transporte = 20     # ruta crítica cuesta 5 -> solo 4 unidades; resto por Z1
    sol = resolver(esc)
    assert sol.costo <= 20 + 1e-6
    assert verificar(esc, sol) == []


def test_relajacion_es_cota_superior():
    esc = cargar(ESC / "02_conceptual.json")
    entera = resolver(esc).icp
    esc.config.relajar_integralidad = True
    rel = resolver(esc).icp
    assert rel >= entera - 1e-9


def test_lexicografico_no_mas_caro_que_ponderado():
    esc = cargar(ESC / "01_pequena.json")
    s1 = resolver(esc)
    esc.config.metodo = "ponderado"
    s2 = resolver(esc)
    assert abs(s1.icp - s2.icp) < 1e-6
    assert s1.costo <= s2.costo + 1e-6


def test_validacion_detecta_errores():
    esc = base()
    esc.centros[0].inventario["X"] = -3
    esc.zonas[0].prioridad = "Inexistente"
    r = validar(esc)
    assert not r.ok and len(r.errores) >= 3


def test_archivo_con_errores_reporta():
    with pytest.raises(ErrorDatos):
        escenario_desde_dict({"centros": [{"id": "C", "capacidad_despacho": "abc"}]})


def test_ida_y_vuelta_json_excel(tmp_path):
    esc = cargar(ESC / "02_conceptual.json")
    for ext in ("json", "xlsx"):
        f = tmp_path / f"e.{ext}"
        guardar(esc, f)
        e2 = cargar(f)
        assert abs(resolver(e2).icp - resolver(esc).icp) < 1e-9


def test_nuevo_tipo_de_ayuda_sin_cambiar_codigo():
    esc = base()
    esc.tipos.append(TipoAyuda("CARPA", peso_unitario=15, indivisible=True))
    esc.centros[0].inventario["CARPA"] = 2
    esc.zonas[1].demanda["CARPA"] = 5
    sol = resolver(esc)
    assert sol.x[("C", "Z2", "CARPA")] == 2


def test_branch_and_bound_coincide_con_solver():
    esc = cargar(ESC / "06_reducida_bb.json")
    arbol = branch_and_bound(esc, escala=36)
    assert arbol.completo and abs(arbol.z_incumbente - 22) < 1e-6
    assert abs(arbol.z_relajacion_raiz - 70 / 3) < 1e-6
    assert abs(resolver(esc).icp * 36 - 22) < 1e-6
