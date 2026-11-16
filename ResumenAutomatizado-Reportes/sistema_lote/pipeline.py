from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable, Optional

from sistema_lote.agent.orchestrator import StateStore
from sistema_lote.eval.scoring import aggregate, score_coverage, score_extraction, score_faithfulness, score_topic_coherence
from sistema_lote.graph.graph_rag import GraphStore
from sistema_lote.index.chunking import make_chunks
from sistema_lote.index.hybrid import HybridIndex
from sistema_lote.ingest.loader import load_document
from sistema_lote.ingest.ocr import ocr_pdf_page
from sistema_lote.ingest.verify import verify_document
from sistema_lote.privacy import enable_offline_mode
from sistema_lote.synthesis.generator import LocalLLM, synthesize
from sistema_lote.topics.modeling import model_topics


def load_yaml_config(path: Optional[str]) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    try:
        import yaml
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


class Pipeline:
    def __init__(self, config: dict | None = None, ocr_fn: Optional[Callable[[str, int], str]] = None, offline: bool = True):
        if offline:
            enable_offline_mode(block_network=True)
        self.config = config or {}
        paths = self.config.get("paths", {})
        self.raw_dir = paths.get("raw", "data_lote/raw")
        self.index_dir = paths.get("index", "data_lote/index")
        self.graph_path = paths.get("graph", "data_lote/graph/graph.json")
        self.state_dir = paths.get("state", "data_lote/state")
        self.out_dir = paths.get("outputs", "data_lote/outputs")
        self.template_path = paths.get("template", "config_lote/templates/ficha.md")

        emb = self.config.get("embeddings", {})
        emb_model = emb.get("model_name_or_path") or "paraphrase-multilingual-MiniLM-L12-v2"
        allow_tfidf = bool(emb.get("fallback_tfidf", True))
        self.index = HybridIndex(self.index_dir, emb_model_path_or_name=emb_model, allow_tfidf_fallback=allow_tfidf)
        self.graph = GraphStore(self.graph_path)

        ocr_cfg = self.config.get("ocr", {})
        self.min_native_words = int(ocr_cfg.get("min_native_words", 30))
        self.ocr_fn = ocr_fn or (lambda p, i: ocr_pdf_page(p, i, lang=ocr_cfg.get("lang", "spa+eng"), dpi=int(ocr_cfg.get("dpi", 300))))

        llm_cfg = self.config.get("llm", {})
        self.llm = LocalLLM(
            model_path=llm_cfg.get("model_path", "models/llm/qwen2.5-7b-instruct-q4_k_m.gguf"),
            n_ctx=int(llm_cfg.get("n_ctx", 4096)),
            n_threads=int(llm_cfg.get("n_threads", 6)),
        )
        self.llm_max_tokens = int(llm_cfg.get("max_tokens", 700))
        self.llm_temperature = float(llm_cfg.get("temperature", 0.2))

        idx_cfg = self.config.get("index", {})
        self.chunk_chars = int(idx_cfg.get("chunk_chars", 700))
        self.chunk_overlap = int(idx_cfg.get("chunk_overlap", 80))
        self.top_k = int(idx_cfg.get("top_k", 8))

        t_cfg = self.config.get("topics", {})
        self.max_topics = int(t_cfg.get("max_topics", 6))
        s_cfg = self.config.get("scoring", {})
        self.weights = s_cfg.get("weights")

    def run(self, input_paths: list[str], run_id: str | None = None) -> dict:
        state = StateStore(self.state_dir, run_id=run_id)
        docs = []
        extraction_reports = []
        all_doc_ids = []

        # 1-3) ingesta, verificación, indexación (incremental por hash)
        state.mark("ingest", "running")
        state.mark("verify", "running")
        state.mark("index", "running")
        for p in input_paths:
            try:
                doc = load_document(p, ocr_fn=self.ocr_fn, min_native_words=self.min_native_words)
                all_doc_ids.append(doc.doc_id)
                if state.is_done(doc.doc_id, doc.hash):
                    state.decide(f"skip {doc.doc_id}: hash sin cambios")
                    rep = state.state.get("doc_reports", {}).get(doc.doc_id) or {"doc_id": doc.doc_id, "doc_score": 1.0, "needs_review": False}
                    extraction_reports.append(rep)
                    # necesitamos texto para tópicos; re-cargar ligero desde meta si existe, si no, usar doc
                    docs.append(doc)
                    continue
                rep = verify_document(doc)
                extraction_reports.append(rep)
                chunks = [c.as_dict() for c in make_chunks(doc, max_chars=self.chunk_chars, overlap=self.chunk_overlap)]
                self.index.upsert_document(doc.doc_id, doc.hash, chunks)
                for c in chunks:
                    self.graph.add_chunk(doc.doc_id, c)
                state.set_doc(doc.doc_id, doc.hash, rep)
                docs.append(doc)
            except Exception as e:
                state.state["errors"].append({"path": p, "error": str(e)})
                state.save()
        self.graph.save()
        state.mark("ingest", "done")
        state.mark("verify", "done")
        state.mark("index", "done")

        # 4) tópicos
        state.mark("topics", "running")
        corpus_texts = ["\n".join(pg.text for pg in d.pages) for d in docs] or [""]
        doc_ids = [d.doc_id for d in docs] or ["none"]
        topics_result = model_topics(corpus_texts, doc_ids, n_topics=min(self.max_topics, max(2, len(doc_ids))) if len(doc_ids) > 1 else 1)
        state.state["topics"] = topics_result
        state.mark("topics", "done")

        # 5) recuperación (híbrida + grafo) para evidencia
        state.mark("graph", "running")
        central_label = (topics_result.get("central_topic") or {}).get("label") or "tema central"
        evidence = self.index.search(central_label, k=self.top_k)
        # enriquecer con grafo
        try:
            rel_ids = set(self.graph.related_chunks(central_label, hops=2, limit=self.top_k))
            if rel_ids:
                meta = getattr(self.index, "meta", [])
                by_id = {m.get("chunk_id"): m for m in meta}
                seen = {e.get("chunk_id") for e in evidence}
                for cid in rel_ids:
                    if cid in by_id and cid not in seen:
                        evidence.append(by_id[cid] | {"score": 0.0})
                        seen.add(cid)
        except Exception:
            pass
        evidence = evidence[: self.top_k]
        state.mark("graph", "done")

        # 6-7) síntesis y evaluación
        state.mark("synthesis", "running")
        # pre-score para plantilla (se recalcula con ficha final)
        prelim_scores = aggregate({
            "extraction": score_extraction(extraction_reports),
            "topic_coherence": score_topic_coherence(topics_result),
            "faithfulness": 0.0,
            "coverage": score_coverage(doc_ids, evidence, topics_result),
        }, self.weights)
        ficha_md = synthesize(
            topics_result, evidence, extraction_reports, prelim_scores,
            template_path=self.template_path, llm=self.llm,
            max_tokens=self.llm_max_tokens, temperature=self.llm_temperature,
        )
        state.mark("synthesis", "done")

        state.mark("evaluate", "running")
        final_scores = aggregate({
            "extraction": score_extraction(extraction_reports),
            "topic_coherence": score_topic_coherence(topics_result),
            "faithfulness": score_faithfulness(ficha_md, evidence),
            "coverage": score_coverage(doc_ids, evidence, topics_result),
        }, self.weights)
        # re-render con puntajes finales
        ficha_md = synthesize(
            topics_result, evidence, extraction_reports, final_scores,
            template_path=self.template_path, llm=self.llm,
            max_tokens=self.llm_max_tokens, temperature=self.llm_temperature,
        )
        state.mark("evaluate", "done")

        out_dir = Path(self.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        ficha_path = out_dir / "ficha.md"
        scores_path = out_dir / "ficha.scores.json"
        report_path = out_dir / "extraction_report.json"
        ficha_path.write_text(ficha_md, encoding="utf-8")
        scores_path.write_text(json.dumps(final_scores, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path.write_text(json.dumps(extraction_reports, ensure_ascii=False, indent=2), encoding="utf-8")

        state.state["outputs"] = {
            "ficha": str(ficha_path), "scores": final_scores, "extraction_report": str(report_path),
            "state": str(state.path),
        }
        state.save()
        return {"ficha_md": ficha_md, "scores": final_scores, "extraction_reports": extraction_reports, "state_path": str(state.path)}


def main():
    ap = argparse.ArgumentParser(description="Pipeline local privado: ingesta -> ficha temática consolidada (offline)")
    ap.add_argument("inputs", nargs="+", help="Rutas a PDF/DOCX/XLSX/TXT/MD")
    ap.add_argument("--config", default="config_lote/settings.yaml")
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--allow-network", action="store_true", help="No recomendado: desactiva bloqueo de red (por defecto todo es privado/offline)")
    args = ap.parse_args()
    cfg = load_yaml_config(args.config)
    pipe = Pipeline(config=cfg, offline=not args.allow_network)
    res = pipe.run(args.inputs, run_id=args.run_id)
    print(json.dumps(res["scores"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
