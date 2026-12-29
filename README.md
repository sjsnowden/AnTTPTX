# AnTTPTX

NVIDIA's PTX instruction set in the proof checker AnTT: what each instruction does, defined on bits, and its text, printed from the same definitions. A theorem about a kernel is then a theorem about the program that the card is given.

The source is NVIDIA's "Parallel Thread Execution ISA", version 9.5; `§` in the files gives its sections.

**This is the first part. The rest of PTX is coming.**

| here | coming |
|---|---|
| whole numbers of 8 to 64 bits, packed and with carry | `cvt` of `e2m1x2`, and `.scaled::n1` with a factor |
| floating-point arithmetic of `f32`, `f64`, `f16`, `bf16` and their pairs, with rounding and approximate; mixed precision, comparison, selection, `cvt` | functions and calls |
| floating-point formats of 8 bits and less: `cvt`, and `add`, `sub`, `mul`, `fma` on four numbers at once | textures and surfaces |
| logic, shifts, comparisons, conversions | matrix and tensor instructions |
| global, shared, local and constant memory, generic addresses | clusters, asynchronous copies, mbarrier |
| atomics up to 128 bits and on floating-point numbers, fences, barriers | video, stack and miscellaneous instructions |
| branches, warp instructions | |

Some forms within the left column are still to come too, among them `ldu`, `discard`, packed `set`, `set` of whole numbers into `.s32` or with `lo`, `ls`, `hi`, `hs`, L2 eviction priorities and `cache_policy`.

## Files

| file | what it has |
|---|---|
| [Num.antt](src/Num.antt) | whole numbers as rows of bits |
| [Float.antt](src/Float.antt) | floating-point formats, rounding and exact arithmetic |
| [Approx.antt](src/Approx.antt) | what the approximate functions may give |
| [Ptx.antt](src/Ptx.antt) | the instructions, and what each does for one thread |
| [Card.antt](src/Card.antt) | all threads: steps, barriers, warps, data races, and `Always`, the form of a theorem about a kernel |
| [Print.antt](src/Print.antt) | the text for NVIDIA's driver |
| [Probe](src/Probe), [FloatProbe](src/FloatProbe) | instructions to compare with a real card |

A theorem rests on these files, all but the last row, being right. That is why they are compared with a card.

## Use

AnTT comes from a checkout of `anthropics/rattle` beside this folder, built there with `cargo build --release -p antt`. Another AnTT project mounts this folder as `isa` in its `antt-project.json`:

```json
"mounts": {"isa": "../AnTTPTX"}
```

`./check.sh` checks every definition, runs over 1,000 instruction forms on the card and compares every word with what the definitions give or, where several results are allowed, asks whether it is one of them. It needs an NVIDIA card, `cuda.h` and gcc. It was run on an RTX 5080 with driver 595.104.02, as PTX 9.3 for `sm_120f`. `ANTT` names another AnTT program, and `GPU_LOCK` a lock file if programs share the card. `./order.sh` runs separate tests of memory order.

## Good to know

- **Undefined means unprovable.** What the document calls undefined is `wrong` here, and a kernel that does it cannot be proved. The same holds for a form that the document does not have, even if the driver takes it. Where the document is unclear, the definitions allow less.
- **In a few places the card differs from the document, and the definitions follow the card:** the carry flag after `sub.cc`, `subc` and `subc.cc` (1 when nothing was borrowed); position and length of the 64-bit `bfe` and `bfi` (not taken modulo 256); `fns` with the offset -2^31 (0); `abs.f64` of a signalling NaN (it comes out quiet); `cvt.rm.ftz.f16.f32` and `.rp` (subnormal inputs are not flushed); the error of `tanh.approx.bf16`, which for one input is just above 2^-8; `cvt` of a negative number into `ue8m0` (its size is converted), and of one that is too large, without `.satfinite` (a NaN).
- **Not compared with a card,** because the driver or the card does not take them: what [FloatRefused.antt](src/FloatRefused.antt) lists, among it `sin` and `cos` with `.2pi`, mixed precision in pairs, `.pzo` and `.rs`, all but a few forms with formats of 8 bits and less, `.noftz` with `.f32` atomics, and `redux.sync` of `.f32`. For those with new arithmetic, [FloatFacts.antt](src/FloatFacts.antt) has cases worked out by hand.
- **Nothing is said** of the bits of a `.tf32` result, which the document leaves to the implementation. With `.rs` either neighbour is allowed. Nor is anything said of a number in the `.s2f6` format, of what a negative number becomes in `ue5m3`, or a NaN or a number that is too large without `.satfinite`, or of `redux.sync` of `.f32` on subnormal numbers.
- **Atomics on pairs in shared memory have no meaning here:** `atom.shared.add.noftz.f16x2`, `.bf16x2` and `red` of these. NVIDIA's assembler makes wrong code for some of them: if the operand comes from `cvt.u32.u64`, the upper number added is bits 32 to 47 of the 64-bit register, and not bits 16 to 31.
- **A NaN that an atomic leaves in memory** can have any bits: the document gives none. The order of additions that round can be told from the result, so several threads may add floating-point numbers to one place between two barriers only if that is the launch's single counter word (`Counter` in Card.antt); vectors and pairs never count as one atomic operation.
- **Only a barrier orders two threads.** Fences and marks such as `.acquire` are defined and printed, but the race rule does not use them. An atomic with `.cta` scope on global memory counts as a plain access there.
- **Launches have one dimension,** and the definitions are for `sm_70` and later.
- **Buffers and address windows.** A theorem about a kernel with `cvta.to.global` takes `OutsideWindows` as a condition on the launch: the buffers lie outside the windows of shared, local and constant memory. `Placed` has the other things the driver sees to: where variables and windows lie.

## License

Apache License 2.0, see [LICENSE](LICENSE).
