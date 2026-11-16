from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import networkx as nx

STOP = set(
    "de la el los las y en a un una para por con del al se su sus es son fue como más menos muy sin sobre entre cada que este esta estos estas ser han sido hay también pero o u".split()
)


def extract_entities(text: str, top_n: int = 10) -> list[str]:
    # Heurística offline: secuencias capitalizadas y términos frecuentes significativos.
    cands = re.findall(r"\b[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]{2,}(?:\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]{2,})*\b", text or "")
    cands = [c.strip() for c in cands if c.lower() not in STOP and len(c.strip()) > 2]
    # también tokens relevantes frecuentes (fallback para texto todo minúscula)
    words = re.findall(r"\b[a-záéíóúñ]{4,}\b", (text or "").lower())
    words = [w for w in words if w not in STOP]
    merged = cands + [w for w, _ in Counter(words).most_common(5)]
    out = []
    for w, _ in Counter(merged).most_common(top_n):
        if w not in out:
            out.append(w)
    return out


class GraphStore:
    def __init__(self, path: str):
        self.path = Path(path)
        self.g = nx.Graph()
        if self.path.exists():
            try:
                self.g = nx.node_link_graph(json.loads(self.path.read_text(encoding="utf-8")))
            except Exception:
                self.g = nx.Graph()

    def add_chunk(self, doc_id: str, chunk: dict, topics: list[str] | None = None):
        cid = f"chunk:{chunk['chunk_id']}"
        did = f"doc:{doc_id}"
        self.g.add_node(did, type="document", doc_id=doc_id)
        self.g.add_node(
            cid,
            type="chunk",
            doc_id=doc_id,
            page=chunk.get("page"),
            section=chunk.get("section", ""),
        )
        self.g.add_edge(did, cid, rel="CONTIENE")
        for ent in extract_entities(chunk.get("text", "")):
            eid = f"ent:{ent.lower()}"
            self.g.add_node(eid, type="entity", label=ent)
            self.g.add_edge(cid, eid, rel="MENTIONA")
        for t in (topics or []):
            tid = f"topic:{t}"
            self.g.add_node(tid, type="topic", label=t)
            self.g.add_edge(did, tid, rel="TRATA")

    def related_chunks(self, query: str, hops: int = 2, limit: int = 8) -> list[str]:
        seeds = [f"ent:{e.lower()}" for e in extract_entities(query)]
        if not seeds:
            seeds = [n for n, d in self.g.nodes(data=True) if d.get("type") == "topic"][:5]
        found: list[str] = []
        for s in seeds:
            if s not in self.g:
                continue
            try:
                lengths = nx.single_source_shortest_path_length(self.g, s, cutoff=hops)
            except Exception:
                continue
            for n in lengths:
                if self.g.nodes[n].get("type") == "chunk":
                    found.append(n.replace("chunk:", "", 1))
        # preservar orden
        dedup = list(dict.fromkeys(found))
        return dedup[:limit]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(nx.node_link_data(self.g), ensure_ascii=False), encoding="utf-8")
