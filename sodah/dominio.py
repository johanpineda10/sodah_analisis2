"""
Capa de dominio (lógica de negocio).

Aquí solo se definen las entidades del problema y sus datos. No hay nada de
solver ni de interfaz: esto permite que la GUI, la carga de archivos y el
modelo matemático trabajen sobre los mismos objetos sin depender entre sí.

Convención de unidades
----------------------
* Las cantidades de ayuda (inventario, demanda, envíos) se miden en UNIDADES
  del tipo de ayuda (kits, litros, paquetes...).
* Las capacidades (despacho de un centro, transporte de una ruta, recepción
  de una zona) se miden en UNIDADES DE CARGA (por ejemplo kg).
  Cada tipo de ayuda tiene un `peso_unitario` que convierte unidades a carga.
* El costo de una ruta es proporcional a la carga transportada
  (costo por unidad de carga).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional


@dataclass
class TipoAyuda:
    id: str
    nombre: str = ""
    unidad: str = "unidad"
    peso_unitario: float = 1.0      # unidades de carga por unidad de ayuda (p_k)
    indivisible: bool = True        # True -> variable entera
    importancia: float = 1.0        # beta_k: prioridad diferenciada por tipo

    def __post_init__(self):
        if not self.nombre:
            self.nombre = self.id


@dataclass
class Prioridad:
    nombre: str
    peso: float                     # w: peso de referencia en la función objetivo


@dataclass
class Centro:
    id: str
    nombre: str = ""
    activo: bool = True
    capacidad_despacho: float = 0.0                       # D_c (unidades de carga)
    inventario: Dict[str, float] = field(default_factory=dict)       # I_ck
    reserva_minima: Dict[str, float] = field(default_factory=dict)   # S_ck

    def __post_init__(self):
        if not self.nombre:
            self.nombre = self.id


@dataclass
class Zona:
    id: str
    nombre: str = ""
    poblacion: int = 0
    prioridad: str = "Media"
    demanda: Dict[str, float] = field(default_factory=dict)          # d_zk
    cobertura_minima: float = 0.0          # m_z en [0,1] (restricción adicional)
    capacidad_recepcion: Optional[float] = None   # R_z (None = sin límite)

    def __post_init__(self):
        if not self.nombre:
            self.nombre = self.id


@dataclass
class Ruta:
    centro: str
    zona: str
    disponible: bool = True
    costo_unitario: float = 0.0        # c_cz (costo por unidad de carga)
    capacidad: float = 0.0             # U_cz (unidades de carga)
    tipos_prohibidos: List[str] = field(default_factory=list)   # incompatibilidades


@dataclass
class Configuracion:
    metodo: str = "lexicografico"           # "lexicografico" | "ponderado"
    presupuesto_transporte: Optional[float] = None   # B (None = sin límite)
    epsilon_costo: float = 1e-3             # solo para el método ponderado
    solver: str = "HiGHS"                   # "HiGHS" | "CBC" (si HiGHS no está instalado se usa CBC)
    tiempo_limite: int = 60                 # segundos para el solver
    gap_relativo: float = 1e-4              # gap relativo de optimalidad aceptado (0 = exacto)
    relajar_integralidad: bool = False      # resolver la relajación lineal (análisis)


@dataclass
class Escenario:
    nombre: str = "Escenario"
    descripcion: str = ""
    tipos: List[TipoAyuda] = field(default_factory=list)
    prioridades: List[Prioridad] = field(default_factory=list)
    centros: List[Centro] = field(default_factory=list)
    zonas: List[Zona] = field(default_factory=list)
    rutas: List[Ruta] = field(default_factory=list)
    config: Configuracion = field(default_factory=Configuracion)

    # ------------------------------------------------------------------ util
    def tipo(self, tid: str) -> Optional[TipoAyuda]:
        return next((t for t in self.tipos if t.id == tid), None)

    def centro(self, cid: str) -> Optional[Centro]:
        return next((c for c in self.centros if c.id == cid), None)

    def zona(self, zid: str) -> Optional[Zona]:
        return next((z for z in self.zonas if z.id == zid), None)

    def ruta(self, cid: str, zid: str) -> Optional[Ruta]:
        return next((r for r in self.rutas if r.centro == cid and r.zona == zid), None)

    def peso_prioridad(self, nombre: str) -> float:
        p = next((p for p in self.prioridades if p.nombre == nombre), None)
        return p.peso if p else 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def prioridades_por_defecto() -> List[Prioridad]:
        return [Prioridad("Crítica", 4), Prioridad("Alta", 3),
                Prioridad("Media", 2), Prioridad("Baja", 1)]
