from __future__ import annotations

from pathlib import Path


def ocr_pdf_page(pdf_path: str, page_index: int, lang: str = "spa+eng", dpi: int = 300) -> str:
    """OCR de una página PDF. Requiere PyMuPDF, Pillow y pytesseract+tesseract instalados."""
    try:
        import fitz
        import pytesseract
        from PIL import Image, ImageFilter, ImageOps
    except Exception as e:
        raise RuntimeError(f"OCR no disponible (faltan dependencias): {e}") from e

    doc = fitz.open(pdf_path)
    try:
        pix = doc.load_page(page_index).get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img = ImageOps.grayscale(img)
        img = img.filter(ImageFilter.MedianFilter(size=3))
        img = img.point(lambda x: 255 if x > 150 else 0)
        return (pytesseract.image_to_string(img, lang=lang) or "").strip()
    finally:
        doc.close()
