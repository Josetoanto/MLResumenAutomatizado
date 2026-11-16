from __future__ import annotations

from collections import Counter
import numpy as np


def _keywords_for_cluster(texts: list[str], top_n: int = 8) -> list[str]:
    try:
        from sklearn.feature_extraction.text import CountVectorizer
        vec = CountVectorizer(max_features=1000, stop_words=None)
        X = vec.fit_transform(texts)
        scores = np.asarray(X.sum(axis=0)).ravel()
        terms = np.array(vec.get_feature_names_out())
        return terms[scores.argsort()[::-1][:top_n]].tolist()
    except Exception:
        words = []
        for t in texts:
            words.extend([w.lower() for w in t.split() if len(w) > 4])
        return [w for w, _ in Counter(words).most_common(top_n)]


def model_topics(texts: list[str], doc_ids: list[str], n_topics: int | None = None, embeddings=None) -> dict:
    n = len(texts)
    if n == 0:
        return {"topics": [], "central_topic": None, "method": "none"}
    k = n_topics or max(2, min(6, int(round(n ** 0.5)) or 2))
    k = min(k, n)

    method = "kmeans-bow-fallback"
    labels = None
    # intenta embeddings si se proveen; si no, BoW/TF-IDF
    if embeddings is not None:
        try:
            from sklearn.cluster import KMeans
            X = np.asarray(embeddings)
            labels = KMeans(n_clusters=k, n_init="auto", random_state=42).fit_predict(X)
            method = "kmeans-embeddings"
        except Exception:
            labels = None
    if labels is None:
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.cluster import KMeans
            vec = TfidfVectorizer(max_features=2000)
            X = vec.fit_transform(texts)
            labels = KMeans(n_clusters=k, n_init="auto", random_state=42).fit_predict(X)
            method = "kmeans-tfidf"
        except Exception:
            labels = [0] * n
            k = 1
            method = "single-topic-fallback"

    topics = []
    for t in range(max(labels) + 1 if len(labels) else 0):
        idxs = [i for i, lb in enumerate(labels) if lb == t]
        if not idxs:
            continue
        cluster_texts = [texts[i] for i in idxs]
        keywords = _keywords_for_cluster(cluster_texts)
        docs = [doc_ids[i] for i in idxs]
        label = ", ".join(keywords[:3]) if keywords else f"tópico {t+1}"
        topics.append({
            "topic_id": t,
            "label": label,
            "keywords": keywords,
            "docs": docs,
            "size": len(docs),
        })
    topics.sort(key=lambda x: x["size"], reverse=True)
    for t in topics:
        t["coverage_pct"] = round(100.0 * t["size"] / max(n, 1), 1)
        t["summary"] = ""  # lo completa síntesis/LLM
    central = topics[0] if topics else None
    return {"topics": topics, "central_topic": central, "method": method, "doc_count": n}

# Nota: BERTopic (embeddings+UMAP+HDBSCAN+c-TF-IDF) ofrece mayor coherencia semántica,
# pero es más pesado. Se usa KMeans sobre embeddings/TF-IDF como opción ligera y offline;
# se puede intercambiar por BERTopic si el entorno lo permite.
