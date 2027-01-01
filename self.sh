#!/bin/bash
# Does this card follow PTX? The card compares two ways to each result itself, and one word is read for each test. Exits 0 only if
#   1. AnTT accepts every file, afresh, with no hole and no axiom: among them the theorem that a word 0 means that the card was right on every input that ran (`zero_says`
#      in src/Suite.antt);
#   2. the basic instructions leave the words that AnTT gives, on the inputs that src/Basic.antt states;
#   3. NVIDIA's assembler takes every test in src/Suite.antt; the word of each is 0; and in each test, if one bit of the results of 32 threads is changed, one in each lane of a
#      warp, the second kernel notices just these. Where a result has several words, this is done for each of them.
# A test whose operands have at most 32 bits together runs on all of them (`every_number`), in 33 launches, or 65 for the tests with constants. Each thread also meets, for every
# number, one with the same lower 27 bits, or 26 (`lanes_meet`). With LONG=1 every number runs in every lane of a warp (`every_lane`).
# The operands of the other tests cannot all run. Their lines say "not all" and how many ran: every combination of 256 awkward numbers in every lane (`combinations_right`; of a
# fourth operand only 33 of them), and pseudorandom ones, of which nothing is proved but that the word 0 covers them too (`right_where`). More of these run with LONG=1.
# For each test it also says what the instruction in doubt became in the machine code, and whether the simpler way or the frame has that too (machine.py). Where the simpler way has it,
# the test says nothing new of the card, only of the assembler. At the end these are counted apart, with those where the machine code does not tell. The others often say the same thing many times:
# what they are is counted in kinds of machine instruction.
# What is assumed of the card, for every line that is printed: all lines but those in doubt do what src/Ptx.antt says; those in doubt leave the registers from %r100 and
# %rd100 on alone, write no memory, and the thread goes on behind them (`Spares` in src/Frame.antt). "every number" and "every pair" also need that the lines in doubt give equal
# results for equal operands at every time, in every block and thread (`Steady` in src/Tests.antt). And not proved are the text that src/Print.antt makes of the kernels, the assembler,
# and self.c, which launches them. ./self-wrong.sh plants mistakes in these. It needs an NVIDIA card with 1.1 GB free, the header cuda.h and gcc, and writes only below ./build.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
work=$(mktemp -d build/self.XXXXXX)
trap 'rm -rf "$work"' EXIT
export ANTT_CACHE_DIR=$PWD/$work/cache
. ./self-lib.sh

cap report --no-cache -j "${JOBS:-3}" src > "$work/report.json" 2> "$work/report.log" || true
python3 -I - "$work/report.json" <<'P'
import json, pathlib, sys
text = open(sys.argv[1]).read()
if not text: sys.exit("NOT ACCEPTED: antt gave no report: " + open(sys.argv[1].replace(".json", ".log")).read()[:2000])
r = json.loads(text)
t, s = r["trust"], r["sums"]
if r["verdict"] != "accepted" or r["exit_status"] or s["not_admitted"] or s["modules_with_errors"]: sys.exit(f"NOT ACCEPTED: {r['verdict']} {s}")
if t["assumed"] or t["on_trust_by_module"] or t.get("elaboration_from_cache") or t.get("cached_with_natives"): sys.exit("NOT ACCEPTED: something is taken on trust")
if sorted(t["native_extensions"]) != ["char", "nat", "string"]: sys.exit(f"NOT ACCEPTED: native code {t['native_extensions']}")
checked = {m["name"] for m in r["modules"]}
for p in pathlib.Path("src").rglob("*.antt"):
    name = "isa" if str(p) == "src/Lib.antt" else "isa." + ".".join(p.with_suffix("").parts[1:])
    if name not in checked: sys.exit(f"NOT CHECKED: {p}")
print(f"accepted: {s['modules']} files, {s['admitted']} declarations, no holes, no axioms")
P

print_tests; find_tools; leave_newest; assemble "$work"
[ -z "${KEEP:-}" ] || cp "$work"/*.ptx "$work"/*.txt "$KEEP"

# A turn at the card is well below 100 seconds.
tests=$(wc -l < "$work/list.txt")
if [ -n "${LONG:-}" ]; then run=long turn=20; else run=short turn=100; fi
failed=0
for ((i = 0; i < tests; i += turn)); do at_card "$work" $i $((i + turn < tests ? turn : tests - i)) $run || failed=1; done
[ $failed = 0 ] || { echo "THE CARD DIFFERS, OR A TEST IS NONE"; exit 1; }
old=$(grep -c "^nothing new" "$work/machine.txt" || true)
if [ -n "$tools" ]; then
  echo "all $tests tests passed. Many of them say one thing: $(cat "$work/kinds.txt"). $old tests say nothing new of the card beside their simpler way, or it can't be told"
else echo "all $tests tests passed; how many of them say something new of the card was not looked at"; fi
echo "NOT SEEN: where the definitions leave a result open, 0 runs instead, and the lines say so."
echo "  $(cut -d'|' -f1 "$work/list.txt" | grep -c "DEPARTS FROM PTX" || true) tests of scalar video instructions leave out operands for which this card does NOT do what PTX says; README.md lists them under \"Video instructions\""
echo "  $(cut -d'|' -f1 "$work/list.txt" | grep -c "PTX contradicts" || true) tests of vset2 and vset4 leave out most operands, because PTX contradicts itself there"
echo "NOT AS IN PTX, and yet 0: in a few places the definitions follow the card where it differs from the document: the flag after sub.cc, subc and subc.cc, place and length of bfe and bfi of 64 bits, fns with the offset -2^31; see README.md"
some=$(cut -d'|' -f1 "$work/list.txt" | grep -c "not all" || true)
echo "$some of the tests ran on some of their operands only, as their lines say. For the other $((tests - some)):"
if [ -n "${LONG:-}" ]; then echo "every number ran in every lane of a warp"
else echo "every number ran, but not in every lane: not seen is a mistake of one lane for operands that differ from all it met in the upper 5 bits, or 6. LONG=1 ./self.sh runs every number in every lane"; fi
