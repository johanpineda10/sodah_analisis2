"""Pestañas de presentación: Resultados y Branch and Bound."""
from __future__ import annotations

import io

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,  # noqa: E402
                               QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..bb import (COLOR_BORDE, COLORES, ETIQUETA_ESTADO, branch_and_bound, dibujar_arbol_paso,
                  pasos_didacticos, resumen_arbol)


def figura_a_widget(fig, dpi=100) -> QScrollArea:
    """Renderiza una figura de matplotlib a imagen (Agg) y la muestra en un area desplazable.
    Asi el resultado no depende del escalado de pantalla del sistema operativo."""
    FigureCanvasAgg(fig)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    pm = QPixmap()
    pm.loadFromData(buf.getvalue())
    lbl = QLabel()
    lbl.setPixmap(pm)
    lbl.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    sc = QScrollArea()
    sc.setWidget(lbl)
    sc.setWidgetResizable(True)
    sc.setStyleSheet("background:white")
    return sc

COLOR_PRIO = {"Crítica": "#b8323b", "Alta": "#e07b39", "Media": "#e8b93a", "Baja": "#6c9a4a"}


def tabla_df(df) -> QTableWidget:
    t = QTableWidget(len(df), len(df.columns))
    t.setHorizontalHeaderLabels([str(c) for c in df.columns])
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setSortingEnabled(False)
    for i, fila in enumerate(df.itertuples(index=False)):
        for j, v in enumerate(fila):
            txt = f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
            it = QTableWidgetItem(txt)
            if isinstance(v, (int, float)):
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(i, j, it)
    t.resizeColumnsToContents()
    fm = t.fontMetrics()
    for j, c in enumerate(df.columns):
        t.setColumnWidth(j, max(t.columnWidth(j), fm.horizontalAdvance(str(c)) + 30, 70))
    t.horizontalHeader().setStretchLastSection(True)
    t.setSortingEnabled(True)
    return t


class Tarjeta(QFrame):
    def __init__(self, titulo):
        super().__init__()
        self.setObjectName("tarjeta")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        self.t = QLabel(titulo)
        self.t.setStyleSheet("color:#5b6470; font-size:11px")
        self.v = QLabel("—")
        self.v.setStyleSheet("font-size:20px; font-weight:600; color:#1d2a3a")
        lay.addWidget(self.t)
        lay.addWidget(self.v)

    def set(self, texto, color=None):
        self.v.setText(texto)
        if color:
            self.v.setStyleSheet(f"font-size:20px; font-weight:600; color:{color}")


