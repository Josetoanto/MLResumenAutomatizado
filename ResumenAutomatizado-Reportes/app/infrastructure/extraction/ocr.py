import tempfile

import fitz
import pytesseract

from app.config import settings

OCR_LANG = "spa"
MAX_PAGES_OCR = 20


def extract_text_from_pdf(pdf_path: str) -> str:
    """Convierte cada página del PDF a imagen y aplica OCR con Tesseract."""
    ocr_engine = settings.OCR_ENGINE or "tesseract"
    document = fitz.open(pdf_path)
    texts: list[str] = []

    for page_number in range(min(len(document), MAX_PAGES_OCR)):
        page = document.load_page(page_number)
        pix = page.get_pixmap(dpi=300)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_name = tmp.name
        pix.save(tmp_name)
        try:
            texto = extract_text_from_image(tmp_name, ocr_engine=ocr_engine)
            texts.append(texto)
        finally:
            import os

            os.unlink(tmp_name)

    document.close()
    return "\n".join(texts)


def extract_text_from_image(image_path: str, ocr_engine: str | None = None) -> str:
    """Extrae texto de una imagen usando Tesseract."""
    engine = ocr_engine or settings.OCR_ENGINE or "tesseract"
    if engine == "tesseract":
        config = "--oem 3 --psm 6"
        try:
            return pytesseract.image_to_string(image_path, lang=OCR_LANG, config=config)
        except pytesseract.pytesseract.TesseractError:
            return pytesseract.image_to_string(image_path, lang="eng", config=config)
    raise ValueError(f"OCR_ENGINE '{engine}' no soportado")
