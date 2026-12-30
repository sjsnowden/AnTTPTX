# AnTTPTX

NVIDIA's PTX instruction set in the proof checker AnTT: what each instruction does, defined on bits, and its text, printed from the same definitions. A theorem about a kernel is then a theorem about the program that the card is given.

The source is NVIDIA's "Parallel Thread Execution ISA", version 9.5; `§` in the files gives its sections.

**The rest of PTX is coming.**

| here | coming |
|---|---|
| whole numbers of 8 to 64 bits, packed and with carry | textures and surfaces |
| floating-point arithmetic of `f32`, `f64`, `f16`, `bf16` and their pairs, with rounding and approximate; mixed precision, comparison, selection, `cvt` | matrix and tensor instructions |
| floating-point formats of 8 bits and less: `cvt`, and `add`, `sub`, `mul`, `fma` on four numbers at once | `setmaxnreg` and `multimem` |
| logic, shifts, comparisons, conversions | the directives for linking |
| global, shared, local and constant memory, generic addresses | |
| atomics up to 128 bits and on floating-point numbers, fences, barriers | |
| branches, warp instructions | |
| `cp.async` from global to shared memory, with groups; `mbarrier`, with `cp.async.mbarrier.arrive` | |
| bulk copies between global memory and a block's shared memory, `cp.reduce.async.bulk`, reports, proxy fences; `st.bulk`; `st.async` and `red.async` into global memory | |
| clusters: `.shared::cluster` memory, `barrier.cluster`, `mapa`, `getctarank`, `mbarrier` operations at other blocks, `st.async`, `red.async` and bulk copies between blocks, multicast, `clusterlaunchcontrol`, the special registers | |
| functions: direct calls, recursion, calls through a pointer, parameters in `.param` variables and registers | |
| the stack: `alloca`, `stacksave`, `stackrestore` | |
| video instructions, of one, two and four numbers | |
| `nanosleep`, `pmevent`, `trace.mark`, `trap`, `brkpt` | |
| the directives of a kernel: `.maxnreg`, `.maxntid`, `.reqntid`, `.minnctapersm`, `.pragma`, `.language`, `.reqnctapercluster`, `.maxclusterrank`, `.explicitcluster`, `.blocksareclusters` | |

Some forms within the left column are still to come too, among them `ldu`, `discard`, packed `set`, `set` of whole numbers into `.s32` or with `lo`, `ls`, `hi`, `hs`, L2 eviction priorities, `createpolicy` and `cache_policy` (also as the `.L2::cache_hint` of copies); and for functions, `.reg` parameters that are vectors or have 128 bits, `.attribute`, and the event labels of `trace.mark`; `.minperctamemory` with its special registers; and `.pragma "used_bytes_mask"`.

## Files

| file | what it has |
|---|---|
| [Num.antt](src/Num.antt) | whole numbers as rows of bits |
| [Float.antt](src/Float.antt) | floating-point formats, rounding and exact arithmetic |
| [Approx.antt](src/Approx.antt) | what the approximate functions may give |
| [Video.antt](src/Video.antt) | the video instructions |
| [Ptx.antt](src/Ptx.antt) | the instructions, and what each does for one thread |
| [Async.antt](src/Async.antt) | asynchronous copies and mbarriers: what they do, and what a thread knows to be done |
| [Card.antt](src/Card.antt) | all threads: steps, barriers, warps, clusters, data races, and `Always` and `AlwaysUnlessAborted`, the forms of a theorem about a kernel |
| [Print.antt](src/Print.antt) | the text for NVIDIA's driver |
| [Probe](src/Probe), [FloatProbe](src/FloatProbe) | instructions to compare with a real card |
| [Aborts.antt](src/Aborts.antt), [FloatRefused.antt](src/FloatRefused.antt) | kernels that the card has to end with an error, and forms that the driver does not take |
| [Launches.antt](src/Launches.antt), [Cancelled.antt](src/Cancelled.antt) | launches that the driver has to take or to refuse, and a launch whose blocks cancel others |
| [CallFacts.antt](src/CallFacts.antt), [FloatFacts.antt](src/FloatFacts.antt), [VideoFacts.antt](src/VideoFacts.antt), [AbortFacts.antt](src/AbortFacts.antt), [DirectiveFacts.antt](src/Print/DirectiveFacts.antt), [OrderFacts.antt](src/OrderFacts.antt), [BulkFacts.antt](src/BulkFacts.antt), [ClusterFacts.antt](src/ClusterFacts.antt) | small cases, among them calls that must have no meaning, and what a thread must not take as done; and how the two forms of a theorem differ |
| [Examples](src/Examples) | whole kernels, proved from beginning to end: [WaitingLoop.antt](src/Examples/WaitingLoop.antt) has threads wait for an mbarrier in a loop; [BulkCopy.antt](src/Examples/BulkCopy.antt) brings data to shared memory with a bulk copy and has every thread use it; both for one block and any number of threads that its launch and the size of the copy allow. [BulkCopyBack.antt](src/Examples/BulkCopyBack.antt) sends four words from shared to global memory with a bulk copy, after a proxy fence, for one thread; [Exchange.antt](src/Examples/Exchange.antt) has each block of a cluster read a word from the shared memory of the next, between two uses of `barrier.cluster`, for any number of clusters of up to 256 blocks of one thread |

