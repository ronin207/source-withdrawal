# Control-flow tests for the sweep and the driver (no Mem0, no Ollama)

`mem0_stub/mem0.py` is a throwaway stand-in for the `mem0` package. It emulates only what `run_sweep_window.py` calls
(`Memory.from_config`, `add`, `search`, `get_all`, `delete`, `close`, `vector_store.search`, `llm.generate_response`) and a ten-memory
dedup window. It proves the control flow and the driver's gates. It proves nothing about real Mem0 behaviour.
Never put `mem0_stub/` on the PYTHONPATH of a real run. Note `python3 -I` ignores PYTHONPATH, so use plain `python3` here.

    STUB=src/prep/testing/mem0_stub; OUTDIR=$(mktemp -d)
    # sweep only, tiny plan
    PYTHONPATH=$STUB SWEEP_ROOT=$OUTDIR SWEEP_TAG=stub SWEEP_CASES=ir01,sh01 SWEEP_N=0,10,30 python3 src/mem0-cohorts/run_sweep_window.py
    # driver paths (use --skip-preflight; this machine has no Ollama)
    PYTHONPATH=$STUB SWEEP_ROOT=$OUTDIR python3 src/prep/run_sequence.py --mem0-python "$(command -v python3)" --skip-preflight                  # gate STOP (exit 4)
    STUB_DISTRACTORS_FIRST=1 PYTHONPATH=$STUB SWEEP_ROOT=$OUTDIR python3 src/prep/run_sequence.py --mem0-python "$(command -v python3)" --skip-preflight --full   # gate OK, full sweep
    STUB_NO_VS=1 PYTHONPATH=$STUB SWEEP_ROOT=$OUTDIR python3 src/prep/run_sequence.py --mem0-python "$(command -v python3)" --skip-preflight        # gate FAIL (exit 3)

Always set `SWEEP_ROOT` to a temp dir so stub results never land in `src/mem0-cohorts/results/sweep/`.
