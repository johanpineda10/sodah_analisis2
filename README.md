# SODAH — Sistema de Optimización para la Distribución de Ayudas Humanitarias

Proyecto final de Análisis y Diseño de Algoritmos II.

Aplicación de escritorio que recibe un escenario de emergencia (centros, tipos de ayuda, zonas,
prioridades y rutas), construye automáticamente un modelo de programación lineal entera mixta,
lo resuelve con HiGHS o CBC (vía PuLP) y presenta la distribución propuesta.

## Instalación

Requiere Python 3.10 o superior.

```bash
pip install -r requirements.txt
```

## Uso

```bash
python app.py                                   # interfaz gráfica
python app.py escenarios/02_conceptual.json     # abre un escenario directamente
python resolver_cli.py escenarios/03_mediana.json --excel resultados.xlsx   # consola
python -m pytest -q tests                       # 18 pruebas automáticas
python experimentos/correr_experimentos.py      # experimentos del informe
python herramientas/crear_escenarios.py         # regenera los escenarios de prueba
```

En la interfaz: **Archivo → Abrir** (JSON o Excel) → editar en las pestañas 1 a 7 →
**Validar datos** → **▶ Optimizar (F5)** → pestaña **Resultados** (exportable a Excel).
La pestaña **Branch and Bound** ejecuta el análisis didáctico sobre el escenario cargado
(usar `escenarios/06_reducida_bb.json` con escala 36).

## Estructura

```
app.py                  interfaz gráfica (punto de entrada)
resolver_cli.py         ejecución por consola
sodah/
  dominio.py            entidades del problema (lógica de negocio)
  datos.py              carga / guardado JSON y Excel
  validacion.py         validación de datos
  modelo.py             construcción del modelo (variables, F.O., restricciones)
  solver.py             ejecución del solver (fase 1 cobertura, fase 2 costo)
  resultados.py         interpretación de la solución
  verificacion.py       verificación independiente de restricciones
  bb.py                 Branch and Bound didáctico
  generador.py          instancias aleatorias
  gui/                  interfaz PySide6
escenarios/             instancias de prueba (pequeña, conceptual, mediana, grande, muy grande, reducida)
experimentos/           script de experimentos y resultados (CSV, PNG)
tests/                  pruebas automáticas
```

## Modelo (resumen)

- Variables: `x[c,z,k]` unidades de la ayuda k del centro c a la zona z (entera si es indivisible),
  `u[z,k]` demanda no atendida.
- Fase 1: minimizar Σ ã[z,k]·u[z,k], con ã = w_prioridad·β_tipo / (N·Demanda_total_tipo)
  (equivale a maximizar el Índice de Cobertura Ponderada, ICP).
- Fase 2: minimizar el costo de transporte manteniendo la cobertura de la fase 1.
- Restricciones: inventario (con reserva mínima), capacidad de despacho, capacidad de ruta,
  rutas bloqueadas, balance de demanda, cobertura mínima, presupuesto, capacidad de recepción,
  incompatibilidad ayuda–ruta.

Ver `informe/Informe_Proyecto_Final_ADA2.pdf` para la formulación completa.
