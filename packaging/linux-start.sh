#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3.12 -m venv .venv
fi
if ! .venv/bin/python -I -c 'import PIL,renderrescue; assert renderrescue.__version__=="0.2.0rc3"' 2>/dev/null; then
  .venv/bin/python -I -m pip install --disable-pip-version-check --no-index --find-links ./wheels ./wheels/renderrescue-*.whl
fi
if [ "$#" = 0 ]; then set -- gui; fi
exec .venv/bin/python -I -m renderrescue "$@"
