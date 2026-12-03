"""
Pestañas de edición del escenario. Cada pestaña sabe:
  * cargar(esc): mostrar los datos del escenario en sus widgets
  * leer(esc) -> lista de errores: volcar lo editado en el escenario
"""
from __future__ import annotations

from typing import List

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QSpinBox, QSplitter, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from ..dominio import Centro, Escenario, Prioridad, Ruta, TipoAyuda, Zona
from .tabla import Col, PanelTabla


def _renombrar_claves(d: dict, mapa: dict) -> dict:
    return {mapa.get(k, k): v for k, v in d.items() if mapa.get(k, k) is not None}


# ====================================================================== Escenario
class PestanaEscenario(QWidget):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        izq = QGroupBox("Datos generales y parámetros del modelo")
        f = QFormLayout(izq)
        self.nombre = QLineEdit()
        self.desc = QPlainTextEdit()
        self.desc.setMaximumHeight(110)
        self.metodo = QComboBox()
        self.metodo.addItem("Lexicográfico: 1° cobertura, 2° costo", "lexicografico")
        self.metodo.addItem("Ponderado: cobertura − ε·costo", "ponderado")
        self.solver = QComboBox()
        self.solver.addItems(["HiGHS", "CBC"])
        self.usa_presupuesto = QCheckBox("Limitar el costo total de transporte a:")
        self.presupuesto = QDoubleSpinBox()
        self.presupuesto.setRange(0, 1e12)
        self.presupuesto.setDecimals(2)
        self.presupuesto.setSingleStep(1000)
        self.usa_presupuesto.toggled.connect(self.presupuesto.setEnabled)
        self.tiempo = QSpinBox()
        self.tiempo.setRange(1, 36000)
        self.tiempo.setSuffix(" s")
        self.gap = QDoubleSpinBox()
        self.gap.setDecimals(6)
        self.gap.setRange(0, 0.5)
        self.gap.setSingleStep(0.0001)
        self.eps = QDoubleSpinBox()
        self.eps.setDecimals(6)
        self.eps.setRange(0, 0.999999)
        self.eps.setSingleStep(0.001)
        self.relajar = QCheckBox("Resolver la relajación lineal (ignorar integralidad)")
        f.addRow("Nombre:", self.nombre)
        f.addRow("Descripción:", self.desc)
        f.addRow("Método de optimización:", self.metodo)
        f.addRow("Solver:", self.solver)
        pres = QHBoxLayout()
        pres.addWidget(self.usa_presupuesto)
        pres.addWidget(self.presupuesto)
        f.addRow("Presupuesto (A2):", pres)
        f.addRow("Tiempo límite por fase:", self.tiempo)
        f.addRow("Gap relativo aceptado:", self.gap)
        f.addRow("ε (solo método ponderado):", self.eps)
        f.addRow("", self.relajar)
        nota = QLabel("El sistema construye automáticamente el modelo de programación lineal entera mixta "
                      "a partir de los datos de las demás pestañas. La función objetivo maximiza el "
                      "<b>Índice de Cobertura Ponderada</b> (ICP): cada unidad entregada vale "
                      "w<sub>prioridad</sub>·β<sub>tipo</sub>/Demanda total<sub>tipo</sub>.")
        nota.setWordWrap(True)
        nota.setStyleSheet("color:#555")
        f.addRow(nota)
        lay.addWidget(izq, 3)
        self.prios = PanelTabla("Prioridades", "Niveles de prioridad y su peso w en la función objetivo "
                                "(mayor peso = mayor relevancia).",
                                [Col("Nombre"), Col("Peso w", "float")])
        lay.addWidget(self.prios, 2)

    def cargar(self, esc: Escenario):
        self.nombre.setText(esc.nombre)
        self.desc.setPlainText(esc.descripcion)
        self.metodo.setCurrentIndex(0 if esc.config.metodo == "lexicografico" else 1)
        self.solver.setCurrentText(esc.config.solver)
        b = esc.config.presupuesto_transporte
        self.usa_presupuesto.setChecked(b is not None)
        self.presupuesto.setEnabled(b is not None)
        self.presupuesto.setValue(b or 0)
        self.tiempo.setValue(esc.config.tiempo_limite)
        self.gap.setValue(esc.config.gap_relativo)
        self.eps.setValue(esc.config.epsilon_costo)
        self.relajar.setChecked(esc.config.relajar_integralidad)
        self.prios.tabla.set_filas([[p.nombre, p.peso] for p in esc.prioridades],
                                   [p.nombre for p in esc.prioridades])

    def leer(self, esc: Escenario) -> List[str]:
        esc.nombre = self.nombre.text().strip() or "Escenario"
        esc.descripcion = self.desc.toPlainText()
        c = esc.config
        c.metodo = self.metodo.currentData()
        c.solver = self.solver.currentText()
        c.presupuesto_transporte = self.presupuesto.value() if self.usa_presupuesto.isChecked() else None
        c.tiempo_limite = self.tiempo.value()
        c.gap_relativo = self.gap.value()
        c.epsilon_costo = self.eps.value()
        c.relajar_integralidad = self.relajar.isChecked()
        filas, err = self.prios.tabla.leer("Prioridades")
        if err:
            return err
        mapa = {}
        nuevas = []
        for i, (n, w) in enumerate(filas):
            if not n:
                continue
            viejo = self.prios.tabla.clave(i)
            if viejo and viejo != n:
                mapa[viejo] = n
            nuevas.append(Prioridad(n, w))
        esc.prioridades = nuevas
        for z in esc.zonas:
            z.prioridad = mapa.get(z.prioridad, z.prioridad)
        return []


