# SoC specification — sg13g2-riscv-soc

- **Status**: proposed 2026-12-20. Not ratified. Ratification is a merged
  PR: an EE review and a market review by two distinct reviewers, neither the
  author, recorded against this head, then the operator's approval; the
  status line merges with it. Agents do not relax a row to make a result
  pass; a change to any row needs a new decision record.
- **Resolves**: #2
- **Decision record**:
  [0001 — SG13G2 SRAM and PDK porting](decision-records/0001-sg13g2-sram-and-pdk-porting.md)
- **Pins**: [`REUSE.md`](../REUSE.md) (proposed)
- This repo is a port. **Part A** is inherited from `2AMLogic/sky130-riscv-soc`
  and is not re-decided here; **Part B** is what the PDK changes and is
  decided here.
- Upstream facts carry a source (repo, commit, path), listed in
  § Sources. A statement marked *unverified* was not read from a source for
  this spec.

**Fmax rule.** Every frequency here is a *target* for a **signoff Fmax**
from static timing, stated with corner and layout state (pre-route /
post-route / extracted). No figure in this repo is *measured* until silicon
is on a bench, and a simulated or STA figure is never called measured.

## Parameter table

One row per `README.md` target-table row. Status is `proposed` or `open`; an
open row names what settles it in § Open items for ratification.

| # | `README.md` row | Target and stretch, as written there | Status | Decided in |
|---|---|---|---|---|
| 1 | Core supply (`VDD` thin-oxide `sg13g2_stdcell`) | 1.20 V ± 10% (`1.08–1.32 V`) across `-40 °C` to `125 °C`; no stretch | proposed rail; envelope qualification open | § Supply and power delivery, § STA corners |
| 2 | ISA & CPU pipeline | `RV32IMC` (Ibex / CVE2 2-stage pipeline, machine-mode CSR & vectored interrupts); no stretch | proposed (Part A) | § Part A |
| 3 | System clock frequency (post-route multi-corner STA closed) | `>= 50 MHz` across slow/typ/fast SG13G2 corners (`setup & hold slack >= 0`); stretch `>= 100 MHz` | proposed target; no closure claim can exist yet | § STA corners, § Fmax |
| 4 | Integrated on-die SRAM capacity | `>= 8 KiB` (`2 × 1024×32` or `8 × 256×32` banked `sg13g2-sram` hard macros); stretch `32 KiB` | proposed, in the `8 × 256×32` form; integrated SRAM deferred until a mask-capable macro passes byte-write and bank-boundary tests; the `2 × 1024×32` form is open | § SRAM |
| 5 | Peripherals & external bus | UART, 16-bit GPIO, SPI master, 64-bit timer, boot-ROM / external memory interface; stretch JTAG debug TAP | proposed; 16-bit GPIO, SPI and SPI-backed external memory stay open until re-pinned RTL passes register, interrupt and transfer tests; the boot flow needs a pinned loader (§ Boot sequence) | § Peripherals |
| 6 | Placed-and-routed SoC core area (including SRAM macros & halo/PDN) | `<= 1.20 mm²`; stretch `<= 0.75 mm²` | **open**: row 4 cannot meet it at the macro's pinned outline | § Area |

## Part A — inherited from `sky130-riscv-soc`

The origin's SoC spec was ratified 2026-10-17. A row here cites the origin; it
does not restate or re-decide the value. "The pin" is the origin commit
`e0a4e189e3d26ce9c7d640c071e139653820e2ab` (§ Reuse boundary).

| Item | Source at the pin | State |
|---|---|---|
| Core choice, ISA configuration, core pin | `spec/decision-records/0001-core-choice.md`; `rtl/soc_top.sv`: `MHPMCounterNum` 10, `MHPMCounterWidth` 40, `RV32E` 0, `RV32M` 2 (`RV32MFast`), `XInterface` 0, `debug_req_i` tied 0, `fetch_enable_i` tied 1 | Ratified at the origin; stamped, not re-decided |
| OBI crossbar topology | `spec/soc.md` row 5 and § Interconnect; `rtl/obi_xbar.sv` | Ratified at the origin; the single-port instruction SRAM is re-derived below |
| Memory-map bases, reset vector, interrupt map | `spec/soc.md` § Memory map | Ratified at the origin; region sizes are re-derived below |
| Trap entry | `spec/decision-records/0003-trap-vector-offset.md` | Ratified at the origin |
| Boot ROM and boot flow | `rtl/boot_rom.sv`; `firmware/boot/` | Ratified at the origin |
| UART, machine timer, 8-bit GPIO | `spec/decision-records/0005-uart-register-map.md`, `0004-peripheral-register-map.md`; `rtl/uart.sv`, `rtl/timer.sv`, `rtl/gpio.sv` | Ratified at the origin; the GPIO width is re-derived below |
| Clock and reset | `spec/soc.md` § Clock and reset; `rtl/rst_sync.sv` | Ratified at the origin |
| Boot firmware, SoC firmware images, cocotb benches | `firmware/`, `verification/` | Ratified at the origin; stamped |

**Core.** CVE2 (CV32E20), top module `cve2_top`, from `openhwgroup/cve2` at
`d7f21568028a1114be663599bd42145dccf28928`, used unmodified. `RV32IMC`:
`RV32E = 0`, `RV32M = RV32MFast` (`rtl/cve2_pkg.sv:38`), the C extension built
into the pipeline. The A (atomic) extension is not implemented: software that
requires atomics is outside this target. No debug module and no JTAG at the target: `debug_req_i`
is tied low. SystemVerilog reaches Icarus and Yosys through sv2v; the
converted core is generated into a build directory, never committed and never
edited.

**Vectored interrupts.** CVE2 initializes `mtvec` on boot to
`{boot_addr_i[31:8], 6'b0, 2'b01}` (`rtl/cve2_cs_registers.sv:520`), which is
vectored mode with a 256-byte-aligned base. With `boot_addr_i = 0x0000_0000`
an exception enters at `0x0000_0000` and an interrupt of cause `n` enters at
`4n` (`rtl/cve2_if_stage.sv:126-127`).

### Origin values re-derived for SG13G2

Each is **superseded by a Part B value** or **open**. This list changes no
Part B value.

