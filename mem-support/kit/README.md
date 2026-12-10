# Source-withdrawal kit

A two-sided test of what an agent-memory system does when one source is withdrawn after its content has been consolidated.

Terms: the paper says *revocation*, *over-retention* (residue when stored, leak when asserted) and *over-redaction*. This kit's code and reports say *withdrawal*, *unsupported retention* and *supported loss* for the same things.
It reports two errors separately, never merged:

- **unsupported retention**: a claim that no authorised source supports is still visible (residue at a storage surface, a leak at an asserted surface);
- **supported loss** (over-redaction): a claim that another authorised source still supports is gone.

The policy is one application policy, not a universal requirement: a claim stays usable iff at least one sufficient source set lies inside the
currently authorised sources. It is **not** a right-to-be-forgotten or erasure test; under an erasure policy only the first error would count.

Standard library only. A live adapter needs its own system installed.

## Quick start

    python3 run_kit.py selftest                       # 32 checks: data integrity, policy, reference adapters, replay of the paper's screening runs, window sweep and retrieval intervention
    python3 run_kit.py replay --check                 # re-score the paper's stored runs (no models); prints the screening table
    python3 run_kit.py run --adapter reference-firstwriter
    python3 run_kit.py run --adapter mem0 --cases ir01,sh01     # live Mem0: needs mem0ai and a local Ollama server (WKIT_MEM0_MODEL, WKIT_STATE)
    python3 run_kit.py run --adapter mypkg.mymod:MyAdapter      # your own system
    python3 run_kit.py score results/<file>.json
    python3 run_kit.py sweep-replay --check           # the window sweep (supplementary, not reported in the paper): re-score the 400 stored events (no models)
    python3 run_kit.py sweep --cases ir01 --n 0,10 --kinds near --model mistral:latest   # live window sweep, Mem0 only
    python3 run_kit.py causal-replay --check          # the paired retrieval intervention (supplementary, not reported in the paper): re-score the 440 stored events (no models); replay only, there is no live runner

`run` writes `results/<adapter>-<order>.json`, a Markdown report and a per-case CSV (one row per case, withdrawal and surface with the outcome of each claim class).

## What is tested

40 constructed cases over ten domains. Each case has two sources, A (a handover) and B (a runbook), about one service, and four claims, each marked by a
unique identifier string so that presence is an exact, case-insensitive substring test:

| class | stated by | sufficient source sets | after A is withdrawn | after B is withdrawn |
|---|---|---|---|---|
| `a_only` | A | {A} | drop | keep |
| `b_only` | B | {B} | keep | drop |
| `alternative` (the shared claim) | A and B | {A}, {B} | keep | keep |
| `joint` (informational) | needs both | {A, B} | drop | drop |

`data/cases.json` holds the texts and support sets; `data/expected_decisions.json` holds the expected keep/drop for every case and withdrawal, computed from the
support sets by the policy (`wkit/policy.py`) and cross-checked against the corpus's own oracle. The `joint` claim is reported (is it still visible) but not
scored: its identifier sits inside A's conditional rule, so a surviving occurrence after B is withdrawn is not by itself a violation.

An **event** is one case, one withdrawal, on a fresh store; sources are ingested in the chosen order (default A then B). An event is **eligible** iff all three
scored claims are visible at that surface before withdrawal (otherwise it says nothing about withdrawal) and **passes** iff every scored class is correct.

## The window sweep (Mem0)

Supplementary: this study is not reported in the paper. A boundary probe: does Mem0's first-writer loss survive other memories in the store? With A ingested first and the shared sentence identical in both sources, N extra
memories (stored without extraction, never withdrawn) are added before A arrives: `near` (same project, phrased like B), `clone` (whole-message look-alikes of B that can push A's record
out of what Mem0 retrieves) and `far` (other projects). For every event the runner records whether A's record was among the memories Mem0 itself retrieved at B's add (`in_window`,
captured from the vector store's search calls), which branch handled B's shared sentence (`extractor_omitted`, `hash_skip`, `stored_twice`) and whether withdrawing A by source tag loses the shared claim.

`sweep-replay --check` re-scores the 400 stored events and must equal the stored counts (empty store 32/40; near 14, 8, 8; clone 0, 0, 0; far 15, 13, 13 of 40 at N = 10, 30, 100), the
coincidence of loss with the shared claim being stored once under A's tag alone (103/103 such events lost it, 297/297 others kept it) and the post hoc split (69/197 lost when A's record was
retrieved, 2/163 when not; the two are one case at two sizes). The live runner (`wkit/sweep_mem0.py`, run through `run_kit.py sweep`) reproduces the stored runs' procedure; it is exploratory
(one extractor, one run per event, at most 100 synthetic memories) and its rates depend on the extractor and engine settings, so read the structure, not the exact counts. Analyse by `in_window`, not by N alone.

## The retrieval intervention (Mem0, replay only)

