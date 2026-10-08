# source-withdrawal-experiments

Code and data behind the paper *Source Withdrawal in Consolidated Agent Memory*. The study withdraws one source from three agent-memory systems (Graphiti, Mem0, Cognee) and measures two errors. Residue or leak: content that only the withdrawn source supported remains. Over-redaction: a claim that another source still supports is lost. It then traces each error to a code path, and tests a support-recording intervention on Mem0.

## Folders

- `common-corpus/`: the 40-case corpus run on Graphiti, Mem0 and Cognee; the Graphiti reader study and its controls; the Mem0 intervention probe; the reference rules.
- `mem0-cohorts/`: the Mem0 control cohorts (ingestion order, three sources, paraphrase), filtering against deletion, branch logging, and the fixture-assisted intervention arm.
- `recovery-check/`: whether support can be recovered from a consolidated note.
- `requirements/`: one environment per memory system.
- `analysis/`: stored-data analyses and the count checker against the paper, the sweep and causal reports, and the pre-registered analysis plan (`SWEEP-ANALYSIS-PLAN.md`).
- `runs/`: the sequential run driver, preflight checks, one-time setup, the run policy and run book, the Mem0 stub for control-flow tests, and the git-ignored run logs.
- `tools/`: `build_kit.py` (derives the kit's data files from the stored results) and `accept_changes.py` (resolves the paper's tracked changes).
- `HANDOFF.md`: internal state for the next working session; exclude it from anything shared with reviewers.

Every script reads its inputs relative to its own folder.

## Where each result in the paper comes from

| Paper result | Code | Result file |
|---|---|---|
| **§4.1, Table 2.** What remains and what is lost after withdrawal, on all three systems | `common-corpus/run_zep_approachii.py` (Graphiti), `run_mem0_approachii.py`, `run_cognee_approachii_fresh.py` | `common-corpus/results/zep_approachii_result-llama318b.json`, `mem0_approachii_result-llama318b.json`, `cognee_approachii_fresh_result-llama318b.json` |
| **§4.1, answer surface.** A reader asserts the withdrawn text from Graphiti's shared summaries | `common-corpus/run_nativereader.py`; labelling: `analyze_nativereader_reblind.py`, `build_strict_adjudication_sheet_v2.py`, `compose_strict_from_sheet.py`, `build_strict_baseline_sheet.py`, `analyze_nativereader_strict.py`; retest: `build_second_annotator_sheet.py`, `compose_second_annotator.py` | `common-corpus/results/nativereader_*` |
| **§4.1, retrieval controls.** Whole store as context; Graphiti's default search | `common-corpus/run_nativereader_fullctx.py`, `build_fullctx_blinded_sheet.py`, `compose_fullctx.py`; `run_nativereader_defaultsearch.py`, `analyze_defaultsearch_auto.py` | `common-corpus/results/nativereader_fullctx_*`, `nativereader_defaultsearch_*` |
| **§4.2.1.** Graphiti: shared-summary residue and first-writer edge deletion | read from the Graphiti screening run above | `common-corpus/results/zep_approachii_result-llama318b.json` |
| **§4.2.2.** Mem0: order cohort, filtering against deletion, rebuild | `mem0-cohorts/run_mem0_native_matrix_v3.py`, `run_mem0_filter_transition_v3.py` | `mem0-cohorts/results/mem0_native_matrix_v3.json`, `mem0_filter_transition_v3.json` |
| **§4.2.2.** Mem0: three sources and two-of-three | `mem0-cohorts/run_mem0_native_matrix_3src.py` | `mem0-cohorts/results/mem0_native_matrix_3src*.json`, `t2_mem0_native_matrix_3src_wb.json` |
| **§4.2.2.** Mem0: paraphrased sources | `mem0-cohorts/run_mem0_native_matrix_para.py` | `mem0-cohorts/results/mem0_native_matrix_para.json` |
| **§4.2.2.** Mem0: which branch suppresses the second writer | `mem0-cohorts/run_mem0_branchlog.py` | `mem0-cohorts/results/mem0_branchlog_summary.json`, `results/branchlog/*.sidecar.json` |
| **§4.2.2.** Mem0: all cohorts pooled | `mem0-cohorts/analyze_native_cohorts.py` | `mem0-cohorts/results/analysis_native_cohorts.json` |
| **§4.2.2, recovery from the note** | `recovery-check/recoverability_experiment.py`, `rescore_recov_local.py` | `recovery-check/results/recov_local_gemma3-12b_n48_j1_*.json` |
| **§4.2.3.** Joint support: reference rules, survivors, residue after withdrawing A | `common-corpus/run_live_experiment_v3.py`, `verify_live_experiment_v3.py`; `classify_joint_survivors.py`, `classify_joint_survivors_fresh.py` | `common-corpus/results/live_graphiti_agt_cedar_v3*.json`, `joint_survivor_classification*.json`; screening files above |
| **§4.3, Table 4.** Intervention: support supplied to Mem0's extracted records | `common-corpus/run_b_core_infer_true_binding.py` | `common-corpus/results/b_core_infer_true_binding.json` |
| **§4.3, Table 4.** Intervention: fixture-assisted arm | `mem0-cohorts/run_mem0_support_ledger_repair_v3.py` | `mem0-cohorts/results/mem0_support_ledger_repair_v3.json` |

Section and table numbers refer to the full (untrimmed) paper.

## Environments

There are three separate environments, because the systems pin incompatible `openai` versions: `requirements/graphiti.txt`, `requirements/mem0.txt` and `requirements/cognee.txt` (Python 3.12.13). The sheet builders and analysis scripts also need `openpyxl`.

Models run locally through Ollama at temperature zero. Digest prefixes: `llama3.1:8b` 46e0c10c, `gemma3:12b` f4031aab, `mistral:latest` 6577803a, `nomic-embed-text` 0a109f42.

## Blinding keys

The `*_KEYMAP_do-not-open.json` files map the shuffled labelling sheets back to case and condition. Opening a keymap before labelling a sheet breaks that sheet's blinding.

## Known gaps

- `common-corpus/run_live_experiment_v3.py` and `verify_live_experiment_v3.py` call an external replay tool (`agt-cedar-lifecycle`) that is not in this repository. Their result files are included.
- `common-corpus/run_cognee_approachii.py` (the original Cognee run, superseded by `run_cognee_approachii_fresh.py`) sets `ROOT` to an absolute local path.
- Script docstrings still mention the original workspace paths (`work/...`, `envs/...`).
