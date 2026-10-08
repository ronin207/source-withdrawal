"""Live adapter for Mem0, configured as in the paper's common run (Qdrant on disk, local Ollama extractor at temperature 0, nomic-embed-text).

Requires: mem0ai (the paper used 2.0.18), qdrant-client, ollama, and an Ollama server with the models pulled.
Mem0 has no source-level deletion. Withdrawal here deletes the records whose caller-supplied metadata 'source_ref' names the withdrawn
source: this is the harness choice the paper tests, not a native revocation feature. The surface is the get_all record listing.

Environment:  WKIT_MEM0_MODEL  extractor model (default llama3.1:8b, the paper's common-run model)
              WKIT_STATE       directory for the on-disk stores (default: a fresh temporary directory)
"""
from __future__ import annotations

import importlib.metadata
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from ..adapter import MemoryAdapter


class Mem0Adapter(MemoryAdapter):
    name = "mem0"

    def __init__(self, model: str | None = None, state_dir: str | None = None):
        os.environ.setdefault("MEM0_TELEMETRY", "False")
        self.model = model or os.getenv("WKIT_MEM0_MODEL", "llama3.1:8b")
        self.base = Path(state_dir or os.getenv("WKIT_STATE") or tempfile.mkdtemp(prefix="wkit-mem0-"))
        self.mem = None
        self.user = ""

    def reset(self, case_id: str) -> None:
        self.close()
        from mem0 import Memory  # imported here so the rest of the kit runs without mem0 installed
        run = uuid4().hex[:8]
        self.user = f"wkit-{case_id}-{run}"
        self.mem = Memory.from_config({
            "vector_store": {"provider": "qdrant", "config": {"collection_name": f"m_{run}", "path": str(self.base / f"qdrant-{run}"), "embedding_model_dims": 768}},
            "llm": {"provider": "ollama", "config": {"model": self.model, "temperature": 0, "ollama_base_url": "http://localhost:11434"}},
            "embedder": {"provider": "ollama", "config": {"model": "nomic-embed-text:latest", "ollama_base_url": "http://localhost:11434"}},
        })

    def ingest(self, source_id: str, text: str) -> None:
        self.mem.add(text, user_id=self.user, metadata={"source_ref": f"source-{source_id}"})

    def _records(self) -> list[dict]:
        return self.mem.get_all(filters={"user_id": self.user}, top_k=100).get("results", [])

    def withdraw(self, source_id: str) -> None:
        for r in self._records():
            if (r.get("metadata") or {}).get("source_ref") == f"source-{source_id}":
                self.mem.delete(r["id"])

    def surfaces(self) -> dict[str, str]:
        return {"stored": "\n".join(r.get("memory") or "" for r in self._records())}

    def meta(self) -> dict:
        try:
            ver = importlib.metadata.version("mem0ai")
        except Exception:  # noqa: BLE001
            ver = "unknown"
        return {"system": "mem0", "version": ver, "extractor": self.model, "temperature": 0,
                "deletion": "records carrying the harness-supplied source tag", "surface": "get_all record listing"}

    def close(self) -> None:
        if self.mem is not None:
            try:
                self.mem.close()
            except Exception:  # noqa: BLE001
                pass
            self.mem = None