A theorem rests on these files, all but the last five rows, being right. That is why they are compared with a card.

## Use

AnTT comes from a checkout of `anthropics/rattle` beside this folder, built there with `cargo build --release -p antt`. Another AnTT project mounts this folder as `isa` in its `antt-project.json`:

```json
"mounts": {"isa": "../AnTTPTX"}
```

`./check.sh` checks every definition, runs over 1,000 instruction forms on the card and compares every word with what the definitions give or, where several results are allowed, asks whether it is one of them. It needs an NVIDIA card, `cuda.h` and gcc. It was run on an RTX 5080 with driver 620.85.02, as PTX 9.5 for `sm_120f`. `ANTT` names another AnTT program, and `GPU_LOCK` a lock file if programs share the card. `./order.sh` runs separate tests of memory order.

## Good to know

- **Undefined means unprovable.** What the document calls undefined is `wrong` here, and a kernel that does it cannot be proved. The same holds for a form that the document does not have, even if the driver takes it. Where the document is unclear, the definitions allow less.
- **In a few places the card differs from the document, and the definitions follow the card:** the carry flag after `sub.cc`, `subc` and `subc.cc` (1 when nothing was borrowed); position and length of the 64-bit `bfe` and `bfi` (not taken modulo 256); `fns` with the offset -2^31 (0); `abs.f64` of a signalling NaN (it comes out quiet); `cvt.rm.ftz.f16.f32` and `.rp` (subnormal inputs are not flushed); the error of `tanh.approx.bf16`, which for one input is just above 2^-8; `cvt` of a negative number into `ue8m0` (its size is converted), and of one that is too large, without `.satfinite` (a NaN).
- **Not compared with a card,** because the driver or the card does not take them: what [FloatRefused.antt](src/FloatRefused.antt) lists, among it mixed precision in pairs, `.pzo` and `.rs`, all but a few forms with formats of 8 bits and less, and `redux.sync` of `.f32`. For those with new arithmetic, [FloatFacts.antt](src/FloatFacts.antt) has cases worked out by hand; and `trace.mark`, the reports of bulk copies, `.L2::evict_last` of the bulk prefetch, `applypriority.async.bulk` and `.multicast::cluster::32b`, which `sm_120f` does not have. [BulkFacts.antt](src/BulkFacts.antt) has cases of reports worked out by hand.
- **Nothing is said** of the bits of a `.tf32` result, which the document leaves to the implementation. With `.rs` either neighbour is allowed. Nor is anything said of a number in the `.s2f6` format, of what a negative number becomes in `ue5m3`, or a NaN or a number that is too large without `.satfinite`, or of `redux.sync` of `.f32` on subnormal numbers.
- **Atomics on pairs in shared memory have no meaning here:** `atom.shared.add.noftz.f16x2`, `.bf16x2` and `red` of these. NVIDIA's assembler makes wrong code for some of them: if the operand comes from `cvt.u32.u64`, the upper number added is bits 32 to 47 of the 64-bit register, and not bits 16 to 31.
- **A NaN that an atomic leaves in memory** can have any bits: the document gives none. The order of additions that round can be told from the result, so several threads may add floating-point numbers to one place between two barriers only if that is the launch's single counter word (`Counter` in Card.antt); vectors and pairs never count as one atomic operation.
- **Barriers and mbarriers order two threads, and nothing else does.** Fences and marks such as `.acquire` are defined and printed, but the race rule does not use them. An atomic with `.cta` scope on global memory counts as a plain access there.
- **Waiting for an mbarrier.** `mbarrier.test_wait` and `try_wait` may always answer "no" at first. A thread that goes on asking gets the "yes" at some time after the phase is complete, however long that takes. That the document does not promise in so many words; it is taken from what the card does. In 115,200 launches in which one thread of a warp came late to the mbarrier and the others were already asking, none hung, and no thread asked more than 154 times. A theorem that a kernel with such a loop ends rests on it. It also rests on the card going on with every thread that can go on, and finishing every copy.
- **Order through copies and mbarriers.** A copy is done for a thread once that thread has waited for it, or was told of it through an mbarrier. An arrival gives order with `.release` and a test with `.acquire`, which is also what the plain forms mean; with `.relaxed` they give none. A thread that can tell of an operation on an mbarrier without such order, from a relaxed answer or from `shfl`, may do nothing with that mbarrier until it has the order. A kernel that uses copies or mbarriers has no data race if each conflicting access is known to be done in this sense. It cannot be proved if it ends while a copy was not waited for.
- **Bulk copies** use another path to memory than loads and stores, the async proxy. What a thread did before counts for its bulk copy only after a `fence.proxy.async`. A bulk copy that was waited for counts for both. The mbarrier of a bulk copy hands on that copy, and not what its thread did before. The card may report the bytes of a copy in parts, so a kernel cannot be proved if a phase could be complete before all copies for it are done, for example because more bytes come than were expected. No thread knows when an `st.async` or `red.async` into global memory is done, not even its own, so nothing in the same launch may read what it wrote. Into the shared memory of another block, it reports to an mbarrier there; it does not use the async proxy, so a bulk copy of what it wrote needs a fence. The fences that work in one direction only are printed and give no order.
- **Clusters.** The size of a cluster and the distance between the shared memories of its blocks are part of the `Launch`; without a size each block is a cluster by itself. An address in `.shared::cluster` names a byte of any block of the cluster, and a `.shared` or generic instruction whose text does not say `.shared::cluster` may use such an address only if it is generic. A block may use the memory of another only once it can tell that the other has begun, from `barrier.cluster` for example, and only while that one has a thread that has not ended. The document promises only that the blocks of a cluster run at the same time.
- **Order between blocks** comes from `barrier.cluster`, unless it is `.relaxed`, and from an mbarrier. An arrival from another block needs `.cluster` as its scope, and so does the test that is to learn of it; the plain forms have `.cta`, which is enough inside one block. A copy to another block, `st.async` or `red.async` releases itself at that scope. `barrier.cluster` also makes each thread wait for the other threads of its warp, in both halves. What a block knows for the async proxy alone, from a wait with `.sync_restrict::proxy::async`, it does not hand on to other blocks.
- **What has no meaning between blocks:** `mbarrier.arrive` with a generic address of another block, where the document contradicts itself, and copies from shared memory, `st.async` and `red.async` with a `.shared::cluster` address in the block that begins them.
- **The end of a block.** Its shared memory ends with it. So when its last thread ends, no copy that uses that memory may be under way, and what other blocks did there must be known to one of its threads, as must its own bulk copies in a cluster of more than one block. To have seen it by a relaxed operation is not enough.
- **`clusterlaunchcontrol`.** A request to cancel a cluster may always fail, so a kernel can be proved only if it is right then too. If it succeeds, the cluster is one that has done nothing yet, and it counts as ended. After an answer that says "no" a block may not ask again. The number that comes back is opaque: only the queries say what it means.
- **Functions** stand after the kernel's own lines in the same list; a line `func` begins each, and its number is the function's name. A call is one instruction together with the `st.param` before it and the `ld.param` after it, because the document wants them there. Nothing is said of what is in the registers and the local memory of a function when it begins, in the part of a parameter that the caller did not fill, and in the carry flag after a call or a return. Arguments must match the function's parameters; anything else is `wrong`.
- **The stack.** A theorem about a kernel with calls or `alloca` speaks of launches whose stack is large enough: `stack_bytes` and `call_bytes` in `Launch`. The kernel itself counts as one call. If `local_span` leaves no room for the memory of a call, the thread cannot go on, so such a theorem also needs a launch with a `local_span` that is large enough. Where `alloca` and calls put their memory is left open, but for its alignment and that it lies on nothing else. The number that `stacksave` gives is good only for `stackrestore`: on the card it is not always the pointer of the last `alloca`, as the document says.
- **Video instructions: where the card does not do what the document says, the result can be any 32-bit number.** A kernel can be proved if it is right whatever that number is, or if it never comes there. That is so with `.sat`, when a `.u32` result is too large, when a negative result goes into a byte or half word, and when `vshl` or `vshr` saturates into one; with `.min` and `.max`, when the result is not in the range of its type, or it and `c` are both 2^31 or more, and for `vset` of `.s32` when `c` is; and with `.sat` or a scale of `vmad`, when a whole `.u32` register is 2^31 or more or the sum does not fit in 64 bits. The result can be any number too for `vset2` and `vset4` where the document's words and its pseudocode differ. The selector `.b1024` is right by the document, but NVIDIA's assembler reads it as a type and refuses the text.
- **`alloca` in a loop.** In some texts of a loop that runs `alloca` again and again without `stackrestore`, NVIDIA's assembler (13.0 to 13.5, and the driver's) gives two pieces the same address. The text printed here was right where that was tried, because every line has a label; check such a kernel on the card.
- **`trap` and `brkpt`** end or suspend the whole launch. There are two forms of a theorem. `Always` says that every launch ends with the right result, and does not hold of a kernel that can come to `trap` or `brkpt`. `AlwaysUnlessAborted` says that every launch ends with the right result or is aborted, so `@!%p trap;` is a test at run time: past it, `%p` is known. It says nothing of what an aborted launch leaves in memory, so it is of use only if the host looks at the error that the driver gives (719 on the card it was tried on). The other threads must do nothing undefined even after the `trap`, for the document does not say how soon they stop; and one that then waits for ever must wait for the thread at `trap`, at a barrier or in its warp. The thread at `trap` must have been on a straight way there: the place lies further down and has no guard, no branch, return, call or other barrier lies between, and the `trap` itself has a guard, so write `@!%p trap;` and not a branch around a plain `trap;`. Else it may have gone past, and nothing can be proved.
- **The directives of a kernel** change no result: an `Entry` is a kernel with its directives, and what is proved of the kernel holds with any of them. `.maxntid` and `.reqntid` make the driver refuse some launches, so a theorem about an entry may take `LaunchOf` as a condition on the launch. The assembler refuses the number 0 and those of 2^32 or more; it changes or ignores a `.maxnreg` that it cannot keep to. `.maxnctapersm` is the old name of `.minnctapersm`, and no version since 2.0 takes it. `.pragma "enable_smem_spilling"` is not here, because the document does not allow it in kernels whose shared memory is sized at the launch, as it is for all kernels printed here.
- **`ld.param.b128` is not here.** NVIDIA's assembler makes wrong code for it (13.0, 13.5 and the driver's): the upper 64 bits are lost. Two `.b64` do the same.
- **`.uni`** is only for `bra`, `ret` and direct calls without a guard, where it is plain that all threads go the same way.
- **Launches have one dimension,** and the definitions are for `sm_70` and later.
- **Buffers and address windows.** A theorem about a kernel with `cvta.to.global` takes `OutsideWindows` as a condition on the launch: the buffers lie outside the windows of shared, local and constant memory. `Placed` has the other things the driver sees to: where variables and windows lie.

## License

Apache License 2.0, see [LICENSE](LICENSE).