| Origin row | Value at the pin | Disposition here |
|---|---|---|
| 7 SRAM source | OpenRAM `sky130_sram_2kbyte_1rw1r_32x512_8` macros | Superseded: `sg13g2-sram` hard macros (record 0001, decision 1) |
| 8 SRAM size and region sizes | 8 KB instruction + 8 KB data, `ISRAM_AW = DSRAM_AW = 11` | Superseded: 4 KB + 4 KB, `ISRAM_AW = DSRAM_AW = 10` (decision 2) |
| 8a SRAM macro organization | Instruction SRAM `1rw1r`: the data side on port 0 and the fetch on port 1, in parallel | Superseded: single-port 1RW for both memories, `ISRAM_1RW = 1` (decision 3) |
| 9 Peripherals | 8-bit GPIO; no SPI, SPI flash XIP a stretch only | 16-bit GPIO and an SPI master are README rows the origin does not deliver: origin changes, not local edits (decision 4) |
| 11 Signoff Fmax | 50 MHz at `ss_100C_1v60` | Superseded: the SG13G2 corners in § STA corners |
| 12 PVT corner set | `ss_100C_1v60`, `tt_025C_1v80`, `ff_n40C_1v95` | Superseded |
| 13 Standard cells | `sky130_fd_sc_hd` | Superseded: `sg13g2_stdcell` |
| 14 Signoff and macro coverage | STA closed at each corner that has a macro view | Tightened: setup and hold both closed at slow, typical and fast with every macro path constrained. A corner without a macro view blocks signoff; it is never skipped. **No corner has a macro view at the macro pin** |

## Part B — Interconnect

OBI v1.4 on both manager ports (origin row 5).

| Manager | Reaches |
|---|---|
| Instruction (CVE2 fetch) | boot ROM (read), instruction SRAM (read) |
| Data (CVE2 load/store) | boot ROM (read), instruction SRAM (read and write), data SRAM (read and write), peripheral window (read and write) |

Subordinates: boot ROM, instruction SRAM, data SRAM, peripheral window. Rules,
from `rtl/obi_xbar.sv` and `rtl/soc_fabric.sv` at the pin:

- **Timing contract.** A request is answered exactly one cycle after its
  grant, so responses return in order with no id tracking. A request is
  granted in the cycle it is made except when it loses arbitration for the
  instruction SRAM or boot ROM, as described below.
- **Single-port instruction SRAM (`ISRAM_1RW = 1`).** The data side and the
  fetch share one memory port. The data side wins with fixed priority; the
  fetch's grant is held low for as long as a data access targets the
  instruction SRAM, and it retries. The loser is never accepted, so the
  response stays one cycle after the grant. The cost is that a fetch *from the
  instruction SRAM* waits while a data access targets that SRAM. A fetch from
  the boot ROM is not held: the ROM grant is constant, so boot-ROM fetch and
  an instruction-SRAM store proceed concurrently. Accepted (record 0001,
  decision 3).
- **Boot ROM.** Shared. The instruction manager has fixed priority; the data
  manager is not granted while the instruction manager wants the ROM.
- **An error, never a hang.** Each of these is granted at once and answered
  one cycle later with an OBI error: an unmapped address; an
  instruction-manager write; an instruction-manager access to the data SRAM or
  the peripheral window; a data-manager write to the boot ROM; an unused
  peripheral page; an offset past a peripheral's last register.
- **Region sizes follow the configuration.** The SRAM decode derives from
  `ISRAM_AW` and `DSRAM_AW`, so an address above the configured size inside a
  region is unmapped and gets an error. It does not alias.

## Part B — Memory map

The exact 32-bit physical memory map. Bases are the origin's and are not
moved; the two SRAM regions are 4 KB each here against 8 KB at the origin.

| Region | Base | End | Size | Backing |
|---|---|---|---|---|
| Boot ROM | `0x0000_0000` | `0x0000_0FFF` | 4 KB | synthesized ROM image, built from the origin's boot firmware |
| Instruction SRAM | `0x1000_0000` | `0x1000_0FFF` | 4 KB | 4 × `sg13g2-sram` 256 × 32 hard macros |
| Data SRAM | `0x2000_0000` | `0x2000_0FFF` | 4 KB | 4 × `sg13g2-sram` 256 × 32 hard macros |
| Peripheral window | `0x4000_0000` | `0x4000_FFFF` | 64 KB | standard cells |
| UART | `0x4000_0000` | `0x4000_0FFF` | 4 KB | page 0 |
| GPIO | `0x4000_1000` | `0x4000_1FFF` | 4 KB | page 1 |
| Machine timer | `0x4000_2000` | `0x4000_2FFF` | 4 KB | page 2 |
| Reserved, unmapped | `0x4000_3000` | `0x4000_3FFF` | 4 KB | page 3: always an OBI error (§ Peripherals, SPI master) |
| SPI master (proposed) | `0x4000_4000` | `0x4000_4FFF` | 4 KB | page 4: an OBI error until the master lands at the origin |
| Unused pages | `0x4000_5000` | `0x4000_FFFF` | 44 KB | pages 5 to 15: OBI error |

Everything else in the 32-bit space is unmapped and answers with an OBI error.
A word address inside an SRAM region is `addr[11:2]`; `addr[1:0]` is the byte
lane.

### Interrupt map

| Source | Core input | Cause | Entry (`mtvec` base + 4 × cause) |
|---|---|---|---|
| Machine timer | `irq_timer_i` | 7 | `0x0000_001C` |
| UART | `irq_fast_i[0]` | 16 | `0x0000_0040` |
| GPIO | `irq_fast_i[1]` | 17 | `0x0000_0044` |
| SPI master (proposed) | `irq_fast_i[2]` | 18 | `0x0000_0048` |

Other interrupt lines are tied 0. A fast interrupt `n` has cause `16 + n`
(`rtl/cve2_pkg.sv:305-306` at the core pin).

## Part B — Peripherals and register maps

Conventions, fixed at the origin and shared by every peripheral:

- A peripheral owns one 4 KB page; `per_addr[15:12]` selects the page.
- Inside a page `addr[11:2]` selects the word and `addr[1:0]` is ignored.
- Every access is granted in the cycle it is made and answered one cycle
  later; `rdata` and `err` are registered.
- A word offset past the peripheral's last register is an OBI error, read or
  write.
