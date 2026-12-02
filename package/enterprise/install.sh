#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$root"
if [ "${1:-}" = "--company" ]; then
  shift
  exec python3 -B -m scripts.enterprise.initializer "$@"
fi
exec python3 -B -m scripts.enterprise "$@" install
