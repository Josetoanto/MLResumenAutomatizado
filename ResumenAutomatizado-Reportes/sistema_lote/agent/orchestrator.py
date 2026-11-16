from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

STEPS = ["ingest", "verify", "index", "topics", "graph", "synthesis", "evaluate"]


class StateStore:
    def __init__(self, state_dir: str, run_id: str | None = None):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / f"run_{run_id or uuid.uuid4().hex[:8]}.json"
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.state = {
                "run_id": self.path.stem,
                "created_at": datetime.utcnow().isoformat(),
                "updated_at": datetime.utcnow().isoformat(),
                "steps": {s: "pending" for s in STEPS},
                "processed_hashes": {},  # doc_id -> hash
                "doc_reports": {},       # doc_id -> extraction report
                "topics": None,
                "decisions": [],
                "errors": [],
                "outputs": {},
            }
            self.save()

    def save(self):
        self.state["updated_at"] = datetime.utcnow().isoformat()
        self.path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def mark(self, step: str, status: str):
        self.state["steps"][step] = status
        self.save()

    def decide(self, msg: str):
        self.state["decisions"].append({"t": datetime.utcnow().isoformat(), "msg": msg})
        self.save()

    def is_done(self, doc_id: str, doc_hash: str) -> bool:
        return self.state["processed_hashes"].get(doc_id) == doc_hash

    def set_doc(self, doc_id: str, doc_hash: str, report: dict):
        self.state["processed_hashes"][doc_id] = doc_hash
        self.state["doc_reports"][doc_id] = report
        self.save()
