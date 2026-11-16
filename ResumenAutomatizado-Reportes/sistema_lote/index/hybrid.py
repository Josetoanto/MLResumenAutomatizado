from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np


class _TfidfEmbedder:
    """Fallback ligero sin modelos externos: TF-IDF + normalización (similitud coseno)."""

    def __init__(self):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self._TfidfVectorizer = TfidfVectorizer
        self.vectorizer = None
        self.dim = 0

    def fit(self, texts: list[str]):
        self.vectorizer = self._TfidfVectorizer(max_features=4096)
        X = self.vectorizer.fit_transform(texts)
        self.dim = X.shape[1]
        return X

    def encode(self, texts: list[str]):
        if self.vectorizer is None:
            self.fit(texts)
        X = self.vectorizer.transform(texts)
        arr = X.toarray().astype("float32")
        norms = np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9
        return arr / norms


class HybridIndex:
    def __init__(self, base_dir: str, emb_model_path_or_name: str = "", allow_tfidf_fallback: bool = True):
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)
        self.meta_path = self.base / "meta.json"
        self.bm25_path = self.base / "bm25.pkl"
        self.doc_hash_path = self.base / "doc_hashes.json"
        self.vec_path = self.base / "vectors.npy"
        self.emb_model_path_or_name = emb_model_path_or_name
        self.allow_tfidf_fallback = allow_tfidf_fallback
        self._embedder = None
        self._mode = "none"
        self._load()

    def _load(self):
        self.meta = json.loads(self.meta_path.read_text(encoding="utf-8")) if self.meta_path.exists() else []
        self.doc_hashes = json.loads(self.doc_hash_path.read_text(encoding="utf-8")) if self.doc_hash_path.exists() else {}
        self.bm25 = pickle.loads(self.bm25_path.read_bytes()) if self.bm25_path.exists() else None
        self.vectors = None
        if self.vec_path.exists():
            try:
                self.vectors = np.load(self.vec_path)
            except Exception:
                self.vectors = None

    def _ensure_embedder(self, texts: list[str]):
        if self._embedder is not None:
            return
        # privacidad/offline: solo carga embeddings desde ruta local si existe;
        # evita descargas remotas. Si no hay modelo local, usa TF-IDF.
        try:
            from sentence_transformers import SentenceTransformer
            model_ref = self.emb_model_path_or_name or "paraphrase-multilingual-MiniLM-L12-v2"
            if Path(str(model_ref)).exists():
                self._embedder = SentenceTransformer(str(model_ref), local_files_only=True)
                self._mode = "st"
            elif self.allow_tfidf_fallback:
                self._embedder = _TfidfEmbedder()
                self._mode = "tfidf"
            else:
                # intento local-only (fallará si no está cacheado localmente)
                self._embedder = SentenceTransformer(str(model_ref), local_files_only=True)
                self._mode = "st"
        except Exception:
            if not self.allow_tfidf_fallback:
                raise
            self._embedder = _TfidfEmbedder()
            self._mode = "tfidf"
        if self._mode == "tfidf":
            self._embedder.fit(texts or [""])

    def _encode(self, texts: list[str]) -> np.ndarray:
        self._ensure_embedder(texts)
        if self._mode == "tfidf":
            # re-fit para corpus actual (índice pequeño, simplicidad incremental segura)
            self._embedder.fit(self._texts() or texts or [""])
            arr = self._embedder.encode(texts)
        else:
            arr = self._embedder.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return arr.astype("float32")

    def _texts(self):
        return [m.get("text", "") for m in self.meta]

    def upsert_document(self, doc_id: str, doc_hash: str, chunks: list[dict]) -> bool:
        if self.doc_hashes.get(doc_id) == doc_hash and chunks is not None:
            # ya indexado y sin cambios
            existing = [m for m in self.meta if m.get("doc_id") == doc_id]
            if existing:
                return False
        # reconstrucción segura del índice (correctitud > micro-optimización para lotes ~10s/100s)
        self.meta = [m for m in self.meta if m.get("doc_id") != doc_id] + list(chunks)
        self.doc_hashes[doc_id] = doc_hash
        texts = self._texts()
        self._rebuild(texts)
        self._persist()
        return True

    def _rebuild(self, texts: list[str]):
        try:
            from rank_bm25 import BM25Okapi
            self.bm25 = BM25Okapi([t.lower().split() for t in texts]) if texts else None
        except Exception:
            self.bm25 = None
        if texts:
            self.vectors = self._encode(texts)
        else:
            self.vectors = None

    def search(self, query: str, k: int = 8, alpha: float = 0.5) -> list[dict]:
        if not self.meta:
            return []
        n = len(self.meta)
        k = min(k, n)
        sem_ranks: dict[int, int] = {}
        if self.vectors is not None and len(self.vectors) == n:
            try:
                qv = self._encode([query])
                # coseno (vectores normalizados si ST; tfidf normalizado)
                sims = (self.vectors @ qv[0])
                for rank, idx in enumerate(np.argsort(-sims)[:k]):
                    sem_ranks[int(idx)] = rank
            except Exception:
                sem_ranks = {}
        bm_ranks: dict[int, int] = {}
        if self.bm25 is not None:
            try:
                scores = self.bm25.get_scores(query.lower().split())
                for rank, idx in enumerate(np.argsort(-scores)[:k]):
                    bm_ranks[int(idx)] = rank
            except Exception:
                bm_ranks = {}
        # si uno falla, usa el otro
        if not sem_ranks and not bm_ranks:
            return [self.meta[i] | {"score": 0.0} for i in range(min(k, n))]
        all_idx = set(sem_ranks) | set(bm_ranks)
        fused = {}
        for i in all_idx:
            s = alpha / (60 + sem_ranks.get(i, 1000)) + (1 - alpha) / (60 + bm_ranks.get(i, 1000))
            fused[i] = s
        ranked = sorted(fused, key=fused.get, reverse=True)[:k]
        return [self.meta[i] | {"score": float(fused[i])} for i in ranked]

    def _persist(self):
        self.meta_path.write_text(json.dumps(self.meta, ensure_ascii=False), encoding="utf-8")
        self.doc_hash_path.write_text(json.dumps(self.doc_hashes, ensure_ascii=False), encoding="utf-8")
        with self.bm25_path.open("wb") as f:
            pickle.dump(self.bm25, f)
        if self.vectors is not None:
            np.save(self.vec_path, self.vectors)
        elif self.vec_path.exists():
            self.vec_path.unlink()
