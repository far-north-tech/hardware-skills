#!/usr/bin/env bash
# Run the tests with KiCad's Python, found the way the skill finds it: tests/run.sh [-v] [-k PATTERN] ...
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
exec "$here/../hardware-review/scripts/run.sh" ../../tests/all.py "$@"
