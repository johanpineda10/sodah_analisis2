
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from PySide6.QtWidgets import QApplication  # noqa: E402
from sodah.gui.ventana import VentanaPrincipal  # noqa: E402

OUT = RAIZ / "capturas"
OUT.mkdir(exist_ok=True)
app = QApplication(sys.argv)
w = VentanaPrincipal(str(RAIZ / "escenarios" / "02_conceptual.json"))
w.resize(1400, 860)
w.show()
nombres = ["01_escenario", "02_tipos", "03_centros", "04_inventarios", "05_zonas", "06_demandas", "07_rutas"]
for i, n in enumerate(nombres):
    w.tabs.setCurrentIndex(i)
    app.processEvents()
    w.grab().save(str(OUT / f"{n}.png"))
w.tabs.setCurrentIndex(0)
w.resolver_sincrono()
w.tabs.setCurrentWidget(w.p_res)
app.processEvents()
w.grab().save(str(OUT / "08_resultados_graficas.png"))
for j, n in [(1, "09_resultados_zona"), (4, "10_resultados_envios"), (8, "11_rutas_usadas")]:
    w.p_res.tabs.setCurrentIndex(j)
    app.processEvents()
    w.grab().save(str(OUT / f"{n}.png"))
w.p_res.tabs.setCurrentIndex(w.p_res.tabs.count() - 1)
app.processEvents()
w.grab().save(str(OUT / "12_mensajes.png"))
# Branch and Bound sobre la instancia reducida
w.abrir(str(RAIZ / "escenarios" / "06_reducida_bb.json"))
w.tabs.setCurrentWidget(w.p_bb)
w.p_bb.escala.setValue(36)
w.p_bb.ejecutar()
app.processEvents()
w.grab().save(str(OUT / "13_branch_and_bound.png"))
# error de carga: archivo con datos inválidos
print("capturas listas:", sorted(p.name for p in OUT.glob("*.png")))
