# Run plan (draft, written before running anything)

Nothing here has been run on the real stack. `preflight.py` was tested on a machine with no Ollama or envs.
`run_sweep_window.py` was tested only against a throwaway stub of Mem0 (control flow, not Mem0's API).
The A2 scripts in `src/analysis/` run on stored data and need no models.

`run_sequence.py` implements the order below; `HOME-CHECKLIST.md` is the short version to follow. This file explains why.

## Rule 0: same setup as the paper

Local Ollama, pinned digests, pinned library versions (`src/README.md`, `requirements/`), Python 3.12 envs.
No hosted or gateway models. New work goes to new files (`results/sweep/`, `src/analysis/out/`); never overwrite
existing `results/` files. The frozen runners write to fixed filenames, so do not rerun them in place.

## Order at home (sequential; everything else in the plan can happen in parallel)

1. `python3 src/prep/preflight.py --mem0-python <envs/mem0 python> --graphiti-python ... --cognee-python ...`
   Everything must be PASS except the interpreter and git warnings. A digest FAIL means results are not comparable.
2. Stored-data analyses (no models): `python3 src/analysis/run_all.py`. Read `src/analysis/out/REPORT.md`.
   Any MISMATCH or NOT-COMPUTABLE line is a paper number you cannot yet reproduce from the repo.
3. Confirm the paper's cited Mem0 lines: in the mem0 env, open `memory/main.py` of the installed mem0ai 2.0.18 and
   check that the hash-skip code is at lines 1009 to 1024.
4. Sweep smoke test: `cd src/mem0-cohorts && SWEEP_CASES=ir01 SWEEP_N=10 SWEEP_KINDS=near,clone python run_sweep_window.py`
   Open the result JSONs and check: `in_window_source` is "captured"; `retrieval_calls` shows a limit and a result count;
   the rank of A's record is a number. If it says "own_search", the vector-store capture did not attach: fix the wrapper
   in `run_sweep_window.py` for the real Mem0 object before going on. Also check `infer=False` and `get_all(top_k=...)`
   are accepted.
5. Check the distractors do what they are meant to: for large N, `clone` (and maybe `near`) should push A's record out of
   what Mem0 retrieved (`in_window` False). A's record is verbatim the shared sentence, so `near` may never do it. If neither
   does, that is a finding (the duplicate is always the nearest neighbour), not a bug. Do not tune after seeing loss rates.
6. Full sweep: `python run_sweep_window.py --dry-run` first (default 400 events: 40 cases x (1 + 3 kinds x 3 sizes)),
   then run it. Resumable: finished events are skipped. Then `python run_sweep_window.py --summary-only`.
7. Optional after reading the sweep: a B-A order control, larger N, or a rerun of the order cohort with `llama3.1:8b`
   in a COPIED results folder.

## Provenance record for every run (append to a RUN-LOG)

date, who ran it, machine, git commit and dirty state, model digests, event count, failures.

## Must not happen

- Rerunning `run_mem0_native_matrix_*`, `run_mem0_branchlog.py` or `run_mem0_support_ledger_repair_v3.py` in place.
- Running `run_cognee_approachii.py` (superseded, absolute path) or `run_live_experiment*.py` / `verify_live_experiment_v3.py`
  (they need `agt-cedar-lifecycle`, which is not in the repo).
- Committing `state/` (now in `src/.gitignore`).