# ====================================================================== Tipos
class PestanaTipos(PanelTabla):
    def __init__(self):
        super().__init__("Tipos de ayuda humanitaria",
                         "Cree tantos tipos como necesite. Peso unitario = unidades de carga (p. ej. kg) "
                         "por unidad de ayuda. Indivisible ⇒ variable entera. Importancia β = prioridad "
                         "diferenciada por tipo de ayuda (1 = normal).",
                         [Col("Id"), Col("Nombre"), Col("Unidad"), Col("Peso unitario", "float"),
                          Col("Indivisible", "bool"), Col("Importancia β", "float")])

    def cargar(self, esc):
        self.tabla.set_filas([[t.id, t.nombre, t.unidad, t.peso_unitario, t.indivisible, t.importancia]
                              for t in esc.tipos], [t.id for t in esc.tipos])

    def leer(self, esc) -> List[str]:
        filas, err = self.tabla.leer("Tipos de ayuda")
        if err:
            return err
        mapa, nuevos = {}, []
        vivos = set()
        for i, (tid, nom, uni, peso, ind, imp) in enumerate(filas):
            if not tid:
                return [f"Tipos de ayuda: la fila {i+1} no tiene Id."]
            viejo = self.tabla.clave(i)
            if viejo and viejo != tid:
                mapa[viejo] = tid
            vivos.add(viejo or tid)
            nuevos.append(TipoAyuda(tid, nom, uni or "unidad", peso if peso else 1.0, ind, imp))
        for t in esc.tipos:                     # tipos eliminados
            if t.id not in vivos:
                mapa[t.id] = None
        esc.tipos = nuevos
        for c in esc.centros:
            c.inventario = _renombrar_claves(c.inventario, mapa)
            c.reserva_minima = _renombrar_claves(c.reserva_minima, mapa)
        for z in esc.zonas:
            z.demanda = _renombrar_claves(z.demanda, mapa)
        for r in esc.rutas:
            r.tipos_prohibidos = [mapa.get(k, k) for k in r.tipos_prohibidos if mapa.get(k, k)]
        return []


