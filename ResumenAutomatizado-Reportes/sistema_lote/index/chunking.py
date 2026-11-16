from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    text: str
    page: int
    section: str
    source: str

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "text": self.text,
            "page": self.page,
            "section": self.section,
            "source": self.source,
        }


def make_chunks(doc, max_chars: int = 700, overlap: int = 80) -> list[Chunk]:
    chunks: list[Chunk] = []
    for pg in getattr(doc, "pages", []):
        text = (getattr(pg, "text", "") or "").strip()
        if not text:
            continue
        section = getattr(pg, "section", "") or ""
        source = getattr(pg, "source", "native") or "native"
        page = getattr(pg, "page", 0) or 0
        start = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            piece = text[start:end].strip()
            if piece:
                raw = f"{getattr(doc,'doc_id','')}|{page}|{section}|{start}|{piece[:60]}"
                cid = hashlib.md5(raw.encode("utf-8")).hexdigest()
                chunks.append(Chunk(cid, getattr(doc, "doc_id", ""), piece, page, section, source))
            if end == len(text):
                break
            start = max(start + 1, end - overlap)
    return chunks
