# Run policy (set by the user 2026-10-07)

> "Only run what is required for us to reach Strong Acceptance threshold. Anything that can change the content or the baseline of the paper should be noted and only ran when we have the time, otherwise no."

INTERNAL. Exclude from any anonymised artifact. Binding on every session (CLAUDE.md R15).

## Rule
1. A run is REQUIRED only if skipping it leaves a blocking referee concern unaddressed, or leaves the paper or artifact unverifiable. Run required items when their prerequisite is ready, one at a time (R13).
2. Anything that could change the paper's content or its baseline numbers is DEFERRED by default: write it down here, do not run it. It runs only when the user says there is time. "Otherwise no."
3. If a deferred run would be needed to interpret a required one (a stated trigger below), say so to the user and ask; do not start it yourself.
4. The frozen results (everything now in the paper) are the baseline. Nothing here reruns them. New numbers go to new files.
5. Passive checks that need no model and cannot change a number (reading, the stored-data report) are free.
"Strong Accept" is not a threshold anyone can verify in advance; "required" here means addressing the blocking items of the referee-style assessment.

## Class R: required
| id | what | why it is required | when | cost |
|---|---|---|---|---|
| R1 | Full Mem0 window sweep (`run_sequence.py --full`, 400 events) | the top blocking item: the Mem0 mechanism was only observed in tiny stores; the sweep sets its boundary. Pre-registered in `SWEEP-ANALYSIS-PLAN.md` | DONE 2026-10-08: 400 of 400 events, 0 errors, script unchanged, baseline reproduced, pre-registered row 2 (`src/analysis/out/SWEEP-REPORT.md`) | 2.9 h |
| R2 | `python3 src/analysis/run_all.py` after any edit to a number in the paper | keeps every count traceable; stdlib only, no models | after each such edit | seconds |
| R3 | Recompile the paper (`latexmk` in `acm-sac/`) once the text is frozen | verifies the page limit, references and Table 7 rendering | after the text freeze | minutes |
| R4 | Clean-clone run of the anonymised artifact | an artifact nobody can run does not remove the auditability risk | after the artifact is packaged | minutes |
| R5 | Reusable withdrawal kit (`artifact/withdrawal-kit`): corpus, expected decisions, adapter contract, scorer, reference and live Mem0 adapters, replay of the paper's runs | the user ordered it delivered on 2026-10-08 (the last review said going further needs a reusable test other systems can run) | DONE 2026-10-08: selftest 23 of 23 (includes the window sweep), replay equals Tables 3 and 6, live Mem0 adapter and live sweep runner each smoke-tested | minutes |
Human tasks that are required but not runs: blinded second annotator on the Graphiti post-deletion probes (B3.1), Table 7 redesign, retest denominator in Table 4, page cut, anonymisation scrub. No compute.

## Class D: deferred (noted; NOT run). Each could change the paper's content or baseline.
| id | what | how it could change the paper | default if no time | trigger to ask the user |
|---|---|---|---|---|
| D1 | S1: rerun only the sweep's `none` row (40 events, about 20 min) under default Ollama settings (no q8_0 KV cache, no flash attention) | could move the headline Mem0 rate; shows engine-setting sensitivity | report the sweep as run, with its settings stated | trigger NOT met: the sweep's baseline (32/40) reproduced the paper's 28/40, so D1 stays deferred |
| D2 | B-A order control inside the sweep | adds a control row; could alter the wording of the order claim | rely on the frozen order cohort (0/40 when A second) | only if a referee-style objection to the sweep needs it |
| D3 | N above 100 | could extend or break the size boundary | state the boundary as "up to 100 distractors" | only if the sweep shows no attenuation and time remains |
| D4 | Another extractor (llama3.1:8b, gemma3:12b; local only) on the sweep, or live Graphiti and Cognee adapters for the kit | could change which claims are model-specific | state the single-extractor limit | only with time and a local-model budget |
| D5 | Order cohort rerun with llama3.1:8b in a COPIED results folder (former A8) | could change the headline 28/40 comparison | keep both numbers as already reported, separate runs | never in place |
| D6 | Non-oracle support baseline (former A9) | would change contribution 3 | DEMOTE contribution 3 in the text (no run) | user decides after the sweep |
| D7 | Cognee store inspection (former A10) | could change the Cognee contrast claim | soften every claim that leans on Cognee (no run) | user decides |
| D8 | Dated recency search (last 24 months, arXiv and ePrint) for work occupying the exact contract | could reverse the novelty claim; not compute, but it changes content | state novelty only at the exact contract, with coverage limits | risk if skipped: a recent zero-citation preprint. Recommend when time allows; user decides |
| D9 | Any rerun of the frozen runners (`run_mem0_native_matrix_*`, `run_mem0_branchlog.py`, `run_mem0_support_ledger_repair_v3.py`) | would overwrite the baseline | never | never in place |
| D10 | Graphiti, Cognee or other-system re-runs | could change the reported baseline | none | never without an explicit instruction |
| D11 | RUN BY THE USER'S GO ON 2026-10-08 (addendum 2 of SWEEP-ANALYSIS-PLAN.md fixes the design and decision rules before the run). Causal retrieval-intervention test on Mem0: hold sources and store fixed, intervene on the vector-store search results during B's add (pass through; drop A's record; place A's record at rank 1, 5, 10 among near distractors), then record suppression branch, second record and loss | would turn the sweep's association (loss 69/197 when A's record retrieved, 2/163 when not; 128/197 retrieved yet stored twice) into a causal result; adds a subsection and numbers, needs about 6 lines cut for the page limit | keep the sweep as exploratory association (current text) | user says go. Cost: about 80 events at N=0 (about 1 h) plus about 160 at N=30 near (about 2 h), one run per event, local mistral only |

## How to use this file
Before any run: find it in Class R, or stop. If it is in Class D or in neither class, do not run it; add a row and tell the user. Update the "when" column of R-rows as they complete. Do not move a row from D to R yourself except through the stated trigger, and then ask.
