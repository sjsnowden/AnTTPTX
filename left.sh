#!/bin/bash
# ./left.sh             which names of whole-number instructions, of those in the syntax of the document and those in src/Probe, have no test on the card, and why
# ./left.sh GROUP ...   the same for some groups; for `others` the names in src/Probe that it does not look at. Exits 0 only if each without a test has its reason in left.py. It looks at the
#                       texts and runs nothing; see left.py.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
work=$(mktemp -d build/left.XXXXXX)
trap 'rm -rf "$work"' EXIT
. ./self-lib.sh
print_tests
for f in src/Probe/*.antt; do
  grep -q "^pub text" "$f" || continue
  cap nf --whole "$f" text > "$work/probe.$(basename "$f" .antt).json" 2> "$work/log" || { cat "$work/log"; exit 1; }
done
python3 -I left.py "$work" "$@"
