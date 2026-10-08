# Sweep analysis plan and claim boundaries (written BEFORE the sweep results were read)

Written 2026-10-07 while `run_sequence.py --full` was running (about 7 of 400 events done). INTERNAL: exclude from any anonymised artifact.
Method: the constructive-adversarial scoping skill (contract and coordinate, cheapest kill, adversarial pass, repair, smallest surviving contribution).
Purpose: fix, before the results exist, which outcome supports which claim, what must be narrowed, and what is NOT claimed, so the paper does not drift
toward whatever the numbers turn out to be. This plan does not promise a Strong Accept; it removes the claims a careful referee would reject.

## 0. Data seen before this plan (disclosure)
The 4 smoke events and the first 7 sweep events, all case `ir01`, were read. They showed: N=0 loses the shared claim (extractor omitted it);
near N=30, far N=30 and clone N=30 each stored the shared claim twice with no loss; clone pushed A's record out of the retrieved ten, near and far did not.
One case, one run: no thresholds below were set from these. They come from the paper's existing numbers (order cohort 28/40, logged ingestion 34/40, filtering 29/40 on mistral; common corpus 5/38 on llama3.1:8b).
Run configuration (fixed for the whole sweep, recorded in `RUN-LOG.md`): local Ollama 0.40.0 with `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`, mistral:latest 6577803a, nomic-embed-text 0a109f42, mem0ai 2.0.18, one run per event.

## 1. Decision and budget
Decision: which sentences about the Mem0 loss may stay in the abstract, introduction and Section 4, and which must be narrowed. Reversible (text only). Effort: one session, no new literature search here.

## 2. Contract and coordinate (what is actually measured)
- Notion: claim-level eligibility under the sufficient-support policy keep(c, L) (Eq. 1 of the paper). Withdrawal is by harness-supplied source tag over Mem0's representation.
- Model: trusted operator, no adversary, cooperative reader; constructed 40-case corpus; A ingested first; local extractor mistral:latest at temperature 0, one run per event.
- What the sweep can show: an existence-and-boundary result about when the first-writer loss occurs as other memories accumulate (at most 100 distractors).
- What it cannot show: prevalence in deployed stores, behaviour of other extractors or Mem0 versions, or large-store behaviour (N=100 is small).

## 3. Cheapest kill (already the sweep itself)
Kill candidate for the Mem0 headline: "the loss is an artifact of a nearly empty store." The sweep is that test. A second cheap kill is already in the stored data: in the logged ingestion 20 of the 34 losses are extractor omission, only 14 are the hash skip, so the mechanism is add-time duplicate suppression (extractor instruction plus hash check), not "deduplication" in the narrow sense. The paper's Section 4.2.2 already reports both branches; contribution 2 and the subsection title say "deduplication" and should say "add-time duplicate suppression".

