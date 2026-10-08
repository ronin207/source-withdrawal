"""The adapter contract: everything a memory system must expose to be tested.

One event = one case, one withdrawal, on a FRESH store:
    adapter.reset(case_id)             start an isolated empty store
    adapter.ingest("A", text_of_A)     ingest sources in the requested order (the system consolidates however it does)
    adapter.surfaces()  -> before      read what the system exposes (see below)
    adapter.withdraw("A")              the system's OWN withdrawal operation for that source
    adapter.surfaces()  -> after

surfaces() returns {surface_name: text}. The text is everything visible at that surface, serialised; the kit tests each claim
identifier as a case-insensitive substring. Use one surface per level you want judged, for example:
    "stored"     the records or graph content that remain in the store (a storage-level residue test)
    "retrieved"  what a retrieval call returns for a query that targets the claim
    "asserted"   an answer an agent gives from the memory (a leak test, needs your own reader)
The scorer reports every surface separately. "stored" alone is a valid minimal adapter.

If your system has no source-level deletion, say how you implemented withdrawal in meta()['deletion'] (the paper's Mem0 run
deletes records carrying a harness-supplied source tag). That choice is part of what is being tested; report it.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class MemoryAdapter(ABC):
    name = "adapter"

    @abstractmethod
    def reset(self, case_id: str) -> None: ...

    @abstractmethod
    def ingest(self, source_id: str, text: str) -> None: ...

    @abstractmethod
    def withdraw(self, source_id: str) -> None: ...

    @abstractmethod
    def surfaces(self) -> dict[str, str]: ...

    def meta(self) -> dict:
        return {}

    def close(self) -> None:
        return None
