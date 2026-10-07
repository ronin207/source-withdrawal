# Home checklist

Everything below was tested only against a stub of Mem0 and on a machine without Ollama. The first real Mem0 run is the smoke test.

## 0. Get these files onto the machine

Everything is committed and pushed on the branch `prep/home-run` (main is untouched). At home:

    git fetch origin && git switch prep/home-run
    # later, to fold it into main:  git switch main && git merge --ff-only prep/home-run && git push

Read `CLAUDE.md` and `src/prep/HANDOFF.md` first (a Claude session started in this repo loads CLAUDE.md automatically).
`src/prep/logs/` and `state/` are git-ignored. Run logs contain a username and hostname; keep them out of the anonymised artifact.

## 1. One-time setup (Python 3.12 and a running Ollama required)

    bash src/prep/setup_home.sh            # mem0 env + mistral:latest + nomic-embed-text
    # bash src/prep/setup_home.sh --all    # only if you will also run Graphiti/Cognee or the llama/gemma checks

Ollama tags move. If `mistral:latest` or `nomic-embed-text` no longer has the pinned digest (mistral 6577803a, nomic 0a109f42), the
preflight will FAIL. Either find the pinned build, or rerun the driver with `--allow-digest-drift`; the actual digest is then written
to the run log and the sweep must be described as run on that build.

## 2. Run, in order

    python3 src/prep/run_sequence.py                 # steps 0 to 4; uses src/envs/mem0/bin/python; stops after the smoke gate
    python3 src/prep/run_sequence.py --full          # same, then the full 400-event sweep (resumable: rerun the same command)

Exit codes: 0 done / gate passed, 1 preflight failed, 2 smoke test crashed, 3 smoke gate failed (Mem0 retrieval not captured),
4 nothing left the window at N=30 (a result; send the output, or `--full-anyway`), 5 estimate above `--max-hours` (default 8; `--force`).

If step 3 crashes, the likely cause is a Mem0 2.0.18 API difference in the sweep (`infer=False` add, `get_all(top_k=...)`).
If step 4 says "not captured", the vector-store wrapper in `run_sweep_window.py` did not attach to the real Mem0 object.
Fix, delete `src/mem0-cohorts/results/sweep/smoke-*.json`, rerun.

## 3. Send back

- `src/prep/logs/<latest>/RUN-LOG.md` and the step-4 gate output (copy from the terminal).
- `src/analysis/out/REPORT.md` (written in step 1).
- After `--full`: `src/mem0-cohorts/results/sweep/summary-mistral-latest.json`. Read it by `in_window`, not by N.

## 4. Do not

- Run the frozen runners (`run_mem0_native_matrix_*`, `run_mem0_branchlog.py`, `run_mem0_support_ledger_repair_v3.py`): they overwrite frozen results.
- Run `run_cognee_approachii.py` or the `run_live_experiment*` / `verify_live_experiment_v3.py` scripts.
- Tune the distractors after seeing loss rates.
