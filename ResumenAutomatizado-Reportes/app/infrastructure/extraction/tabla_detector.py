from __future__ import annotations

import json
import logging
from typing import Any

from app.infrastructure.extraction.config import (
    ExtractionConfig,
    load_extraction_config,
)

logger = logging.getLogger(__name__)

try:
    import camelot

    CAMELOT_DISPONIBLE = True
except ImportError:  # pragma: no cover - depende del entorno
    camelot = None
    CAMELOT_DISPONIBLE = False


def detect_tables_available() -> bool:
    """Indica si camelot-py está instalado como motor primario."""
    return CAMELOT_DISPONIBLE


def _normalize_cell(celda: Any) -> str:
    return " ".join(str(celda).split())


def _filtro_tabla(tabla: dict, min_rows: int, min_cols: int) -> bool:
    data = tabla.get("data", [])
    if len(data) < min_rows:
        return False
    return len(data[0]) >= min_cols


def _clave_dedup(tabla: dict) -> str:
    """Clave de deduplicación: página + primeras celdas normalizadas."""
    filas = [
        [_normalize_cell(c) for c in fila[:8]] for fila in tabla["data"][:8]
    ]
    return json.dumps({"page": tabla.get("page"), "data": filas}, ensure_ascii=False)


def _dedup(tablas: list[dict]) -> list[dict]:
    vistos: set[str] = set()
    resultado: list[dict] = []
    for tabla in tablas:
        clave = _clave_dedup(tabla)
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append(tabla)
    return resultado


def _camelot_extract(
    pdf_path: str, cfg: ExtractionConfig, pages: str = "all", flavor: str = "lattice"
) -> list[dict]:
    if not CAMELOT_DISPONIBLE:
        return []
    umbral = cfg.ocr.confidence_threshold
    if pages == "all" and cfg.extraccion.max_pages:
        pages = f"1-{cfg.extraccion.max_pages}"
    try:
        tablas_m = camelot.read_pdf(pdf_path, pages=pages, flavor=flavor)
    except Exception as exc:  # camelot puede fallar por ghostscript/pdf
        logger.warning("camelot (%s) falló para %s: %s", flavor, pdf_path, exc)
        return []
    detectadas: list[dict] = []
    for tm in tablas_m:
        data = getattr(tm, "data", None)
        if not data:
            continue
        detectadas.append(
            {
                "data": data,
                "page": getattr(tm, "page", None),
                "accuracy": float(getattr(tm, "accuracy", 0.0) or 0.0),
                "origen": f"camelot_{flavor}",
            }
        )
    if umbral > 0:
        detectadas = [t for t in detectadas if t["accuracy"] >= umbral]
    return detectadas


def _pdfplumber_extract(
    pdf_path: str, cfg: ExtractionConfig
) -> list[dict]:
    import pdfplumber

    detectadas: list[dict] = []
    max_pages = cfg.extraccion.max_pages
    try:
        with pdfplumber.open(pdf_path) as pdf:
            paginas = pdf.pages[:max_pages] if max_pages else pdf.pages
            for pagina in paginas:
                try:
                    extraidas = pagina.extract_tables()
                except Exception as exc:  # pragma: no cover - variante pdf
                    logger.debug("pdfplumber falló en página %s: %s", pagina.page_number, exc)
                    continue
                for extraida in extraidas:
                    data = [
                        [_normalize_cell(c) for c in fila]
                        for fila in extraida
                    ]
                    detectadas.append(
                        {
                            "data": data,
                            "page": pagina.page_number,
                            "accuracy": 1.0,
                            "origen": "pdfplumber",
                        }
                    )
    except Exception as exc:
        logger.warning("pdfplumber falló para %s: %s", pdf_path, exc)
        return []
    return detectadas


def detect_tables(
    pdf_path: str, pages: str = "all", config: ExtractionConfig | None = None
) -> list[dict]:
    """Detecta tablas con motor configurado y respaldos en cascada.

    Orden: camelot ``lattice`` → camelot ``stream`` → pdfplumber. Desdeduplica
    por (página, celdas normalizadas) para evitar doble conteo en KPIs. Los
    fallos de cada motor se registran con ``logging.warning`` en lugar de
    tragarse en silencio.
    """
    cfg = config or load_extraction_config()
    metodo = cfg.extraccion.tabla_detection_method
    min_rows = cfg.extraccion.tabla_min_rows
    min_cols = cfg.extraccion.tabla_min_cols

    tablas: list[dict] = []
    if metodo == "camelot":
        if not CAMELOT_DISPONIBLE:
            logger.warning(
                "camelot no está instalado; usando pdfplumber para %s", pdf_path
            )
        else:
            tablas = _camelot_extract(pdf_path, cfg, pages=pages, flavor="lattice")
            if not tablas:
                tablas = _camelot_extract(pdf_path, cfg, pages=pages, flavor="stream")

    if not tablas:
        tablas = _pdfplumber_extract(pdf_path, cfg)

    filtradas = [t for t in tablas if _filtro_tabla(t, min_rows, min_cols)]
    return _dedup(filtradas)