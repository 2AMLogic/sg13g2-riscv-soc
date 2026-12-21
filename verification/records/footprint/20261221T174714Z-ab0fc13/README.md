# Firmware footprint on the proposed 4 KiB + 4 KiB SRAM split

Record `20261221T174714Z-ab0fc13`. Workload `uartmon`, revision `0735d3a8a99d`. Memory map from PR #9 at `39e93f8`, which is `Status: proposed` and not ratified.

## Result

| Memory | Required (bytes) | Available | Headroom | Used | Result |
|---|---:|---:|---:|---:|---|
| Instruction SRAM (`0x10000000`) | 2,536 | 4,096 | 1,560 | 61.9 % | fits |
| Data SRAM (`0x20000000`) | 768 | 4,096 | 3,328 | 18.8 % | fits |

Each memory is judged on its own. The two requirements add up to 3,304 of 8,192 bytes; that sum is given for reference and decides nothing. [Limit checks](#limit-checks) shows two builds of this workload whose sum fits while one memory overflows.

The boot ROM is accounted separately: the harness's reset stub is 8 bytes of 4,096, and the workload places nothing else there.

This result holds for the workload, build and input named below. It is evidence for the capacity decision in #10. That decision, and ratification, stay with the operator.

## Workload

`uartmon` is a line-oriented UART command monitor ([`verification/footprint/firmware/`](../../../footprint/firmware/)):

- UART receive and transmit are interrupt-driven through ring buffers (64 and 128 bytes).
- A machine-timer interrupt ticks at 1 kHz, re-arming the 64-bit compare value each time.
- The timer interrupt toggles a GPIO heartbeat and appends to a 32-entry sample log.
- Ten commands: version, echo, CRC-32, integer statistics, GPIO, uptime, timed wait, log, settings and quit. Numbers are parsed and printed in decimal and in hexadecimal.
- Its settings are initialized data, so the image carries a `.data` load image.

It is new local firmware written for this measurement. It is separate from the origin's boot and SoC test images, which are padded boot-ROM images and never run from the instruction SRAM, and it is not part of the reused suite.

## Build

- Compiler: `riscv64-unknown-elf-gcc (g6afcc4f6d) 16.1.0`; linker: `GNU ld (GNU Binutils) 2.47.20260726`.
- Compile flags: `-march=rv32imc_zicsr -mabi=ilp32 -Os -ffreestanding -fno-builtin -ffunction-sections -fdata-sections -Wall -Wextra -Werror -fstack-usage -fcallgraph-info=su`.
- Link flags: `-march=rv32imc_zicsr -mabi=ilp32 -nostdlib -nostartfiles -Wl,--gc-sections`, with [`link.ld`](../../../footprint/firmware/link.ld). No C library and no libgcc are linked.
- ELF sha256 `3ab56f11543a7bd9eda436c7b59a8b965aa3fb162df192391c296d33e581cc59`; the linker map is [`baseline.map`](baseline.map). The map comes from the measurement link, which keeps the real region origins and makes each region 1 MiB long so that an over-size image still links and can be measured. A second, strict link uses the real 4,096-byte lengths; its outcome is in [Limit checks](#limit-checks).

## Input and completion condition

- Input: [`session.txt`](../../../footprint/stimulus/session.txt), sha256 `1ad779794e864ab0…`: 23 command lines in 6 bursts, 351 bytes, sent at the UART's reset rate (115,200 baud at 50 MHz). Lines of a burst arrive back to back; the next burst waits for the prompts of the previous one.
- The session is run 64 times. Each run adds 797 more cycles to the host's think time, which moves every command against the 1 kHz tick and changes where interrupts land.
- Completion: the program counter reaches `_halt` after `quit`, with the UART idle, the transcript equal to [`session.expect`](../../../footprint/stimulus/session.expect), no byte dropped, and the tick count the workload prints agreeing with the timer interrupts delivered.
- One run is 66,299 to 66,657 instructions over 3,084,128 to 3,384,550 clock cycles, 61.7 to 67.7 ms of device time at 50 MHz. 64 of 64 runs passed.

## Instruction SRAM

| Section | Role | Address | Bytes | Alignment | Padding before |
|---|---|---|---:|---:|---:|
| `.vectors` | runtime | `0x10000000` | 128 | 1 | 0 |
| `.text` | runtime | `0x10000080` | 2,040 | 2 | 0 |
| `.rodata` | runtime | `0x10000878` | 360 | 4 | 0 |
| `.data` | load image | `0x100009e0` | 8 | 4 | 0 |
| **Required** | | | **2,536** | | 0 |
| Available | | | 4,096 | | |

- `.vectors` is the 32-slot trap table. The pinned CVE2 forces `mtvec` to a 256-byte-aligned, vectored base, so the table sits at the base of the instruction SRAM and counts against it.
- `.rodata` stays in the instruction SRAM; the data port can read it.
- `.data` (load image) is the initial value of the workload's initialized data. Startup code copies it to the data SRAM.
- Sizes are taken from the ELF section and program headers. No padded memory image is involved.

## Data SRAM

| Section | Role | Address | Bytes | Alignment | Padding before |
|---|---|---|---:|---:|---:|
| `.data` | runtime | `0x20000000` | 8 | 4 | 0 |
| `.bss` | runtime | `0x20000008` | 568 | 8 | 0 |
| Static data | | | 576 | | 0 |
| Stack, worst case | bound | grows down from `0x20001000` | 192 | | |
| Heap | none | | 0 | | |
| **Required** | | | **768** | | |
| Available | | | 4,096 | | |

### Stack

- Bound: 192 bytes = 160 for the deepest call chain (`_start → main → put_field → put_str`) + 32 for the deepest interrupt handler (`isr_uart`).
- Handler depths: `isr_timer` 16, `isr_uart` 32, `trap_fatal` 0. Handlers do not nest: `mstatus.MIE` is cleared on entry and no handler sets it, which is checked in the linked code and observed in every run (deepest nesting seen: 1).
- Method: frame sizes and the call graph are the ones GCC records with `-fcallgraph-info=su` ([`baseline.su`](baseline.su)); each frame is cross-checked against the stack-pointer adjustment in the linked code. The analysis refuses recursion, calls through pointers and frames of dynamic size; the workload has none.
- Observed: the lowest stack pointer the simulator saw, over all 64 runs, is 192 bytes below the top (per-run peaks: 192). The requirement above uses the bound.

### Heap

None. The workload links no allocator, and no byte between the end of static data and the lowest stack pointer was read or written in any run.

### Fixed-address buffers

The workload uses none: every data SRAM access in every run fell inside a linker-managed section or the stack (0 bytes elsewhere), and all 576 bytes of static data were touched.

One fixed-address block exists outside this workload. The origin's pinned boot image (`firmware/boot/boot.S` at `2AMLogic/sky130-riscv-soc` `e0a4e18`) writes a result block at `0x2000_0000`–`0x2000_001F` by raw address, including a boot counter meant to survive reset. This workload's static data starts at `0x2000_0000` and would overwrite it. A product that keeps that block alongside an application has 32 fewer bytes of data SRAM for the application.

## Boot ROM

| Section | Role | Address | Bytes | Alignment | Padding before |
|---|---|---|---:|---:|---:|
| `.text` | runtime | `0x00000000` | 8 | 1 | 0 |

8 bytes of 4,096. The proposed spec has no loader yet (its open item 8), so the harness preloads the instruction SRAM the way a loader would and [`rom_stub.S`](../../../footprint/firmware/rom_stub.S) only jumps to the entry at `0x1000_0080`. A real loader will be larger; it lives in the ROM and takes nothing from either SRAM. The origin pads every ROM image to 1,024 words, 4,096 bytes, whatever it holds (`firmware/build-image.sh` at `2AMLogic/sky130-riscv-soc` `e0a4e18`), so the length of an image says nothing about how much of a memory is needed.

## Limit checks

Two more builds of the same sources show that an overflow of one memory is reported when the total still fits in 8 KiB. They are checks of the method. The baseline above is the measurement.

| Build | Instruction SRAM | Data SRAM | Sum of 8,192 | Result | Strict 4 KiB link | Simulator |
|---|---:|---:|---:|---|---|---|
| `baseline`: the measured workload (`-Os`) | 2,536 | 768 | 3,304 | fits | links | 64 of 64 runs pass |
| `O0`: limit check: the same source unoptimized (`-O0`) | 4,484 (**+388**) | 988 | 5,472 | **overflow**: Instruction SRAM | `ISRAM` overflowed by 388 | refused: the image needs 4484 bytes of the instruction SRAM, which has 4096: 388 bytes do not fit |
| `log512`: limit check: the sample log deepened from 32 to 512 entries (`-Os -DLOG_DEPTH=512u`) | 2,608 | 4,608 (**+512**) | 7,216 | **overflow**: Data SRAM | `DSRAM` overflowed by 320 | refused: store outside every writable region: 0x20001000 is the first byte past the end of the data SRAM (0x20000000-0x20000fff, 4096 bytes) |

The data SRAM figure includes the stack bound, which the linker does not know about; the linker's figure for that memory is therefore smaller by the stack. Maps: [`baseline.map`](baseline.map), [`O0.map`](O0.map), [`log512.map`](log512.map).

## Consistency checks

`baseline`: 11 of 11 passed.

- pass: the stack starts at the true top of the data SRAM
- pass: static data ends where the data SRAM sections end
- pass: the application places nothing in the boot ROM
- pass: the entry point is at the fixed address the boot ROM jumps to
- pass: the boot ROM stub places nothing in either SRAM
- pass: the compiler's frame sizes match the linked code
- pass: no interrupt handler can re-enable interrupts
- pass: no heap allocator is linked
- pass: the strict 4 KiB link succeeds exactly when the sections fit
- pass: the workload completes the session inside both SRAMs at every phase
- pass: the observed stack never exceeds the bound

`O0`: 13 of 13 passed.

- pass: the stack starts at the true top of the data SRAM
- pass: static data ends where the data SRAM sections end
- pass: the application places nothing in the boot ROM
- pass: the entry point is at the fixed address the boot ROM jumps to
- pass: the boot ROM stub places nothing in either SRAM
- pass: the compiler's frame sizes match the linked code
- pass: no interrupt handler can re-enable interrupts
- pass: no heap allocator is linked
- pass: the strict 4 KiB link succeeds exactly when the sections fit
- pass: the linker reports the same overflow, in bytes, as the accounting
- pass: the simulator refuses the over-budget image
- pass: the build overflows exactly the region it was made to overflow
- pass: the combined footprint still fits in the sum of the two SRAMs

`log512`: 13 of 13 passed.

- pass: the stack starts at the true top of the data SRAM
- pass: static data ends where the data SRAM sections end
- pass: the application places nothing in the boot ROM
- pass: the entry point is at the fixed address the boot ROM jumps to
- pass: the boot ROM stub places nothing in either SRAM
- pass: the compiler's frame sizes match the linked code
- pass: no interrupt handler can re-enable interrupts
- pass: no heap allocator is linked
- pass: the strict 4 KiB link succeeds exactly when the sections fit
- pass: the linker reports the same overflow, in bytes, as the accounting
- pass: the simulator refuses the over-budget image
- pass: the build overflows exactly the region it was made to overflow
- pass: the combined footprint still fits in the sum of the two SRAMs

## What this does not cover

- **A C library.** The workload is freestanding. The compiler on the measuring host ships libc and libgcc for its default target only (`-print-multi-lib`: `.;`), so a build that links `printf`, `malloc` or 64-bit division helpers was not measured.
- **Other firmware classes.** No SPI or flash loader, no GPIO interrupts, no protocol stack, no RTOS. The workload drives GPIO bits 7 to 0; the simulator models the proposed 16-bit port.
- **The loader.** The accounting assumes a loader fills only the instruction SRAM, so initialized data needs its load image there.
- **RTL.** No SoC RTL is pinned in this repository yet. The simulator is an instruction-level model with register-level peripherals written from the spec tables. It is not a cycle model of CVE2: it decides only where interrupts land, and the stack requirement uses the static bound.
- **Other compilers, versions and flags.** Sizes are those of the build above.

## Reproduce

From a clean checkout, with a RISC-V GCC on `PATH` (`RISCV_PREFIX` selects it):

```
make -C verification/footprint test      # unit and integration tests
make -C verification/footprint measure   # build, account, bound, simulate; report in build/
make -C verification/footprint verify    # rebuild and compare with the latest record
```

Measured at commit `ab0fc132f6419bed4021929ecb3af344973d30c8`. Source hashes, tool versions and the exact commands are in [`provenance.json`](provenance.json); every number above is in [`footprint.json`](footprint.json).
