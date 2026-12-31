#!/bin/bash
# Exits 0 only if
#   1. AnTT accepts every file, afresh, with no hole and no axiom;
#   2. for every instruction listed, the text that AnTT prints from its data runs on the card, and every word it leaves equals what `meaning` in
#      src/Ptx.antt gives, computed by AnTT (src/Probe.antt, src/Probe/*.antt), on the numbers that src/Probe.antt states. Numbers that
#      `needs`, `divides` or `wrong` leaves out are counted and printed. An instruction with all numbers left out fails;
#   3. for `atom` with all threads on one word (src/Probe/Chain.antt), where no words can be expected, compare.py finds an order of the
#      threads that explains every word the card left, by the values that `updated` in src/Ptx.antt gives;
#   4. a kernel in which a thread comes to trap or brkpt (src/Aborts.antt) ends with an error that the driver gives;
#   5. the driver launches a kernel with .maxntid, .reqntid or a directive for clusters only if `allowed` and `allowed_cluster` in src/Ptx.antt
#      allow it (src/Launches.antt); and where blocks cancel clusters, each block runs or is cancelled, and not both (src/Cancelled.antt);
#   6. in every family, each planted mistake in a copy of the definitions is seen by the comparison. A mistake is a line of the family's file,
#      `-- plant: FILE | TEXT | INSTEAD`; TEXT must be there exactly once, and every family has at least one.
# It needs an NVIDIA card, the header cuda.h and gcc, and writes only below ./build.
set -euo pipefail
cd "$(dirname "$0")"
antt=${ANTT:-../rattle/rattle/build/cargo/release/antt}
jobs=${JOBS:-6}
cap() { prlimit --as=10000000000 timeout 600 "$antt" "$@" < /dev/null; }

mkdir -p build
work=$(mktemp -d build/check.XXXXXX)
trap 'rm -rf "$work"' EXIT
export ANTT_CACHE_DIR=$PWD/$work/cache

cap report --no-cache -j "$jobs" src > "$work/report.json" 2> "$work/report.log" || true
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

