# What self.sh and self-wrong.sh share. $work is a folder for what they make.
antt=${ANTT:-../rattle/rattle/build/cargo/release/antt}
cap() { prlimit --as=8000000000 timeout 300 "$antt" "$@" < /dev/null; }
value() { cap nf --whole "src/$1.antt" "$2" > "$work/$1.$2" 2> "$work/log" || { cat "$work/log"; exit 1; }; }

# Prints the kernels from AnTT into $work: basic.ptx with its numbers, N.tested.ptx and N.compared.ptx, and list.txt.
print_tests() {
  parts=$(grep -oE '^pub text(_\w+)? :' src/Suite.antt | cut -d' ' -f2)
  for part in $parts; do value Suite $part; done; value Suite how_many; value Basic text; value Basic inputs; value Basic wanted
  python3 -I - "$work" $parts <<'P'
import json, re, sys
d = sys.argv[1]
parts = re.split(r"^//@(tested .*|compared)\n", "".join(json.load(open(f"{d}/Suite.{part}")) for part in sys.argv[2:]), flags=re.M)[1:]
heads, texts = parts[0::2], parts[1::2]
if not heads or len(heads) % 2 or any(h != "compared" for h in heads[1::2]) or any(h == "compared" for h in heads[0::2]): sys.exit("the kernels do not come in pairs")
many = int(re.search(r"\d+", open(f"{d}/Suite.how_many").read())[0])
if many != len(heads) // 2: sys.exit(f"{len(heads) // 2} tests are printed, and the list has {many}: a text is missing in Suite.antt")
for i, text in enumerate(texts): open(f"{d}/{i // 2}.{'compared' if i % 2 else 'tested'}.ptx", "w").write(text)
open(f"{d}/list.txt", "w").write("".join(h.removeprefix("tested ") + "\n" for h in heads[0::2]))
open(f"{d}/basic.ptx", "w").write(json.load(open(f"{d}/Basic.text")))
for file, name in ("Basic", "inputs"), ("Basic", "wanted"): open(f"{d}/{name}.txt", "w").write(" ".join(re.findall(r"\d+", open(f"{d}/{file}.{name}").read())))
P
}

# Builds the program that runs the tests, and finds the newest assembler of NVIDIA that knows the card; $tools stays empty if there is none.
find_tools() {
  gcc -O2 -Wall -o "$work/self" self.c -lcuda
  target=$("$work/self")
  tools=$(for p in /usr/local/cuda*/bin "$(dirname "$(command -v ptxas || echo /none)")"; do
    if [ -x "$p/nvdisasm" ] && "$p/ptxas" --help 2> /dev/null | grep "$target\b" > /dev/null; then echo "$p"; fi; done | sort -V | tail -1)
}

# leave_newest: takes the tests at the end of the list away that only cards of another kind can run, and says so.
leave_newest() {
  python3 -I - "$work" "$target" <<'P'
import pathlib, re, sys
d, target = pathlib.Path(sys.argv[1]), sys.argv[2]
lines = (d / "list.txt").read_text().splitlines(keepends=True)
kinds = [re.search(r"^\.target (\S+)", (d / f"{i}.tested.ptx").read_text(), flags=re.M)[1] for i in range(len(lines))]
alien = [i for i, kind in enumerate(kinds) if kind.endswith("a") and kind != target + "a"]
if not alien: sys.exit()
if alien != list(range(alien[0], len(lines))): sys.exit("the tests for cards of one kind do not come last")
(d / "list.txt").write_text("".join(lines[:alien[0]]))
for i in alien:
    for k in "tested", "compared": (d / f"{i}.{k}.ptx").unlink()
print(f"  {len(alien)} tests of instructions that a card of the kind {target} does not have are left out")
P
}

# assemble DIR: machine code for every text in DIR, at most 4 at a time, and machine.txt. Without an assembler the driver makes the machine code, unseen.
assemble() {
  if [ -z "$tools" ]; then
    echo "  no assembler for $target found: the driver makes the machine code, and nobody looks at it"
    sed 's/.*/not seen/' "$1/list.txt" > "$1/machine.txt"; return
  fi
  for f in "$1"/*.ptx; do echo "$f"; done | xargs -P4 -I{} sh -c 'a=$(sed -n "s/^\.target \(sm_[0-9]*a\)$/\1/p" "$2"); "$1/ptxas" -lineinfo -arch="${a:-'"$target"'}" "$2" -o "${2%.ptx}.cubin" > "$2.log" 2>&1 || { echo "NOT TAKEN BY THE ASSEMBLER: $2"; head -3 "$2.log"; exit 1; }' _ "$tools" {} || return 1
  python3 -I machine.py "$1" "$tools/nvdisasm" "${target/sm_/SM}"
}

# at_card DIR FIRST COUNT short|long
at_card() { flock "${GPU_LOCK:-/tmp/gpu-card.lock}" timeout 100 "$work/self" "$@"; }
