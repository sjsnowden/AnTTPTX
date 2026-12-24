# AnTTPTX

NVIDIA's PTX instruction set, version 9.5, in the proof checker AnTT: what each instruction does, defined on bits; its text, printed from the same definitions; and a comparison of both with a real card.
The goal is every instruction of NVIDIA's "Parallel Thread Execution ISA". **The library has not landed here yet.**

## What it needs

- AnTT, from a checkout of `anthropics/rattle` beside this folder (`../rattle`), built there with `cargo build --release -p antt`. `ANTT=/path/to/antt` names another program.
- For the comparison: an NVIDIA card, its driver, `cuda.h` and gcc.

`./check.sh` checks every definition afresh and then compares the instructions with the card. Another AnTT project uses the library by mounting this folder as `isa` in its `antt-project.json`.

If several programs share the card, `GPU_LOCK` names the file that they lock in turn.

## License

Apache License 2.0, see [LICENSE](LICENSE).