- Only the data manager reaches the window.
- Reads return zero-extended values. A write acts only if `be[0]` is set and
  ignores the upper bits, unless the register says otherwise.

### Boot ROM — `0x0000_0000`

Inherited. Read-only, 4 KB (1024 × 32), one-cycle synchronous read
(`rtl/boot_rom.sv`). The image is generated from the origin's
`firmware/boot/boot.S` and begins with a 32-entry vector table. A data-manager
write to the ROM is an OBI error.

### UART — `0x4000_0000`

Inherited: one instance, 8N1, TX and RX, programmable baud divisor, TX and RX
interrupt. Values are fixed at the origin (its record 0005 and `rtl/uart.sv`)
and are restated here, not re-decided.

| Offset | Name | Access | Reset | Meaning |
|---|---|---|---|---|
| `0x00` | `DATA` | write: TX; read: RX | `0x00` | a write queues one byte for TX only if the holding register is empty; a write while `TX_BUSY=1` is silently dropped. Software must wait for `TX_BUSY=0` before each write (`TX_ACTIVE` reports the shifter state). A read returns the received byte and clears `RX_VALID`. No FIFO: one holding register each way |
| `0x04` | `STATUS` | read-only; write 1 to clear bits 2 and 3 | `0x00` | bit 0 `TX_BUSY`, bit 1 `RX_VALID`, bit 2 `OVERRUN`, bit 3 `FRAME_ERR`, bit 4 `TX_ACTIVE` |
| `0x08` | `CTRL` | read/write | `0x00` | bit 0 `TX_IE`, bit 1 `RX_IE` |
| `0x0C` | `DIV` | read/write, 16 bits in `be[1:0]` | `0x01B1` (433) | bit period = `DIV + 1` clocks. Reset: 434 clocks, 115200 baud at 50 MHz |

Interrupt: `(TX_IE & !TX_BUSY) or (RX_IE & RX_VALID)`, a level, to
`irq_fast_i[0]`. Framing and overrun rules are the origin's.

### GPIO — `0x4000_1000` (16 bits, proposed)

The README row is 16-bit GPIO. The layout below is the origin's (its record
0004) with the register width raised from 8 to 16 bits, so the low 8 bits
behave identically and firmware written for 8 bits is unaffected.

| Offset | Name | Access | Reset | Meaning |
|---|---|---|---|---|
| `0x00` | `OUT` | read/write | `0x0000` | output data, bits `[15:0]`; drives `gpio_o` |
| `0x04` | `DIR` | read/write | `0x0000` | per-pin direction, 1 = output; drives `gpio_oe_o` |
| `0x08` | `IN` | read-only | `0x0000` | `gpio_i` after a 2-flop synchronizer |
| `0x0C` | `IRQ_EN` | read/write | `0x0000` | per-pin interrupt enable |
| `0x10` | `IRQ_PEND` | read/write 1 to clear | `0x0000` | per-pin sticky pending, set on a rising edge of the synchronized input |

Interrupt: any `IRQ_PEND & IRQ_EN`, a level, to `irq_fast_i[1]`. An edge in
the same cycle as a clearing write wins and stays pending. Each byte lane is
written only if its `be` bit is set.

**Not delivered by the origin at the pin.** `rtl/gpio.sv` there is fixed at
8 bits, at the pin and at its head. The width becomes a parameter on the
origin module, lands there, and is stamped here by re-pin. Until then this
page is the origin's 8-bit GPIO. A local 16-bit copy would fork the
peripheral across the ports.

### Machine timer — `0x4000_2000`

