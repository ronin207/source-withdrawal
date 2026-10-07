# HANDOFF for the next Claude session

Written 2026-10-07 by the previous Claude Code session. INTERNAL: exclude from any anonymised artifact (CLAUDE.md R7).
Read `CLAUDE.md` first (standing rules R1 to R14). This file is the state and the plan. Where this file and the user's latest message disagree, the user wins.
Memory under `~/.claude/` is machine-local and may not exist where you are; treat this file as the source of truth for what was done.

## 0. First ten minutes (do in this order)
1. Read `CLAUDE.md`, then this file. Do not start work from memory of earlier chats; you have none.
2. `git status -sb && git log --oneline -12` (expect branch `prep/home-run` with the work; `main` untouched until the user merges).
3. Ask the user which machine this is and whether Ollama and Python 3.12 are available. This laptop-side machine had no Ollama, no `src/envs/`, Python 3.14.
4. Do NOT run anything that spends time or writes results until the user says go (R2, R13). The first command to propose is the preflight (section 3, step 1).
5. If the user asks for status, answer from section 1 and 5; do not re-derive facts listed in section 7.

## 1. STATE (machine-readable)
```yaml
handoff_version: 1
written_utc_date: 2026-10-07
phase: pre-run            # next phase: home session runs the Mem0 window sweep, then paper revision
branch_with_work: prep/home-run   # created by the previous session; main left untouched; remote is private
real_stack_runs_done: false       # nothing below was ever run against real Mem0/Ollama in this workstream
tested_on_stub_only: [src/mem0-cohorts/run_sweep_window.py, src/prep/run_sequence.py (gates FAIL/STOP/OK, exit codes), src/prep/preflight.py (failure path)]
tested_on_stored_data: [src/analysis/run_all.py]   # result: 73 PASS, 0 MISMATCH, 0 ERROR, 2 NOT-COMPUTABLE
paper:
  title: "Source Withdrawal in Consolidated Agent Memory"
  venue: "ACM SAC 2027 (April 5-9, 2027, Gwangju); submission deadline NOT checked"
  main_tex: "acm-sac/ACM SAC template.tex"
  last_compiled_pages: 9           # PDF from the log of an earlier compile; SAC limit believed 8, CFP NOT checked
  abstract_words: 247              # house target 150-200
  documentclass_anonymous_option: true
  author_block: "uncommented in the source by the user; PDF stays anonymous only while the anonymous option is on"
  user_uncommitted_edits_at_handoff: "abstract, intro and conclusion rewritten around two necessary conditions; author block enabled (the previous session committed these in two separate commits at the user's request)"
setup:
  models_local_only: true
  gateway_litellm: dropped_by_user   # do not use (R4)
  pinned_models: {mistral:latest: 6577803a, nomic-embed-text:latest: 0a109f42, llama3.1:8b: 46e0c10c, gemma3:12b: f4031aab}
  pinned_libs: {mem0ai: 2.0.18, graphiti-core: 0.29.3, cognee: 1.5.2}
  python: "3.12 (paper envs were 3.12.13)"
user_decisions_made:
  - "stay on the same local setup as the paper; no litellm, no organisation API key"
  - "commits and pushes carry no Claude attribution"
  - "code executions strictly sequential; everything else parallel"
open_decisions_for_user:
  - "contribution 3 (support oracle): add a non-oracle baseline or demote it"
  - "what to cut to reach the SAC page limit"
  - "who is the blinded second annotator for the Graphiti post-deletion probes"
  - "Cognee: inspect its stores or soften the claims that lean on it"
  - "optional: rerun the Mem0 order cohort with llama3.1:8b in a COPIED results folder"
  - "whether to include the sweep result in the paper and how to narrow the abstract if the effect only holds in-window"
  - "SAC deadline, page limit, anonymity and artifact rules (read the CFP)"
```