# one FILE: compares the family in FILE with the card, plants its mistakes, and exits 0 only if all is as it should be. Families run side by
# side, at most $jobs at a time; the lock lets one of them at the card. An error ends the shell it runs in, before `.fine` is written.
one() {
  set -euo pipefail
  local file=$1 failed=0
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
  [ $failed = 0 ]
}
export antt work jobs
export -f cap expect one
failed=0
printf '%s\n' src/Probe/*.antt | xargs -P "$jobs" -I{} bash -c 'one "$1" > "$work/$(basename "$1").log" 2>&1; touch "$work/$(basename "$1").fine"' _ {} || true
for file in src/Probe/*.antt; do
  log=$work/$(basename "$file")
  cat "$log.log"
  [ -e "$log.fine" ] || { echo "FAILED: $file"; failed=1; }
done
# Floating point (src/FloatProbe.antt, src/FloatProbe/*.antt). The card runs first and AnTT judges its words, with `meaning` as above.
# The same four demands: the text is AnTT's, the verdicts are AnTT's, an instruction with all numbers left out fails, and in every family
# each planted mistake is seen. Also, in every family, a wrong word put among the card's must be refused. What does not use the card
# runs side by side, at most 6 at a time. Forms that the driver does not take are listed in src/FloatRefused.antt: they are printed, the
# driver's words are shown, and NVIDIA's assembler has to take them.
# evaluate LIST: each line of LIST is a file, a name in it, and where to write its value.
evaluate() {
  xargs -r -P "$jobs" -n 3 bash -c 'cap nf --whole --step-limit 200000000 "$1" "$2" > "$3" 2> "$3.log" || { cat "$3.log"; echo "NOT EVALUATED: $1 $2"; exit 255; }' _ < "$1"
}
# copy_with DIR FAMILY WORDS PLANT: a copy of the definitions in DIR, the mistake PLANT put in unless it is empty, the card's words in WORDS
# appended to the family's file.
copy_with() {
  mkdir "$1"; cp -r src "$1/src"
  python3 -I -c 'import json, os, sys
p = json.load(open("antt-project.json")); p["mounts"] = {k: os.path.abspath(v) for k, v in p["mounts"].items()}
json.dump(p, open(sys.argv[1], "w"))' "$1/antt-project.json"
  if [ -n "$4" ]; then
    python3 -I - "$1/src" "$4" <<'P'
import sys
src, line = sys.argv[1:]
name, old, new = line.split(" | ")
path = f"{src}/{name}"
text = open(path).read()
if text.count(old) != 1: sys.exit(f"PLANT: {old!r} is in {name} {text.count(old)} times")
open(path, "w").write(text.replace(old, new))
P
  fi
  cat "$3" >> "$1/src/FloatProbe/$2.antt"
}

echo "== floating point"
cap nf --whole src/FloatProbe.antt inputs > "$work/float-inputs.nf" 2> "$work/float-inputs.log" || { cat "$work/float-inputs.log"; exit 1; }
floats=()
for file in src/FloatProbe/*.antt; do
  family=$(basename "$file" .antt); floats+=("$family")
  d=$work/float-$family; mkdir "$d"; cp "$work/float-inputs.nf" "$d/inputs.nf"
  echo "$file text $d/text.json"; echo "$file facts $d/facts.nf"
done > "$work/float-texts"
evaluate "$work/float-texts"

for family in "${floats[@]}"; do
  d=$work/float-$family
  python3 -I verdict.py split "$d"
  flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$d"
  python3 -I verdict.py give "$d"
done

for family in "${floats[@]}"; do
  d=$work/float-$family
  copy_with "$d/real" "$family" "$d/got.antt" ""
  echo "$d/real/src/FloatProbe/$family.antt verdicts $d/verdicts.nf"
  mapfile -t plants < <(sed -n 's/^-- plant: //p' "src/FloatProbe/$family.antt")
  [ ${#plants[@]} -gt 0 ] || { echo "NO PLANTED MISTAKE in $family" >&2; exit 1; }
  for i in "${!plants[@]}"; do
    copy_with "$d/plant$i" "$family" "$d/got.antt" "${plants[$i]}"
    echo "$d/plant$i/src/FloatProbe/$family.antt verdicts $d/plant$i.nf"
  done
done > "$work/float-verdicts"
evaluate "$work/float-verdicts"

for family in "${floats[@]}"; do
  d=$work/float-$family
  echo "== float $family"
  python3 -I verdict.py judged "$d" "$d/verdicts.nf" || failed=1
  mapfile -t plants < <(sed -n 's/^-- plant: //p' "src/FloatProbe/$family.antt")
  for i in "${!plants[@]}"; do
    status=0; python3 -I verdict.py judged "$d" "$d/plant$i.nf" > "$d/plant$i.txt" 2>&1 || status=$?
    if [ $status = 1 ] && grep -q ' [1-9][0-9]* differ' "$d/plant$i.txt"; then echo "  planted mistake seen: ${plants[$i]##* | }"
    else tail -5 "$d/plant$i.txt"; echo "PLANTED MISTAKE NOT SEEN: ${plants[$i]}"; failed=1; fi
  done
  python3 -I verdict.py wrong "$d" "$d/verdicts.nf"
  copy_with "$d/wrong" "$family" "$d/wrong.antt" ""
done
for family in "${floats[@]}"; do
  d=$work/float-$family
  echo "$d/wrong/src/FloatProbe/$family.antt verdicts $d/wrong.nf"
done > "$work/float-wrong"
evaluate "$work/float-wrong"
for family in "${floats[@]}"; do
  python3 -I verdict.py refused "$work/float-$family" "$work/float-$family/wrong.nf" || failed=1
done
# Kernels that come to trap or brkpt (src/Aborts.antt): the driver has to take each, and to give an error for the launch.
echo "== trap and brkpt"
d=$work/aborts; mkdir "$d"
cap nf --whole src/Aborts.antt text > "$d/text.json" 2> "$d/text.log" || { cat "$d/text.log"; exit 1; }
python3 -I - "$d" <<'P'
import json, pathlib, re, sys
d = sys.argv[1]
parts = re.split(r"^//@case (.*)\n", json.load(open(f"{d}/text.json")), flags=re.M)[1:]
if not parts: sys.exit("no cases")
for i, (name, text) in enumerate(zip(parts[0::2], parts[1::2])):
    p = pathlib.Path(d, str(i)); p.mkdir()
    (p / "0.ptx").write_text(text); (p / "name").write_text(name); (p / "cases.txt").write_text("0.ptx 0 0\n")
P
for one in "$d"/*/; do
  cp "$work/float-${floats[0]}/inputs.txt" "$one"
  status=0; flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$one" > "$one/out.txt" 2>&1 || status=$?
  if [ $status = 2 ] && grep -q 'cuCtxSynchronize(): unspecified launch failure$' "$one/out.txt"; then echo "  $(cat "$one/name"): the launch ends with error 719"
  else cat "$one/out.txt"; echo "NO ERROR FROM THE LAUNCH: $(cat "$one/name")"; failed=1; fi
