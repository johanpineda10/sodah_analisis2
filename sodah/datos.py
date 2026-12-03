"""
Capa de entrada / salida de datos.

Formatos soportados:
  * JSON  (un único archivo con todo el escenario)  -> formato principal
  * Excel (.xlsx con varias hojas: Tipos, Prioridades, Centros, Inventario,
           Zonas, Demanda, Rutas, Config)           -> cómodo para el usuario

La lectura convierte el archivo a objetos del dominio. Los errores de formato
(campos faltantes, números inválidos...) se acumulan y se reportan todos
juntos con un mensaje comprensible (exception ErrorDatos).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, List

from .dominio import (Centro, Configuracion, Escenario, Prioridad, Ruta,
                      TipoAyuda, Zona)


class ErrorDatos(Exception):
    def __init__(self, errores: List[str]):
        self.errores = errores
        super().__init__("\n".join(errores))


# ---------------------------------------------------------------- helpers
def _num(valor: Any, campo: str, errores: List[str], defecto=None, permitir_none=False):
    if valor is None or (isinstance(valor, str) and valor.strip() == "") or \
            (isinstance(valor, float) and math.isnan(valor)):
        if permitir_none:
            return None
        if defecto is not None:
            return defecto
        errores.append(f"Falta el valor numérico de '{campo}'.")
        return 0.0
    try:
        return float(str(valor).replace(",", ".")) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        errores.append(f"El valor '{valor}' de '{campo}' no es un número válido.")
        return defecto if defecto is not None else 0.0


def _bool(valor: Any, defecto=True) -> bool:
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return defecto
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    return str(valor).strip().lower() in ("1", "si", "sí", "true", "verdadero", "x",
                                          "activo", "disponible", "habilitada", "yes")


def _lista(valor: Any) -> List[str]:
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return []
    if isinstance(valor, list):
        return [str(v).strip() for v in valor if str(v).strip()]
    return [s.strip() for s in str(valor).replace(";", ",").split(",") if s.strip()]


# ---------------------------------------------------------------- JSON
def escenario_desde_dict(d: dict) -> Escenario:
    errores: List[str] = []
    if not isinstance(d, dict):
        raise ErrorDatos(["El archivo no contiene un objeto JSON válido."])

    tipos = []
    for i, t in enumerate(d.get("tipos", [])):
        if "id" not in t:
            errores.append(f"Tipo de ayuda #{i+1}: falta el campo 'id'.")
            continue
        tipos.append(TipoAyuda(
            id=str(t["id"]), nombre=str(t.get("nombre", "") or ""),
            unidad=str(t.get("unidad", "unidad")),
            peso_unitario=_num(t.get("peso_unitario"), f"tipos[{t['id']}].peso_unitario", errores, 1.0),
            indivisible=_bool(t.get("indivisible"), True),
            importancia=_num(t.get("importancia"), f"tipos[{t['id']}].importancia", errores, 1.0)))

    prioridades = [Prioridad(str(p["nombre"]), _num(p.get("peso"), f"prioridad {p.get('nombre')}", errores))
                   for p in d.get("prioridades", []) if "nombre" in p]
    if not prioridades:
        prioridades = Escenario.prioridades_por_defecto()

    centros = []
    for i, c in enumerate(d.get("centros", [])):
        if "id" not in c:
            errores.append(f"Centro #{i+1}: falta el campo 'id'.")
            continue
        cid = str(c["id"])
        centros.append(Centro(
            id=cid, nombre=str(c.get("nombre", "") or ""),
            activo=_bool(c.get("activo"), True),
            capacidad_despacho=_num(c.get("capacidad_despacho"), f"centros[{cid}].capacidad_despacho", errores),
            inventario={str(k): _num(v, f"centros[{cid}].inventario[{k}]", errores, 0.0)
                        for k, v in (c.get("inventario") or {}).items()},
            reserva_minima={str(k): _num(v, f"centros[{cid}].reserva_minima[{k}]", errores, 0.0)
                            for k, v in (c.get("reserva_minima") or {}).items()}))

    zonas = []
    for i, z in enumerate(d.get("zonas", [])):
        if "id" not in z:
            errores.append(f"Zona #{i+1}: falta el campo 'id'.")
            continue
        zid = str(z["id"])
        zonas.append(Zona(
            id=zid, nombre=str(z.get("nombre", "") or ""),
            poblacion=int(_num(z.get("poblacion"), f"zonas[{zid}].poblacion", errores, 0)),
            prioridad=str(z.get("prioridad", "Media")),
            demanda={str(k): _num(v, f"zonas[{zid}].demanda[{k}]", errores, 0.0)
                     for k, v in (z.get("demanda") or {}).items()},
            cobertura_minima=_num(z.get("cobertura_minima"), f"zonas[{zid}].cobertura_minima", errores, 0.0),
            capacidad_recepcion=_num(z.get("capacidad_recepcion"), f"zonas[{zid}].capacidad_recepcion",
                                     errores, permitir_none=True)))

    rutas = []
    for i, r in enumerate(d.get("rutas", [])):
        if "centro" not in r or "zona" not in r:
            errores.append(f"Ruta #{i+1}: debe indicar 'centro' y 'zona'.")
            continue
        nombre = f"rutas[{r['centro']}->{r['zona']}]"
        rutas.append(Ruta(
            centro=str(r["centro"]), zona=str(r["zona"]),
            disponible=_bool(r.get("disponible"), True),
            costo_unitario=_num(r.get("costo_unitario"), nombre + ".costo_unitario", errores, 0.0),
            capacidad=_num(r.get("capacidad"), nombre + ".capacidad", errores),
            tipos_prohibidos=_lista(r.get("tipos_prohibidos"))))

    cfg = d.get("config", {}) or {}
    config = Configuracion(
        metodo=str(cfg.get("metodo", "lexicografico")),
        presupuesto_transporte=_num(cfg.get("presupuesto_transporte"), "config.presupuesto_transporte",
                                    errores, permitir_none=True),
        epsilon_costo=_num(cfg.get("epsilon_costo"), "config.epsilon_costo", errores, 1e-3),
        solver=str(cfg.get("solver", "HiGHS")),
        tiempo_limite=int(_num(cfg.get("tiempo_limite"), "config.tiempo_limite", errores, 60)),
        gap_relativo=_num(cfg.get("gap_relativo"), "config.gap_relativo", errores, 1e-4),
        relajar_integralidad=_bool(cfg.get("relajar_integralidad"), False))

    if errores:
        raise ErrorDatos(errores)
    return Escenario(nombre=str(d.get("nombre", "Escenario")), descripcion=str(d.get("descripcion", "")),
                     tipos=tipos, prioridades=prioridades, centros=centros, zonas=zonas,
                     rutas=rutas, config=config)


def cargar_json(ruta: str | Path) -> Escenario:
    try:
        with open(ruta, encoding="utf-8") as f:
            d = json.load(f)
    except json.JSONDecodeError as e:
        raise ErrorDatos([f"El archivo JSON tiene un error de sintaxis en la línea {e.lineno}, "
                          f"columna {e.colno}: {e.msg}."])
    except OSError as e:
        raise ErrorDatos([f"No se pudo abrir el archivo: {e}"])
    return escenario_desde_dict(d)


def guardar_json(esc: Escenario, ruta: str | Path) -> None:
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(esc.to_dict(), f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- Excel
HOJAS = ["Tipos", "Prioridades", "Centros", "Inventario", "Zonas", "Demanda", "Rutas", "Config"]


def cargar_excel(ruta: str | Path) -> Escenario:
    import pandas as pd
    try:
        libro = pd.read_excel(ruta, sheet_name=None)
    except Exception as e:  # noqa: BLE001
        raise ErrorDatos([f"No se pudo leer el archivo Excel: {e}"])
    faltan = [h for h in ["Tipos", "Centros", "Zonas", "Rutas"] if h not in libro]
    if faltan:
        raise ErrorDatos([f"Al archivo Excel le faltan las hojas obligatorias: {', '.join(faltan)}. "
                          f"Hojas esperadas: {', '.join(HOJAS)}."])

    def filas(h):
        if h not in libro:
            return []
        df = libro[h].dropna(how="all")
        return df.where(df.notna(), None).to_dict("records")

    d: dict = {"nombre": Path(ruta).stem, "tipos": filas("Tipos"), "prioridades": filas("Prioridades")}
    centros = {str(c["id"]): {**c, "inventario": {}, "reserva_minima": {}} for c in filas("Centros")}
    for f in filas("Inventario"):
        c = centros.get(str(f.get("centro")))
        if c is None:
            raise ErrorDatos([f"Hoja Inventario: el centro '{f.get('centro')}' no existe en la hoja Centros."])
        c["inventario"][str(f["tipo"])] = f.get("cantidad")
        if f.get("reserva_minima") is not None:
            c["reserva_minima"][str(f["tipo"])] = f.get("reserva_minima")
    zonas = {str(z["id"]): {**z, "demanda": {}} for z in filas("Zonas")}
    for f in filas("Demanda"):
        z = zonas.get(str(f.get("zona")))
        if z is None:
            raise ErrorDatos([f"Hoja Demanda: la zona '{f.get('zona')}' no existe en la hoja Zonas."])
        z["demanda"][str(f["tipo"])] = f.get("cantidad")
    d["centros"] = list(centros.values())
    d["zonas"] = list(zonas.values())
    d["rutas"] = filas("Rutas")
    cfg = {}
    for f in filas("Config"):
        if f.get("parametro"):
            cfg[str(f["parametro"])] = f.get("valor")
    d["config"] = cfg
    return escenario_desde_dict(d)


def guardar_excel(esc: Escenario, ruta: str | Path) -> None:
    import pandas as pd
    from dataclasses import asdict
    with pd.ExcelWriter(ruta, engine="openpyxl") as w:
        pd.DataFrame([asdict(t) for t in esc.tipos]).to_excel(w, sheet_name="Tipos", index=False)
        pd.DataFrame([asdict(p) for p in esc.prioridades]).to_excel(w, sheet_name="Prioridades", index=False)
        pd.DataFrame([{"id": c.id, "nombre": c.nombre, "activo": c.activo,
                       "capacidad_despacho": c.capacidad_despacho} for c in esc.centros]
                     ).to_excel(w, sheet_name="Centros", index=False)
        pd.DataFrame([{"centro": c.id, "tipo": k, "cantidad": v,
                       "reserva_minima": c.reserva_minima.get(k, 0)}
                      for c in esc.centros for k, v in c.inventario.items()]
                     ).to_excel(w, sheet_name="Inventario", index=False)
        pd.DataFrame([{"id": z.id, "nombre": z.nombre, "poblacion": z.poblacion,
                       "prioridad": z.prioridad, "cobertura_minima": z.cobertura_minima,
                       "capacidad_recepcion": z.capacidad_recepcion} for z in esc.zonas]
                     ).to_excel(w, sheet_name="Zonas", index=False)
        pd.DataFrame([{"zona": z.id, "tipo": k, "cantidad": v}
                      for z in esc.zonas for k, v in z.demanda.items()]).to_excel(w, sheet_name="Demanda", index=False)
        pd.DataFrame([{"centro": r.centro, "zona": r.zona, "disponible": r.disponible,
                       "costo_unitario": r.costo_unitario, "capacidad": r.capacidad,
                       "tipos_prohibidos": ",".join(r.tipos_prohibidos)} for r in esc.rutas]
                     ).to_excel(w, sheet_name="Rutas", index=False)
        pd.DataFrame([{"parametro": k, "valor": v} for k, v in asdict(esc.config).items()]
                     ).to_excel(w, sheet_name="Config", index=False)


def cargar(ruta: str | Path) -> Escenario:
    ext = Path(ruta).suffix.lower()
    if ext == ".json":
        return cargar_json(ruta)
    if ext in (".xlsx", ".xls"):
        return cargar_excel(ruta)
    raise ErrorDatos([f"Formato de archivo no soportado: '{ext}'. Use .json o .xlsx."])


def guardar(esc: Escenario, ruta: str | Path) -> None:
    ext = Path(ruta).suffix.lower()
    if ext in (".xlsx", ".xls"):
        guardar_excel(esc, ruta)
    else:
        guardar_json(esc, ruta)