Inherited: 64-bit `mtime` and `mtimecmp` (the origin's record 0004).

| Offset | Name | Access | Reset | Meaning |
|---|---|---|---|---|
| `0x00` | `MTIME_LO` | read/write | `0x0000_0000` | low half of `mtime`, which increments every clock |
| `0x04` | `MTIME_HI` | read/write | `0x0000_0000` | high half of `mtime` |
| `0x08` | `MTIMECMP_LO` | read/write | `0xFFFF_FFFF` | low half of the compare value |
| `0x0C` | `MTIMECMP_HI` | read/write | `0xFFFF_FFFF` | high half of the compare value |

Interrupt: `mtime >= mtimecmp` as 64-bit unsigned, a level, to `irq_timer_i`.
Each byte lane is writable. To set the compare value without a spurious
interrupt: write `MTIMECMP_LO = 0xFFFF_FFFF`, then `MTIMECMP_HI`, then
`MTIMECMP_LO`. To read `mtime` atomically: read `MTIME_HI`, `MTIME_LO`,
`MTIME_HI` again and retry if the two `MTIME_HI` reads differ.

### SPI master — `0x4000_4000` (proposed)

The README row names an SPI master. The origin has none: SPI flash XIP is a
stretch there and is not built. A peripheral is designed once, at the origin
(`REUSE.md`), so what follows is this port's **proposal** for it. It binds
this repo when it lands at the origin as a decision record and is stamped
here by re-pin. At the pin this page answers an OBI error.

One master, 8-bit frames, four wires: `spi_sck_o`, `spi_cs_o`, `spi_mosi_o`,
`spi_miso_i`, with one chip-select output. Software drives the chip select,
so a multi-byte command such as a flash read needs no command engine.

| Offset | Name | Access | Reset | Meaning |
|---|---|---|---|---|
| `0x00` | `CTRL` | read/write | `0x0000_0000` | bit 0 `CS`: 1 selects the device and drives `spi_cs_o` low. bits `[2:1]` `MODE`: `{CPOL, CPHA}`, SPI mode 0 to 3. bit 8 `IE`: transfer-complete interrupt enable. Lane rule: `CS` and `MODE` are in lane 0 and `IE` is in lane 1; a write changes only the bits of the lanes whose `be` bit is set. Set or clear `IE` with a lane-1 write (`be=0b0010`, byte address `0x4000_4001`), which preserves `CS` and `MODE`; a lane-0-only write leaves `IE` unchanged. This is the SoC requirement, an exception to the common `be[0]` rule above; it is proposed here for the origin to design once (decision 4) |
| `0x04` | `DIV` | read/write, 16 bits in `be[1:0]` | `0x0009` | half period = `DIV + 1` clocks, so SCK = `clk_i / (2 × (DIV + 1))`. Reset: 2.5 MHz at 50 MHz |
| `0x08` | `DATA` | write: TX; read: RX | `0x00` | a write starts one 8-bit transfer and is dropped while `BUSY`; a read returns the byte clocked in by the last completed transfer |
| `0x0C` | `STATUS` | read-only; write 1 to clear bit 1 | `0x00` | bit 0 `BUSY`, bit 1 `DONE`, sticky, set when a transfer completes |

Interrupt: `IE & DONE`, a level, to `irq_fast_i[2]`; cleared by writing 1 to
`DONE`. A transfer is one full-duplex 8-bit shift, MSB first, sampled on the
clock edge the selected mode selects.

**Page 3 (`0x4000_3000`) stays unmapped on purpose.** The single-sourced boot
firmware and its bench read `0x4000_3000` and require a fault
(`firmware/boot/boot.S`, `verification/tests/boot/test_boot.py` at the pin).

**External memory interface.** External memory is the SPI master's target: a
loader in the boot ROM or in SRAM reads it under software control. A
memory-mapped execute-in-place window is a stretch and is not mapped here.

### JTAG debug TAP

Stretch only, as in `README.md`. The core's debug request is tied low and no
debug module is built. Adding either is a spec change at the origin with its
own record.

## Part B — Clock, reset and boot sequence

One clock domain. `clk_i` is an input to the core macro; there is no PLL in
this block. The target period is 20 ns (§ Fmax).

**Reset.** `rst_ni` is active low. It is asserted asynchronously and released
synchronously by a two-flop synchronizer in the SoC top (`rtl/rst_sync.sv`).
Reset restores every peripheral register to the reset value above, sets
`mtime` to 0 and `mtimecmp` to all ones, and restarts the core at the reset
vector. It does not clear either SRAM.

**Reset vector `0x0000_0000`**, the boot ROM base. CVE2 fetches its first
instruction from `boot_addr_i` and initializes `mtvec` to
`{boot_addr_i[31:8], 6'b0, 2'b01}`, so `mtvec` reads `0x0000_0001` out of
reset. Exceptions enter at `0x0000_0000` and an interrupt of cause `n` at
`4n`. Reset and every exception therefore share one entry; firmware tells
them apart by `mcause`, which is 0 only after reset.

**Boot sequence at the pin.** What the pinned image does, read from
`firmware/boot/boot.S` at the origin pin:

1. Reset releases. The core enters at `0x0000_0000`, reads `mcause` = 0 and
   takes the reset path of the dispatcher there.
2. The reset path records `mtvec`, clears the trap count, and increments the
   32-bit word at `0x2000_001C` (D-SRAM byte offset `0x1C`). The
   `lw`, `addi`, `sw` sequence uses the retained value without initializing it.
   SRAM powers up with unspecified contents, so the first boot count has no
   defined value. Across a warm reset with power retained, each completed
   increment adds one to the previous value modulo 2³². The firmware then
   reads an unused peripheral page (`0x4000_3000`) and an address outside every region (`0x3000_0000`).
   Each read must raise a load access fault. The trap handler counts it,
   records `mcause`, `mepc` and `mtval`, and returns past the instruction.
3. The image then spins. **It does not initialize the UART, load the
   instruction SRAM or jump into it.** The pinned image is a trap-and-fault
   self-test, not a loader.

**Loader: not specified, not pinned.** The README's boot-ROM flow (initialize
the UART, copy or receive a program into the instruction SRAM through the
data-side port, jump there) needs a loader that does not exist at the pin. It
is open (§ Open items, item 8) until a loader image is pinned and a bench
shows it loading and executing code from the instruction SRAM. When it is
pinned, the sequence is: the loader stores into the instruction SRAM through
the data port, a store withholds only an instruction-SRAM fetch grant (a fetch
from the boot ROM, where the loader runs, proceeds concurrently), and the
loader jumps into the instruction SRAM after the last store. The verification
row "code loaded into the instruction SRAM and executed" is therefore
unproven here.

The origin RTL boot bench zeroes the result block once in `Soc.start()`
before asserting reset (`verification/tests/boot/test_boot.py` and
`verification/tests/lib/soc_top_bench.py`). Its absolute boot counts depend
on that preload. A retention test can seed the word, observe its value after
one boot, then reset without reloading and check the increment.

## Part B — SRAM

### Hard-macro rule

Every SRAM in this SoC is an instance of the `sg13g2-sram` hard macro, carried
through synthesis and place-and-route as a real LEF / Liberty / GDS block
with a routing halo, metal obstructions and power pins. It is never a
synthesized flip-flop array in a final P&R claim. Concretely:

- The synthesized netlist instantiates the macro as a black box, one instance
  per bank. A synthesis or P&R run that infers a memory bit array or a
  register file in place of an SRAM is a failed run, not a result.
- The behavioural memory used in simulation, the origin's wrapper, is
  outside the synthesis source set.
- A placed-and-routed layout that stands flip-flop arrays, behavioural models
  or placeholder boxes in for the macros supports no signoff claim.

### What the macro is at the macro pin

Read from `2AMLogic/sg13g2-sram` at
`ac268711f2e14d037813e2f638e1d40fde4fa1a8`. The macro's own spec is proposed,
not ratified.

| Item | At the pin |
|---|---|
| Organization | 256 words × 32 bits (1 kB), single-port synchronous 1RW (`spec/sram.md`) |
| Array | 128 rows × 64 columns, mux 2, 32 bit slices (`layout/reports/macro-record.json`) |
| Outline | 417.88 × 616.395 µm: 257,579 µm² = 0.2576 mm² (`macro.lef` `SIZE`) |
| GDS | `layout/sram_256x32/macro.gds`, top cell `macro`, sha256 `abf46bc3386b691810b88bfad498738dc9c260b2fec498512bdaf52f97bbcf00` |
| LEF | `layout/sram_256x32/macro.lef`, `MACRO macro`, 78 pins, sha256 `f70241c171901be7c536614ea64c59b2061f7c3d0f9693b28ae4117add2a4907` |
| Liberty | none tracked in the repo. The macro's target is one file per corner, 45 corners |
| Verilog, CDL | none tracked. Both are target views of the macro |
| Routing state | Partly routed: the array interface and the signal nets inside each cell are wired; there is no wiring between blocks and none to the pins (`layout/README.md`, "What this macro is not") |
| LVS | Not possible at the pin. The pins are drawn but not connected to the logic |
| Supply | Internal rails on `Metal4` lanes and `Metal5` trunks. The `VDD` and `VSS` pin squares are not connected to them |