done
# 4,000 blocks in clusters of two that cancel each other (src/Cancelled.antt).
echo "== clusterlaunchcontrol"
d=$work/cancelled; mkdir "$d"; cp "$work/Directive/inputs.nf" "$d/inputs.nf"
cap nf --whole src/Cancelled.antt text > "$d/text.json" 2> "$d/text.log" || { cat "$d/text.log"; exit 1; }
cap nf --whole src/Cancelled.antt wanted > "$d/wanted.txt" 2> "$d/wanted.log" || { cat "$d/wanted.log"; exit 1; }
python3 -I compare.py split "$d"
BLOCKS=4000 flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$d"
python3 -I compare.py compare "$d" "$d/got.txt" || failed=1
# The launches of src/Launches.antt: the driver has to take what `allowed` and `allowed_cluster` in src/Ptx.antt allow, and to refuse the rest.
echo "== launches"
d=$work/launches; mkdir "$d"
cap nf --whole src/Launches.antt text > "$d/text.json" 2> "$d/text.log" || { cat "$d/text.log"; exit 1; }
cap nf --whole src/Launches.antt wanted > "$d/wanted.txt" 2> "$d/wanted.log" || { cat "$d/wanted.log"; exit 1; }
python3 -I - "$d" <<'P'
import json, pathlib, re, sys
d = sys.argv[1]
parts = re.split(r"^//@case .*\n", json.load(open(f"{d}/text.json")), flags=re.M)[1:]
wanted = re.findall(r"\d+", open(f"{d}/wanted.txt").read())
if len(parts) != len(wanted) or set(wanted) != {"0", "1"}: sys.exit("LAUNCHES: there must be a word for each, and both kinds")
for i, (text, w) in enumerate(zip(parts, wanted)):
    p = pathlib.Path(d, str(i)); p.mkdir()
    (p / "0.ptx").write_text(text); (p / "wanted").write_text(w); (p / "cases.txt").write_text("0.ptx 0 0\n")
    (p / "name").write_text(" ".join(re.findall(r"^\.(?:maxntid|reqntid|reqnctapercluster|maxclusterrank|explicitcluster).*", text, re.M)))
P
for one in "$d"/*/; do
  cp "$work/Directive/inputs.txt" "$one"
  status=0; flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$one" > "$one/out.txt" 2>&1 || status=$?
  if [ $status = 0 ]; then did=1; elif [ $status = 2 ] && grep -qE 'cuLaunchKernel\(.*: (invalid argument|a kernel launch error has occurred due to cluster misconfiguration)$' "$one/out.txt"; then did=0; else did="?"; fi
  if [ $did = "$(cat "$one/wanted")" ]; then echo "  $(cat "$one/name"): $([ $did = 1 ] && echo launched || echo refused), as it should be"
  else cat "$one/out.txt"; echo "THE LAUNCH DIFFERS: $(cat "$one/name")"; failed=1; fi
done
# What src/FloatRefused.antt lists is not compared. The driver has to refuse each of them.
echo "== floating point, not compared"
d=$work/refused; mkdir "$d"
cap nf --whole src/FloatRefused.antt text > "$d/text.json" 2> "$d/text.log" || { cat "$d/text.log"; exit 1; }
python3 -I - "$d" <<'P'
import json, re, sys
d = sys.argv[1]
parts = re.split(r"^//@case (.*)\n", json.load(open(f"{d}/text.json")), flags=re.M)[1:]
if not parts: sys.exit("no cases")
for i, (name, text) in enumerate(zip(parts[0::2], parts[1::2])):
    open(f"{d}/{i}.ptx", "w").write(text)
    open(f"{d}/{i}.name", "w").write(name)
P
# The newest assembler of NVIDIA found, or the one that PTXAS names: it has to take each of these texts, with .version and .target raised to
# ones that have the form, so that what is defined is at least good text. A form that no version and target take is marked in
# src/FloatRefused.antt by a line `-- none: NAME | reason`.
assembler=${PTXAS:-}
if [ -z "$assembler" ]; then
  assembler=$(for p in /usr/local/cuda*/bin/ptxas "$(command -v ptxas || true)"; do
      [ -x "$p" ] && echo "$("$p" --version | sed -n 's/.*release \([0-9.]*\),.*/\1/p') $p"
    done | sort -V | tail -1 | cut -d' ' -f2- || true)
