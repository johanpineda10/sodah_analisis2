"""Resuelve un escenario desde la consola:  python resolver_cli.py escenarios/02_conceptual.json"""
import argparse
import sys

from sodah.datos import ErrorDatos, cargar
from sodah.resultados import interpretar
from sodah.solver import resolver


def main():
    ap = argparse.ArgumentParser(description="Optimización de distribución de ayudas humanitarias")
    ap.add_argument("archivo", help="Escenario .json o .xlsx")
    ap.add_argument("--relajar", action="store_true", help="Resolver la relajación lineal")
    ap.add_argument("--metodo", choices=["lexicografico", "ponderado"])
    ap.add_argument("--excel", help="Exportar resultados a este archivo .xlsx")
    a = ap.parse_args()
    try:
        esc = cargar(a.archivo)
    except ErrorDatos as e:
        print("Errores en el archivo:\n" + "\n".join(" - " + x for x in e.errores))
        sys.exit(1)
    if a.relajar:
        esc.config.relajar_integralidad = True
    if a.metodo:
        esc.config.metodo = a.metodo
    sol = resolver(esc)
    print(sol.validacion.texto())
    res = interpretar(esc, sol)
    for k, v in res.resumen.items():
        print(f"{k:55s} {v}")
    for m in sol.mensajes + sol.diagnostico:
        print(m)
    if sol.tiene_solucion:
        import pandas as pd
        pd.set_option("display.width", 200, "display.max_columns", 20)
        print("\nCobertura por zona\n", res.por_zona.to_string(index=False))
        print("\nCobertura por tipo\n", res.por_tipo.to_string(index=False))
    if a.excel and sol.tiene_solucion:
        res.exportar_excel(a.excel)
        print("Resultados exportados a", a.excel)


if __name__ == "__main__":
    main()
