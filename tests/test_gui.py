"""Prueba de la interfaz en modo offscreen: edición, renombres y optimización."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
QtW = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtW.QApplication.instance() or QtW.QApplication([])


def test_flujo_gui(app):
    from sodah.gui.ventana import VentanaPrincipal
    w = VentanaPrincipal(str(RAIZ / "escenarios" / "01_pequena.json"))
    # renombrar un tipo de ayuda y verificar que se propaga a inventarios y demandas
    w.tabs.setCurrentIndex(1)
    t = w.p_tipos.tabla
    t.item(0, 0).setText("MERCADO")
    w.tabs.setCurrentIndex(3)          # al cambiar de pestaña se leen los datos
    assert "MERCADO" in w.esc.centros[0].inventario
    assert "MERCADO" in w.esc.zonas[0].demanda
    # agregar un tipo nuevo sin tocar código
    w.tabs.setCurrentIndex(1)
    t.agregar_fila(["CARPA", "Carpa", "u", 15, True, 1])
    w.tabs.setCurrentIndex(5)          # Demandas: aparece la columna nueva
    assert w.p_dem.paneles[0].tabla.columnCount() == 2 + 4
    # bloquear todas las rutas desde la pestaña de rutas
    w.tabs.setCurrentIndex(6)
    w.p_rutas.tabla.selectAll()
    w.p_rutas._marcar(False)
    w.tabs.setCurrentIndex(0)
    assert all(not r.disponible for r in w.esc.rutas)
    w.resolver_sincrono()
    assert w.sol.codigo in (1, -1)     # sin rutas: o infactible por cobertura mínima o cobertura 0
    # dato inválido -> no deja cambiar de pestaña
    w.tabs.setCurrentIndex(2)
    w.p_centros.tabla.item(0, 3).setText("abc")
    errores = w.p_centros.leer(w.esc)
    assert errores