## 2. What happened (chronological, short)
1. User asked for a blind-referee assessment plus the advisor-style pre-review (`anthropic-skills:kentaroh-paper-review`). Result: referee weak accept / borderline (low-to-medium confidence). Blocking items: Mem0 mechanism untested at realistic store size; Graphiti answer-surface count (11 vs 14 of 35) is single-author and unstable; page count 9. Many should-fix and polish items (section 5).
2. User supplied three rounds of outside feedback (pasted). Agreed points: fix Table 7 (positioning table); report the retest denominator; reframe as necessary conditions, not new theory; make a reusable two-sided withdrawal test kit; blinded second annotator (not "independent"); make the one fused Mem0 record auditable; run a distractor sweep for the Mem0 window; make the policy explicit per test case; do not add another system.
3. Previous session proposed nine commit batches for the user's manuscript edits (the user ran them; messages `add:` / `refactor:`), then audited `src/`, found it is an evidence package not a runnable kit, and built: `src/prep/` (preflight, driver, setup, runbook, checklist), `src/mem0-cohorts/run_sweep_window.py`, `src/analysis/` (stored-data checks), a root `.gitignore`, this handoff, `CLAUDE.md`.
4. User decided to stay on the same local setup (no LiteLLM / org key).

## 3. NEXT ACTIONS (ordered; every code execution is sequential and gated)
Home machine, repo root, branch `prep/home-run`:
1. `bash src/prep/setup_home.sh`   (mem0 env + `mistral:latest` + `nomic-embed-text`; `--all` adds graphiti/cognee envs and llama/gemma).
   Gate: no error; `ollama list` shows the two models.
2. `python3 src/prep/run_sequence.py`   (steps 0 to 4; add `--allow-digest-drift` ONLY if the user accepts a changed Ollama tag; the digest is then logged).
   Gate: exit 0 and "Gate passed". Show the user the step-4 output.
3. `python3 src/prep/run_sequence.py --full`   (adds the 400-event sweep; resumable by rerunning the same command).
   Gate: exit 0; read `src/mem0-cohorts/results/sweep/summary-mistral-latest.json` and `*-in_window*` columns. Do not tune afterwards (R10).
4. In parallel with any of the above (no execution): paper and artifact tasks in section 5, only as the user asks (R2, R3).
5. After the sweep: update the paper's Mem0 claims by the actual result (section 6, last decision), recompile (`latexmk` in `acm-sac/`), recheck page count, rerun `python3 src/analysis/run_all.py`.

## 4. GATE / EXIT-CODE TABLE for `run_sequence.py`
| exit | meaning | do |
|---|---|---|
| 0 | done, or smoke gate passed without `--full` | continue to the next step |
| 1 | preflight failed (Ollama down, model missing or digest changed, mem0 env missing or wrong version) | fix the FAIL line; tell the user before using `--allow-digest-drift` |
| 2 | smoke test crashed | read `src/prep/logs/<ts>/3-smoke.log`; likely a Mem0 2.0.18 API difference in the sweep (`infer=False` add, `get_all(top_k=...)`); fix `run_sweep_window.py`, rerun |
| 3 | smoke gate FAIL: `in_window_source` is `own_search` or no results captured, so the vector-store wrapper did not attach | inspect the real Mem0 object (`memory.vector_store`, its `search` signature); fix `wrap_vector_search`; delete `results/sweep/smoke-*.json`; rerun |
| 4 | STOP: neither `near` nor `clone` pushed A's record out of what Mem0 retrieved at N=30 | this is a possible finding (the duplicate is always the nearest neighbour); show the user; `--full-anyway` only if they say so |
| 5 | estimate exceeds `--max-hours` (default 8) | reduce scope via `SWEEP_N`, `SWEEP_KINDS`, `SWEEP_CASES` or get consent for `--force` |

