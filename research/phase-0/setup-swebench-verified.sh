#!/usr/bin/env bash
# Explicit setup: downloads public benchmark dependencies and the pinned dataset.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
venv="$HOME/.local/share/sofie-swebench-venv"
umask 077
python3 "$here/swebench_verified.py" self-test
python3 "$here/swebench_verified.py" check
if [[ ! -x "$venv/bin/python" ]]; then
  mkdir -p "$(dirname -- "$venv")"
  if command -v uv >/dev/null; then
    uv venv --python 3.12 --seed "$venv"
  elif command -v python3.12 >/dev/null; then
    python3.12 -m venv "$venv"
  else
    echo "BLOCKED: install uv or Python 3.12 using your approved package manager; Python 3.14 is not assumed compatible." >&2
    exit 2
  fi
fi
"$venv/bin/python" -c 'import sys; assert sys.version_info[:2] == (3, 12), "Expected Python 3.12"'
if "$venv/bin/python" -c 'import importlib.metadata as m; assert m.version("swebench") == "5.0.1"' 2>/dev/null; then
  echo "Reusing pinned SWE-bench evaluator"
else
  "$venv/bin/python" -m pip install 'swebench==5.0.1'
fi
"$venv/bin/python" "$here/swebench_verified.py" prepare
echo "Preparation completed. No model inference or reference evaluation performed."
echo "Run the official gold preflight with:"
printf '%q %q gold-preflight\n' "$venv/bin/python" "$here/swebench_verified.py"
