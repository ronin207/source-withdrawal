# Losing Track of Sources: dataset, scoring kit and experiments

Material for the paper "Losing Track of Sources: Measuring and Preventing Revocation Errors in Agent Memory Systems" (ACM SAC 2027).

The paper measures what happens to stored claims when one source is revoked from a memory system that has consolidated several sources: which revoked claims remain, and which claims another source still supports are lost.

- `dataset/`: the 40 two-source cases, the expected outcome of each revocation, a template for new cases and the structural checks.
- `kit/`: a scoring tool that runs the cases against a memory system through a small adapter, with three model-free reference adapters, a live Mem0 adapter and a replay of the paper's stored screening runs.

Quick check, no models and no installation beyond Python 3:

    python3 dataset/validate_cases.py
    python3 kit/run_kit.py selftest
    python3 kit/run_kit.py replay --check

## Licence

These terms cover this `mem-support/` folder only.

- Code (`kit/` except `kit/data/`, and `dataset/validate_cases.py`): MIT, see `LICENSE`.
- Data (`dataset/*.json` and `kit/data/`): Creative Commons Attribution 4.0 International (CC BY 4.0), see `LICENSE-DATA`.