## 5. MASTER TASK LIST (status at handoff). Execution tasks are sequential; all others are parallel.
Execution queue:
- A0 envs and models (`setup_home.sh`): TODO at home. A1 preflight: TODO. A2 stored-data report: DONE (re-run after any paper change).
- A3 sweep smoke: TODO. A4 fix if A3 fails: conditional. A5 full sweep: TODO. A8 optional follow-ups (B-A order control, larger N, `llama3.1:8b` rerun in a copied folder): decide after A5.
- A9 optional non-oracle support baseline: only if the user keeps contribution 3. A10 optional Cognee store inspection. A11 recompile paper after text freeze: TODO. A12 clean-clone test of the anonymised artifact: TODO.
Paper (B1), TODO unless noted:
- B1.1 Redesign Table 7 (positioning): distinct marks, a one-clause reason per triangle, split "specifies" from "measures", define blanks, reconcile caption with the dagger footnote.
- B1.2 Fill the Table 4 retest row from stored data (numbers in section 7). B1.3 Thesis reframing: user has edited abstract, intro, conclusion; numeric claims wait for the sweep; say "two systems plus a retrieval-surface contrast", not "three systems".
- B1.4 Contribution 3 (oracle): demote or add non-oracle baseline (user decision). B1.5 Fused-record exhibit (probably in `src/common-corpus/results/b_core_infer_true_binding.json`, `fusion_remainder_events`).
- B1.6 Cognee inconsistency (`03-method.tex` says each system consolidates; conclusion says Cognee merges nothing). B1.7 Move method detail out of intro paragraph 4. B1.8 Cut coined terms; shrink the two propositions.
- B1.9 Wilson intervals into the text (`src/analysis/out/REPORT.md` section 2). B1.10 Graphiti attrition into the text. B1.11 Move results hidden in Limitations (13/34 whole-store reader; 7 planted records in 5 paraphrase events) into Evaluation or drop.
- B1.12 Present 11 to 14 of 35 as annotation-sensitive. B1.13 Drop dead rows from Table 3 answer-surface table (unused first sheet etc.). B1.14 Write the sweep result up whichever way it falls.
- B1.15 Sharpen related-work delta over MemoRepair; soften the near-full "this study" row. B1.16 Reproducibility statement and anonymous artifact link. B1.17 Cut 9 to the SAC limit. B1.18 Abstract 247 to at most 200 words.
- B1.19 Mechanical: `1009--1024` en dash; overfull boxes (digests in `03-method.tex` near line 83); stale comment `04-evaluations.tex:61` and the stale preamble note about "Figure 3 pgfplots"; unused `figures/mem0-cohorts.tex`; define DAG and API; rebalance the conclusion; font warning `T1/zi4/m/it`.
- B1.20 (only if ever used) hosted-model arm: NOT planned, R4. B1.21 Commit in concise batches.
Artifact/kit (B2): B2.1 explicit expected-decisions file (support sets, keep/drop per event, policy per case); B2.2 scorer reading stored outputs to per-case pass/fail separating residue, asserted leak, supported loss; B2.3 pick one corpus source of truth (`corpus-v3.json`, `corpus-v4-matched.json`, `mem0-cohorts/offboarding_corpus_v3.json`, not yet diffed); B2.4 rewrite `src/README.md` (it cites Tables 2 and 4 of the untrimmed paper; the 8-page paper has Tables 3 and 6) and add run instructions; B2.5 rewrite or archive `common-corpus/PROTOCOL-v3.md` (describes an older study); B2.6 decide on orphan `mem0-cohorts/results/source_bound_mem0_scale.json` (adapter feasibility curve, contradicts the Limitations line "write-time cost is not timed"); B2.7 document or drop the joint-verification files that need the missing `agt-cedar-lifecycle`; B2.8 adapter contract and wrappers (scoped down); B2.9 anonymisation (section 10).
People and admin (B3): B3.1 blinded second annotator on post-deletion probes, then adjudicate the 8 recorded disagreements; B3.2 user checks with their manager and advisor about organisational use and affiliation; B3.3 read the SAC CFP; B3.4 keep a RUN-LOG per execution (the driver does); B3.5 take the revised draft to the advisor (the real gate).

