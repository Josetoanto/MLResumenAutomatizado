from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import fitz  # PyMuPDF


@dataclass
class PageText:
    page: int
    text: str
    source: str  # native|ocr|table
    section: str = ""


@dataclass
class DocUnit:
    doc_id: str
    path: str
    doc_type: str
    title: str
    author: str
    created: str
    pages: list[PageText] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    hash: str = ""
    metadata: dict = field(default_factory=dict)


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def load_document(path: str, ocr_fn: Optional[Callable[[str, int], str]] = None, min_native_words: int = 30) -> DocUnit:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    ext = p.suffix.lower()
    if ext == ".pdf":
        return _load_pdf(p, ocr_fn=ocr_fn, min_native_words=min_native_words)
    if ext == ".docx":
        return _load_docx(p)
    if ext in {".xlsx", ".xls"}:
        return _load_excel(p)
    if ext in {".txt", ".md"}:
        return _load_text(p)
    raise ValueError(f"Formato no soportado: {ext}")


def _load_pdf(p: Path, ocr_fn=None, min_native_words: int = 30) -> DocUnit:
    doc = fitz.open(p)
    try:
        meta = doc.metadata or {}
        pages: list[PageText] = []
        tables: list[dict] = []
        try:
            import pdfplumber
            with pdfplumber.open(p) as pdf:
                for i, page in enumerate(pdf.pages):
                    for t in (page.extract_tables() or []):
                        if t:
                            tables.append({"page": i + 1, "rows": t})
        except Exception:
            tables = []
        for i in range(len(doc)):
            native = (doc.load_page(i).get_text("text") or "").strip()
            source = "native"
            text = native
            if len(native.split()) < min_native_words and ocr_fn is not None:
                try:
                    ocr_text = (ocr_fn(str(p), i) or "").strip()
                except Exception:
                    ocr_text = ""
                if len(ocr_text.split()) > len(native.split()):
                    text = ocr_text
                    source = "ocr"
            pages.append(PageText(page=i + 1, text=text, source=source))
        title = (meta.get("title") or "").strip() or _infer_title(pages) or p.stem
        author = (meta.get("author") or "").strip()
        created = str(meta.get("creationDate") or meta.get("modDate") or "")
        return DocUnit(
            doc_id=p.stem, path=str(p), doc_type="pdf", title=title, author=author,
            created=created, pages=pages, tables=tables, hash=file_hash(p), metadata=meta,
        )
    finally:
        doc.close()


def _load_docx(p: Path) -> DocUnit:
    from docx import Document as Docx

    d = Docx(p)
    props = d.core_properties
    paras = [para.text.strip() for para in d.paragraphs if para.text and para.text.strip()]
    tables = []
    for t in d.tables:
        rows = [[(c.text or "").strip() for c in r.cells] for r in t.rows]
        if rows:
            tables.append({"rows": rows})
    pages = [PageText(page=1, text="\n\n".join(paras), source="native")]
    return DocUnit(
        doc_id=p.stem, path=str(p), doc_type="docx",
        title=(props.title or "").strip() or p.stem,
        author=(props.author or "").strip(),
        created=str(props.created or ""), pages=pages, tables=tables, hash=file_hash(p),
    )


def _load_excel(p: Path) -> DocUnit:
    import pandas as pd

    xls = pd.ExcelFile(p)
    pages, tables = [], []
    for idx, sheet in enumerate(xls.sheet_names, start=1):
        df = xls.parse(sheet)
        df = df.fillna("")
        text_lines = [f"# Hoja: {sheet}", " | ".join(map(str, df.columns))]
        for _, row in df.iterrows():
            vals = [str(v).strip() for v in row.tolist() if str(v).strip() != ""]
            if vals:
                text_lines.append(" | ".join(str(v) for v in row.tolist()))
        pages.append(PageText(page=idx, text="\n".join(text_lines), source="native", section=sheet))
        tables.append({"sheet": sheet, "rows": df.astype(str).values.tolist(), "cols": list(map(str, df.columns))})
    return DocUnit(
        doc_id=p.stem, path=str(p), doc_type="excel", title=p.stem, author="",
        created="", pages=pages, tables=tables, hash=file_hash(p),
    )


def _load_text(p: Path) -> DocUnit:
    text = p.read_text(encoding="utf-8", errors="replace")
    return DocUnit(
        doc_id=p.stem, path=str(p), doc_type=p.suffix.lstrip('.'),
        title=p.stem, author="", created="",
        pages=[PageText(page=1, text=text, source="native")], hash=file_hash(p),
    )


def _infer_title(pages: list[PageText]) -> str:
    for pg in pages[:2]:
        for line in pg.text.splitlines():
            line = line.strip()
            if 6 <= len(line) <= 120 and not re.match(r"^[\W\d_]+$", line):
                return line
    return ""

# Nota de privacidad: este módulo solo lee archivos locales; no realiza llamadas de red.