The outline is not final. The macro is still being routed, and its own records
show the outline growing with each step, from 176,848 µm²
(`layout/reports/macro-record.json`) to 257,579 µm²
(`macro-record-supply-terminals.json`, the record of the committed LEF). For
comparison, those records measure the foundry `sg13g2_sram` 256 × 32 macro at
49,488.5 µm²; the pinned macro is 5.20 times that.

### Macro interface: ports

78 pins, from `.subckt macro` in `design/macro/macro.spice` and `macro.lef`.

| Port | Direction | Width | Use | LEF |
|---|---|---|---|---|
| `A[7:0]` | input | 8 | word address within the bank | `Metal2`, west edge |
| `CEN` | input | 1 | chip enable, active low | `Metal2`, west edge |
| `CLK` | input | 1 | clock; single-port synchronous | `Metal2`, west edge, `USE CLOCK` |
| `D[31:0]` | input | 32 | write data | `Metal2`, south edge |
| `Q[31:0]` | output | 32 | read data | `Metal2`, south edge |
| `GWEN` | input | 1 | global write enable, active low | `Metal2`, west edge |
| `WEN` | input | 1 at the pin | whole-word write enable, active low. Scalar in the netlist and the LEF. The macro's pinned Ports section lists `WEN` without a width and calls a per-bit mask optional; the provider's mask width is open upstream (`2AMLogic/sg13g2-sram#126`) | `Metal2`, west edge |
| `VDD` | inout | 1 | power, `USE POWER` | `Metal2`, west edge |
| `VSS` | inout | 1 | ground, `USE GROUND` | `Metal2`, west edge |

Polarity, read from the committed netlist (subcircuit `control`):
`ACT = CLK & ~CEN` and `WRITE = ~(GWEN or WEN)`, so `CEN`, `GWEN` and `WEN`
are active low. The macro repo has no ratified polarity record. The wrapper
treats this as provisional until a Liberty or Verilog view states it.

### Macro interface: physical

From `macro.lef` at the pin, abstract mode `coarse`.

| Feature | Value |
|---|---|
| Class and size | `CLASS BLOCK`, 417.88 × 616.395 µm |
| Signal pins | 76, all `Metal2` squares 0.5 × 0.5 µm on the boundary. West edge at 1 µm pitch: `A[7:0]`, `CEN`, `CLK`, `GWEN`, `WEN`. South edge: `D[31:0]` and `Q[31:0]`, x = 232.27 to 413.21 µm |
| Power pins | `VDD` (`USE POWER`, `INOUT`) and `VSS` (`USE GROUND`, `INOUT`): one `Metal2` square each, on the west edge at y = 13.71 µm and y = 14.71 µm |
| Obstructions | `Metal1`, `Metal3` and `Metal4` have rectangles covering most of the footprint. `Metal2` has a polygon with cutouts for the pin squares. `Metal5` has a 2.2 µm-wide east-edge rectangle, x = 415.68 to 417.88 µm, where the supply trunks run |
| Free over the macro | `TopMetal1` and `TopMetal2` carry no obstruction, so power straps on those layers can cross every macro |

### Banks and the wrapper contract

Each memory is 4 KB = 1024 words = four banks of one macro. For a byte offset
`o[11:0]` inside an SRAM region:

| Field | Goes to |
|---|---|
| `o[1:0]` | byte lane; not sent to the macro |
| `o[9:2]` | macro `A[7:0]`, the word within a bank |
| `o[11:10]` | bank select, one of four |

The local wrapper `rtl/soc_sram_i.sv` exposes the origin's
`soc_sram_i(AW, USE_PORT1)` interface at `AW = 10`, `USE_PORT1 = 0`, so the
stamped fabric needs no change.

**Source selection.** Compile exactly one provider of `soc_sram_i`. Use
`verification/models/soc_sram_i_behavioural.sv` for behavioural simulation
and the local wrapper for synthesis or hard-macro simulation. The stamped
`soc_fabric.sv` raises `$error` when the origin's own define
`SOC_SRAM_MACRO` is set with `ISRAM_1RW = 1` (at the pin, lines 97-101). The
hard-macro build therefore must not set that define: this repo's wrapper owns
a differently named define (chosen in the RTL issue) and the stamped files
stay untouched. Required evidence before the SRAM row is bound: elaboration
of the macro build at `ISRAM_1RW = 1` passes without the origin define, and
synthesis shows all eight macro instances preserved as black boxes. The
local wrapper maps the interface onto the banks as follows.

| Wrapper signal | Macro port | Rule |
|---|---|---|
| `csb0` | `CEN` | low on the selected bank only; high on the other three |
| `clk0` | `CLK` | the core clock, to every bank |
| `addr0[7:0]` | `A[7:0]` | to every bank |
| `din0` | `D[31:0]` | to every bank |
| `web0` | `GWEN` | low = write |
| `wmask0[3:0]` | `WEN` | no valid byte-lane mapping at the pin (see write control below) |
| `dout0` | `Q[31:0]` | the bank selected by the previous access |

The wrapper assumes a synchronous one-cycle read: `Q` is valid in the cycle
after the enabled access, which is the response the crossbar's contract
needs. It is confirmed against the macro's timing view when that view
exists.

For a selected bank on an active access, the pinned `control` subcircuit
decodes the two scalar inputs with a NOR gate. All 32 bits share the write
enable.

| `GWEN` | `WEN` | `WRITE` | Effect on the addressed word |
|---|---|---|---|
| 1 | either | 0 | unchanged |
| 0 | 1 | 0 | unchanged |
| 0 | 0 | 1 | all 32 bits written |

Connecting the four active-high `wmask0` bits directly to scalar `WEN`
would retain only bit 0. With `GWEN=0`, a lane-0 store (`0001`) would be
suppressed, while a lane-1 store (`0010`) would overwrite the whole word,
including the three unselected lanes. Inverting a scalar still gives only
whole-word control.

**Integrated SRAM is deferred.** OBI requires each asserted `be` bit to
select its byte independently. The wrapper needs a pinned mask-capable
interface (`2AMLogic/sg13g2-sram#126`). Read-modify-write would break the
one-cycle response contract. With the provider's model, initialize a word
with distinct bytes, write each lane in turn, and read back all four bytes.
Check the last word of each bank against the first word of the next bank
with distinct data on both sides, in both SRAM regions.