# ====================================================================== Centros
class PestanaCentros(PanelTabla):
    def __init__(self):
        super().__init__("Centros de almacenamiento",
                         "Capacidad de despacho en unidades de carga. Un centro inactivo no despacha. "
                         "Los inventarios se registran en la pestaña «Inventarios».",
                         [Col("Id"), Col("Nombre"), Col("Activo", "bool"), Col("Capacidad de despacho", "float")])

    def cargar(self, esc):
        self.tabla.set_filas([[c.id, c.nombre, c.activo, c.capacidad_despacho] for c in esc.centros],
                             [c.id for c in esc.centros])

    def leer(self, esc) -> List[str]:
        filas, err = self.tabla.leer("Centros")
        if err:
            return err
        viejos = {c.id: c for c in esc.centros}
        mapa, nuevos = {}, []
        for i, (cid, nom, act, cap) in enumerate(filas):
            if not cid:
                return [f"Centros: la fila {i+1} no tiene Id."]
            viejo = self.tabla.clave(i)
            base = viejos.get(viejo) if viejo else None
            if viejo and viejo != cid:
                mapa[viejo] = cid
            nuevos.append(Centro(cid, nom, act, cap, dict(base.inventario) if base else {},
                                 dict(base.reserva_minima) if base else {}))
        ids = {c.id for c in nuevos}
        esc.centros = nuevos
        for r in esc.rutas:
            r.centro = mapa.get(r.centro, r.centro)
        esc.rutas = [r for r in esc.rutas if r.centro in ids]
        return []


class PestanaMatriz(QWidget):
    """Matriz (filas = centros o zonas) × (columnas = tipos de ayuda)."""

    def __init__(self, titulo, ayuda, tablas: List[tuple]):
        super().__init__()
        lay = QVBoxLayout(self)
        sp = QSplitter(Qt.Vertical)
        self.paneles = []
        for i, (t, a) in enumerate(tablas):
            p = PanelTabla(t if i else titulo, a if i else ayuda, [Col("Id", solo_lectura=True)], con_botones=False)
            self.paneles.append(p)
            sp.addWidget(p)
        lay.addWidget(sp)

    def _cargar_matriz(self, panel, filas_ids, nombres, tipos, valores):
        panel.tabla.configurar([Col("Id", solo_lectura=True), Col("Nombre", solo_lectura=True)] +
                               [Col(t.id, "float", ayuda=f"{t.nombre} ({t.unidad})") for t in tipos])
        panel.tabla.set_filas([[fid, nombres[n]] + [valores[n].get(t.id, 0.0) for t in tipos]
                               for n, fid in enumerate(filas_ids)])

    def _leer_matriz(self, panel, tipos, nombre):
        filas, err = panel.tabla.leer(nombre)
        return [{t.id: v for t, v in zip(tipos, f[2:]) if v != 0} for f in filas], err


class PestanaInventarios(PestanaMatriz):
    def __init__(self):
        super().__init__("Inventario disponible (unidades) por centro y tipo de ayuda",
                         "Cantidad disponible en cada centro para cada tipo de ayuda.",
                         [("", ""), ("Reserva mínima de inventario (restricción adicional)",
                                     "Unidades que cada centro debe conservar y no puede despachar.")])

    def cargar(self, esc):
        ids = [c.id for c in esc.centros]
        nom = [c.nombre for c in esc.centros]
        self._cargar_matriz(self.paneles[0], ids, nom, esc.tipos, [c.inventario for c in esc.centros])
        self._cargar_matriz(self.paneles[1], ids, nom, esc.tipos, [c.reserva_minima for c in esc.centros])

    def leer(self, esc):
        inv, e1 = self._leer_matriz(self.paneles[0], esc.tipos, "Inventario")
        res, e2 = self._leer_matriz(self.paneles[1], esc.tipos, "Reserva mínima")
        if e1 or e2:
            return e1 + e2
        for c, i, r in zip(esc.centros, inv, res):
            c.inventario, c.reserva_minima = i, r
        return []


