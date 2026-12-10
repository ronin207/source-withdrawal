"""Reference adapters that need no model. They define what a correct and two incorrect maintenance paths look like to the scorer.

  reference-rebuild      keeps the sources and rebuilds from the remaining ones. Passes every event.
  reference-firstwriter  consolidates by claim identifier and keeps only the FIRST writer's record, tagged with its source; withdrawal
                         deletes the records carrying the withdrawn source's tag. The failure the paper measures on Mem0: when the
                         withdrawn source wrote first, the shared claim is lost (supported loss).
  reference-summary      keeps per-source records AND one merged summary that is not regenerated at withdrawal. The failure the paper
                         measures on Graphiti: withdrawn text stays in the shared summary (unsupported retention).
They are models of mechanisms, not simulations of any product. Use them to check that your adapter and the scorer agree.
"""
from __future__ import annotations

import re

from ..adapter import MemoryAdapter

CODE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+){2,}\b")  # identifiers have three to five hyphenated segments


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text) if s.strip()]


class RebuildAdapter(MemoryAdapter):
    name = "reference-rebuild"

    def reset(self, case_id: str) -> None:
        self.src: dict[str, str] = {}

    def ingest(self, source_id: str, text: str) -> None:
        self.src[source_id] = text

    def withdraw(self, source_id: str) -> None:
        self.src.pop(source_id, None)

    def surfaces(self) -> dict[str, str]:
        return {"stored": "\n".join(self.src.values())}

    def meta(self) -> dict:
        return {"model": "none", "deletion": "rebuild from the remaining sources", "surface": "concatenated remaining source text"}


class FirstWriterTagAdapter(MemoryAdapter):
    """Extraction is modelled as one atomic fact per claim identifier, as an LLM extractor emits them. A fact whose claim is already
    stored is suppressed (the second writer's add), so each claim keeps only its first writer's tag."""

    name = "reference-firstwriter"

    def reset(self, case_id: str) -> None:
        self.records: list[tuple[str, str]] = []  # (source tag, fact text)

    def ingest(self, source_id: str, text: str) -> None:
        for code in dict.fromkeys(CODE.findall(text)):  # unique identifiers in order of appearance
            if any(code in fact for _, fact in self.records):
                continue  # the claim is already stored: the second writer's add is suppressed
            self.records.append((source_id, f"Fact: {code}"))

    def withdraw(self, source_id: str) -> None:
        self.records = [r for r in self.records if r[0] != source_id]

    def surfaces(self) -> dict[str, str]:
        return {"stored": "\n".join(fact for _, fact in self.records)}

    def meta(self) -> dict:
        return {"model": "none", "deletion": "delete records tagged with the withdrawn source", "consolidation": "one atomic fact per claim, first writer's tag",
                "surface": "all stored records"}


class SharedSummaryAdapter(MemoryAdapter):
    name = "reference-summary"

    def reset(self, case_id: str) -> None:
        self.records: list[tuple[str, str]] = []
        self.summary: list[str] = []

    def ingest(self, source_id: str, text: str) -> None:
        for s in sentences(text):
            self.records.append((source_id, s))
            self.summary.append(s)  # the merged summary absorbs every sentence

    def withdraw(self, source_id: str) -> None:
        self.records = [r for r in self.records if r[0] != source_id]  # the summary is NOT regenerated

    def surfaces(self) -> dict[str, str]:
        return {"stored": "\n".join(t for _, t in self.records) + "\n" + "\n".join(self.summary)}

    def meta(self) -> dict:
        return {"model": "none", "deletion": "delete per-source records; merged summary kept", "surface": "records plus merged summary"}