## 4. Pre-registered analysis
Unit: one event = (case, kind, N). Eligible = all three identifiers present before withdrawal. Report every denominator. Never pool across kinds.
Kinds: none (N=0 baseline), near, clone (look-alikes of B's whole message), far (other projects). N in {10, 30, 100}. `far` is the control for distraction without a window change.
Outcomes: loss rate (shared claim absent after deleting A's records), branch distribution (extractor_omitted, hash_skip, stored_twice), and `in_window` (A's record among the memories Mem0 itself retrieved at B's add).
Intervals: Wilson 95%. No other statistical test. No cells or contrasts beyond those below. Single run per event: say so.

Baseline reproduction criterion (checked first): the `none` row's loss rate has a Wilson interval overlapping the order cohort's 28/40 interval [55%, 82%].
If it does not, the sweep is reported as a standalone experiment, the comparison with 28/40 is withheld, and the Ollama settings become the first suspect (see section 7, arm S1).

Primary contrast: for each kind, the loss rate at N=100 versus the `none` baseline. A kind is "attenuated" at N=100 when its point estimate lies below the lower Wilson bound of the baseline; otherwise "not attenuated".
Secondary: within each cell, loss rate by `in_window` and the branch distribution. Descriptive only.

## 5. Outcome to claim mapping (decided now)
| Pattern at N=100 | Reading | What the paper may say | What must change |
|---|---|---|---|
| near, far, clone all not attenuated | the loss does not depend on store size up to 100 | "persists as unrelated and related memories accumulate (to 100)". Keep 28/40 as the controlled headline | add the boundary "up to 100 distractors, one extractor" |
| near and far attenuated, clone not or also | any extra memories change the extractor's behaviour, independent of the window | loss is conditional on a sparse context; the structural diagnosis (attribution is stored, support is not) stands | abstract must say "in small stores"; drop any wording implying general prevalence; Section 4.2.2 reports distraction, not window exit, as the cause |
| only clone attenuated and out of window (`in_window` False) | the loss needs A's record to be surfaced at B's add | state the boundary condition: loss occurs when the first writer's record is within Mem0's retrieved neighbours | mechanism sentence gains "when A's record is retrieved"; note `clone` also altered extraction content |
| mixed or unclear | no stable boundary at this scale | report the table as exploratory, claim only the N=0 existence result | do not state a boundary |
Whatever the pattern: a loss-free "stored twice" event is correct by redundant storage, not by recording support. State that, and do not present it as Mem0 tracking support.

## 6. Claim register (boundary, evidence class, what is NOT claimed)
| Claim | Evidence class | Boundary | Not claimed |
|---|---|---|---|
| C1 A two-sided, support-controlled withdrawal test (residue and supported loss, reported separately) | definition plus constructed corpus | trusted operator; the stated retention policy only | other policies (supersession, erasure); prevalence |
| C2 Mem0 loses a claim two sources state when the first writer is withdrawn | observed experiment, existence result | source-tag deletion over Mem0 2.0.18; mistral at T=0; identical shared sentence in the controlled cohort; the sweep sets the size boundary | native revocation; Mem0 users in general; other extractors (llama gave 5/38) |
| C3 Mechanism: add-time duplicate suppression (extractor omission or hash skip) | observed, code-path and branch log | as C2 | "deduplication" alone; any specific fraction beyond the logged 20/14 of 34 |
| C4 Graphiti keeps withdrawn text in shared summaries | observed at the stored surface (stores not in the repo: not reproducible from the artifact) | graphiti-core 0.29.3; 20 of 40 eligible cases (all `fa` cases excluded) | other Graphiti versions; every domain |
| C5 A reader asserts that text when summaries are served | observed, annotation-sensitive | 11 (initial) to 14 (same-author retest) of 35; summary-serving retrieval only | a stable leak rate; adversarial readers |
| C6 Supplying ground-truth support removes the Mem0 loss | intervention, near-tautological | tests the attribution diagnosis only | a repair; that support can be inferred; the recovery check says it is not recoverable from the note |
| C7 Decision sufficiency and realizability | formal, necessary conditions, admitted not new | stated model | novelty of the principle; sufficiency |
| C8 Cognee shows neither failure at its retrieved surface | observed, weakest | access control off, stores not inspected | that Cognee is correct |
Novelty is claimed only at the exact contract: executed source withdrawal on shipped stores, a support-controlled corpus, both error directions. At the observation level the Mem0 behaviour was located earlier by an independent static review (cited); our addition is the executed, order-controlled demonstration and its boundary. A dated recency search (last 24 months, arXiv and ePrint) has NOT been run and could reverse the novelty conclusion; it is the next probe.

## 7. Guardrails
- No change to `run_sweep_window.py` or the corpus during or after the run to improve a pattern. A genuine bug fix is logged (commit hash), only the affected cells are rerun, and the deviation is disclosed.
- The Ollama settings stay fixed for the whole sweep. Sensitivity arm S1 (rerun only the `none` row, 40 events, under default Ollama settings) is DEFERRED by the run policy (`RUN-POLICY.md` D1). It is run only if the baseline reproduction check in section 4 fails, or if the user says there is time.
- `clone` changes extraction content (spurious "no longer active" facts were seen). Report that next to any `clone` number.
- Report errored or ineligible events. Never drop them silently.
- The Wilson intervals, not the point estimates, carry the prose. The wording tracks the interval.

## 8. Kill criteria for the paper's Mem0 positioning
The Mem0 claim is narrowed (not abandoned) if: the baseline fails to reproduce (section 4); or near and far attenuate (section 5, row 2). It is dropped from the abstract's headline numbers if: an independent rerun with default Ollama settings does not reproduce a loss rate near 28/40 (S1).

## 9. What else a Strong Accept needs (not guaranteed by anything here)
Fix Table 7 and the retest denominator (the data is in `src/analysis/out/REPORT.md`); a blinded second annotator on the Graphiti post-deletion probes; demote the oracle result or add a non-oracle baseline; an anonymised, runnable artifact; get to the SAC page limit; run the recency search. A referee-style assessment before this plan was: weak accept to borderline.

## 10. Amendment 1 (same day, before any result was read)
The user set a run policy: only runs required for the Strong Accept target are run; anything that could change the paper's content or baseline is noted and deferred (`src/runs/RUN-POLICY.md`). Effect on this plan: the full sweep (R1) continues unchanged; S1 and every other arm named here are deferred.

## 11. Branch ledger
| Branch | Status | Could it reverse the conclusion? |
|---|---|---|
| Recent preprint occupying the exact contract | OPEN, not searched | yes (novelty) |
| Other extractors (llama3.1:8b, a larger model) on the sweep | OUT OF SCOPE by the local-only decision | would widen, not reverse |
| Engine-setting sensitivity (S1) | OPEN, optional after the sweep | yes (headline robustness) |
| Larger stores (N above 100) | OPEN, future work | would extend the boundary |
| Graphiti analogue of the sweep | OUT OF SCOPE | no |

## 12. Addendum 2: causal retrieval-intervention test (written BEFORE it was run; user said go on 2026-10-08)
Mechanism read from the installed Mem0 2.0.18 (`memory/main.py`, `_add_to_vector_store`, lines 915 to 1030): at the second add, (1) `vector_store.search(..., top_k=10)` returns the ten nearest memories; they go into the extraction prompt AND their hashes form the duplicate set; (2) separately, `db.get_last_messages(scope, limit=10)` feeds the extractor the last ten RAW messages, which include A's original text. So there are two routes by which A's content can reach the second add: the retrieval route and the raw-message route.
Design. For each case and store size, build the store ONCE (distractors, then A), close it, and copy the on-disk store (Qdrant directory and history database) for every condition, so the store before B arrives is identical across conditions; only B's add differs, by an intervention on what Mem0 receives. Same sources, extraction prompt, extractor (mistral:latest, temperature 0), surface (get_all) and branch classification as the sweep. Interventions apply only during B's add:
- pass: no intervention (control).  drop: remove A's shared-claim records from the search results and backfill with the next-nearest memories (the window stays ten).  clearmsgs: `get_last_messages` returns nothing.  dropclear: both.  rank1, rank5, rank10: place A's shared-claim record at that rank among the ten (the rest filled by the nearest other memories).
Conditions: N=0 store: pass, drop, clearmsgs, dropclear, plus a second run of pass and drop (run-to-run noise); N=30 near store: pass, drop, rank1, rank5, rank10. 40 cases each, so 440 B-adds. One run per event; the Ollama settings are those of the sweep.
Manipulation checks recorded per event: whether A's shared-claim record was in the list Mem0 received, whether the extraction prompt contained A's raw text, and a hash of the pre-B store (must be identical across conditions of a case and size).
Unit and tests. Paired by case (the store is shared). Primary comparisons at N=0, eligible events whose base store holds an A-tagged record of the shared claim: drop versus pass; clearmsgs versus pass; dropclear versus pass. Exact two-sided binomial (sign) test on the discordant pairs, alpha 0.05, descriptive; Wilson intervals for rates. Secondary at N=30: each rank condition and drop versus pass, and rank10 versus rank1. Noise: pass versus its repeat.
Decision rules (fixed now):
- Retrieval route involved: loss(drop) is lower than loss(pass) by at least 20 percentage points with p below 0.05.
- Raw-message route involved: the same for clearmsgs versus pass.
- Both routes: both of the above, and dropclear is the lowest of the four.
- Neither alone is the cause if dropclear is not lower than pass by 20 points: then suppression comes from something else in the prompt (the extractor's own instruction), and the paper must not say retrieval determines it.
- A rank effect is claimed only if rank10 differs from rank1 at p below 0.05; otherwise report the rates without a trend.
- If pass versus its repeat disagree on more than a quarter of the cases, call every difference noisy and say so.
What this can and cannot show: the intervention changes what Mem0 is given, not Mem0's code; it tests whether those inputs matter for this extractor on these 40 cases. It does not show the effect for other extractors, stores, or versions.
