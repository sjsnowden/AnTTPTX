#!/bin/bash
# Exits 0 only if
#   1. AnTT accepts every file, afresh, with no hole and no axiom;
#   2. for every instruction listed, the text that AnTT prints from its data runs on the card, and every word it leaves equals what `meaning` in
#      src/Ptx.antt gives, computed by AnTT (src/Probe.antt, src/Probe/*.antt), on the numbers that src/Probe.antt states. Numbers that
#      `needs`, `divides` or `wrong` leaves out are counted and printed. An instruction with all numbers left out fails;
#   3. for `atom` with all threads on one word (src/Probe/Chain.antt), where no words can be expected, compare.py finds an order of the
#      threads that explains every word the card left, by the values that `updated` in src/Ptx.antt gives;
#   4. in every family, each planted mistake in a copy of the definitions is seen by the comparison. A mistake is a line of the family's file,
#      `-- plant: FILE | TEXT | INSTEAD`; TEXT must be there exactly once, and every family has at least one.
# It needs an NVIDIA card, the header cuda.h and gcc, and writes only below ./build.
set -euo pipefail
cd "$(dirname "$0")"
antt=${ANTT:-../rattle/rattle/build/cargo/release/antt}
cap() { prlimit --as=10000000000 timeout 600 "$antt" "$@" < /dev/null; }

mkdir -p build
work=$(mktemp -d build/check.XXXXXX)
trap 'rm -rf "$work"' EXIT
export ANTT_CACHE_DIR=$PWD/$work/cache

cap report --no-cache -j 8 src > "$work/report.json" 2> "$work/report.log" || true
python3 -I - "$work/report.json" <<'P'
import json, pathlib, sys
text = open(sys.argv[1]).read()
if not text: sys.exit("NOT ACCEPTED: antt gave no report: " + open(sys.argv[1].replace(".json", ".log")).read()[:2000])
r = json.loads(text)
t, s = r["trust"], r["sums"]
if r["verdict"] != "accepted" or r["exit_status"] or s["not_admitted"] or s["modules_with_errors"]:
    sys.exit(f"NOT ACCEPTED: {r['verdict']} {s}")
if t["assumed"] or t["on_trust_by_module"] or t.get("elaboration_from_cache") or t.get("cached_with_natives"): sys.exit(f"NOT ACCEPTED: taken on trust: {t}")
if sorted(t["native_extensions"]) != ["char", "nat", "string"]: sys.exit(f"NOT ACCEPTED: native code {t['native_extensions']}")
checked = {m["name"] for m in r["modules"]}
for p in pathlib.Path("src").rglob("*.antt"):
    name = "isa" if str(p) == "src/Lib.antt" else "isa." + ".".join(p.with_suffix("").parts[1:])
    if name not in checked: sys.exit(f"NOT CHECKED: {p}")
print(f"accepted: {s['modules']} files, {s['admitted']} declarations, no holes, no axioms; the libraries were checked too")
P

gcc -O2 -Wall -o "$work/probe" probe.c -lcuda

# expect DIR FAMILY OUT: what the definitions in DIR make of the family.
expect() { cap nf --whole "$1/src/Probe/$2.antt" wanted > "$3" 2> "$3.log" || { cat "$3.log"; exit 1; }; }

failed=0
for file in src/Probe/*.antt; do
  family=$(basename "$file" .antt)
  echo "== $family"
  d=$work/$family; mkdir "$d"
  expect . "$family" "$d/wanted.txt"
  cap nf --whole "$file" text > "$d/text.json" 2> "$d/text.log" || { cat "$d/text.log"; exit 1; }
  cap nf --whole src/Probe.antt inputs > "$d/inputs.nf" 2> "$d/inputs.log" || { cat "$d/inputs.log"; exit 1; }
  python3 -I compare.py split "$d"
  flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$d"
  python3 -I compare.py compare "$d" "$d/got.txt" || failed=1
  mapfile -t plants < <(sed -n 's/^-- plant: //p' "$file")
  [ ${#plants[@]} -gt 0 ] || { echo "NO PLANTED MISTAKE in $family"; failed=1; }
  for plant in "${plants[@]}"; do
    copy=$(mktemp -d "$work/copy.XXXXXX")
    cp -r src "$copy"
    # The copy lies elsewhere, so its paths to the libraries are written out in full.
    python3 -I -c 'import json, os, sys
p = json.load(open("antt-project.json")); p["mounts"] = {k: os.path.abspath(v) for k, v in p["mounts"].items()}
json.dump(p, open(sys.argv[1], "w"))' "$copy/antt-project.json"
    python3 -I - "$copy/src" "$plant" <<'P'
import sys
src, line = sys.argv[1:]
name, old, new = line.split(" | ")
path = f"{src}/{name}"
text = open(path).read()
if text.count(old) != 1: sys.exit(f"PLANT: {old!r} is in {name} {text.count(old)} times")
open(path, "w").write(text.replace(old, new))
P
    expect "$copy" "$family" "$copy/wanted.txt"
    mkdir "$copy/d"; cp "$d/split.json" "$copy/d"; cp "$copy/wanted.txt" "$copy/d"
    status=0; python3 -I compare.py compare "$copy/d" "$d/got.txt" > "$copy/out.txt" 2>&1 || status=$?
    if [ $status = 1 ] && grep -q ' [1-9][0-9]* differ' "$copy/out.txt"; then echo "  planted mistake seen: ${plant##* | }"
    else cat "$copy/out.txt"; echo "PLANTED MISTAKE NOT SEEN: $plant"; failed=1; fi
  done
done
[ $failed = 0 ] || { echo "THE COMPARISON FAILED"; exit 1; }
echo "all checks passed"
