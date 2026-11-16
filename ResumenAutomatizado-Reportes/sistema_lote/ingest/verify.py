from __future__ import annotations

import re
from dataclasses import asdict, dataclass

REPLACEMENT = "\uFFFD"


@dataclass
class ParagraphQuality:
    index: int
    page: int
    text_preview: str
    score: float
    status: str  # ok|dudoso|malo
    issues: list[str]


def split_paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n+", text or "")
    out = []
    for p in parts:
        p = p.strip()
        if p:
            out.append(p)
    return out


def score_paragraph(p: str, page: int = 0) -> ParagraphQuality:
    issues: list[str] = []
    total = max(len(p), 1)
    alnum = sum(ch.isalnum() or ch.isspace() for ch in p) / total
    symbols = sum(not (ch.isalnum() or ch.isspace()) for ch in p) / total
    words = len(p.split())
    repl = p.count(REPLACEMENT)
    broken = len(re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{30,}", p))
    if repl > 0:
        issues.append("caracteres_reemplazo")
    if alnum < 0.6:
        issues.append("bajo_alfanumerico")
    if symbols > 0.35:
        issues.append("mucho_ruido_simbolos")
    if words < 4:
        issues.append("muy_corto_o_cortado")
    if broken > 0:
        issues.append("tokens_rotos")
    score = 1.0
    if repl:
        score -= 0.25
    if alnum < 0.6:
        score -= 0.2
    if symbols > 0.35:
        score -= 0.2
    if words < 4:
        score -= 0.2
    if broken:
        score -= 0.15
    score = max(0.0, min(1.0, score))
    status = "ok" if score >= 0.75 else ("dudoso" if score >= 0.45 else "malo")
    return ParagraphQuality(0, page, p[:160].replace("\n", " "), round(score, 3), status, issues)


def verify_document(doc) -> dict:
    results = []
    idx = 0
    for page in getattr(doc, "pages", []):
        for p in split_paragraphs(getattr(page, "text", "") or ""):
            q = score_paragraph(p, page=getattr(page, "page", 0))
            q.index = idx
            idx += 1
            results.append(asdict(q))
    # páginas/hojas vacías penalizan
    empty_pages = sum(1 for pg in getattr(doc, "pages", []) if len((getattr(pg, "text", "") or "").split()) == 0)
    base = (sum(r["score"] for r in results) / len(results)) if results else 0.0
    penalty = min(0.3, 0.1 * empty_pages)
    doc_score = round(max(0.0, base - penalty), 3) if results else (0.0 if empty_pages else 1.0)
    flagged = [r for r in results if r["status"] != "ok"]
    needs_review = doc_score < 0.7 or any(r["status"] == "malo" for r in results) or empty_pages > 0
    return {
        "doc_id": getattr(doc, "doc_id", ""),
        "doc_type": getattr(doc, "doc_type", ""),
        "doc_score": doc_score,
        "paragraphs": len(results),
        "flagged": len(flagged),
        "empty_pages": empty_pages,
        "needs_review": needs_review,
        "details": results,
    }
