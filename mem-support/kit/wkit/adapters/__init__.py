"""Adapter registry. A custom adapter is given as 'package.module:ClassName' (the class must subclass wkit.adapter.MemoryAdapter)."""
from __future__ import annotations

import importlib

from ..adapter import MemoryAdapter
from .reference import FirstWriterTagAdapter, RebuildAdapter, SharedSummaryAdapter

BUILTIN = {
    "reference-rebuild": RebuildAdapter,
    "reference-firstwriter": FirstWriterTagAdapter,
    "reference-summary": SharedSummaryAdapter,
}


def get_adapter(spec: str) -> MemoryAdapter:
    if spec in BUILTIN:
        return BUILTIN[spec]()
    if spec == "mem0":
        from .mem0_adapter import Mem0Adapter  # lazy: needs mem0ai and Ollama
        return Mem0Adapter()
    if ":" in spec:
        mod, cls = spec.split(":", 1)
        obj = getattr(importlib.import_module(mod), cls)()
        if not isinstance(obj, MemoryAdapter):
            raise SystemExit(f"{spec} is not a wkit.adapter.MemoryAdapter")
        return obj
    raise SystemExit(f"unknown adapter {spec!r}; built-ins: {sorted(BUILTIN) + ['mem0']}, or 'package.module:ClassName'")
