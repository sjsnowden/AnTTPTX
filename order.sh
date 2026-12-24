#!/bin/bash
# Tests on the card that memory is ordered (src/Probe/Marks/Order.antt). It can find a fault and cannot show that there is none, and it is no part
# of check.sh. usage: ./order.sh [LAUNCHES] (500 by default: 8 million pairs a case). Exit 1 if a forbidden result was seen.
set -euo pipefail
cd "$(dirname "$0")"
antt=${ANTT:-../rattle/rattle/build/cargo/release/antt}
mkdir -p build
work=$(mktemp -d build/order.XXXXXX)
trap 'rm -rf "$work"' EXIT
ANTT_CACHE_DIR=$PWD/$work/cache prlimit --as=10000000000 timeout 600 "$antt" nf --whole src/Probe/Marks/Order.antt text < /dev/null > "$work/text.json" 2> "$work/text.log" || { cat "$work/text.log"; exit 1; }
python3 -I - "$work" <<'P'
import json, re, sys
d = sys.argv[1]
parts = re.split(r"^//@case (.*)\n", json.loads(open(f"{d}/text.json").read()), flags=re.M)[1:]
open(f"{d}/names.txt", "w").write("".join(n + "\n" for n in parts[0::2]))
for i, text in enumerate(parts[1::2]): open(f"{d}/{i}.ptx", "w").write(text)
P
gcc -O2 -Wall -o "$work/order" order.c -lcuda
flock ${GPU_LOCK:-/tmp/gpu-card.lock} timeout 100 "$work/order" "$work" "${1:-500}"
