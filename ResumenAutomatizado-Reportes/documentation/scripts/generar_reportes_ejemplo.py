"""Genera los PDFs de ejemplo de ``documentation/reportes_ejemplo``.

Uso::

    .venv/bin/python documentation/scripts/generar_reportes_ejemplo.py

Los PDFs se crean de forma determinista (misma data cada ejecucion) y con un
trazado de tabla (*lattice*) cuyos textos van alineados dentro de cada celda,
de modo que pdfplumber los asocia correctamente a columnas y filas.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import fitz  # PyMuPDF

_RAIZ = Path(__file__).resolve().parent.parent.parent
SALIDA = _RAIZ / "documentation" / "reportes_ejemplo"

ANCHO, ALTO = 612, 792  # carta
MARGEN = 72

_TITULOS = {
    "enero": "Reporte de Ingresos Municipales - Enero 2026 - Municipio Centro",
    "febrero": "Reporte de Ingresos Municipales - Febrero 2026 - Municipio Centro",
    "marzo": "Reporte de Ingresos Municipales - Marzo 2026 - Municipio Centro",
}

_DATOS = {
    "enero": [
        ["Educacion", "1,250,000", "1,180,000", "94%"],
        ["Salud", "980,000", "940,000", "96%"],
        ["Infraestructura", "740,000", "685,000", "93%"],
        ["Seguridad", "520,000", "515,000", "99%"],
        ["Servicios Publicos", "860,000", "820,000", "95%"],
    ],
    "febrero": [
        ["Educacion", "1,250,000", "1,210,000", "97%"],
        ["Salud", "980,000", "922,000", "94%"],
        ["Infraestructura", "790,000", "730,000", "92%"],
        ["Seguridad", "540,000", "520,000", "96%"],
        ["Servicios Publicos", "920,000", "888,000", "97%"],
    ],
    "marzo": [
        ["Educacion", "1,320,000", "1,290,000", "98%"],
        ["Salud", "1,010,000", "965,000", "96%"],
        ["Infraestructura", "830,000", "742,000", "89%"],
        ["Seguridad", "560,000", "558,000", "100%"],
        ["Servicios Publicos", "910,000", "874,000", "96%"],
    ],
}

_FILA_DEFAULT = [
    ["Educacion", "910,000", "880,000", "97%"],
    ["Salud", "760,000", "720,000", "95%"],
    ["Infraestructura", "640,000", "600,000", "94%"],
    ["Seguridad", "480,000", "470,000", "98%"],
    ["Servicios Publicos", "700,000", "660,000", "94%"],
]


def _fecha_pdf(mes: str) -> str:
    """Devuelve la fecha de creacion en formato PDF ``D:YYYYMMDDHHmmSS+00'00'``."""
    anio = 2026
    numero = {"enero": 1, "febrero": 2, "marzo": 3}.get(mes, 1)
    momento = datetime.datetime(anio, numero, 15, 9, 30, 0, tzinfo=datetime.timezone.utc)
    return "D:" + momento.strftime("%Y%m%d%H%M%S") + "+00'00'"


def _celdas(x0, y0, x1, y1, filas, cols) -> list[tuple[float, float, float, float, int, int]]:
    """Devuelve ``(x0, y0, x1, y1, fila, col)`` para cada celda de la matriz."""
    celdas: list[tuple[float, float, float, float, int, int]] = []
    dx = (x1 - x0) / cols
    dy = (y1 - y0) / filas
    for f in range(filas):
        for c in range(cols):
            celdas.append((x0 + c * dx, y0 + f * dy, x0 + (c + 1) * dx, y0 + (f + 1) * dy, f, c))
    return celdas


def _dibujar_tabla(pagina: "fitz.Page", filas: list[list[str]]) -> float:
    """Dibuja una tabla lattice con el texto alineado dentro de cada celda.

    Devuelve la coordenada ``y`` en la que termina la tabla.
    """
    eneabezado = ["Concepto", "Presupuesto", "Ejecutado", "Pct"]
    n_filas = len(filas) + 1
    n_cols = len(eneabezado)

    x0, y0 = MARGEN, 250
    dy = 34
    x1, y1 = ANCHO - MARGEN, y0 + n_filas * dy

    dx = (x1 - x0) / n_cols

    for c in range(n_cols + 1):
        x = x0 + c * dx
        pagina.draw_line(fitz.Point(x, y0), fitz.Point(x, y1), color=(0, 0, 0), width=0.8)
    for f in range(n_filas + 1):
        y = y0 + f * dy
        pagina.draw_line(fitz.Point(x0, y), fitz.Point(x1, y), color=(0, 0, 0), width=0.8)

    for (cx0, cy0, cx1, cy1, f, c) in _celdas(x0, y0, x1, y1, n_filas, n_cols):
        texto = eneabezado[c] if f == 0 else filas[f - 1][c]
        rect = fitz.Rect(cx0 + 4, cy0 + 6, cx1 - 4, cy1 - 6)
        pagina.insert_text(
            (rect.x0, rect.y1 - 6),
            texto,
            fontsize=10,
            fontname="helv",
            color=(0, 0, 0),
        )
    return y1


def _crear(mes: str) -> None:
    doc = fitz.open()
    pagina = doc.new_page(width=ANCHO, height=ALTO)
    datos = _DATOS.get(mes, _FILA_DEFAULT)

    pagina.insert_text((MARGEN, 100), _TITULOS[mes], fontsize=16, fontname="hebo")
    pagina.insert_text(
        (MARGEN, 125),
        f"Periodo {mes.capitalize()} 2026 | Unidad: pesos mexicanos (MXN)",
        fontsize=11,
        fontname="helv",
    )

    fin = _dibujar_tabla(pagina, datos)

    pagina.insert_text(
        (MARGEN, fin + 40),
        "Fuente: Direccion de Finanzas del Municipio Centro. Cifras en pesos.",
        fontsize=9,
        fontname="helv",
    )

    doc.set_metadata(
        {
            "title": _TITULOS[mes],
            "author": "ResumenAutomatizado-Reportes",
            "subject": f"Reporte mensual {mes.capitalize()} 2026",
            "creationDate": _fecha_pdf(mes),
            "modDate": _fecha_pdf(mes),
        }
    )

    SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = SALIDA / f"reporte_{mes}_2026.pdf"
    doc.save(ruta)
    doc.close()
    print("Generado:", ruta)


def main() -> None:
    for mes in ("enero", "febrero", "marzo"):
        _crear(mes)


if __name__ == "__main__":
    main()