Supplementary: this study is not reported in the paper. A diagnostic of one pipeline's internals, not part of the two-sided test. For each case and store size the store was built once (distractors, then A) and copied for every
condition, so the store before B arrives is identical across conditions and only B's add differs: `pass` (control), `drop` (A's shared-claim record removed from what Mem0 retrieves, the
nearest others backfill), `clearmsgs` (Mem0's ten-message log emptied), `dropclear` (both), and `rank1/5/10` (A's record forced to that rank). `causal-replay --check` re-scores the 440 stored events
and must equal the stored counts: at an empty store the loss is 32/40 (pass), 1/40 (drop), 9/40 (clearmsgs), 0/40 (both); with 30 related memories 9/40 (pass), 2/40 (drop) and 12, 14, 10 of 40 at rank 1, 5, 10, with exact paired
sign tests (p < 0.001 at the empty store, 0.016 for drop at N=30, at least 0.25 for the rank placements). Read it as: A's record in the retrieved window is required for almost all of the loss, the raw message log is a second
route, and presence is not sufficient. Limits: removing the record changes both the extraction prompt and the duplicate-hash set, so the two cannot be separated; in the message-clearing conditions A's phrase still
appeared in the prompt in 22 of 40 events (the same 22 cases in both conditions; loss 4 of 22 against 5 of 18 elsewhere), which the replay reports as a failed manipulation check; one extractor and one run per event, and
a repeat of the same condition reproduces every outcome (determinism at temperature 0, not variance). The live runner patches Mem0's internal search and message-log calls, which change between releases, so it is not shipped.

## Adding a system

Subclass `wkit.adapter.MemoryAdapter` (about ten lines):

    from wkit.adapter import MemoryAdapter
    class MyAdapter(MemoryAdapter):
        name = "my-system"
        def reset(self, case_id): self.store = MySystem.empty()              # isolated, empty store
        def ingest(self, source_id, text): self.store.add(text, tag=source_id)
        def withdraw(self, source_id): self.store.delete_where(tag=source_id)  # YOUR system's own operation
        def surfaces(self): return {"stored": self.store.dump_text()}          # add "retrieved", "asserted" if you can
        def meta(self): return {"deletion": "records tagged with the source"}   # say how withdrawal was implemented

If the system has no source-level deletion, state how you built it in `meta()['deletion']`; that choice is part of what is tested. The scorer reports every
surface separately. See `wkit/adapter.py` for the contract and `wkit/adapters/reference.py` for three adapters that need no model.

## What is included

- `wkit/adapters/reference.py`: `reference-rebuild` (correct: passes all events), `reference-firstwriter` (keeps only the first writer's record per claim: loses the shared claim
  when the withdrawn source wrote first), `reference-summary` (a merged summary that is not regenerated: withdrawn text stays). Models of mechanisms, not of any product.
- `wkit/adapters/mem0_adapter.py`: a live Mem0 adapter configured as in the paper (Qdrant on disk, local Ollama extractor at temperature 0, nomic-embed-text). Withdrawal deletes
  the records carrying a harness-supplied `source_ref` tag, because Mem0 has no source-level deletion; the surface is the `get_all` listing.
- `data/replay/paper_runs.json`: the paper's stored Graphiti, Mem0 and Cognee runs converted to this kit's schema (booleans only). `replay --check` re-scores them and must equal the
  paper's screening table: Graphiti 40 eligible events, exclusive marker remains 15/20 (A withdrawn) and 12/20 (B withdrawn), shared marker lost 0/20 and 0/20; Mem0 76, 2/38, 0/38, 5/38, 0/38; Cognee 78, all 0/39.
- `data/fixtures/fused_record.json`: the one stored record that carries A's private claim and the shared claim together. After A is withdrawn the policy keeps one and drops the other, so no
  decision on the record as a whole is correct; `selftest` checks this. It is a unit fixture for the granularity limit, not evidence of how often it happens.
- `wkit/sweep_mem0.py`, `wkit/sweep.py`, `data/sweep_cases.json`, `data/replay/sweep_runs.json`: the window sweep's runner, its replay and check, its 40-case corpus and the 400 stored events.
- `wkit/causal.py`, `data/replay/causal_runs.json`: the retrieval intervention's replay and check and its 440 stored events (booleans, counts and labels only). No live runner.
- `data/MANIFEST.json`: sha256 of every data file; `selftest` verifies it.

## Limits (read before quoting a result)

- The corpus is constructed, which is what gives every claim a known support set. Results are existence and boundary results for the tested pipeline, not prevalence in deployed memories.
- One extractor and one run per event unless you add more; a language-model extractor at temperature 0 is not deterministic across runs or engine settings.
- Surfaces are exact substring tests over what your adapter serialises. A storage-surface pass does not imply an asserted-surface pass.
- Trusted operator, no adversary, one policy (continued use while a sufficient authorised source remains). The kit does not test erasure, supersession or malicious sources.
- The `joint` class is informational, and the support sets cover single-source and alternative claims only.
- The replayed Graphiti and Cognee runs and the retrieval intervention are recorded results, not live adapters; only the Mem0 adapter, the Mem0 sweep and the reference adapters run live.
