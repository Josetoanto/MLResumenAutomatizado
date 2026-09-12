from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app.domain.entities import Plantilla
from app.infrastructure.extraction.ocr import extract_text_from_image
from app.infrastructure.extraction.pdf_parser import extract_text
from app.infrastructure.extraction.plantilla_matcher import PlantillaMatcher
from app.infrastructure.extraction.tabla_detector import detect_tables

pytestmark = pytest.mark.extraction


def test_extract_text_from_native_pdf(tmp_pdf):
    texto = extract_text(str(tmp_pdf))
    assert texto
    assert "Reporte" in texto


def test_extract_text_returns_string(tmp_pdf):
    texto = extract_text(str(tmp_pdf))
    assert isinstance(texto, str)


def test_detect_tables_returns_list(tmp_pdf):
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
        tablas = detect_tables(str(tmp_pdf))

    assert isinstance(tablas, list)
    assert len(tablas) == 1
    assert tablas[0]["data"][1][0] == "2025-02-01"


def test_ocr_wrapper_handles_image(tmp_path):
    img_path = tmp_path / "pagina_scaneada.png"
    Image.new("RGB", (120, 120), color="white").save(img_path)

    with patch(
        "app.infrastructure.extraction.ocr.pytesseract.image_to_string",
        return_value="Texto extraido por OCR",
    ) as mock_ocr:
        resultado = extract_text_from_image(str(img_path))

    assert resultado == "Texto extraido por OCR"
    mock_ocr.assert_called_once()


def test_plantilla_matcher_finds_match(sample_extracted_data):
    plantilla = Plantilla(
        nombre="plantilla_ingresos",
        columnas_esperadas=sample_extracted_data["tables"][0]["headers"],
        patrones_regex={},
    )
    columnas_detectadas = ["fecha", "municipio", "ingresos", "egresos"]

    matcher = PlantillaMatcher()
    resultado = matcher.match(columnas_detectadas, [plantilla])

    assert resultado is not None
    assert resultado.nombre == "plantilla_ingresos"