import time

from app.domain.ports import IExtractor
from app.infrastructure.extraction import pdf_parser, tabla_detector
from app.infrastructure.extraction.ocr import extract_text_from_pdf

MIN_WORDS_NATIVO = 20


class ExtractorRegular(IExtractor):
    """Extractor que prioriza texto nativo del PDF y usa OCR como respaldo."""

    def _parse_nativo(self, pdf_path: str) -> dict:
        pages = pdf_parser.extract_text_by_page(pdf_path)
        text = " ".join(p["text"] for p in pages)
        metadata = pdf_parser.extract_metadata(pdf_path)
        total_words = sum(p["num_words"] for p in pages)

        datos: dict = {
            "metadata": metadata,
            "num_paginas": metadata.get("num_paginas"),
            "texto_completo": text.strip(),
            "paginas": pages,
            "metodo": "nativo",
        }

        tablas = []
        if tabla_detector.detect_tables_available():
            try:
                tablas = tabla_detector.detect_tables(pdf_path)
            except Exception:
                tablas = []
        if tablas:
            datos["tablas"] = tablas
            datos["num_tablas"] = len(tablas)

        if total_words < MIN_WORDS_NATIVO:
            try:
                ocr_text = extract_text_from_pdf(pdf_path)
                if ocr_text.strip():
                    datos["metodo"] = "ocr"
                    datos["texto_completo"] = ocr_text.strip()
            except Exception:
                datos["ocr_error"] = True

        return datos

    def extract(self, pdf_path: str) -> dict:
        return self._parse_nativo(pdf_path)

    def extract_with_confidence(self, pdf_path: str) -> tuple[dict, float]:
        start = time.time()
        datos = self._parse_nativo(pdf_path)
        elapsed = time.time() - start

        confianza = 0.9
        if datos.get("metodo") == "ocr":
            num_paginas = datos.get("num_paginas") or 1
            words = len(datos.get("texto_completo", "").split())
            words_per_page = words / max(num_paginas, 1)
            confianza = min(0.9, 0.3 + min(words_per_page / 300.0, 0.6))
        elif datos.get("ocr_error"):
            confianza = 0.35

        datos["tiempo_procesamiento"] = elapsed
        return datos, confianza