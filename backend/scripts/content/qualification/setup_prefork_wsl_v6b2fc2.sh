#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == --local-only ]]
cd /mnt/d/DeepLingo/backend
task_env=/var/tmp/deeplingo-prefork-v6b2fc2-env
[[ ! -L "$task_env" ]]
python3 -m venv "$task_env"
"$task_env/bin/python" -m pip install -r requirements.txt
"$task_env/bin/python" -m pip check
"$task_env/bin/python" -c 'import celery, sys; print(sys.version); print(celery.__version__)'
