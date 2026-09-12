import fitz


def extract_text(pdf_path: str) -> str:
    """Extrae texto nativo del PDF usando PyMuPDF."""
    document = fitz.open(pdf_path)
    try:
        return "\n".join(page.get_text() for page in document)
    finally:
        document.close()


def extract_text_by_page(pdf_path: str) -> list[dict]:
    """Extrae texto página por página. Cada dict: {'page', 'text', 'num_words'}."""
    document = fitz.open(pdf_path)
    output: list[dict] = []
    try:
        for page_number, page in enumerate(document, start=1):
            text = page.get_text()
            output.append(
                {
                    "page": page_number,
                    "text": text,
                    "num_words": len(text.split()),
                }
            )
    finally:
        document.close()
    return output


def extract_metadata(pdf_path: str) -> dict:
    """Extrae metadatos del PDF."""
    document = fitz.open(pdf_path)
    try:
        metadata = document.metadata or {}
        return {
            "titulo": metadata.get("title"),
            "autor": metadata.get("author"),
            "materia": metadata.get("subject"),
            "palabras_clave": metadata.get("keywords"),
            "num_paginas": document.page_count,
            "fecha_creacion": metadata.get("creationDate"),
        }
    finally:
        document.close()