# ====================================================================== Zonas
class PestanaZonas(PanelTabla):
    def __init__(self):
        super().__init__("Zonas afectadas",
                         "Cobertura mínima (%) = atención mínima exigida de cada tipo de ayuda (restricción "
                         "adicional A1). Capacidad de recepción en unidades de carga; vacío = sin límite (A3). "
                         "Las demandas se registran en la pestaña «Demandas».",
                         [Col("Id"), Col("Nombre"), Col("Población", "int"), Col("Prioridad", "combo"),
                          Col("Cobertura mínima %", "pct"), Col("Capacidad de recepción", "opt_float")])

    def cargar(self, esc):
        self.tabla.cols[3].opciones = [p.nombre for p in esc.prioridades]
        self.tabla.set_filas([[z.id, z.nombre, z.poblacion, z.prioridad, z.cobertura_minima, z.capacidad_recepcion]
                              for z in esc.zonas], [z.id for z in esc.zonas])

    def leer(self, esc):
        filas, err = self.tabla.leer("Zonas")
        if err:
            return err
        viejos = {z.id: z for z in esc.zonas}
        mapa, nuevas = {}, []
        for i, (zid, nom, pob, pri, cmin, rec) in enumerate(filas):
            if not zid:
                return [f"Zonas: la fila {i+1} no tiene Id."]
            viejo = self.tabla.clave(i)
            base = viejos.get(viejo) if viejo else None
            if viejo and viejo != zid:
                mapa[viejo] = zid
            nuevas.append(Zona(zid, nom, pob, pri, dict(base.demanda) if base else {}, cmin, rec))
        ids = {z.id for z in nuevas}
        esc.zonas = nuevas
        for r in esc.rutas:
            r.zona = mapa.get(r.zona, r.zona)
        esc.rutas = [r for r in esc.rutas if r.zona in ids]
        return []


class PestanaDemandas(PestanaMatriz):
    def __init__(self):
        super().__init__("Demanda (unidades) por zona y tipo de ayuda",
                         "Necesidad registrada de cada zona para cada tipo de ayuda.", [("", "")])

    def cargar(self, esc):
        self._cargar_matriz(self.paneles[0], [z.id for z in esc.zonas], [z.nombre for z in esc.zonas],
                            esc.tipos, [z.demanda for z in esc.zonas])

    def leer(self, esc):
        dem, err = self._leer_matriz(self.paneles[0], esc.tipos, "Demandas")
        if err:
            return err
        for z, d in zip(esc.zonas, dem):
            z.demanda = d
        return []


# ====================================================================== Rutas
class PestanaRutas(PanelTabla):
    def __init__(self):
        super().__init__("Rutas centro → zona",
                         "Una ruta no registrada o bloqueada no puede usarse. Costo por unidad de carga "
                         "transportada; capacidad en unidades de carga. «Tipos prohibidos»: ayudas que no "
                         "pueden viajar por esa ruta (separadas por comas).",
                         [Col("Centro", "combo"), Col("Zona", "combo"), Col("Disponible", "bool"),
                          Col("Costo unitario", "float"), Col("Capacidad", "float"), Col("Tipos prohibidos")])
        self.esc = None
        self.boton("Completar todas las combinaciones", self.completar)
        self.boton("Bloquear seleccionadas", lambda: self._marcar(False))
        self.boton("Habilitar seleccionadas", lambda: self._marcar(True))

    def cargar(self, esc):
        self.esc = esc
        self.tabla.cols[0].opciones = [c.id for c in esc.centros]
        self.tabla.cols[1].opciones = [z.id for z in esc.zonas]
        self.tabla.set_filas([[r.centro, r.zona, r.disponible, r.costo_unitario, r.capacidad,
                               ", ".join(r.tipos_prohibidos)] for r in esc.rutas])

    def completar(self):
        if not self.esc:
            return
        existentes = set()
        for i in range(self.tabla.rowCount()):
            existentes.add((self.tabla.cellWidget(i, 0).currentText(), self.tabla.cellWidget(i, 1).currentText()))
        for c in self.esc.centros:
            for z in self.esc.zonas:
                if (c.id, z.id) not in existentes:
                    self.tabla.agregar_fila([c.id, z.id, True, 1.0, 0.0, ""])

    def _marcar(self, valor):
        from PySide6.QtCore import Qt as _Qt
        for i in sorted({ix.row() for ix in self.tabla.selectedIndexes()}):
            self.tabla.item(i, 2).setCheckState(_Qt.Checked if valor else _Qt.Unchecked)

    def leer(self, esc):
        filas, err = self.tabla.leer("Rutas")
        if err:
            return err
        esc.rutas = [Ruta(c, z, d, cost, cap, [s.strip() for s in proh.replace(";", ",").split(",") if s.strip()])
                     for c, z, d, cost, cap, proh in filas if c and z]
        return []
