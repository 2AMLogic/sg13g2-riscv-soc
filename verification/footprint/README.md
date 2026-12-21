# Firmware footprint harness

Measures how much of each on-die SRAM a firmware image needs, against the
memory map proposed in PR #9: a 4 KiB instruction SRAM at `0x1000_0000` and a
4 KiB data SRAM at `0x2000_0000`. The map is `Status: proposed`; the head it
was read from is in [`harness/memmap.py`](harness/memmap.py).

Each memory is judged on its own. An image whose total fits in 8 KiB can
still overflow one of them, and this harness reports that.

Results are records under
[`verification/records/footprint/`](../records/footprint/). They are
append-only: a new measurement adds a record and never edits an old one.

## What is here

| Path | What it is |
|---|---|
| `firmware/` | `uartmon`, the workload, with its startup code and linker script, and the boot ROM reset stub the harness boots through. New local firmware: it is not one of the origin's boot or SoC test images and is not part of the reused suite |
| `stimulus/` | the UART session the workload is exercised with, and the transcript it must produce |
| `harness/` | the tools, Python standard library only |
| `tests/` | their tests |

## What the tools do

1. **Build** (`harness/build.py`). Compiles the workload with a RISC-V GCC
   from a copy of the sources, by relative path, so the ELF and the linker map
   are the same wherever they are built. It links twice: once with the real
   region origins and 1 MiB lengths, so an over-size image still links and can
   be measured, and once with the real 4 KiB lengths, to get the linker's own
   opinion.
2. **Account** (`harness/account.py`). Charges every allocated ELF section to
   the region it lives in, alignment padding included, and charges the load
   image of initialized data to the region that stores it. Sizes come from
   section and program headers, never from the length of a padded memory
   image. The boot ROM is a separate region.
3. **Bound the stack** (`harness/stackbound.py`). Adds the deepest call chain
   from the entry point to the deepest interrupt handler, using the frame
   sizes and call graph GCC records, and checks them against the linked code.
   It refuses recursion, calls through pointers and frames of dynamic size.
4. **Simulate** (`harness/rv32.py`, `harness/soc.py`, `harness/session.py`).
   Runs the image from the reset vector on an RV32IMC model with memories of
   exactly the proposed sizes. An access one byte outside a region ends the
   run with the address; nothing aliases. It records the lowest stack pointer
   and every data SRAM byte touched, and repeats the session at many
   interrupt phases.
5. **Report** (`harness/measure.py`, `harness/report.py`). Bytes required,
   available and left over for each memory, plus the consistency checks
   between the four steps above.

Two extra builds of the same sources are measured with each record as limit
checks: one overflows only the instruction SRAM, the other only the data
SRAM, and in both the total fits in 8 KiB.

## Running it

From the repository root. Building needs a RISC-V GCC on `PATH`; set
`RISCV_PREFIX` to choose the tool prefix (default: the first of
`riscv64-unknown-elf`, `riscv-none-elf`, `riscv32-unknown-elf`).

```
make -C verification/footprint test      # all tests
make -C verification/footprint measure   # measure into verification/footprint/build/
make -C verification/footprint verify    # rebuild and compare with the latest record
make -C verification/footprint record    # append a new record (needs a clean tree)
```

Without a RISC-V GCC, `make test` still runs the tests that need no compiler
and skips the end-to-end ones; the other targets stop with exit status 2.

`measure` exits 0 when the measurement completed and its checks agree, whether
or not the image fits: an over-budget result is a result. It exits 1 when a
check fails.

## Limits of the method

- The simulator is an instruction-level model with register-level peripherals
  written from the spec tables in PR #9. No SoC RTL is pinned in this
  repository yet, and the model is not a cycle model of CVE2. Its decoder is
  compared with GNU objdump on every instruction of the built images.
- The stack requirement is the static bound. The simulator's observation is a
  cross-check and can only be lower or equal.
- A record describes one workload, one compiler and one set of flags.
