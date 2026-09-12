from datetime import date
from unittest.mock import patch

import pytest

from app.application.cargar_reporte import CargarReporte
from app.infrastructure.extraction.config import (
    ExtractionConfig,
    ExtraccionOptions,
    OCROptions,
    PreprocessOptions,
    load_extraction_config,
)
from app.infrastructure.extraction.extractor import ExtractorRegular
from app.infrastructure.extraction.pdf_parser import ParsedPDF
from app.infrastructure.extraction.pdf_parser import extract_metadata
from app.infrastructure.extraction.pdf_parser import extract_text
from app.infrastructure.extraction.pdf_parser import parse_pdf

pytestmark = pytest.mark.extraction


def _cfg(max_pages=None, **extraccion):
    return ExtractionConfig(
        ocr=OCROptions(),
        extraccion=ExtraccionOptions(max_pages=max_pages or 50, **extraccion),
    )


def _pdf_mixto(path, con_pagina_2=True):
    import fitz

    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_textbox(
        fitz.Rect(72, 72, 540, 700),
        "Texto nativo suficiente para no disparar OCR. " * 15,
        fontsize=11,
    )
    if con_pagina_2:
        doc.new_page()
    doc.save(str(path))
    doc.close()
    return path


@pytest.mark.parametrize(
    "raw,esperado",
    [
        ("D:20260215093000+00'00'", date(2026, 2, 15)),
        ("D:20260331000000Z", date(2026, 3, 31)),
        ("", None),
        ("fecha libre sin formato", None),
    ],
)
def test_parse_pdf_date(raw, esperado):
    assert CargarReporte._parse_pdf_date(raw) == esperado


def test_fecha_desde_texto_mes_anio():
    parsed = ParsedPDF(
        pages=[{"page": 1, "text": "Informe del mes de enero 2026", "num_words": 6}],
        metadata={"titulo": None},
        num_paginas=1,
    )
    assert CargarReporte._obtener_fecha(parsed) == date(2026, 1, 1)


def test_fecha_desde_texto_formato_periodo():
    parsed = ParsedPDF(
        pages=[{"page": 1, "text": "Reporte periodo 2026-03", "num_words": 4}],
        metadata={"titulo": None},
        num_paginas=1,
    )
    assert CargarReporte._obtener_fecha(parsed) == date(2026, 3, 1)


def test_fecha_prefiere_metadata_pdf():
    parsed = ParsedPDF(
        pages=[{"page": 1, "text": "Reporte enero 2026", "num_words": 4}],
        metadata={"fecha_creacion": "D:20260215093000+00'00'"},
        num_paginas=1,
    )
    assert CargarReporte._obtener_fecha(parsed) == date(2026, 2, 15)


def test_municipio_por_regex():
    parsed = ParsedPDF(
        pages=[
            {
                "page": 1,
                "text": "Reporte municipal\nMunicipio de San Pedro\nCifras oficiales",
                "num_words": 8,
            }
        ],
        metadata={"titulo": None},
        num_paginas=1,
    )
    assert CargarReporte._obtener_municipio(parsed) == "San"


def test_municipio_desde_titulo():
    parsed = ParsedPDF(
        pages=[{"page": 1, "text": "Tabla de numeros", "num_words": 3}],
        metadata={"titulo": "Reporte - Municipio Centro"},
        num_paginas=1,
    )
    assert CargarReporte._obtener_municipio(parsed) == "Centro"


def test_municipio_fallback_palabra_mayuscula():
    parsed = ParsedPDF(
        pages=[{"page": 1, "text": "Presupuesto Anual 2026", "num_words": 3}],
        metadata={"titulo": ""},
        num_paginas=1,
    )
    assert CargarReporte._obtener_municipio(parsed) == "Presupuesto"


def test_extractor_mixto_ocr_por_pagina(tmp_path):
    pdf = _pdf_mixto(tmp_path / "mixto.pdf")
    with patch(
        "app.infrastructure.extraction.extractor.ocr_page_with_confidence",
        return_value=("Texto reconocido por OCR", 0.8),
    ) as mock_ocr:
        datos, confianza = ExtractorRegular().extract_with_confidence(str(pdf))

    assert datos["metodo"] == "mixto"
    assert datos["paginas_ocr"] == 1
    assert datos["paginas_nativas"] == 1
    assert datos["paginas"][0]["metodo"] == "nativo"
    assert datos["paginas"][1]["metodo"] == "ocr"
    assert datos["paginas"][1]["confianza_ocr"] == 0.8
    assert "Texto reconocido por OCR" in datos["texto_completo"]
    assert mock_ocr.called
    assert 0.0 < confianza < 1.0


def test_extractor_nativo_sin_ocr(tmp_path):
    pdf = _pdf_mixto(tmp_path / "nativo.pdf", con_pagina_2=False)
    with patch(
        "app.infrastructure.extraction.extractor.ocr_page_with_confidence"
    ) as mock_ocr:
        datos, confianza = ExtractorRegular().extract_with_confidence(str(pdf))

    assert datos["metodo"] == "nativo"
    assert datos["paginas_ocr"] == 0
    assert confianza == pytest.approx(0.9, abs=0.05)
    mock_ocr.assert_not_called()


def test_extractor_parseo_reutilizado(tmp_path):
    pdf = _pdf_mixto(tmp_path / "reuso.pdf")
    parsed = parse_pdf(str(pdf), max_pages=50)
    with patch(
        "app.infrastructure.extraction.pdf_parser.parse_pdf",
        wraps=parse_pdf,
    ) as mock_parse:
        datos, _ = ExtractorRegular().extract_with_confidence(
            str(pdf), parsed_pdf=parsed
        )
    assert datos["num_paginas"] == 2
    mock_parse.assert_not_called()


def test_parse_pdf_max_pages(tmp_path):
    import fitz

    pdf_path = tmp_path / "multi.pdf"
    doc = fitz.open()
    for _ in range(4):
        page = doc.new_page()
        page.insert_text((72, 72), "contenido de una pagina")
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_pdf(str(pdf_path), max_pages=2)
    assert parsed.num_paginas == 4
    assert len(parsed.pages) == 2
    assert parsed.texto_completo()


def test_parse_pdf_metadata_y_extract_text(tmp_path):
    import fitz

    pdf_path = tmp_path / "meta.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Reporte de prueba con contenido")
    doc.set_metadata({"title": "Mi Reporte", "creationDate": "D:20260101000000Z"})
    doc.save(str(pdf_path))
    doc.close()

    assert extract_metadata(str(pdf_path))["titulo"] == "Mi Reporte"
    assert "Reporte de prueba" in extract_text(str(pdf_path))


def test_config_carga_yaml():
    cfg = load_extraction_config()
    assert cfg.ocr.engine == "tesseract"
    assert "spa" in cfg.ocr.languages
    assert cfg.extraccion.tabla_min_rows >= 2
    assert cfg.extraccion.max_pages >= 1


def test_config_preprocess_deep_merge(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "ocr:\n  preprocess:\n    threshold: 200\nextraccion:\n  max_pages: 7\n",
        encoding="utf-8",
    )
    cfg = load_extraction_config(str(p))
    assert cfg.ocr.preprocess.threshold == 200
    assert cfg.ocr.preprocess.grayscale is True
    assert cfg.extraccion.max_pages == 7