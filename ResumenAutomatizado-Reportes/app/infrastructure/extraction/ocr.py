from __future__ import annotations

import logging

import fitz
import pytesseract
from PIL import Image, ImageFilter

from app.infrastructure.extraction.config import (
    ExtractionConfig,
    load_extraction_config,
)

logger = logging.getLogger(__name__)

OCR_TESSERACT_CONFIG = "--oem 3 --psm 6"
DPI_OCR = 200

try:
    from pytesseract import Output as _TesseractOutput
except ImportError:  # pragma: no cover
    _TesseractOutput = None


def _render_page(page: "fitz.Page", dpi: int = DPI_OCR) -> Image.Image:
    """Renderiza una página a PIL Image en memoria (sin archivos temporales)."""
    matrix = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=matrix)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _preprocess(image: Image.Image, cfg: ExtractionConfig) -> Image.Image:
    """Aplica el preprocesado configurado: grayscale, umbral y denoise."""
    pre = cfg.ocr.preprocess
    if pre.grayscale:
        image = image.convert("L")
        if pre.threshold:
            image = image.point(lambda p: 255 if p > pre.threshold else 0)
    if pre.denoise:
        image = image.filter(ImageFilter.MedianFilter(3))
    return image


def _language(cfg: ExtractionConfig) -> str:
    return cfg.ocr.lang_string


def ocr_page(page: "fitz.Page", config: ExtractionConfig | None = None) -> str:
    """OCR de una sola página renderizada con el preprocesado configurado."""
    cfg = config or load_extraction_config()
    img = _preprocess(_render_page(page), cfg)
    lang = _language(cfg)
    try:
        return pytesseract.image_to_string(img, lang=lang, config=OCR_TESSERACT_CONFIG)
    except pytesseract.TesseractError:
        logger.warning("OCR falló con lang=%s, reintentando eng", lang)
        return pytesseract.image_to_string(
            img, lang="eng", config=OCR_TESSERACT_CONFIG
        )


def ocr_page_with_confidence(
    page: "fitz.Page", config: ExtractionConfig | None = None
) -> tuple[str, float]:
    """OCR de una página devolviendo (texto, confianza media 0-1 por palabra)."""
    cfg = config or load_extraction_config()
    img = _preprocess(_render_page(page), cfg)
    lang = _language(cfg)
    try:
        texto = pytesseract.image_to_string(
            img, lang=lang, config=OCR_TESSERACT_CONFIG
        )
        confianza = _confidence(img, lang)
    except pytesseract.TesseractError:
        logger.warning("OCR falló con lang=%s, reintentando eng", lang)
        texto = pytesseract.image_to_string(
            img, lang="eng", config=OCR_TESSERACT_CONFIG
        )
        confianza = _confidence(img, "eng")
    return texto, confianza


def _confidence(image: Image.Image, lang: str) -> float:
    if _TesseractOutput is None:
        return 0.0
    try:
        data = pytesseract.image_to_data(
            image,
            lang=lang,
            config=OCR_TESSERACT_CONFIG,
            output_type=_TesseractOutput.DICT,
        )
    except pytesseract.TesseractError:
        return 0.0
    confs = [
        float(c)
        for c, txt in zip(data.get("conf", []), data.get("text", []))
        if str(txt).strip() and isinstance(c, (int, float)) and float(c) > 0
    ]
    if not confs:
        return 0.0
    return min(float(sum(confs)) / len(confs) / 100.0, 1.0)


def extract_text_from_pdf(
    pdf_path: str, config: ExtractionConfig | None = None
) -> str:
    """Convierte cada página del PDF a imagen y aplica OCR con Tesseract."""
    cfg = config or load_extraction_config()
    document = fitz.open(pdf_path)
    textos: list[str] = []
    try:
        max_pages = cfg.extraccion.max_pages
        for page_number in range(min(len(document), max_pages)):
            page = document.load_page(page_number)
            textos.append(ocr_page(page, cfg))
    finally:
        document.close()
    return "\n".join(textos)


def extract_text_from_image(
    image_path: str, ocr_engine: str | None = None
) -> str:
    """Extrae texto de una imagen usando Tesseract.

    ``ocr_engine`` se conserva por compatibilidad; solo soporta Tesseract.
    """
    cfg = load_extraction_config()
    engine = ocr_engine or cfg.ocr.engine or "tesseract"
    if engine != "tesseract":
        raise ValueError(f"OCR_ENGINE '{engine}' no soportado")

    image = Image.open(image_path)
    image = _preprocess(image, cfg)
    lang = _language(cfg)
    try:
        return pytesseract.image_to_string(
            image, lang=lang, config=OCR_TESSERACT_CONFIG
        )
    except pytesseract.TesseractError:
        return pytesseract.image_to_string(
            image, lang="eng", config=OCR_TESSERACT_CONFIG
        )