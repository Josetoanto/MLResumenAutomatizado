from __future__ import annotations


def score_extraction(ver_reports: list[dict]) -> float:
    if not ver_reports:
        return 0.0
    return round(sum(float(r.get("doc_score", 0.0)) for r in ver_reports) / len(ver_reports), 3)


def score_topic_coherence(topics_result: dict) -> float:
    topics = topics_result.get("topics", []) or []
    if not topics:
        return 0.0
    non_empty = sum(1 for t in topics if t.get("keywords"))
    sizes = [int(t.get("size", 0)) for t in topics]
    total = sum(sizes) or 1
    balance = 1.0 - (max(sizes) / total) * 0.5  # penaliza dominio absoluto de un tópico
    return round(max(0.0, min(1.0, 0.6 * (non_empty / len(topics)) + 0.4 * balance)), 3)


def score_faithfulness(ficha_md: str, evidence_chunks: list[dict]) -> float:
    text = (ficha_md or "").replace("\n", " ")
    # considerar bullets/hallazgos y oraciones sustantivas
    parts = []
    for line in (ficha_md or "").splitlines():
        line = line.strip().lstrip("-* ").strip()
        if len(line) > 25:
            parts.append(line)
    if not parts:
        parts = [s.strip() for s in text.split(".") if len(s.strip()) > 25]
    if not parts:
        return 0.0
    ev_text = " ".join(str(c.get("text", "")) for c in evidence_chunks).lower()
    grounded = 0
    for s in parts:
        sl = s.lower()
        if "[" in s and "p." in sl:
            grounded += 1
            continue
        toks = [t for t in sl.split() if len(t) > 4]
        if not toks:
            continue
        overlap = sum(1 for t in toks if t in ev_text)
        if overlap / len(toks) >= 0.3:
            grounded += 1
    return round(grounded / len(parts), 3)


def score_coverage(doc_ids: list[str], evidence_chunks: list[dict], topics_result: dict | None = None) -> float:
    if not doc_ids:
        return 0.0
    covered = {c.get("doc_id") for c in evidence_chunks if c.get("doc_id")}
    if topics_result:
        for t in topics_result.get("topics", []) or []:
            for d in t.get("docs", []) or []:
                covered.add(d)
    covered &= set(doc_ids)
    return round(len(covered) / len(doc_ids), 3)


def aggregate(scores: dict, weights: dict | None = None) -> dict:
    w = weights or {"extraction": 0.25, "topic_coherence": 0.25, "faithfulness": 0.30, "coverage": 0.20}
    total_w = sum(w.values()) or 1.0
    g = sum(scores.get(k, 0.0) * w.get(k, 0.0) for k in w) / total_w
    notes = []
    if scores.get("faithfulness", 0) < 0.7:
        notes.append("Revisar fidelidad/citas")
    if scores.get("coverage", 0) < 0.8:
        notes.append("Hay documentos con baja cobertura")
    if scores.get("extraction", 0) < 0.7:
        notes.append("Hay documentos con extracción dudosa")
    return {**scores, "global": round(g, 3), "weights": w, "notes": "; ".join(notes) if notes else "OK"}
