#!/usr/bin/env bash
# One-time setup on the machine that will run the experiments. Safe to rerun.
#   bash src/prep/setup_home.sh          # mem0 env + the two models the sweep needs (mistral, nomic-embed-text)
#   bash src/prep/setup_home.sh --all    # also graphiti and cognee envs and llama3.1:8b, gemma3:12b (large downloads)
# Needs Python 3.12 (set PYTHON312=/path/to/python3.12 if it is not on PATH) and a running Ollama.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON312:-python3.12}"
ALL=0; [[ "${1:-}" == "--all" ]] && ALL=1

command -v "$PY" >/dev/null || { echo "ERROR: $PY not found. Install Python 3.12 or set PYTHON312." >&2; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' || { echo "ERROR: $PY is not Python 3.12 (the paper envs are 3.12.13)." >&2; exit 1; }
command -v ollama >/dev/null || { echo "ERROR: ollama not installed." >&2; exit 1; }
curl -sf -m 3 http://localhost:11434/api/tags >/dev/null || { echo "ERROR: Ollama is not running at localhost:11434 (start the app or run 'ollama serve')." >&2; exit 1; }

make_env () {  # $1 = env name (mem0|graphiti|cognee)
  local dir="$SRC/envs/$1"
  [[ -x "$dir/bin/python" ]] || "$PY" -m venv "$dir"
  "$dir/bin/python" -m pip install --quiet --upgrade pip
  "$dir/bin/python" -m pip install --quiet -r "$SRC/requirements/$1.txt"
  echo "env $1: $("$dir/bin/python" -c 'import sys; print(sys.version.split()[0])')"
}

make_env mem0
if [[ $ALL -eq 1 ]]; then
  make_env graphiti
  make_env cognee
  for e in graphiti cognee; do "$SRC/envs/$e/bin/python" -m pip install --quiet openpyxl; done
fi

MODELS=(mistral:latest nomic-embed-text:latest)
[[ $ALL -eq 1 ]] && MODELS+=(llama3.1:8b gemma3:12b)
for m in "${MODELS[@]}"; do ollama pull "$m"; done

echo
echo "Pinned digest prefixes (src/README.md): mistral:latest 6577803a, nomic-embed-text 0a109f42, llama3.1:8b 46e0c10c, gemma3:12b f4031aab"
ollama list
echo
echo "Next: python3 src/prep/run_sequence.py"