fi
[ -n "$assembler" ] && [ -x "$(command -v "$assembler" || true)" ] || { echo "  no ptxas found: these texts are not assembled"; assembler=""; }
# assemble FILE: the version and target with which the assembler takes the text, or else its words about the last one tried.
assemble() {
  local version target
  for version in 9.5 9.4; do
    for target in sm_107f sm_100a sm_103a sm_107a sm_120a sm_120f sm_110a sm_121a; do
      sed -e "s/^\.version .*/.version $version/" -e "s/^\.target .*/.target $target/" "$1" > "${1%.ptx}.raised"
      if "$assembler" -arch "$target" "${1%.ptx}.raised" -o "${1%.ptx}.o" > "${1%.ptx}.ptxas" 2>&1; then echo ".version $version, $target"; return 0; fi
    done
  done
  sed -n 's/.*error *: *//p' "${1%.ptx}.ptxas" | head -1
  return 1
}
# refuse FILE: one of these texts. Side by side, at most $jobs at a time; `.fine` is written only if all is as it should be.
refuse() {
  set -euo pipefail
  local ptx=$1 one=${1%.ptx} status=0 bad=0 name none taken
  name=$(cat "$one.name")
  mkdir "$one"; cp "$ptx" "$one/0.ptx"; cp "$work/float-inputs.txt" "$one/inputs.txt"; echo "0.ptx 0 0" > "$one/cases.txt"
  flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/probe" "$one" > "$one/out.txt" 2>&1 || status=$?
  if [ $status = 2 ] && grep -q 'the driver refuses it' "$one/out.txt"; then
    echo "  $name: $(sed 's/^.*the driver refuses it: //' "$one/out.txt" | grep -m1 . )"
  else cat "$one/out.txt"; echo "NOT REFUSED: $name"; bad=1; fi
  if [ -n "$assembler" ]; then
    none=$(sed -n 's/^-- none: //p' src/FloatRefused.antt | awk -F' [|] ' -v n="$name" '$1 == n { print $2 }')
    if taken=$(assemble "$ptx"); then
      if [ -n "$none" ]; then echo "MARKED AS NOT TAKEN BUT TAKEN ($taken): $name"; bad=1; else echo "    assembled with $taken"; fi
    elif [ -n "$none" ]; then echo "    no assembler takes it: $none ($taken)"
    else echo "NOT ASSEMBLED: $name: $taken"; bad=1; fi
  fi
  [ $bad = 0 ] && touch "$one.fine"
}
export assembler
export -f assemble refuse
cp "$work/float-${floats[0]}/inputs.txt" "$work/float-inputs.txt"
printf '%s\n' "$d"/*.ptx | xargs -P "$jobs" -I{} bash -c 'refuse "$1" > "${1%.ptx}.log" 2>&1' _ {} || true
for ptx in "$d"/*.ptx; do
  cat "${ptx%.ptx}.log"
  [ -e "${ptx%.ptx}.fine" ] || { echo "FAILED: $(cat "${ptx%.ptx}.name")"; failed=1; }
done
[ $failed = 0 ] || { echo "THE COMPARISON FAILED"; exit 1; }
echo "all checks passed"