### Timing views

| View | Needed for | At the pin |
|---|---|---|
| Liberty, at least at the three corners of § STA corners | place-and-route, STA, signoff Fmax | none |
| Verilog black box with the netlist's ports | synthesis, gate-level LVS | none |
| LEF abstract | floorplan, pin access, routing blockages | delivered |
| GDS | the merged layout, DRC, LVS | delivered |
| CDL | the macro's own LVS reference; not read by this repo | none |

Corner pairing, once the Liberty exists. The macro's corner set (`spec/sram.md`
at the macro pin) is {`mos_tt`, `mos_ss`, `mos_ff`, `mos_sf`, `mos_fs`} ×
{−40, 25, 125 °C} × {1.08, 1.20, 1.32 V}. Each standard-cell corner is a point
of that grid, so no interpolation or voltage derating is needed. The two skew
process corners have no standard-cell partner and are not paired.

| Standard-cell corner | Macro corner |
|---|---|
| slow: 1.08 V, 125 °C | `mos_ss`, 125 °C, 1.08 V |
| typical: 1.20 V, 25 °C | `mos_tt`, 25 °C, 1.20 V |
| fast: 1.32 V, −40 °C | `mos_ff`, −40 °C, 1.32 V |

The macro has no ratified access-time target, and whether its clock-to-Q
fits a 20 ns period together with the fabric and core paths is unknown until a
Liberty view exists.

### What is missing, and the rule until it arrives

| The SoC needs | At the pin | Tracked at the macro repo |
|---|---|---|
| Liberty at every corner | none | Views row of `spec/sram.md`. Characterisation is blocked on a tool gap the macro repo filed (`#126`) |
| Verilog black box | none | Views row of `spec/sram.md` |
| Per-byte write mask | scalar `WEN` | `#126` |
| Pins connected to nets and rails; an LVS-clean macro | not LVS-able | `#108`, behind `#107` and `#95`; LVS is `#30` |
| One supply island per rail inside the macro | two per supply: the rail network and the detached pin square | `#31` |

Rules, in force until each item is delivered at a commit pinned in
`reuse.lock.json`:

1. **No local stand-in.** No timing model, behavioural macro model or Liberty
   is written here. Behavioural simulation uses the origin's stamped wrapper.
   Hard-macro simulation uses the local wrapper with the macro provider's
   Verilog model once available.
2. **No timing claim through the macro.** An STA run before the macro Liberty
   exists is reported as "logic only, macro paths unconstrained". It is not a
   signoff Fmax and not a hold result.
3. **No layout claim without power.** A placed-and-routed layout whose macros
   are not connected to the supply network is a floorplan experiment, not a
   signoff layout.
4. **A missing view is never declared imported.** A pin is recorded in
   `reuse.lock.json` only for bytes that exist at the pinned commit.

### Integration requirements

Binding on the physical issue. Each is a gate on a claim, not a preference.

1. **Hard macros only**, per the hard-macro rule above.
2. **Halo.** Every macro instance has a routing halo on all four sides. Its
   width is a floorplan parameter, recorded with the floorplan, and it counts
   toward the area row.
3. **Power straps over every macro.** `VDD` and `VSS` straps on `TopMetal1`
   and `TopMetal2` run continuously across each macro and connect to it. The
   standard-cell rows take their rails on `Metal1`, with tap cells and end
   caps. The `klt place-and-route` request carries a `power` block
   (`flow/README.md`): a route that reached `target_stage: "route"` without
   one has no power grid.
4. **Signal routing.** Keep through-routes on `Metal1` through `Metal4` outside
   the full macro footprint. On higher layers, observe the LEF obstructions,
   including the `Metal5` trunk strip. Route to macro signals only at their
   `Metal2` pin squares. Over the macros `Metal1` to `Metal4` are blocked and
   `TopMetal1`/`TopMetal2` carry power straps, so `Metal5` (less the east trunk
   strip) is the only free signal layer there. The floorplan must keep
   over-macro signal routing to that layer and bound it.
5. **Power connectivity.** `klt lvs` against a gate-level Verilog reference:
   `status: match` and `power_connectivity.status: match`. A signal-only
   compare says nothing about power.
6. **Supply integrity.** `klt erc`: one island for `VDD` and one for `VSS`
   over the whole SoC, and zero `missing_tie`.

## Part B — STA corners

The proposed standard-cell inputs are from IHP-Open-PDK release `v0.3.0`,
commit `5cccb161f7492697cfa52eb14dc03beb00bdca9e`, directory
`ihp-sg13g2/libs.ref/sg13g2_stdcell/lib/`. The table records the SHA-256
of each Liberty file and its nominal voltage and temperature.

| Corner | Role | Standard-cell Liberty | Supply, temperature | Standard-cell SHA-256 | Macro view |
|---|---|---|---|---|---|
| slow | setup and hold; signoff clock | `sg13g2_stdcell_slow_1p08V_125C.lib` | 1.08 V, 125 °C | `1ac6a0301184b3a8aa1a4a01910967f624c8e869517777f529985f11f04588c3` | none at the pin |
| typical | setup and hold | `sg13g2_stdcell_typ_1p20V_25C.lib` | 1.20 V, 25 °C | `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396` | none at the pin |
| fast | setup and hold | `sg13g2_stdcell_fast_1p32V_m40C.lib` | 1.32 V, −40 °C | `f191a3132d0f2f59ca2721884cdb1d8360c8fbf3e0012056af62583dd69ae701` | none at the pin |

The three library points are exactly 1.2 V −10 %, nominal and +10 %: the
README supply range on voltage. They cover a diagonal of the voltage-temperature
envelope. The set omits (1.08 V, −40 °C) and (1.32 V, 125 °C). Using it
to bound delay over the full envelope requires evidence of monotonic delay
and absence of temperature inversion. The library's 1.5 V family corners
(`*_1p50V_*`, `*_1p35V_*`, `*_1p65V_*`) are out of scope.

