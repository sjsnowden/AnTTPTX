#!/bin/bash
# Do the tests of self.sh see a wrong card? It makes cards that are wrong in what no theorem speaks of, by changing the printed text of one test, runs the program self on them, and
# exits 0 only if each is seen, or, where that can't be, if the output says so. No list of mistakes is complete; these are ones that passed once.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
work=$(mktemp -d build/wrong.XXXXXX)
trap 'rm -rf "$work"' EXIT
. ./self-lib.sh
print_tests; find_tools; cards=0
list=$work/names.txt; cut -d'|' -f2 "$work/list.txt" > "$list"

# card WHAT TEST short|long WANTED CHANGE-IN-THE-FIRST CHANGE-IN-THE-SECOND: the changes are for sed. WANTED is what the output has to have: with "seen: " before it, self
# has to fail too, and with "said: " it has to pass. TEST is the name of one, or else a part of the name of the first that has it.
card() {
  local n d says=0 wanted=${4#*: }; cards=$((cards + 1)); d=$work/card$cards; mkdir "$d"
  n=$({ grep -nxF " $2" "$list" || grep -nF "$2" "$list"; } | head -1 | cut -d: -f1); n=$((n - 1))
  sed "$((n + 1))!d" "$work/list.txt" | sed "1i $(head -1 "$work/list.txt")" > "$d/list.txt"
  cp "$work/0.tested.ptx" "$work/0.compared.ptx" "$d"
  sed -E "$5" "$work/$n.tested.ptx" > "$d/1.tested.ptx"; sed -E "$6" "$work/$n.compared.ptx" > "$d/1.compared.ptx"
  for i in tested:"$5" compared:"$6"; do if [ -n "${i#*:}" ] && cmp -s "$work/$n.${i%%:*}.ptx" "$d/1.${i%%:*}.ptx"; then echo "THE CHANGE FINDS NO LINE: $1"; exit 1; fi; done
  assemble "$d" > /dev/null
  echo "$1"
  at_card "$d" 1 1 "$3" > "$d/out" || says=$?
  head -1 "$d/out"
  if [ $says != "$([ "${4%%: *}" = seen ] && echo 1 || echo 0)" ] || ! grep -q "$wanted" "$d/out"; then echo "NOT AS IT SHOULD BE: exit $says, wanted \"$4\""; exit 1; fi
}

# One too many in lane 3 of a warp, for the operands that $1 names (%p91), given the lane in %r90 and the operand in %r1.
lane() { echo "/popc\.b32 %r6, %r1;/a and.b32 %r90, %r102, 31; and.b32 %r91, %r1, 31; $1 setp.eq.u32 %p90, %r90, 3; and.pred %p90, %p90, %p91; add.u32 %r92, %r6, 1; selp.b32 %r6, %r92, %r6, %p90;"; }
card "no mistake" "popc.b32 %r6, %r1" short "said: bits that differ: 00000000" "" ""
card "popc wrong in lane 3, for operands whose lower 5 bits are not 3" "popc.b32 %r6, %r1" short "seen: DIFFERENT BITS" "$(lane "setp.ne.u32 %p91, %r91, 3;")" ""
card "popc wrong in lane 3, for operands whose lower 5 bits are 20" "popc.b32 %r6, %r1" short "seen: DIFFERENT BITS" "$(lane "setp.eq.u32 %p91, %r91, 20;")" ""
one="setp.eq.u32 %p91, %r1, 3000000000;"
card "popc wrong in lane 3, for one operand that this lane does not meet in the short run: not seen there, as self.sh says at the end" "popc.b32 %r6, %r1" short "said: bits that differ: 00000000" "$(lane "$one")" ""
card "the same, in the long run" "popc.b32 %r6, %r1" long "seen: DIFFERENT BITS" "$(lane "$one")" ""
card "mul.lo.u16 adds, and the second kernel does not compare" "mul.lo.u16 %h6, %h1, %h2" short "seen: CHANGED BITS NOT NOTICED ffffffff" "s/mul\.lo\.u16 %h6/add.u16 %h6/" "s/or\.b32 %r105, %r105, %r90/or.b32 %r105, %r105, 0/"
card "mul.lo.u16 adds, and the second kernel compares" "mul.lo.u16 %h6, %h1, %h2" short "seen: DIFFERENT BITS" "s/mul\.lo\.u16 %h6/add.u16 %h6/" ""
card "the first kernel stores only the first time" "cvt.u8.u32 %b1, %r1" short "seen: DIFFERENT BITS" 's/^(L[0-9]+:) (st\.global\.b32 .*)/setp.eq.u32 %p99, %r100, 0;\n\1 @%p99 \2/' ""
card "and.b16 and and.b32 are both wrong for one pair: not seen, but the line says that the test says nothing new of the card" "and.b16 %h6, %h1, %h2" short "said: nothing new of the card" \
  '/cvt\.u32\.u16 %r6, %h6;/a setp.eq.u32 %p90, %r1, 1450709556; selp.b32 %r6, 7, %r6, %p90;' '/mov\.b32 %r21, %r6;/i setp.eq.u32 %p90, %r0, 1450709556; selp.b32 %r6, 7, %r6, %p90;'
# Tests with operands that cannot all run.
sums="add.cc.u32 %r6, %r1, %r2; addc.cc.u32 %r7, %r3, %r4; addc.u32 %r8, 0, 0"
card "the last addc loses the carry" "$sums" short "seen: DIFFERENT BITS" 's/addc\.u32 %r8, 0, 0;/mov.b32 %r8, 0;/' ""
card "the carry into the second word is lost in lane 3 only" "$sums" short "seen: DIFFERENT BITS" \
  '/addc\.cc\.u32 %r7/a and.b32 %r90, %r102, 31; setp.eq.u32 %p90, %r90, 3; add.u32 %r91, %r3, %r4; selp.b32 %r7, %r91, %r7, %p90;' ""
card "mul.hi.u64 wrong in one bit of the upper word, for one pair of awkward numbers, in lane 3 only" "mul.hi.u64 %rd6, %rd1, %rd2" short "seen: DIFFERENT BITS" \
  '/mul\.hi\.u64 %rd6/a and.b32 %r90, %r102, 31; setp.eq.u32 %p90, %r90, 3; setp.eq.u64 %p91, %rd1, 18446744073709551615; setp.eq.u64 %p92, %rd2, 4294967297; and.pred %p90, %p90, %p91; and.pred %p90, %p90, %p92; xor.b64 %rd90, %rd6, 1099511627776; selp.b64 %rd6, %rd90, %rd6, %p90;' ""
card "add.u32 wrong for one constant and one operand" "add.u32 %r6, %r1, 1; add.u32 %r7, %r1, 4294967295; add.u32 %r8, %r1, 2147483648; add.u32 %r9, %r1, 3735928559" short "seen: DIFFERENT BITS" \
  '/add\.u32 %r9, %r1/a setp.eq.u32 %p90, %r1, 3000000000; selp.b32 %r9, 0, %r9, %p90;' ""
card "vabsdiff4 wrong in the lowest bit of the third byte, where that byte of the first operand is 128" "vabsdiff4.u32.u32.u32 %r6.b3210, %r1.b3210, %r2.b7654, %r3" short "seen: DIFFERENT BITS" \
  '/vabsdiff4\.u32/a shr.u32 %r90, %r1, 16; and.b32 %r90, %r90, 255; setp.eq.u32 %p90, %r90, 128; xor.b32 %r91, %r6, 65536; selp.b32 %r6, %r91, %r6, %p90;' ""
ratio="div.u32 %r6, %r1, %r2; rem.u32 %r7, %r1, %r2"
less='/rem\.u32 %r7/a setp.eq.u32 %p90, %r1, 4294967295; setp.eq.u32 %p91, %r2, 3; and.pred %p90, %p90, %p91; sub.u32 %r90, %r6, 1; add.u32 %r91, %r7, %r2; selp.b32 %r6, %r90, %r6, %p90; selp.b32 %r7, %r91, %r7, %p90;'
card "div one too small and rem larger by the divisor, for one pair, so that a = q b + r still holds" "$ratio" short "seen: DIFFERENT BITS" "$less" ""
card "the same, and the second kernel does not ask whether r < b" "$ratio" short "said: bits that differ: 00000000" "$less" 's/selp\.b32 %r56, %r57, 0, %p42;/mov.b32 %r56, 0;/'
card "the second kernel asks nothing about div and rem" "$ratio" short "seen: CHANGED BITS NOT NOTICED" "" 's/or\.b32 %r90, %r55, %r56;/mov.b32 %r90, 0;/'
card "mad.hi.u32 wrong for one triple that does not run: not seen, and the line says that not all ran" "mad.hi.u32 %r6, %r1, %r2, %r3" short "said: not all: every combination" \
  '/mad\.hi\.u32 %r6/a setp.eq.u32 %p90, %r1, 3000000001; setp.eq.u32 %p91, %r2, 3000000003; setp.eq.u32 %p92, %r3, 3000000007; and.pred %p90, %p90, %p91; and.pred %p90, %p90, %p92; selp.b32 %r6, 0, %r6, %p90;' ""
card "div of two negative numbers is rounded the wrong way where the quotient is odd" "neg.s64 %rd40, %rd40; mov.b64 %rd26, %rd40" short "seen: DIFFERENT BITS" \
  '/div\.s64 %rd6, %rd26, %rd36;/a and.b64 %rd90, %rd6, 1; setp.ne.s64 %p90, %rd90, 0; setp.lt.s64 %p91, %rd26, 0; and.pred %p90, %p90, %p91; sub.s64 %rd91, %rd6, 1; selp.b64 %rd6, %rd91, %rd6, %p90;' ""
card "dp4a takes the second operand with a sign where it has none" "dp4a.u32.u32 %r6, %r1, %r2, %r3; dp4a.u32.s32" short "seen: DIFFERENT BITS" 's/dp4a\.s32\.u32 %r8/dp4a.s32.s32 %r8/' ""
card "vmad forgets to limit its sum" "vmad.s32.s32.s32.sat %r6, %r1, %r2, %r3; vmad.s32.s32.s32.shr7" short "seen: DIFFERENT BITS" 's/vmad\.s32\.s32\.s32\.sat %r6/vmad.s32.s32.s32 %r6/' ""
card "fns gives the place before the right one where that is 31, in lane 3 only" "fns.b32 %r6" short "seen: DIFFERENT BITS" \
  '/fns\.b32 %r6/a and.b32 %r90, %r102, 31; setp.eq.u32 %p90, %r90, 3; setp.eq.u32 %p91, %r6, 31; and.pred %p90, %p90, %p91; selp.b32 %r6, 30, %r6, %p90;' ""
card "shr.u64 wrong for amounts of 192 to 255" "shr.u64 %rd7, %rd1, %r2" short "seen: DIFFERENT BITS" \
  '/shr\.u64 %rd7, %rd1, %r2;/a setp.ge.u32 %p90, %r2, 192; setp.le.u32 %p91, %r2, 255; and.pred %p90, %p90, %p91; selp.b64 %rd7, 7, %rd7, %p90;' ""
card "the assembler takes the name hs for hi" "setp.hs.u64" short "seen: DIFFERENT BITS" 's/setp\.hs\.u64/setp.hi.u64/' ""
# Video instructions: where operands are left out nothing is seen, and the line says that they are.
card "vadd.sat gives 7 for a sum above 2^32-1, where the real card does not do what PTX says either: not seen, and the line says that this is left out" "vadd.u32.u32.u32.sat %r6, %r1, %r2; vadd.u32.u32.u32.sat.add" short "said: 0 where THIS CARD DEPARTS FROM PTX" \
  '/vadd\.u32\.u32\.u32\.sat %r6/a not.b32 %r90, %r1; setp.gt.u32 %p90, %r2, %r90; selp.b32 %r6, 7, %r6, %p90;' ""
card "vmad.sat with a byte of %r1 gives 0 where the whole %r1 is 2^31 or more: not seen, because the test leaves these out for the instruction beside it" "vmad.s32.u32.u32.sat.shr15 %r6, %r1, %r2, %r3; vmad.s32.u32.u32.sat %r7, %r1.b2, %r2, %r3" short "said: 0 where THIS CARD DEPARTS FROM PTX" \
  '/vmad\.s32\.u32\.u32\.sat %r7/a setp.ge.u32 %p90, %r1, 2147483648; selp.b32 %r7, 0, %r7, %p90;' ""
lane_of() { echo "shr.u32 $1, $2, $3; and.b32 $1, $1, 255;"; }
card "vset4.eq with a mask says unequal for all equal bytes from 12 to 126: not seen, because few operands are left" "vset4.s32.s32.eq %r6.b2, %r1.b2523, %r2.b7654, %r3" short "said: 0 where PTX contradicts itself" \
  "/vset4\.s32\.s32\.eq %r6/a $(lane_of %r90 %r2 8) $(lane_of %r91 %r2 16) setp.eq.u32 %p90, %r90, %r91; setp.ge.u32 %p91, %r90, 12; setp.le.u32 %p92, %r90, 126; and.pred %p90, %p90, %p91; and.pred %p90, %p90, %p92; and.b32 %r92, %r6, 4278255615; selp.b32 %r6, %r92, %r6, %p90;" ""
echo "all $cards cards are as they should be"
