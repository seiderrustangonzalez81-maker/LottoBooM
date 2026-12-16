#!/usr/bin/env python3
"""Guardias estáticas y regresiones de fecha para el scraper, sin llamadas externas."""

import ast
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

source = (ROOT / "scraper.py").read_text(encoding="utf-8")
module = ast.parse(source, filename="scraper.py")
main = next(
    (node for node in module.body
     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
     and node.name == "main"),
    None,
)
if main is None:
    raise SystemExit("ERROR: no se encontró main() en scraper.py")

assignment_index = next(
    (
        index
        for index, statement in enumerate(main.body)
        if isinstance(statement, (ast.Assign, ast.AnnAssign))
        and any(
            isinstance(target, ast.Name) and target.id == "dia_operativo"
            for target in (
                statement.targets if isinstance(statement, ast.Assign)
                else [statement.target]
            )
        )
    ),
    None,
)

read_indices = [
    index
    for index, statement in enumerate(main.body)
    if any(
        isinstance(node, ast.Name)
        and node.id == "dia_operativo"
        and isinstance(node.ctx, ast.Load)
        for node in ast.walk(statement)
    )
]

if assignment_index is None:
    raise SystemExit("ERROR: dia_operativo no se inicializa directamente en main()")
if not read_indices:
    raise SystemExit("ERROR: no se encontró ninguna lectura de dia_operativo en main()")
if assignment_index >= min(read_indices):
    raise SystemExit(
        "ERROR: dia_operativo se lee antes de inicializarse en main()"
    )

print("OK: dia_operativo se inicializa antes de su primera lectura en main().")

# Pruebas puras del calendario USA: no abren navegador ni realizan HTTP.
def _stub_module(name, **attributes):
    if name not in sys.modules:
        module_stub = types.ModuleType(name)
        for key, value in attributes.items():
            setattr(module_stub, key, value)
        sys.modules[name] = module_stub


_stub_module("requests")
_stub_module("bs4", BeautifulSoup=object)
if "playwright" not in sys.modules:
    playwright_stub = types.ModuleType("playwright")
    playwright_stub.__path__ = []
    sys.modules["playwright"] = playwright_stub
_stub_module("playwright.sync_api", sync_playwright=lambda: None)

from scraper import calcular_fechas_esperadas_usa  # noqa: E402


def _verificar_fecha(nombre, instante_utc, esperado):
    obtenido = calcular_fechas_esperadas_usa(nombre, instante_utc)
    if obtenido != esperado:
        raise SystemExit(
            f"ERROR: {nombre} en {instante_utc.isoformat()}: "
            f"se obtuvo {obtenido!r}; se esperaba {esperado!r}"
        )


UTC = timezone.utc
CASOS_FECHA_USA = (
    # Antes del sorteo de Florida: no comparar la tarjeta de ayer con una fecha futura.
    ("Florida 1:35 PM", datetime(2026, 11, 30, 11, 54, tzinfo=UTC), (None, None)),
    ("Florida 1:35 PM", datetime(2026, 11, 30, 18, 40, tzinfo=UTC), ("2026-11-30", "2026-11-30")),
    # Georgia cruza medianoche UTC, pero el sorteo sigue siendo del día operativo anterior.
    ("Georgia 11:34 PM", datetime(2026, 12, 1, 4, 30, tzinfo=UTC), (None, None)),
    ("Georgia 11:34 PM", datetime(2026, 12, 1, 4, 40, tzinfo=UTC), ("2026-11-30", "2026-11-30")),
    # Eastern: invierno, verano y transición de primavera con reglas IANA.
    ("Florida 1:35 PM", datetime(2026, 1, 15, 18, 40, tzinfo=UTC), ("2026-01-15", "2026-01-15")),
    ("Florida 1:35 PM", datetime(2026, 7, 15, 17, 40, tzinfo=UTC), ("2026-07-15", "2026-07-15")),
    ("Florida 1:35 PM", datetime(2026, 3, 8, 17, 40, tzinfo=UTC), ("2026-03-08", "2026-03-08")),
    # Tennessee conserva la zona Central que hoy declara la configuración del scraper.
    ("Tennessee 10:20 AM", datetime(2026, 11, 30, 16, 25, tzinfo=UTC), ("2026-11-30", "2026-11-30")),
)

for _caso in CASOS_FECHA_USA:
    _verificar_fecha(*_caso)

_verificar_fecha(
    "Texas",
    datetime(2026, 11, 30, 18, 0, tzinfo=UTC),
    (None, None),
)

print(f"OK: {len(CASOS_FECHA_USA) + 1} regresiones de fecha USA (sin HTTP/browser).")
