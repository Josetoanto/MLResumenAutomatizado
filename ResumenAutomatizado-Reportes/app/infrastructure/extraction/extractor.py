import logging
import time

import fitz

from app.domain.ports import IExtractor
from app.infrastructure.extraction import pdf_parser, tabla_detector
from app.infrastructure.extraction.config import (
    ExtractionConfig,
    load_extraction_config,
)
from app.infrastructure.extraction.ocr import ocr_page_with_confidence
from app.infrastructure.extraction.pdf_parser import ParsedPDF

logger = logging.getLogger(__name__)

MIN_WORDS_NATIVO_PAGINA = 30


class ExtractorRegular(IExtractor):
    """Extractor que prioriza texto nativo del PDF y usa OCR por página como respaldo.

    Combina un parseo único del documento (texto nativo por página + metadata)
    con OCR solo en las páginas cuyo texto nativo es pobre, lo que reduce
    tiempo de cómputo frente a OCR de todo el documento.
    """

    def __init__(self, config: ExtractionConfig | None = None):
        self._config = config or load_extraction_config()

    def extract(self, pdf_path: str, parsed_pdf: ParsedPDF | None = None) -> dict:
        return self._parse_nativo(pdf_path, parsed_pdf)

    def extract_with_confidence(
        self, pdf_path: str, parsed_pdf: ParsedPDF | None = None
    ) -> tuple[dict, float]:
        start = time.time()
        datos = self._parse_nativo(pdf_path, parsed_pdf)
        datos["tiempo_procesamiento"] = time.time() - start
        confianza = self._calcular_confianza(datos)
        return datos, confianza

    def _parse_nativo(
        self, pdf_path: str, parsed_pdf: ParsedPDF | None = None
    ) -> dict:
        cfg = self._config
        if parsed_pdf is None:
            parsed_pdf = pdf_parser.parse_pdf(
                pdf_path, max_pages=cfg.extraccion.max_pages
            )

        pages = [dict(p) for p in parsed_pdf.pages]
        metadata = dict(parsed_pdf.metadata)
        ocr_error = not bool(pages)

        paginas_ocr = self._aplicar_ocr_faltante(pdf_path, pages)

        metodo = self._determinar_metodo(pages)
        texto = " ".join(p["text"] for p in pages).strip()

        datos: dict = {
            "metadata": metadata,
            "num_paginas": len(pages),
            "num_paginas_documento": parsed_pdf.num_paginas,
            "texto_completo": texto,
            "paginas": pages,
            "metodo": metodo,
            "paginas_ocr": paginas_ocr,
            "paginas_nativas": len(pages) - paginas_ocr,
        }
        if ocr_error:
            datos["ocr_error"] = True

        tablas = self._detectar_tablas(pdf_path, cfg)
        if tablas:
            datos["tablas"] = tablas
            datos["num_tablas"] = len(tablas)

        return datos

    def _aplicar_ocr_faltante(
        self, pdf_path: str, pages: list[dict]
    ) -> int:
        """Aplica OCR a las páginas con texto nativo pobre. Devuelve contador."""
        if not pages:
            return 0
        document: "fitz.Document | None" = None
        paginas_ocr = 0
        pagina_actual = 0
        try:
            for i, p in enumerate(pages):
                pagina_actual = i
                if p.get("num_words", 0) >= MIN_WORDS_NATIVO_PAGINA:
                    continue
                if document is None:
                    document = fitz.open(pdf_path)
                texto, confianza = ocr_page_with_confidence(
                    document.load_page(i), self._config
                )
                p["text"] = texto
                p["num_words"] = len(texto.split())
                p["metodo"] = "ocr"
                p["confianza_ocr"] = confianza
                paginas_ocr += 1
        except Exception as exc:
            logger.warning(
                "OCR falló para %s (página %d): %s",
                pdf_path,
                pagina_actual + 1,
                exc,
            )
            return paginas_ocr or 0
        finally:
            if document is not None:
                document.close()
        return paginas_ocr

    @staticmethod
    def _determinar_metodo(pages: list[dict]) -> str:
        if not pages:
            return "nativo"
        nativas = sum(1 for p in pages if p.get("metodo") == "nativo")
        if nativas == len(pages):
            return "nativo"
        if nativas == 0:
            return "ocr"
        return "mixto"

    def _detectar_tablas(self, pdf_path: str, cfg: ExtractionConfig) -> list[dict]:
        try:
            return tabla_detector.detect_tables(pdf_path, config=cfg)
        except Exception as exc:
            logger.warning(
                "Detección de tablas falló para %s: %s", pdf_path, exc
            )
            return []

    def _calcular_confianza(self, datos: dict) -> float:
        if datos.get("ocr_error"):
            return 0.35
        pages = datos.get("paginas", [])
        n = len(pages) or 1
        cobertura = sum(1 for p in pages if (p.get("num_words") or 0) > 0) / n

        metodo = datos.get("metodo")
        if metodo in ("ocr", "mixto"):
            confs = [
                p.get("confianza_ocr", 0.0)
                for p in pages
                if p.get("metodo") == "ocr"
            ]
            conf_ocr = (sum(confs) / len(confs)) if confs else 0.4
            confianza = 0.15 + 0.35 * cobertura + 0.35 * conf_ocr
            if metodo == "mixto":
                confianza += 0.1
        else:
            confianza = 0.9 * (0.5 + 0.5 * cobertura)
        return round(min(float(confianza), 0.95), 3)