class PestanaResultados(QWidget):
    def __init__(self, exportar_cb):
        super().__init__()
        lay = QVBoxLayout(self)
        fila = QGridLayout()
        self.cards = {}
        for i, n in enumerate(["Estado", "ICP (cobertura ponderada)", "Cobertura global", "Demanda no atendida",
                               "Costo de transporte", "Variables / restricciones", "Tiempo de solución"]):
            self.cards[n] = Tarjeta(n)
            fila.addWidget(self.cards[n], 0, i)
        lay.addLayout(fila)
        barra = QHBoxLayout()
        self.lbl = QLabel("Ejecute la optimización para ver resultados.")
        self.lbl.setStyleSheet("color:#555")
        barra.addWidget(self.lbl, 1)
        self.btn_exp = QPushButton("Exportar resultados a Excel…")
        self.btn_exp.clicked.connect(exportar_cb)
        self.btn_exp.setEnabled(False)
        barra.addWidget(self.btn_exp)
        lay.addLayout(barra)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

    def limpiar(self):
        self.tabs.clear()
        for c in self.cards.values():
            c.set("—", "#1d2a3a")

    def mostrar(self, esc, sol, res, texto_mensajes: str):
        self.limpiar()
        r = res.resumen
        ok = sol.tiene_solucion
        self.cards["Estado"].set(sol.estado.split(" (")[0], "#1e7b3a" if sol.codigo == 1 else
                                 ("#b07b00" if sol.codigo == 2 else "#b8323b"))
        self.cards["Variables / restricciones"].set(f"{sol.stats.variables} / {sol.stats.restricciones}")
        self.cards["Tiempo de solución"].set(f"{sol.tiempo_solver:.3f} s")
        self.btn_exp.setEnabled(ok)
        if ok:
            self.cards["ICP (cobertura ponderada)"].set(f"{r['Índice de cobertura ponderada ICP (%)']:.2f} %")
            self.cards["Cobertura global"].set(f"{r['Cobertura global (unidades) (%)']:.2f} %")
            self.cards["Demanda no atendida"].set(f"{r['Demanda no atendida (u)']:,.0f} u")
            self.cards["Costo de transporte"].set(f"{r['Costo total de transporte']:,.2f}")
            self.lbl.setText(f"{esc.nombre} — método {r['Método']}; relajación lineal: {r['Relajación lineal']}.")
            self.tabs.addTab(self._graficas(res), "Gráficas")
            for nombre, df in res.tablas().items():
                self.tabs.addTab(tabla_df(df), nombre)
        else:
            self.lbl.setText("No se obtuvo una distribución. Revise la pestaña «Mensajes».")
        txt = QPlainTextEdit(texto_mensajes)
        txt.setReadOnly(True)
        self.tabs.addTab(txt, "Mensajes y modelo")
        if not ok:
            self.tabs.setCurrentWidget(txt)

    def _graficas(self, res):
        fig = Figure(figsize=(13, 6.2), tight_layout=True)
        ax1 = fig.add_subplot(2, 2, (1, 2))
        pz = res.por_zona
        cols = [COLOR_PRIO.get(p, "#4a78a8") for p in pz["Prioridad"]]
        ax1.bar(pz["Zona"], pz["Cobertura %"], color=cols)
        ax1.set_ylim(0, 125)
        ax1.set_yticks(range(0, 101, 20))
        ax1.set_ylabel("Cobertura (%)")
        ax1.set_title("Cobertura por zona (color = prioridad)", fontsize=10)
        ax1.tick_params(axis="x", rotation=45 if len(pz) > 8 else 0, labelsize=8)
        from matplotlib.patches import Patch
        ax1.legend(handles=[Patch(color=c, label=p) for p, c in COLOR_PRIO.items()], fontsize=8, ncol=4,
                   loc="upper right")
        ax2 = fig.add_subplot(2, 2, 3)
        pt = res.por_tipo
        ax2.bar(pt["Ayuda"], pt["Atendida"], color="#4a78a8", label="Atendida")
        ax2.bar(pt["Ayuda"], pt["No atendida"], bottom=pt["Atendida"], color="#d9d9d9", label="No atendida")
        ax2.set_title("Demanda por tipo de ayuda (unidades)", fontsize=10)
        ax2.legend(fontsize=8)
        ax2.tick_params(axis="x", labelsize=8)
        ax3 = fig.add_subplot(2, 2, 4)
        pc = res.por_centro
        ax3.barh(pc["Centro"], pc["Uso despacho %"], color="#7a6aa8")
        ax3.set_xlim(0, 105)
        ax3.set_title("Uso de la capacidad de despacho por centro (%)", fontsize=10)
        ax3.tick_params(labelsize=8)
        return figura_a_widget(fig, dpi=95)


