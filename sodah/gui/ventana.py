"""Ventana principal de la aplicacion (capa de presentacion)."""
from __future__ import annotations

import copy
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QFileDialog, QInputDialog, QMainWindow, QMessageBox,
                               QProgressDialog, QTabWidget)

from ..datos import ErrorDatos, cargar, guardar
from ..dominio import Escenario, TipoAyuda
from ..generador import generar
from ..resultados import interpretar
from ..solver import resolver
from ..validacion import validar
from ..verificacion import verificar
from .pestanas import (PestanaCentros, PestanaDemandas, PestanaEscenario, PestanaInventarios, PestanaRutas,
                       PestanaTipos, PestanaZonas)
from .vistas import PestanaBB, PestanaResultados

ESTILO = """
QMainWindow, QWidget { font-size: 12px; }
QTabWidget::pane { border: 1px solid #c9ced6; border-radius: 4px; }
QTabBar::tab { padding: 6px 12px; }
QTabBar::tab:selected { background: #1f4e79; color: white; border-radius: 3px; }
QPushButton { padding: 5px 10px; border: 1px solid #9aa5b1; border-radius: 4px; background: #f4f6f8; }
QPushButton:hover { background: #e3e9f0; }
QHeaderView::section { background: #e8edf3; padding: 4px; border: 0px; border-right: 1px solid #c9ced6;
                       font-weight: 600; }
QFrame#tarjeta { background: #f4f7fb; border: 1px solid #d5dde8; border-radius: 6px; }
QGroupBox { font-weight: 600; }
"""


class Trabajador(QObject):
    terminado = Signal(object, object)
    fallo = Signal(str)

    def __init__(self, esc):
        super().__init__()
        self.esc = esc

    def correr(self):
        try:
            sol = resolver(self.esc)
            res = interpretar(self.esc, sol)
            self.terminado.emit(sol, res)
        except Exception:  # noqa: BLE001
            self.fallo.emit(traceback.format_exc())


def escenario_vacio() -> Escenario:
    return Escenario("Nuevo escenario", "", [TipoAyuda("MERC", "Kit de mercado", "kit", 10)],
                     Escenario.prioridades_por_defecto())


