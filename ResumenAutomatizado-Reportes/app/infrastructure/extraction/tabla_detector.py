from typing import Optional

try:
    import camelot

    CAMELOT_DISPONIBLE = True
except ImportError:
    camelot = None
    CAMELOT_DISPONIBLE = False

MIN_ROWS = 2
MIN_COLS = 2


def detect_tables(pdf_path: str, pages: str = "all") -> list[dict]:
    """Detecta tablas en el PDF usando camelot-py."""
    if not CAMELOT_DISPONIBLE:
        raise RuntimeError(
            "camelot-py no está instalado. Instálalo con: pip install 'camelot-py[base]'"
        )
    tables = camelot.read_pdf(pdf_path, pages=pages, flavor="lattice")
    detected: list[dict] = []
    for table in tables:
        data = table.data
        if not data:
            continue
        rows = len(data)
        cols = len(data[0])
        if rows < MIN_ROWS or cols < MIN_COLS:
            continue
        detected.append(
            {
                "data": data,
                "page": table.page,
                "accuracy": float(table.accuracy),
            }
        )
    return detected


def detect_tables_available() -> bool:
    """Indica si camelot-py está instalado para detección de tablas."""
    return CAMELOT_DISPONIBLE