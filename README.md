# AnTTPTX

NVIDIA's PTX instruction set in the proof checker AnTT: what each instruction does, defined on bits, and its text, printed from the same definitions. A theorem about a kernel is then a theorem about the program that the card is given.

The source is NVIDIA's "Parallel Thread Execution ISA", version 9.5; `§` in the files gives its sections.

**This is the first part. The rest of PTX is coming.**

| here | coming |
|---|---|
| whole numbers of 8 to 64 bits, packed and with carry | floating point, of every size |
| logic, shifts, comparisons, conversions | functions and calls |
| global, shared, local and constant memory, generic addresses | textures and surfaces |
| atomics up to 128 bits, fences, barriers | matrix and tensor instructions |
| branches, warp instructions | clusters, asynchronous copies, mbarrier |
| | video, stack and miscellaneous instructions |

Some forms within the left column are still to come too, among them `ldu`, `discard`, packed `set`, L2 eviction priorities and `cache_policy`.

## Files

| file | what it has |
|---|---|
| [Num.antt](src/Num.antt) | whole numbers as rows of bits |
| [Ptx.antt](src/Ptx.antt) | the instructions, and what each does for one thread |
| [Card.antt](src/Card.antt) | all threads: steps, barriers, warps, data races, and `Always`, the form of a theorem about a kernel |
| [Print.antt](src/Print.antt) | the text for NVIDIA's driver |
| [Probe](src/Probe) | instructions to compare with a real card |

A theorem rests on the first four files being right. That is why they are compared with a card.

## Use

AnTT comes from a checkout of `anthropics/rattle` beside this folder, built there with `cargo build --release -p antt`. Another AnTT project mounts this folder as `isa` in its `antt-project.json`:

```json
"mounts": {"isa": "../AnTTPTX"}
```

`./check.sh` checks every definition, runs over 1,000 instruction forms on the card and compares every word with what the definitions give. It needs an NVIDIA card, `cuda.h` and gcc. It was run on an RTX 5080 with driver 595.104.02, as PTX 9.3 for `sm_120f`. `ANTT` names another AnTT program, and `GPU_LOCK` a lock file if programs share the card. `./order.sh` runs separate tests of memory order.

## Good to know

- **Undefined means unprovable.** What the document calls undefined is `wrong` here, and a kernel that does it cannot be proved. Where the document is unclear, the definitions allow less.
- **In a few places the card differs from the document, and the definitions follow the card:** the carry flag after `sub.cc`, `subc` and `subc.cc` (1 when nothing was borrowed); position and length of the 64-bit `bfe` and `bfi` (not taken modulo 256); `fns` with the offset -2^31 (0).
- **Only a barrier orders two threads.** Fences and marks such as `.acquire` are defined and printed, but the race rule does not use them. An atomic with `.cta` scope on global memory counts as a plain access there.
- **Launches have one dimension,** and the definitions are for `sm_70` and later.
- **Buffers and address windows.** A theorem about a kernel with `cvta.to.global` takes `OutsideWindows` as a condition on the launch: the buffers lie outside the windows of shared, local and constant memory. `Placed` has the other things the driver sees to: where variables and windows lie.

## License

Apache License 2.0, see [LICENSE](LICENSE).
