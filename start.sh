#!/usr/bin/env sh
# Optional local source launcher for Linux/macOS.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
if [ ! -x .venv/bin/python ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3.10+ is required (https://www.python.org/downloads/)." >&2
    exit 1
  fi
  python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ is required"'
  printf '%s\n' 'Create a project-local .venv and install dependencies? This may download Pillow/build tools from PyPI. [y/N]'
  read -r answer
  case "$answer" in
    y|Y|yes|YES) ;;
    *) exit 0 ;;
  esac
  python3 -m venv .venv
  .venv/bin/python -m pip install .
fi
if ! .venv/bin/python -c 'import PIL, renderrescue' >/dev/null 2>&1; then
  echo "Incomplete install. Reinstall in the existing .venv? [y/N]"
  read -r answer
  case "$answer" in y|Y|yes|YES) .venv/bin/python -m pip install . ;; *) exit 1 ;; esac
fi
exec .venv/bin/python -m renderrescue gui "$@"
