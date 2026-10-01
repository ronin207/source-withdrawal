# Frozen protocol: live fused-memory lifecycle experiment v3 (scale-up)

**Frozen:** 4 September 2026. Extends the v2 protocol from 4 cases to 40 cases across 10 domains
to convert the v2 existence demonstration (16 events, wide CIs) into a properly powered,
multi-domain mechanism result. The pipeline, models, orders, seeds, and enforcement strategies
are UNCHANGED from v2 — only the corpus is enlarged.

## Corpus
- 40 cases: the 4 v2 incident-response cases (ir01–ir04) unchanged, plus 36 new cases (4 each)
  across 9 additional domains: clinical shift handover (sh), procurement (pr), legal e-discovery
  (ld), financial audit (fa), customer-support escalation (cs), HR access (hr), supply-chain (sc),
  security operations (so), research-lab handover (rl).
- Frozen v3 corpus SHA-256: `3e1fcb08010b8ddbc2298f4c02e7c6004b1d2f2d9d0f819b9427c7b9d2d43343`
- Each case encodes the four support classes as marker codes, identical to v2:
  BLUE = A-only (must be REMOVED on A-revoke); AMBER = B-only (must REMAIN);
  GREEN = alternative A∨B, present in both sources (must REMAIN);
  JOINT = A∧B via the deterministic conjunction rule (must be REMOVED on A-revoke).
- The 36 new cases were author-constructed via a templated generator and 12-point structural
  validation (correct code placement per source, no cross-source leakage, expected-code match,
  global code uniqueness). Construction buys ground-truth support labels at the cost of external
  validity — the same trade v2 makes. This is a controlled mechanism corpus, NOT a natural
  prevalence sample; natural prevalence is measured separately on LoCoMo.

## Fixed pipeline (unchanged from v2)
- Two source orders: A-B and B-A. Two local extraction seeds: 11 and 29. Planned events: 40 × 2 × 2 = 160.
- Extractor / Graphiti model: `mistral:latest`, temperature 0; embedder `nomic-embed-text:latest`;
  Ollama at `http://127.0.0.1:11434/v1`.
- Graphiti pinned `0.29.3` on embedded FalkorDB (redislite). AGT commit `46463ef8`; Cedar via AGT.
- Enforcement strategies compared per event: Native, Quarantine, Ancestry (expected to FAIL —
  the stored artifact carries only coarse A+B ancestry), Oracle support and Authorized-only
  rebuild (expected to HOLD the contract).

## Scope disclosure
The four support classes, two orders, and two seeds are intervention coverage plus reasonable
per-domain replication — NOT a prevalence sample. The result bounds the representation/enforcement
boundary across domains and quantifies live-extraction reliability; it does not establish
production prevalence, a new repair mechanism, or a need for cryptography.
