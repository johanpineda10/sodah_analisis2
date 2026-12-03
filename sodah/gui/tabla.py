"""Tabla editable genérica (QTableWidget) con columnas tipadas y validación."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

ROJO = QColor("#f8d7da")


@dataclass
class Col:
    titulo: str
    tipo: str = "str"          # str | float | int | bool | combo | opt_float | pct
    opciones: List[str] = field(default_factory=list)
    ayuda: str = ""
    solo_lectura: bool = False


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:g}" if abs(v) < 1e15 else str(v)
    return str(v)


class TablaEditable(QTableWidget):
    def __init__(self, columnas: Sequence[Col], parent=None):
        super().__init__(parent)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.verticalHeader().setDefaultSectionSize(26)
        self.configurar(columnas)

    # ---------------------------------------------------------------- columnas
    def configurar(self, columnas: Sequence[Col]):
        self.cols = list(columnas)
        self.setRowCount(0)
        self.setColumnCount(len(self.cols))
        for j, c in enumerate(self.cols):
            it = QTableWidgetItem(c.titulo)
            if c.ayuda:
                it.setToolTip(c.ayuda)
            self.setHorizontalHeaderItem(j, it)
        h = self.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        h.setMinimumSectionSize(70)

    def set_opciones(self, j: int, opciones: List[str]):
        self.cols[j].opciones = list(opciones)
        for i in range(self.rowCount()):
            w = self.cellWidget(i, j)
            if isinstance(w, QComboBox):
                actual = w.currentText()
                w.clear()
                w.addItems(opciones)
                if actual in opciones:
                    w.setCurrentText(actual)

    # ---------------------------------------------------------------- filas
    def agregar_fila(self, valores: Optional[Sequence[Any]] = None, clave: Any = None):
        i = self.rowCount()
        self.insertRow(i)
        valores = list(valores) if valores is not None else [None] * len(self.cols)
        for j, c in enumerate(self.cols):
            v = valores[j] if j < len(valores) else None
            if c.tipo == "bool":
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if (v if v is not None else True) else Qt.Unchecked)
                self.setItem(i, j, it)
            elif c.tipo == "combo":
                cb = QComboBox()
                cb.addItems(c.opciones)
                if v is not None:
                    if str(v) not in c.opciones:
                        cb.addItem(str(v))
                    cb.setCurrentText(str(v))
                self.setCellWidget(i, j, cb)
                self.setItem(i, j, QTableWidgetItem())
            else:
                txt = _fmt(v * 100 if (c.tipo == "pct" and v is not None) else v)
                it = QTableWidgetItem(txt)
                if c.tipo != "str":
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c.solo_lectura:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                    it.setBackground(QBrush(QColor("#f1f1f1")))
                self.setItem(i, j, it)
        if clave is not None:
            self.item(i, 0).setData(Qt.UserRole, clave)
        return i

    def set_filas(self, filas: Sequence[Sequence[Any]], claves: Optional[Sequence[Any]] = None):
        self.setRowCount(0)
        for n, f in enumerate(filas):
            self.agregar_fila(f, claves[n] if claves else None)
        self.resizeColumnsToContents()
        for j in range(self.columnCount() - 1):
            self.setColumnWidth(j, max(self.columnWidth(j) + 12, 80))

    def eliminar_seleccionadas(self):
        filas = sorted({ix.row() for ix in self.selectedIndexes()}, reverse=True)
        for i in filas:
            self.removeRow(i)

    def clave(self, i):
        it = self.item(i, 0)
        return it.data(Qt.UserRole) if it else None

    # ---------------------------------------------------------------- lectura
    def leer(self, nombre_tabla: str = "") -> tuple[list, list]:
        filas, errores = [], []
        for i in range(self.rowCount()):
            fila = []
            for j, c in enumerate(self.cols):
                it = self.item(i, j)
                if it is not None and c.tipo not in ("bool", "combo"):
                    it.setBackground(QBrush(QColor("#f1f1f1") if c.solo_lectura else QColor(0, 0, 0, 0)))
                if c.tipo == "bool":
                    fila.append(it.checkState() == Qt.Checked)
                    continue
                if c.tipo == "combo":
                    fila.append(self.cellWidget(i, j).currentText())
                    continue
                txt = (it.text() if it else "").strip()
                if c.tipo == "str":
                    fila.append(txt)
                    continue
                if txt == "":
                    if c.tipo == "opt_float":
                        fila.append(None)
                        continue
                    txt = "0"
                try:
                    v = float(txt.replace(",", "."))
                    if c.tipo == "int":
                        v = int(round(v))
                    if c.tipo == "pct":
                        v = v / 100.0
                    fila.append(v)
                except ValueError:
                    errores.append(f"{nombre_tabla}: fila {i+1}, columna '{c.titulo}': '{txt}' no es un número.")
                    if it:
                        it.setBackground(QBrush(ROJO))
                    fila.append(0.0)
            filas.append(fila)
        return filas, errores


class PanelTabla(QWidget):
    """Título + ayuda + tabla + botones Agregar / Eliminar (+ botones extra)."""

    def __init__(self, titulo: str, ayuda: str, columnas: Sequence[Col], con_botones=True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        t = QLabel(f"<b style='font-size:14px'>{titulo}</b>")
        lay.addWidget(t)
        if ayuda:
            a = QLabel(ayuda)
            a.setWordWrap(True)
            a.setStyleSheet("color:#555")
            lay.addWidget(a)
        self.tabla = TablaEditable(columnas)
        lay.addWidget(self.tabla, 1)
        self.botones = QHBoxLayout()
        if con_botones:
            self.btn_agregar = QPushButton("＋ Agregar")
            self.btn_eliminar = QPushButton("－ Eliminar seleccionadas")
            self.btn_agregar.clicked.connect(lambda: self.tabla.agregar_fila())
            self.btn_eliminar.clicked.connect(self.tabla.eliminar_seleccionadas)
            self.botones.addWidget(self.btn_agregar)
            self.botones.addWidget(self.btn_eliminar)
        self.botones.addStretch(1)
        lay.addLayout(self.botones)

    def boton(self, texto, fn):
        b = QPushButton(texto)
        b.clicked.connect(fn)
        self.botones.insertWidget(self.botones.count() - 1, b)
        return b