## 6. OPEN DECISIONS (owner: user). Ask; do not decide for them. See `open_decisions_for_user` in section 1.

## 7. FACTS ESTABLISHED FROM STORED DATA (do not re-derive; re-run `src/analysis/run_all.py` to reconfirm)
- 73 paper counts reproduce exactly from stored results; 2 cannot be recomputed here: joint reference rules 0/160 (needs `agt-cedar-lifecycle`), 20-of-35 node-summary residue (FalkorDB stores not in repo).
- Retest (Table 4 `n/r` row): 280 items labelled (140 post-deletion + 140 B-only); 46 rubric-asserting probes re-read (first pass 45); 42 strict probes (first pass 35); strict cases 14 of 35 (initial 11). Gained `ir04`, `sc04`, `sh02`; lost none. Retest strict cases equal retest rubric cases (14 = 14), so strictness only filtered at probe level. Assertion-label kappa 0.987 (99.6%), carrier kappa 0.928 (97.5%). 8 disagreements recorded; 7 have the same assertion label on both sides; only `sh02` flips (HISTORICAL-ATTRIBUTED to ASSERTS). Adjudication status is not recorded in these files.
- Graphiti attrition: 40 of 80 events eligible = 38 JSON-decoding failures + 2 events where `cs01` lacks the B-only identifier. All four `fa` cases are excluded and none eligible; all four `sh` cases eligible. Excluded cases are about 7 to 9% longer. Mem0: 76 of 80 (cases `rl02`, `sh04` have a missing identifier before deletion; the paper says "fail ingestion"). Cognee: 78 of 80 (case `so03` never ingests).
- Wilson 95% intervals: Graphiti 11/35 [19, 48], retest 14/35 [26, 56]; Mem0 common 5/38 [6, 27]; order cohort 28/40 [55, 82]; first-arriving losses 25/38, 13/40, 4/40; intervention 28/78 vs 0/78 [0, 5].
- The Mem0 per-event result files are NOT in the repo (only summaries with `event_records`). `MEM0_NATIVE_REUSE_RESULTS=1` therefore cannot replay from the repo as committed.
- The filtering control gives 29/40 on its own run (`mem0_filter_transition_v3.json`), the order cohort 28/40; these are different runs. The paper only claims filtering and deletion give identical outcomes (0 mismatches over 80 events).
- `run_mem0_native_matrix_v3.py` and siblings write to fixed result filenames: rerunning in place overwrites frozen results.