class VentanaPrincipal(QMainWindow):
    def __init__(self, archivo: str | None = None):
        super().__init__()
        self.setWindowTitle("SODAH · Optimizacion de la distribucion de ayudas humanitarias")
        self.resize(1400, 860)
        self.setStyleSheet(ESTILO)
        self.esc = escenario_vacio()
        self.ruta_archivo = None
        self.sol = self.res = None

        self.tabs = QTabWidget()
        self.p_esc = PestanaEscenario()
        self.p_tipos = PestanaTipos()
        self.p_centros = PestanaCentros()
        self.p_inv = PestanaInventarios()
        self.p_zonas = PestanaZonas()
        self.p_dem = PestanaDemandas()
        self.p_rutas = PestanaRutas()
        self.p_res = PestanaResultados(self.exportar_resultados)
        self.p_bb = PestanaBB(self._escenario_para_bb, self._cargar_ejemplo_bb)
        self.editables = [self.p_esc, self.p_tipos, self.p_centros, self.p_inv, self.p_zonas, self.p_dem,
                          self.p_rutas]
        for w, n in [(self.p_esc, "1. Escenario y prioridades"), (self.p_tipos, "2. Tipos de ayuda"),
                     (self.p_centros, "3. Centros"), (self.p_inv, "4. Inventarios"), (self.p_zonas, "5. Zonas"),
                     (self.p_dem, "6. Demandas"), (self.p_rutas, "7. Rutas"), (self.p_res, "Resultados"),
                     (self.p_bb, "Branch and Bound")]:
            self.tabs.addTab(w, n)
        self._actual = 0
        self.tabs.currentChanged.connect(self._cambio_pestana)
        self.setCentralWidget(self.tabs)
        self._acciones()
        self.refrescar()
        if archivo:
            self.abrir(archivo)

    # ---------------------------------------------------------------- menú
    def _acciones(self):
        tb = self.addToolBar("Principal")
        tb.setMovable(False)
        menu = self.menuBar().addMenu("&Archivo")
        for texto, fn, atajo in [("Nuevo", self.nuevo, QKeySequence.New),
                                 ("Abrir escenario (JSON / Excel)…", lambda: self.abrir(), QKeySequence.Open),
                                 ("Guardar", self.guardar, QKeySequence.Save),
                                 ("Guardar como…", self.guardar_como, QKeySequence.SaveAs),
                                 ("Generar instancia aleatoria…", self.generar, None)]:
            a = QAction(texto, self)
            if atajo:
                a.setShortcut(atajo)
            a.triggered.connect(fn)
            menu.addAction(a)
            if texto in ("Nuevo", "Abrir escenario (JSON / Excel)…", "Guardar"):
                tb.addAction(a)
        tb.addSeparator()
        mo = self.menuBar().addMenu("&Modelo")
        for texto, fn, atajo in [("Validar datos", self.validar, "Ctrl+L"),
                                 ("▶ Optimizar", self.optimizar, "F5")]:
            a = QAction(texto, self)
            a.setShortcut(atajo)
            a.triggered.connect(fn)
            mo.addAction(a)
            tb.addAction(a)
        ay = self.menuBar().addMenu("A&yuda")
        a = QAction("Acerca de", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, "Acerca de", "SODAH 1.0\nProyecto final de Analisis y Diseño de Algoritmos II.\n"
            "Modelo de programacion lineal entera mixta resuelto con PuLP + HiGHS/CBC."))
        ay.addAction(a)

    # ---------------------------------------------------------------- sincronización
    def refrescar(self):
        for p in self.editables:
            p.cargar(self.esc)
        self.statusBar().showMessage(f"Escenario: {self.esc.nombre}  |  {len(self.esc.centros)} centros, "
                                     f"{len(self.esc.zonas)} zonas, {len(self.esc.tipos)} tipos de ayuda, "
                                     f"{len(self.esc.rutas)} rutas")

    def leer_actual(self) -> bool:
        idx = self._actual
        if idx < len(self.editables):
            errores = self.editables[idx].leer(self.esc)
            if errores:
                QMessageBox.warning(self, "Datos invalidos", "Corrija estos datos:\n\n" + "\n".join(errores))
                return False
        return True

    def _cambio_pestana(self, nuevo):
        if not self.leer_actual():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._actual)
            self.tabs.blockSignals(False)
            return
        self._actual = nuevo
        self.refrescar()

    # ---------------------------------------------------------------- archivos
    def nuevo(self):
        self.esc = escenario_vacio()
        self.ruta_archivo = None
        self.refrescar()
        self.p_res.limpiar()

    def abrir(self, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(self, "Abrir escenario", "", "Escenarios (*.json *.xlsx)")
            if not ruta:
                return
        try:
            self.esc = cargar(ruta)
        except ErrorDatos as e:
            QMessageBox.critical(self, "Error al cargar el archivo",
                                 "El archivo contiene errores:\n\n" + "\n".join("• " + x for x in e.errores))
            return
        self.ruta_archivo = ruta
        self.refrescar()
        self.p_res.limpiar()
        v = validar(self.esc)
        self.statusBar().showMessage(f"Cargado {Path(ruta).name}. " +
                                     ("Valido." if v.ok else f"{len(v.errores)} errores de validacion."), 8000)

    def guardar(self):
        if not self.leer_actual():
            return
        if not self.ruta_archivo:
            return self.guardar_como()
        guardar(self.esc, self.ruta_archivo)
        self.statusBar().showMessage(f"Guardado en {self.ruta_archivo}", 5000)

    def guardar_como(self):
        if not self.leer_actual():
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar escenario", "escenario.json",
                                              "JSON (*.json);;Excel (*.xlsx)")
        if ruta:
            self.ruta_archivo = ruta
            guardar(self.esc, ruta)

    def generar(self):
        txt, ok = QInputDialog.getText(self, "Instancia aleatoria",
                                       "Centros, zonas, tipos de ayuda, semilla:", text="5, 12, 5, 1")
        if not ok:
            return
        try:
            nc, nz, nk, s = [int(v) for v in txt.split(",")]
        except ValueError:
            QMessageBox.warning(self, "Formato", "Escriba 4 enteros separados por comas.")
            return
        self.esc = generar(nc, nz, nk, s)
        self.ruta_archivo = None
        self.refrescar()

    # ---------------------------------------------------------------- modelo
    def validar(self):
        if not self.leer_actual():
            return
        v = validar(self.esc)
        (QMessageBox.information if v.ok else QMessageBox.warning)(self, "Validacion", v.texto())

    def optimizar(self):
        if not self.leer_actual():
            return
        v = validar(self.esc)
        if not v.ok:
            QMessageBox.warning(self, "No se puede optimizar", v.texto())
            return
        esc = copy.deepcopy(self.esc)
        self._prog = QProgressDialog("Construyendo el modelo y ejecutando el solver…", None, 0, 0, self)
        self._prog.setWindowTitle("Optimizando")
        self._prog.setMinimumDuration(0)
        self._prog.show()
        self._hilo = QThread()
        self._trab = Trabajador(esc)
        self._trab.moveToThread(self._hilo)
        self._hilo.started.connect(self._trab.correr)
        # IMPORTANTE: conectar a métodos de la ventana (no a lambdas) y en modo "Queued",
        # para que el resultado se procese en el hilo de la interfaz y no en el del solver.
        self._esc_pendiente = esc
        self._trab.terminado.connect(self._listo_hilo, Qt.QueuedConnection)
        self._trab.fallo.connect(self._fallo, Qt.QueuedConnection)
        self._trab.terminado.connect(self._hilo.quit)
        self._trab.fallo.connect(self._hilo.quit)
        self._hilo.start()

    @Slot(object, object)
    def _listo_hilo(self, sol, res):
        self._listo(self._esc_pendiente, sol, res)

    @Slot(str)
    def _fallo(self, tb):
        self._prog.close()
        QMessageBox.critical(self, "Error inesperado", tb)

    def _listo(self, esc, sol, res):
        self._prog.close()
        self.sol, self.res, self.esc_resuelto = sol, res, esc
        self.p_res.mostrar(esc, sol, res, self.texto_mensajes(esc, sol))
        self.tabs.setCurrentWidget(self.p_res)

    def resolver_sincrono(self):
        """Usado por pruebas/capturas: optimiza sin hilo."""
        self.leer_actual()
        esc = copy.deepcopy(self.esc)
        sol = resolver(esc)
        res = interpretar(esc, sol)
        self._listo_sin_prog(esc, sol, res)

    def _listo_sin_prog(self, esc, sol, res):
        self.sol, self.res, self.esc_resuelto = sol, res, esc
        self.p_res.mostrar(esc, sol, res, self.texto_mensajes(esc, sol))

    def texto_mensajes(self, esc, sol) -> str:
        lin = [f"ESTADO: {sol.estado}", ""]
        lin += sol.mensajes
        if sol.diagnostico:
            lin += ["", "DIAGNOSTICO DE INFACTIBILIDAD"] + sol.diagnostico
        st = sol.stats
        lin += ["", "TAMAÑO DEL MODELO",
                f"  Variables: {st.variables}  (enteras: {st.variables_enteras}, continuas: {st.variables_continuas})",
                f"  Restricciones: {st.restricciones}"]
        lin += [f"     {k}: {v}" for k, v in st.por_familia.items()]
        lin += [f"  Tiempo de construccion: {sol.tiempo_construccion:.4f} s",
                f"  Tiempo del solver: fase 1 = {sol.tiempo_fase1:.4f} s, fase 2 = {sol.tiempo_fase2:.4f} s"]
        if sol.tiene_solucion:
            viol = verificar(esc, sol)
            lin += ["", "VERIFICACION INDEPENDIENTE DE RESTRICCIONES",
                    "  ✔ La solucion cumple todas las restricciones." if not viol else
                    "  ✘ Violaciones:\n" + "\n".join("    " + v for v in viol)]
        lin += ["", "VALIDACION DE DATOS", sol.validacion.texto()]
        return "\n".join(lin)

    def exportar_resultados(self):
        if not self.res:
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar resultados", "resultados.xlsx", "Excel (*.xlsx)")
        if ruta:
            self.res.exportar_excel(ruta)
            self.statusBar().showMessage(f"Resultados exportados a {ruta}", 5000)

    def _cargar_ejemplo_bb(self):
        ruta = Path(__file__).resolve().parents[2] / "escenarios" / "06_reducida_bb.json"
        if not ruta.exists():
            QMessageBox.warning(self, "Ejemplo no encontrado",
                                f"No se encontro {ruta}.\nEjecute: python herramientas/crear_escenarios.py")
            return
        self.abrir(str(ruta))

    def _escenario_para_bb(self):
        if not self.leer_actual():
            return None
        v = validar(self.esc)
        if not v.ok:
            QMessageBox.warning(self, "Datos invalidos", v.texto())
            return None
        return copy.deepcopy(self.esc)


def main(argv=None):
    import sys
    app = QApplication(argv or sys.argv)
    archivo = (argv or sys.argv)[1] if len(argv or sys.argv) > 1 else None
    w = VentanaPrincipal(archivo)
    w.show()
    return app.exec()