**Rules while no corner has a macro view.** (1) No signoff Fmax or hold claim
at any corner for a path that crosses the macro boundary. (2) An interim
figure is reported only as "logic only, macro paths unconstrained; not
signoff". (3) The `>= 50 MHz` signoff claim is therefore gated on a macro
Liberty at all three corners. Setup and hold are both required at slow,
typical and fast (the `setup & hold slack >= 0` row), with every macro path
constrained; 50 MHz stays open until a routed 20 ns STA closes.

## Part B — Fmax

| Figure | Value | Corner | Layout state | Status |
|---|---|---|---|---|
| Target | 50 MHz (20 ns) | setup and hold at slow, typical and fast | post-route | target; no result exists and none can until a macro Liberty does |
| Stretch | 100 MHz (10 ns) | setup and hold at slow, typical and fast | post-route | stretch; must not drive architecture before the target closes |

No fallback frequency is proposed: `README.md` gives a target and a stretch. 50 and 100 MHz are carried from the origin and not re-derived for SG13G2; the sibling `gf180-riscv-soc` re-derived its row with a fallback, and this record diverges only because no SG13G2 STA exists yet to derive one from.
`retarget/pdk/sg13g2.yml` carries `period: 10.0` as the flow's starting value,
to be replaced with the achieved clock; it is not a spec figure. Nothing here
is measured.

## Part B — Area

| Quantity | Value | Source |
|---|---|---|
| One macro outline | 417.88 × 616.395 µm = 257,579 µm² = 0.2576 mm² | `macro.lef` `SIZE` at the macro pin |
| Row 4 target: 8 macros | 2.0606 mm², macro outlines alone, before any halo, power grid or logic | arithmetic |
| Row 6 bound | 1.20 mm², macros, halo and PDN included | `README.md` |
| Ratio | the eight outlines alone are 1.72 times the bound | arithmetic |
| 4 macros (2 KB + 2 KB) | 1.0303 mm², leaving 0.17 mm² for logic, halo and power grid | arithmetic |
| 32 KiB stretch: 32 macros | 8.24 mm² | arithmetic |

**Status: open.** Row 4 and row 6 cannot both hold at the macro's pinned
outline, and this spec relaxes neither. It records the conflict for
ratification (§ Open items for ratification, item 1). Until it is settled, no
area result is claimed against row 6.

## Part B — Supply and power delivery

One 1.2 V rail, a **design target** until supply connectivity and evidence
over the claimed envelope exist: the libraries name only three PVT points and
the macro's power pins are unconnected (below). `sg13g2_stdcell` logic and every SRAM macro run on the same
`VDD` and `VSS` at 1.08, 1.20 and 1.32 V. There is no second supply domain and
no level shifter inside the block: the macro's supply range is the same ±10 %
around 1.2 V, on one rail (`spec/sram.md` at the macro pin).

Not in this block: a PLL, a power-on reset, a brownout supervisor and a pad
ring. `clk_i` and `rst_ni` arrive at the core macro boundary and pair at chip
level with `sg13g2-pll`, `sg13g2-temp-por` and `sg13g2-io-ring` (`README.md`).

**Power hookup is open at the macro.** At the pin there is no legal connection
from an SoC power strap to a macro rail:

- The macro's rails are `Metal4` lanes and `Metal5` trunks inside it.
- The `Metal4` obstruction covers most of the footprint, and the `Metal5`
  obstruction covers the east-edge trunk strip. The SoC routing plan keeps
  `Metal4` routes off the footprint and requires exposed supply terminals
  for the straps.
- The `VDD` and `VSS` pins are `Metal2` squares that are not connected to
  those rails. `klt erc` on the macro reports `erc.unconnected_net` for each
  supply, two islands each (`layout/README.md`, "Supply ERC").

This SoC needs the macro to expose `VDD` and `VSS` terminals that are
connected to its internal rails, sit on a layer the SoC may land on
(`TopMetal1` or `TopMetal2`, which the LEF leaves free) and form one island
per supply. That is a prerequisite tracked at the macro repo (`#108`, `#31`),
not something this repo works around: no strap is drawn to an unconnected
pin square and called a hookup. Integration gates 5 and 6 of § SRAM cannot
pass before it is delivered.

## Verification plan

Claim, suite, pass criterion. Each result is an append-only record under
`verification/records/` or `reports/sg13g2/`. For each integrated run, record
the SoC commit, PDK and view hashes, tool versions, configuration, command
to rerun it, and reports. The SRAM LEF and GDS hashes above and the three
standard-cell Liberty hashes identify available inputs. Rows 1, 3 and 4 remain
open pending the missing macro views and integrated results.

| Claim | Suite | Pass criterion |
|---|---|---|
| ISA conformance of the SoC | `riscv-arch-test` for RV32 I, M, C and the privileged CSRs CVE2 implements, on the simulated SoC. **Future work, not part of the `e0a4e18` stamp:** that pin has no `verification/tests/archtest/`. Adoption is a separate import, by a new record, of the harness stamped from `2AMLogic/sky130-riscv-soc` commit `92cc92ea21f1e17e2dec0095e897c367c7329da3` (a later origin commit than the RTL pin, as the first port did: the RTL edge stays at `e0a4e18`) and the suite imported whole from `riscv-non-isa/riscv-arch-test` commit `9929db1c3a84f90f808f39f21678d9cd98776147` (see `2AMLogic/gf180-riscv-soc` `spec/archtest-decision.md`, § Sources), with its test configuration, including the 512 KiB two-port test RAM for images larger than the 4 KiB instruction SRAM. That RAM replaces the single-port instruction SRAM. A pass covers the tested ISA and trap behaviour. The crossbar and SRAM-seam rows test the 4 KiB single-port instruction path separately. Until then this row is unverified | each selected image checks its results against embedded Sail expectations and signals `RVMODEL_HALT_PASS`; record the observed halt result per image and a reason for each skip |
| Crossbar, decode, single-port instruction SRAM | the origin's cocotb fabric benches at `ISRAM_1RW = 1`, `ISRAM_AW = DSRAM_AW = 10` | each mapped region is reachable by its allowed managers; every forbidden and unmapped access gets an OBI error; both grant cases, each checked for its grant and its response cycle: (a) a boot-ROM fetch and an instruction-SRAM store are both granted in the same cycle; (b) an instruction-SRAM fetch with a data read, and with a data write, to the instruction SRAM: the fetch is not granted, retries, and completes with correct data after the data access; no hang |
| SRAM seam | cocotb benches on the wrapper over the macro provider's model | every bank, first and last word included: word write, byte write that leaves the other bytes unchanged, read after write; instruction-SRAM fetch concurrent with a data read and with a data write to the instruction SRAM, and a boot-ROM fetch concurrent with an instruction-SRAM store |
| Peripherals | cocotb register and interrupt benches | UART and timer match their register maps. After a compatible re-pin, check GPIO loopback and interrupt delivery on all 16 bits, and SPI transmit, receive and completion IRQ on the proposed page |
| SoC functional | firmware on the simulated SoC: boot from ROM and print a banner; UART echo; GPIO toggle and readback; timer interrupt; SPI transfer; code loaded into the instruction SRAM and executed | the golden UART transcript matches; every interrupt is taken exactly once within its cycle bound |
| Netlist equals RTL | the same firmware on the post-synthesis netlist | same transcript as RTL |
| Hard macros preserved | the synthesis report and the placed netlist | one black-box instance per bank; zero inferred memory bit arrays or register files in an SRAM's place |
| Timing | STA on the routed layout at all three corners of § STA corners, every macro path constrained | setup WNS >= 0 and TNS = 0 at 20 ns, and hold slack >= 0, at **each of slow, typical and fast**. A corner without a macro Liberty view fails the check; it is not skipped. The report is archived with corner, Liberty names and layout state |
| Power connectivity | `klt lvs` and `klt erc` on the routed, merged layout | signal and power `match`; one island per supply; zero `missing_tie` |
| Physical | `klt drc` on the merged GDS | zero violations; reports archived |