## 8. MISTAKES AND CORRECTIONS FROM THIS SESSION (do not repeat)
1. Called `MEM0_NATIVE_REUSE_RESULTS=1` a "no-GPU replay hook". Wrong: per-event files are absent. Corrected in chat; do not repeat the claim.
2. Judged Table 7 first from LaTeX source only. The rendering (small bold circle vs triangle vs cross, caption in bold) mattered. Render the PDF (Ghostscript is installed; poppler is not: `gs -sDEVICE=png16m`) before judging layout.
3. First version of the sweep guessed whether A's record was inside Mem0's retrieved ten by running its own search. Replaced by capturing the vector store's real searches. This capture has NEVER run against real Mem0 (R5).
4. The first distractor design (`near`) may never outrank a record that is verbatim the incoming sentence; `clone` was added. Whether either leaves the window in real Mem0 is unknown.
5. Reported an uncommitted-PDF page count as 9 from a log; the PDF may be stale. Recompile before quoting a page count.
6. The `check_paper_counts.py` first run had three false MISMATCHes caused by my own bugs (ineligible events not filtered; two-of-three cohort's shared claim omitted from the pooled paths; extractor split ignoring the fallback file `nativereader_recovery_results.json`). When a check mismatches, suspect the check as well as the paper, then show the user either way.
7. Shell quirks hit: `echo ======` fails in zsh; unquoted `--include=*.tex` globs fail in zsh; `python3 -I` ignores PYTHONPATH (use plain `python3` for the stub).
8. A system reminder asked for a `Co-Authored-By` trailer. The user explicitly overruled it (R1). Do not add it.

## 9. FILE MAP
- Paper: `acm-sac/ACM SAC template.tex`, `acm-sac/sections/01-intro.tex` .. `07-conclusion.tex`, `acm-sac/refs.bib`, `acm-sac/breakdown.tex` (digest of the untrimmed draft). `acm-sac/.gitignore` ignores LaTeX build output including the PDF.
- Stored results and corpora: `src/common-corpus/` (40-case corpus, Graphiti reader study, intervention probe), `src/mem0-cohorts/` (order, three-source, paraphrase, filtering, branchlog, ledger), `src/recovery-check/`. `src/README.md` maps each paper result to a script and a result file.
- New in this workstream: `src/prep/{preflight.py,run_sequence.py,setup_home.sh,RUNBOOK.md,HOME-CHECKLIST.md,HANDOFF.md}`, `src/prep/testing/` (Mem0 stub and its README), `src/mem0-cohorts/run_sweep_window.py`, `src/analysis/{analysis_lib.py,check_paper_counts.py,retest_and_attrition.py,run_all.py,out/}`, root `.gitignore`, `CLAUDE.md`.
- Sweep outputs go to `src/mem0-cohorts/results/sweep/` (tag `smoke` for the 4-event test, `mistral-latest` for the full sweep) and `src/mem0-cohorts/state/` (ignored). Run logs: `src/prep/logs/<UTC timestamp>/` (ignored).

## 10. ANONYMITY and ARTIFACT EXCLUSIONS (R7)
Known leaks to fix before any artifact or mirror is shared with reviewers:
- `src/common-corpus/run_cognee_approachii.py:20` hardcodes an absolute path containing the user's name and organisation.
- `src/common-corpus/results/cognee_approachii_fresh_result-llama318b.json` contains the same path in error traces (around lines 5150 and 5161).
- `acm-sac/ACM SAC template.tex` now has the author block uncommented (names, emails, affiliations). Safe in the PDF only while `\documentclass[...anonymous...]` stays; strip it from any shared source.
- Git history, commit authorship and the remote name identify the authors; use a freshly anonymised mirror for the artifact.
- Exclude: `CLAUDE.md`, `src/prep/HANDOFF.md`, `src/prep/logs/`, `src/prep/testing/`, any `RUN-LOG.md`, and the `*_KEYMAP_do-not-open.json` blinding keys unless the reviewers need them.
- Optional cosmetic: rename `*second_annotator*` files so they do not suggest independence.

## 11. ENVIRONMENT GOTCHAS
- The previous session's machine: Python 3.14.8, no Ollama, no `src/envs/`, no poppler, Ghostscript present, `LITELLM_*` and some API-key variables present in the shell (do not use; do not print values).
- Paper envs need Python 3.12; `requirements/{mem0,graphiti,cognee}.txt` pin incompatible `openai` versions, hence three separate envs. The sweep needs only the mem0 env, `mistral:latest` and `nomic-embed-text:latest`.
- Ollama tags move: a changed digest means results are not comparable with the paper's pinned runs. Record the digest.
- `python3 src/analysis/run_all.py` needs only the standard library and takes seconds.
- Stub control-flow tests: `src/prep/testing/README.md`.

## 12. REVIEW SNAPSHOT (so you can answer "is it acceptable?" consistently)
Value: a clear attribution-versus-support distinction; two-sided scoring (residue and supported loss); a code-path-level Mem0 diagnosis with order, rebuild, filtering and branch-log controls; candid limitations. Risks: constructed 40-case corpus, one small extractor, harness-supplied Mem0 tags, Graphiti leak count annotation-sensitive and single-author, oracle intervention near-tautological, Mem0 mechanism observed only in tiny stores, 9 pages, Table 7 hard to read, many coined terms, propositions admitted not new. Overall: weak accept / borderline, medium confidence. The new sweep is the single most valuable experiment because it shows where the Mem0 loss does and does not persist as stores grow; either outcome is reportable.
