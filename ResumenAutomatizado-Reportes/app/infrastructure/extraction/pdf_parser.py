from __future__ import annotations

from dataclasses import dataclass

import fitz


@dataclass
class ParsedPDF:
    """Resultado de un parseo único del PDF: páginas, metadata y totales."""

    pages: list[dict]
    metadata: dict
    num_paginas: int

    def texto_completo(self) -> str:
        return " ".join(p["text"] for p in self.pages).strip()

    def primera_pagina_con_texto(self) -> dict | None:
        return next((p for p in self.pages if p["text"].strip()), None)

    @property
    def num_palabras(self) -> int:
        return sum(p["num_words"] for p in self.pages)


def _page_dict(page_number: int, page: "fitz.Page") -> dict:
    text = page.get_text()
    return {
        "page": page_number,
        "text": text,
        "num_words": len(text.split()),
    }


def _metadata(document: "fitz.Document") -> dict:
    metadata = document.metadata or {}
    return {
        "titulo": metadata.get("title"),
        "autor": metadata.get("author"),
        "materia": metadata.get("subject"),
        "palabras_clave": metadata.get("keywords"),
        "num_paginas": document.page_count,
        "fecha_creacion": metadata.get("creationDate"),
    }


def parse_pdf(pdf_path: str, max_pages: int | None = None) -> ParsedPDF:
    """Abre el PDF una sola vez y extrae texto por página + metadata.

    Las páginas se truncan a ``max_pages`` (si se define). El texto nativo se
    obtiene con PyMuPDF; los modelados con ``metodo: nativo``.
    """
    document = fitz.open(pdf_path)
    try:
        pages = [
            _page_dict(page_number, page)
            for page_number, page in enumerate(document, start=1)
        ]
        metadata = _metadata(document)
        num_paginas = document.page_count
    finally:
        document.close()

    if max_pages and max_pages > 0 and len(pages) > max_pages:
        pages = pages[:max_pages]

    for p in pages:
        p["metodo"] = "nativo"
    return ParsedPDF(pages=pages, metadata=metadata, num_paginas=num_paginas)


def extract_text(pdf_path: str) -> str:
    """Extrae texto nativo del PDF usando PyMuPDF."""
    return parse_pdf(pdf_path).texto_completo()


def extract_text_by_page(pdf_path: str) -> list[dict]:
    """Extrae texto página por página. Cada dict: {'page', 'text', 'num_words'}."""
    return [dict(p) for p in parse_pdf(pdf_path).pages]


def extract_metadata(pdf_path: str) -> dict:
    """Extrae metadatos del PDF."""
    return dict(parse_pdf(pdf_path).metadata)