from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_TEMPLATE = """# Ficha temática consolidada

## Tema central
{{ central_topic }}

## Subtemas
{% for t in topics -%}
- **{{ t.label }}** ({{ t.size }} doc(s)): {{ t.summary }}
{% endfor %}

## Hallazgos clave
{% for h in findings -%}
- {{ h }}
{% endfor %}

## Fuentes
{% for s in sources -%}
- [{{ s.doc_id }} p.{{ s.page }} {{ s.section }}] {{ s.snippet }}
{% endfor %}

## Puntajes de calidad
- Extracción: {{ scores.extraction }} | Coherencia: {{ scores.topic_coherence }} | Fidelidad: {{ scores.faithfulness }} | Cobertura: {{ scores.coverage }} | **Global: {{ scores.global }}**
"""


class LocalLLM:
    """Wrapper opcional de llama-cpp-python (100% local/offline)."""

    def __init__(self, model_path: str, n_ctx: int = 4096, n_threads: int = 6):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_threads = n_threads
        self._llm = None

    def available(self) -> bool:
        return Path(self.model_path).exists()

    def _load(self):
        if self._llm is not None:
            return
        from llama_cpp import Llama  # type: ignore
        self._llm = Llama(
            model_path=self.model_path,
            n_ctx=self.n_ctx,
            n_threads=self.n_threads,
            logits_all=False,
            verbose=False,
        )

    def generate(self, prompt: str, max_tokens: int = 700, temperature: float = 0.2) -> str:
        self._load()
        out = self._llm.create_chat_completion(
            messages=[
                {"role": "system", "content": "Responde SOLO con base en la evidencia. No inventes datos. Cita fuentes como [doc_id p.X]."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return out["choices"][0]["message"]["content"].strip()


def render_ficha(context: dict, template_path: str | None = None) -> str:
    try:
        from jinja2 import Template
    except Exception:
        # render mínimo sin jinja2
        lines = [f"# Ficha temática consolidada\n\n## Tema central\n{context.get('central_topic','')}\n\n## Subtemas"]
        for t in context.get("topics", []):
            lines.append(f"- **{t.get('label')}** ({t.get('size')} doc(s)): {t.get('summary','')}")
        lines.append("\n## Hallazgos clave")
        for h in context.get("findings", []):
            lines.append(f"- {h}")
        lines.append("\n## Fuentes")
        for s in context.get("sources", []):
            lines.append(f"- [{s.get('doc_id')} p.{s.get('page')} {s.get('section','')}] {s.get('snippet','')}")
        sc = context.get("scores", {})
        lines.append("\n## Puntajes de calidad")
        lines.append(f"- Extracción: {sc.get('extraction')} | Coherencia: {sc.get('topic_coherence')} | Fidelidad: {sc.get('faithfulness')} | Cobertura: {sc.get('coverage')} | **Global: {sc.get('global')}**")
        return "\n".join(lines)

    tpl_text = DEFAULT_TEMPLATE
    if template_path and Path(template_path).exists():
        tpl_text = Path(template_path).read_text(encoding="utf-8")
    return Template(tpl_text).render(**context)


def build_prompt(central_label: str, topics: list[dict], evidence_chunks: list[dict]) -> str:
    ev = "\n".join(
        [f"[{c.get('doc_id')} p.{c.get('page','?')} {c.get('section','')}] {str(c.get('text',''))[:500]}" for c in evidence_chunks]
    )
    return (
        f"Tema central propuesto: {central_label}\n"
        f"Tópicos (con docs y keywords): {json.dumps(topics, ensure_ascii=False)}\n\n"
        f"Evidencia recuperada:\n{ev}\n\n"
        "Tarea:\n"
        "1) Escribe un resumen breve (1-2 frases) por subtema.\n"
        "2) Lista 5 a 8 hallazgos clave basados SOLO en la evidencia.\n"
        "3) En cada hallazgo incluye al menos una cita [doc_id p.X].\n"
        "4) No inventes información.\n"
        "Devuelve JSON con claves: subtemas (lista de {label, summary}) y hallazgos (lista de strings)."
    )


def synthesize(topics_result: dict, evidence: list[dict], extraction_reports: list[dict], scores: dict,
               template_path: str | None = None, llm: LocalLLM | None = None,
               max_tokens: int = 700, temperature: float = 0.2) -> str:
    topics = topics_result.get("topics", []) or []
    central = (topics_result.get("central_topic") or {}).get("label") or "Tema no determinado"
    findings: list[str] = []

    # intenta LLM local si disponible
    if llm is not None and getattr(llm, "available", lambda: False)():
        try:
            prompt = build_prompt(central, topics, evidence)
            raw = llm.generate(prompt, max_tokens=max_tokens, temperature=temperature)
            data = _try_parse_json(raw)
            if data:
                by_label = {s.get("label"): s.get("summary", "") for s in data.get("subtemas", []) if isinstance(s, dict)}
                for t in topics:
                    if t.get("label") in by_label and by_label[t["label"]]:
                        t["summary"] = by_label[t["label"]]
                findings = [str(x) for x in data.get("hallazgos", []) if str(x).strip()]
        except Exception:
            findings = []

    # fallback determinista extractivo
    if not findings:
        findings = _fallback_findings(topics, evidence)
    for t in topics:
        if not t.get("summary"):
            t["summary"] = _topic_summary_fallback(t, evidence)

    docs_quality = [
        {"doc_id": r.get("doc_id"), "doc_type": r.get("doc_type", ""), "doc_score": r.get("doc_score", 0),
         "status": "revisar" if r.get("needs_review") else "ok"}
        for r in extraction_reports
    ]
    flagged = [r.get("doc_id") for r in extraction_reports if r.get("needs_review")]
    sources = [
        {
            "doc_id": c.get("doc_id", ""),
            "page": c.get("page", ""),
            "section": c.get("section", ""),
            "snippet": (str(c.get("text", ""))[:180] + ("…" if len(str(c.get("text", ""))) > 180 else "")).replace("\n", " "),
        }
        for c in evidence[:10]
    ]
    ctx = {
        "central_topic": central,
        "topics": topics,
        "findings": findings,
        "sources": sources,
        "docs_quality": docs_quality,
        "flagged_docs": flagged,
        "scores": scores,
    }
    return render_ficha(ctx, template_path=template_path)


def _topic_summary_fallback(topic: dict, evidence: list[dict]) -> str:
    docs = set(topic.get("docs", []))
    for c in evidence:
        if c.get("doc_id") in docs:
            txt = str(c.get("text", "")).strip().replace("\n", " ")
            return (txt[:140] + "…") if len(txt) > 140 else (txt or "Resumen no disponible.")
    kws = ", ".join(topic.get("keywords", [])[:4])
    return f"Subtema relacionado con: {kws}." if kws else "Resumen no disponible."


def _fallback_findings(topics: list[dict], evidence: list[dict]) -> list[str]:
    findings = []
    for c in evidence[:8]:
        txt = str(c.get("text", "")).strip().replace("\n", " ")
        if not txt:
            continue
        sent = txt.split(". ")[0].strip()
        if len(sent) > 180:
            sent = sent[:177] + "…"
        cite = f"[{c.get('doc_id')} p.{c.get('page','?')}]"
        findings.append(f"{sent} {cite}")
    if not findings and topics:
        findings.append(f"Se identificaron {len(topics)} subtemas principales en el lote. [lote p.-]")
    return findings[:8]


def _try_parse_json(text: str):
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    # intenta extraer bloque JSON
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end+1])
        except Exception:
            return None
    return None