## Reuse boundary

Summary. The pins, the stamped file set and the rules are in
[`REUSE.md`](../REUSE.md).

| PDK-independent: single-sourced from the origin, stamped unmodified | PDK-specific: stays in this repo |
|---|---|
| SoC top, OBI crossbar, boot ROM, UART, GPIO and timer RTL | the SRAM wrapper: the seam between the stamped fabric and `sg13g2-sram` |
| CVE2 core, fetched at the core pin and converted by the stamped script | standard-cell library, corner set, SDC timing numbers |
| Memory map, reset vector, interrupt map | floorplan, macro placement, halo, power grid, clock tree, P&R recipe |
| Boot firmware, SoC firmware images, golden transcripts | DRC, LVS and ERC decks and reports |
| cocotb benches at the origin pin. The `riscv-arch-test` configuration is not at the pin: future work, see § Verification plan | retarget configuration |

The origin pin is `e0a4e18…`, the same as the first port's, because its fabric
can build a single-port instruction SRAM there and the origin's head cannot
(record 0001, decision 3).

## Open items for ratification

| # | Open item | What settles it |
|---|---|---|
| 1 | **Area.** Row 6 (`<= 1.20 mm²`) and row 4 (8 banks) cannot both hold at the macro's pinned outline: the eight outlines alone are 2.06 mm². Neither row is changed here | A joint ruling on rows 4 and 6 backed by a dimensioned floorplan with the selected banks, halos, PDN and logic |
| 2 | **Macro views.** No Liberty, no Verilog model, no per-byte write mask, pins not connected, no macro LVS, two supply islands per rail | The macro repo issues in § SRAM; each is adopted at a commit pinned in `reuse.lock.json` |
| 3 | **GPIO width.** 16 bits needs an origin change | The origin's GPIO width parameter lands, then a re-pin; otherwise the origin's 8 bits |
| 4 | **SPI master.** No RTL exists | The origin's SPI record and RTL, then a re-pin. The page and register map above are this port's proposal for it |
| 5 | **"External memory interface".** Read here as the SPI master's target, with no execute-in-place window | Ratification confirms the reading, or a record maps a window |
| 6 | **`2 × 1024×32`.** The README's other organization needs a 1024-word macro; the macro repo delivers 256 × 32 only | Dropped at ratification, or kept until the macro's parameterized generator exists |
| 7 | **PDK revision.** § STA corners pins the proposed release and standard-cell views. The build lock has no store version yet | The bring-up flow fetches and checks the pinned inputs |
| 8 | **Boot loader.** The pinned boot image is a fault self-test and never loads the instruction SRAM | A compatible origin re-pin and loader image, with a bench showing UART init, a load into the 4 KiB single-port instruction SRAM, and an observable result produced by the loaded code after the jump |
| 9 | **Reproducible evidence.** No pinned, runnable flow or archived result covers rows 1, 3 or 4 | PDK and view revisions pinned, and runs on the integrated design archived with their inputs |

## Sources

Read on 2026-12-20 from shallow clones, each at the commit listed.

| Repository | Role | Commit | Committed (UTC) |
|---|---|---|---|
| `2AMLogic/sky130-riscv-soc` | origin: master for Part A; the pin | `e0a4e189e3d26ce9c7d640c071e139653820e2ab` | 2026-11-15 |
| `2AMLogic/sky130-riscv-soc` | origin head, read for the pin choice | `7a3978160ce3e886c82df0b2b494ca696d09f810` | 2026-12-20 |
| `2AMLogic/gf180-riscv-soc` | first port: the stamping and SRAM-seam precedent | `0dcb2ab9937b249b40fe5de7cbfe5f74aace2f42` | 2026-12-18 |
| `2AMLogic/sg13g2-sram` | SRAM macro | `ac268711f2e14d037813e2f638e1d40fde4fa1a8` | 2026-12-19 |
| `2AMLogic/sg13g2-noc` | `sg13g2_stdcell` corner names and PDK release | `40b5104a8800a1340546712165d5ad118400714a` | 2026-12-18 |
| `openhwgroup/cve2` | core | `d7f21568028a1114be663599bd42145dccf28928` | 2026-10-09 |
| `2AMLogic/sky130-riscv-soc` | origin commit the architecture-test harness is stamped from (future work), later than the RTL pin | `92cc92ea21f1e17e2dec0095e897c367c7329da3` | 2026-12-03 |
| `riscv-non-isa/riscv-arch-test` | architecture-test suite, imported whole (future work) | `9929db1c3a84f90f808f39f21678d9cd98776147` | not read |

The standard-cell Liberty files in § STA corners were read directly at the
cited IHP-Open-PDK commit. The release tarball hash is recorded by
`2AMLogic/sg13g2-noc` in `layout/pdk.json`.
