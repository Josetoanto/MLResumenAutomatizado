from unittest.mock import MagicMock, patch

import pytest

from app.infrastructure.extraction import tabla_detector as td
from app.infrastructure.extraction.config import (
    ExtractionConfig,
    ExtraccionOptions,
    OCROptions,
)

pytestmark = pytest.mark.extraction


def _cfg(**extraccion):
    return ExtractionConfig(
        ocr=OCROptions(confidence_threshold=0.0),
        extraccion=ExtraccionOptions(**extraccion),
    )


def test_detect_tables_camelot_lattice(tmp_pdf):
    tabla_fake = MagicMock()
    tabla_fake.data = [["fecha", "municipio"], ["2025-02-01", "Centro"]]
    tabla_fake.page = 1
    tabla_fake.accuracy = 95.0

    with patch(
        "app.infrastructure.extraction.tabla_detector.CAMELOT_DISPONIBLE", True
    ), patch(
        "app.infrastructure.extraction.tabla_detector.camelot"
    ) as mock_camelot:
        mock_camelot.read_pdf.return_value = [tabla_fake]
        tablas = td.detect_tables(str(tmp_pdf), config=_cfg())

    assert len(tablas) == 1
    assert tablas[0]["data"][1][0] == "2025-02-01"
    assert tablas[0]["origen"].startswith("camelot")


def test_detect_tables_camelot_stream_respaldo(tmp_pdf):
    tabla_lattice = MagicMock()
    tabla_lattice.data = [["fecha", "municipio"], ["2025-02-01", "Centro"]]
    tabla_lattice.page = 1
    tabla_lattice.accuracy = 90.0
    tabla_stream = MagicMock()
    tabla_stream.data = [["partida", "monto"], ["Servicios", 500]]
    tabla_stream.page = 1
    tabla_stream.accuracy = 88.0

    with patch(
        "app.infrastructure.extraction.tabla_detector.CAMELOT_DISPONIBLE", True
    ), patch(
        "app.infrastructure.extraction.tabla_detector.camelot"
    ) as mock_camelot:
        mock_camelot.read_pdf.side_effect = [[], [tabla_stream]]
        tablas = td.detect_tables(str(tmp_pdf), config=_cfg())

    assert len(tablas) == 1
    assert tablas[0]["data"][0][0] == "partida"
    assert mock_camelot.read_pdf.call_count == 2


def test_detect_tables_fallback_pdfplumber(tmp_pdf, monkeypatch):
    class FakePage:
        page_number = 1

        def extract_tables(self):
            return [[["fecha", "monto"], ["2025-01-01", "100"]]]

    class FakeCtx:
        pages = [FakePage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(td, "CAMELOT_DISPONIBLE", False)
    monkeypatch.setattr("pdfplumber.open", lambda *a, **k: FakeCtx())

    tablas = td.detect_tables(str(tmp_pdf), config=_cfg())

    assert len(tablas) == 1
    assert tablas[0]["origen"] == "pdfplumber"
    assert tablas[0]["data"][0][0] == "fecha"


def test_detect_tables_filtra_min_rows(tmp_pdf, monkeypatch):
    class FakePage:
        page_number = 1

        def extract_tables(self):
            return [[["una", "sola"], ["fila", "corta"]]]

    class FakeCtx:
        pages = [FakePage()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(td, "CAMELOT_DISPONIBLE", False)
    monkeypatch.setattr("pdfplumber.open", lambda *a, **k: FakeCtx())

    tablas = td.detect_tables(str(tmp_pdf), config=_cfg(tabla_min_rows=5))
    assert tablas == []


def test_dedup_elimina_duplicados():
    tabla = {
        "data": [["a", "b"], ["1", "2"]],
        "page": 1,
        "accuracy": 1.0,
        "origen": "pdfplumber",
    }
    duplicado = {
        "data": [["a", "b"], ["1", "2"]],
        "page": 1,
        "accuracy": 1.0,
        "origen": "camelot_lattice",
    }
    otro = {
        "data": [["c", "d"], ["3", "4"]],
        "page": 1,
        "accuracy": 1.0,
        "origen": "pdfplumber",
    }
    resultado = td._dedup([tabla, duplicado, otro])
    assert len(resultado) == 2