class ZoomableImageArea(QScrollArea):
    """Área desplazable con zoom para imágenes QPixmap."""

    _ZOOM_MIN = 0.25
    _ZOOM_MAX = 4.0
    _ZOOM_STEP = 0.25

    def __init__(self):
        super().__init__()
        self._pixmap_original: QPixmap | None = None
        self._zoom: float = 1.0
        self._lbl = QLabel()
        self._lbl.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setWidget(self._lbl)
        self.setWidgetResizable(True)
        self.setStyleSheet("background:white")

    # ------------------------------------------------------------------
    @property
    def zoom_factor(self) -> float:
        return self._zoom

    def set_pixmap(self, pm: QPixmap) -> None:
        self._pixmap_original = pm
        self._aplicar_zoom()

    def zoom_in(self) -> None:
        self._zoom = min(self._ZOOM_MAX, round(self._zoom + self._ZOOM_STEP, 10))
        self._aplicar_zoom()

    def zoom_out(self) -> None:
        self._zoom = max(self._ZOOM_MIN, round(self._zoom - self._ZOOM_STEP, 10))
        self._aplicar_zoom()

    def zoom_reset(self) -> None:
        self._zoom = 1.0
        self._aplicar_zoom()

    # ------------------------------------------------------------------
    def _aplicar_zoom(self) -> None:
        if self._pixmap_original is None:
            return
        nuevo_ancho = int(self._pixmap_original.width() * self._zoom)
        nuevo_alto = int(self._pixmap_original.height() * self._zoom)
        escalado = self._pixmap_original.scaled(
            nuevo_ancho, nuevo_alto,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self._lbl.setPixmap(escalado)
        self._lbl.resize(escalado.size())

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
        else:
            super().wheelEvent(event)


class PestanaBB(QWidget):
    """Branch and Bound didáctico: árbol dibujado paso a paso, explicación en lenguaje sencillo,
    tabla de nodos y formulación. Pensado para instancias reducidas."""

    MAX_ENTERAS_RECOMENDADO = 12

    def __init__(self, obtener_escenario, cargar_ejemplo=None):
        super().__init__()
        self.obtener = obtener_escenario
        self.arbol, self.pasos, self.k = None, [], 0
        lay = QVBoxLayout(self)

        info = QLabel("<b>¿Qué es esto?</b> El solver usa <b>Branch and Bound</b> (ramificar y podar) para "
                      "encontrar soluciones con números enteros. Aquí lo ejecutamos <b>a mano</b> y lo "
                      "mostramos paso a paso. Úsalo con la <b>instancia reducida</b> (botón de la izquierda): "
                      "con instancias grandes el árbol crece demasiado.")
        info.setWordWrap(True)
        info.setStyleSheet("background:#eef4fb; border:1px solid #c9d8ea; border-radius:6px; padding:8px")
        lay.addWidget(info)

        ctr = QHBoxLayout()
        if cargar_ejemplo:
            be = QPushButton("📂 Cargar ejemplo reducido")
            be.clicked.connect(lambda: (cargar_ejemplo(), self.escala.setValue(36)))
            ctr.addWidget(be)
        self.estr = QComboBox()
        self.estr.addItem("Profundidad (rama ≤ primero)", "profundidad")
        self.estr.addItem("Mejor cota", "mejor_cota")
        self.escala = QDoubleSpinBox()
        self.escala.setRange(0.001, 1e9)
        self.escala.setDecimals(2)
        self.escala.setValue(100)
        self.escala.setToolTip("Z = escala × ICP. Con 100, Z es el ICP en %. Para el ejemplo reducido use 36.")
        self.maxn = QSpinBox()
        self.maxn.setRange(1, 500)
        self.maxn.setValue(40)
        b = QPushButton("▶ Ejecutar Branch and Bound")
        b.setStyleSheet("font-weight:600")
        b.clicked.connect(self.ejecutar)
        for w in (QLabel("Estrategia:"), self.estr, QLabel("Escala de Z:"), self.escala,
                  QLabel("Máx. nodos:"), self.maxn, b):
            ctr.addWidget(w)
        ctr.addStretch(1)
        lay.addLayout(ctr)

        self.aviso = QLabel("")
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color:#8a5a00; background:#fff4dc; border:1px solid #f0d49a; "
                                 "border-radius:6px; padding:6px")
        self.aviso.hide()
        lay.addWidget(self.aviso)

        fila = QGridLayout()
        self.cards = {}
        for i, (n, ayuda) in enumerate([("Cota de la raíz (con decimales)", "Lo máximo que se podría lograr"),
                                        ("Mejor solución entera", "La respuesta del problema"),
                                        ("Brecha", "Diferencia entre las dos anteriores"),
                                        ("Nodos explorados", ""), ("Podas", "por cota / infactible / entera")]):
            self.cards[n] = Tarjeta(n)
            self.cards[n].setToolTip(ayuda)
            fila.addWidget(self.cards[n], 0, i)
        lay.addLayout(fila)

        sp = QSplitter(Qt.Horizontal)
        izq = QWidget()
        li = QVBoxLayout(izq)
        li.setContentsMargins(0, 0, 0, 0)
        ley = QLabel(" &nbsp; ".join(
            f"<span style='background:{COLORES[e]}; border:1px solid {COLOR_BORDE[e]}; "
            f"padding:1px 6px'>{ETIQUETA_ESTADO[e]}</span>"
            for e in ["ramificado", "entera (incumbente)", "podado: cota", "podado: infactible"])
            + " &nbsp; <span style='border:1px dashed #aaa; padding:1px 6px'>Pendiente</span>"
            + " &nbsp; <span style='border:2px solid #e67e22; padding:1px 6px'>Paso actual</span>")
        ley.setWordWrap(True)
        li.addWidget(ley)
        fila_zoom = QHBoxLayout()
        btn_zi = QPushButton("🔍+")
        btn_zi.setToolTip("Acercar (Ctrl+rueda)")
        btn_zi.clicked.connect(self._zoom_in)
        btn_zo = QPushButton("🔍-")
        btn_zo.setToolTip("Alejar (Ctrl+rueda)")
        btn_zo.clicked.connect(self._zoom_out)
        btn_zr = QPushButton("100%")
        btn_zr.setToolTip("Restablecer zoom")
        btn_zr.clicked.connect(self._zoom_reset)
        self.lbl_zoom = QLabel("100 %")
        self.lbl_zoom.setStyleSheet("min-width:46px")
        for w in (btn_zi, btn_zo, btn_zr, self.lbl_zoom):
            fila_zoom.addWidget(w)
        fila_zoom.addStretch(1)
        li.addLayout(fila_zoom)
        self.area = ZoomableImageArea()
        li.addWidget(self.area, 1)
        sp.addWidget(izq)

        der = QTabWidget()
        # --- paso a paso
        pp = QWidget()
        lp = QVBoxLayout(pp)
        nav = QHBoxLayout()
        self.btns = []
        for txt, fn in [("⏮", lambda: self.ir(1)), ("◀ Anterior", lambda: self.ir(self.k - 1)),
                        ("Siguiente ▶", lambda: self.ir(self.k + 1)), ("⏭ Final", lambda: self.ir(len(self.pasos)))]:
            bt = QPushButton(txt)
            bt.clicked.connect(fn)
            bt.setEnabled(False)
            nav.addWidget(bt)
            self.btns.append(bt)
        self.lbl_paso = QLabel("")
        self.lbl_paso.setStyleSheet("font-weight:600")
        nav.addWidget(self.lbl_paso)
        nav.addStretch(1)
        lp.addLayout(nav)
        self.expl = QLabel("Presione «Ejecutar Branch and Bound».")
        self.expl.setWordWrap(True)
        self.expl.setTextFormat(Qt.RichText)
        self.expl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.expl.setStyleSheet("font-size:13px; background:#fbfbfb; border:1px solid #ddd; "
                                "border-radius:6px; padding:10px")
        sc = QScrollArea()
        sc.setWidget(self.expl)
        sc.setWidgetResizable(True)
        lp.addWidget(sc, 1)
        self.concl = QLabel("")
        self.concl.setWordWrap(True)
        self.concl.setStyleSheet("font-size:12px; padding:6px")
        lp.addWidget(self.concl)
        der.addTab(pp, "Paso a paso")
        # --- tabla de nodos
        self.tabla = QTableWidget(0, 6)
        self.tabla.setHorizontalHeaderLabels(["Paso", "Nodo", "Restricción agregada", "Z (relajación)",
                                              "Variable con decimales", "Decisión"])
        self.tabla.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabla.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.cellClicked.connect(lambda r, c: self.ir(r + 1))
        der.addTab(self.tabla, "Tabla de nodos")
        # --- formulación
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size:11px")
        der.addTab(self.txt, "Formulación y registro")
        sp.addWidget(der)
        sp.setSizes([760, 520])
        lay.addWidget(sp, 1)

    # ------------------------------------------------------------------
    def _zoom_in(self) -> None:
        self.area.zoom_in()
        self.lbl_zoom.setText(f"{int(self.area.zoom_factor * 100)} %")

    def _zoom_out(self) -> None:
        self.area.zoom_out()
        self.lbl_zoom.setText(f"{int(self.area.zoom_factor * 100)} %")

    def _zoom_reset(self) -> None:
        self.area.zoom_reset()
        self.lbl_zoom.setText(f"{int(self.area.zoom_factor * 100)} %")

    # ------------------------------------------------------------------
    def ejecutar(self):
        esc = self.obtener()
        if esc is None:
            return None
        n_ent = sum(1 for t in esc.tipos if t.indivisible)
        arbol = branch_and_bound(esc, max_nodos=self.maxn.value(), estrategia=self.estr.currentData(),
                                 escala=self.escala.value())
        self.arbol = arbol
        self.pasos = pasos_didacticos(arbol)
        n_vars = sum(1 for nm in arbol.nombres if nm.startswith("x"))
        if n_vars > self.MAX_ENTERAS_RECOMENDADO and n_ent:
            self.aviso.setText(f"⚠ Este escenario tiene {n_vars} variables de envío: el árbol es demasiado grande "
                               "para analizarlo a mano (por eso se detiene en el máximo de nodos). Para explicar "
                               "Branch and Bound use el botón «Cargar ejemplo reducido».")
            self.aviso.show()
        else:
            self.aviso.hide()
        r = resumen_arbol(arbol)
        z_inc = arbol.z_incumbente
        self.cards["Cota de la raíz (con decimales)"].set(f"{arbol.z_relajacion_raiz:.3f}" if arbol.z_relajacion_raiz is not None else "—")
        self.cards["Mejor solución entera"].set(f"{z_inc:.3f}" if z_inc is not None else "—", "#1e8449")
        self.cards["Brecha"].set(f"{arbol.z_relajacion_raiz - z_inc:.3f}" if z_inc is not None else "—")
        self.cards["Nodos explorados"].set(f"{r['explorados']}" + ("" if arbol.completo else " (incompleto)"))
        self.cards["Podas"].set(f"{r['cota']} / {r['infactible']} / {r['enteras']}")
        if arbol.completo and z_inc is not None:
            self.concl.setText(f"<b>Conclusión:</b> se revisó todo el árbol. La mejor solución entera es "
                               f"<b>Z = {z_inc:.3f}</b> y es <b>ÓPTIMA</b>: ninguna rama pendiente puede superarla.")
        else:
            self.concl.setText("<b>Conclusión:</b> se alcanzó el máximo de nodos; el árbol quedó incompleto. "
                               "La mejor solución encontrada no está garantizada como óptima.")
        self.txt.setPlainText("FORMULACIÓN DEL PROBLEMA ENTERO (forma de maximización, Z = escala × ICP)\n"
                              + arbol.formulacion + "\n\nREGISTRO DETALLADO\n" + "\n".join(arbol.log))
        self._llenar_tabla()
        for bt in self.btns:
            bt.setEnabled(True)
        self.ir(1)
        return arbol

    def _llenar_tabla(self):
        self.tabla.setRowCount(len(self.pasos))
        for i, p in enumerate(self.pasos):
            n = p["nodo"]
            vals = [str(i + 1), f"N{n.id}", n.rama if n.padre is not None else "(raíz)",
                    f"{n.z:.3f}" if n.z is not None else "infactible",
                    f"{n.var_ramificacion} = {n.valor_ramificacion:.3f}" if n.var_ramificacion else "—",
                    ETIQUETA_ESTADO.get(n.estado, n.estado)]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j == 5:
                    it.setBackground(QColor(COLORES.get(n.estado, "#ffffff")))
                self.tabla.setItem(i, j, it)
        self.tabla.resizeColumnsToContents()

    def ir(self, k):
        if not self.pasos:
            return
        self.k = max(1, min(len(self.pasos), k))
        p = self.pasos[self.k - 1]
        self.lbl_paso.setText(f"Paso {self.k} de {len(self.pasos)}")
        self.expl.setText(p["html"])
        self.tabla.selectRow(self.k - 1)
        hojas = sum(1 for n in self.arbol.nodos if not n.hijos)
        prof = max(n.nivel for n in self.arbol.nodos) + 1
        grande = len(self.arbol.nodos) > 15
        fig = Figure(figsize=(min(max(7, (1.3 if grande else 2.3) * hojas), 60),
                              min((1.3 if grande else 1.9) * prof + 0.4, 40)))
        ax = fig.add_subplot(111)
        fig.subplots_adjust(0, 0, 1, 1)
        dibujar_arbol_paso(self.arbol, ax, self.k)
        FigureCanvasAgg(fig)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=85, bbox_inches="tight")
        pm = QPixmap()
        pm.loadFromData(buf.getvalue())
        self.area.set_pixmap(pm)
        # centrar la vista en el nodo del paso actual (útil cuando el árbol es grande)
        from PySide6.QtCore import QTimer
        fx, fy = getattr(ax, "frac_actual", (0.5, 0))

        def centrar():
            for barra, f in ((self.area.horizontalScrollBar(), fx), (self.area.verticalScrollBar(), fy)):
                barra.setValue(int(f * (barra.maximum() + barra.pageStep()) - barra.pageStep() / 2))
        QTimer.singleShot(0, centrar)
