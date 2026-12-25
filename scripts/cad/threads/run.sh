#!/bin/sh
# Local-only reconstruction. Use the existing locked CAD and Node installations.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)"
export PYTHONNOUSERSITE=1 PYTHONOPTIMIZE=0
python=.venv-cad/bin/python
for stage in source pilot cut assembly reopen compare controls fit verify report viewer; do
  "$python" -u "scripts/cad/threads/$stage.py"
done
"$python" scripts/cad/validate_assets.py --threaded
node scripts/assets/optimize.mjs --threaded
node scripts/assets/verify-three.mjs --threaded
"$python" scripts/cad/threads/viewer.py --prepare
