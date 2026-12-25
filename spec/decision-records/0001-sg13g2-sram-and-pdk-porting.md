# 0001 — SG13G2 SRAM and PDK porting

- **Status**: proposed 2026-12-20. Not ratified; it ratifies with
  [`spec/soc.md`](../soc.md).
- **Supersedes**: none
- **Superseded by**: none
- **Spec rows**: every row of the `spec/soc.md` parameter table; § Interconnect,
  § SRAM, § STA corners, § Area
- **Resolves**: #2

## Context

`sg13g2-riscv-soc` is the third PDK port of one microcontroller SoC. It has no
RTL yet: `rtl/` and `verification/` hold a README each. The question is what
it adopts, from which commit, and what it has to answer for itself.

Facts read on 2026-12-20 from shallow clones at the commits in
[`spec/soc.md` § Sources](../soc.md#sources). "The pin" is the origin commit
`e0a4e189e3d26ce9c7d640c071e139653820e2ab`; "the macro pin" is
`2AMLogic/sg13g2-sram` at `ac268711f2e14d037813e2f638e1d40fde4fa1a8`.

**The origin has moved past the shape this macro needs.** At the pin,
`rtl/soc_fabric.sv` builds the instruction SRAM either with two ports or
single-port behind an `ISRAM_1RW` parameter. The origin's head,
`7a3978160ce3e886c82df0b2b494ca696d09f810`, removed that parameter (its
record 0006, by operator ruling) because no sky130 macro view existed for a
single-port instruction SRAM, and it says that needing the shape again is a
new decision record there, not a restoration. `sg13g2-sram` is single-port.

**The macro is early.** At the macro pin it has a GDS, a LEF, a socket
descriptor and a supply spec. It has no Liberty, no Verilog model and no CDL.
It is partly routed and not LVS-able: its pins are drawn but not connected.
Its netlist and LEF carry a scalar `WEN`. With a bank active, driving
`GWEN` and `WEN` low enables a write to every bit of the word. The SoC
requires independent byte enables. Integration waits for the provider's
mask-capable interface (`2AMLogic/sg13g2-sram#126`).

**The macro is large.** Its LEF outline is 417.88 × 616.395 µm, 0.2576 mm²,
5.20 times the foundry reference the macro repo measures against. Eight of
them are 2.06 mm² before any halo, power grid or logic. `README.md` bounds
the whole placed-and-routed core at 1.20 mm².

**The corners line up exactly.** The `sg13g2_stdcell` library has three
corners at the 1.2 V family: 1.08 V 125 °C, 1.20 V 25 °C and 1.32 V −40 °C.
Each is a point of the macro's 45-corner grid, so no pairing rule is needed
once the macro has a Liberty view.

**Two README rows have no RTL at the origin.** `rtl/gpio.sv` is fixed at 8
bits, at the pin and at the head, where the two files are byte-identical.
There is no SPI master: SPI flash XIP is a stretch at the origin and is not
built.

**The first port met the same constraint and chose the same pin.**
`2AMLogic/gf180-riscv-soc` pins the origin at `e0a4e18…` because its SRAM is
single-port too (its `spec/soc.md` and
`spec/row-8a-instruction-sram-decision.md`). Its eight `rtl/common/` files
equal the origin's at the pin, sha256 for sha256.

## Decisions

### 1. SRAM source: adopt `sg13g2-sram`

**Options.**

| Option | Verdict |
|---|---|
| `2AMLogic/sg13g2-sram` 256 × 32 hard macro, the same-PDK sibling | **adopted** |
| The foundry `sg13g2_sram` macros shipped in the PDK | not adopted: the `README.md` row names `sg13g2-sram`, and the macro repo keeps the foundry part as its comparison point, not as a part it wraps |
| Standard-cell memory, a flip-flop array | rejected: it is what the hard-macro rule forbids in a final layout |
| Another open SRAM generator for SG13G2 | not evaluated: no generator is needed where a sibling exists |

**Decision.** Every SRAM in this SoC is an instance of the `sg13g2-sram` 256 ×
32 macro, adopted by pinned reference. This repo designs no bitcell, no array
and no macro.

**Consequence.** This SoC's schedule follows the macro's. Each view it needs
is adopted at a commit pinned in `reuse.lock.json` when that view exists
(decision 6).

### 2. Organization: 4 KB instruction + 4 KB data, eight banks

**Decision.** The instruction SRAM and the data SRAM are 4 KB each, at the
origin's bases `0x1000_0000` and `0x2000_0000`: four banks of one macro per
side, eight in all, 8 KiB total. The fabric is configured with
`ISRAM_AW = DSRAM_AW = 10`. Inside a side, `addr[9:2]` is the word within a
bank and `addr[11:10]` selects the bank.

**Why.** One macro is 1 kB, so a side is built from whole macros and the
region is decoded at its real size. The origin's fabric already parameterizes
the depth, and its decode follows the parameter, so an address above 4 KB is
unmapped and faults instead of aliasing.

**The `README.md` alternative, `2 × 1024×32`.** It needs a 1024-word macro.
The macro repo delivers a fixed 256 × 32 instance and lists a parameterized
generator as a stretch, so this form is not available. It is recorded as an
open item for ratification, not adopted.

**Stretch, `32 KiB`.** Not designed here. At this macro it is 32 instances.

### 3. Both memories single-port, and the origin pin

**Decision.** The instruction SRAM is single-port 1RW, like the data SRAM:
the fabric is built with `ISRAM_1RW = 1`. A data-side store into the
instruction SRAM and an instruction fetch then share one port; the data side
wins with fixed priority and the fetch is held and retried. Two grant cases
follow at the origin pin:

1. **Boot-ROM fetch with an instruction-SRAM store.** The ROM grant is tied
   high, so both are granted in the same cycle and proceed concurrently.
2. **Instruction-SRAM fetch with any data access to the instruction SRAM**,
   a read or a write (`isi_gnt = !isd_req`). The fetch is not granted and
   retries, in steady state as well as in the boot loader: a program reading
   a constant from the SRAM it executes from stalls its own fetch. The pinned
   contention bench expects grants `(0,1)` and then `(1,0)`.

**The origin is pinned at `e0a4e189e3d26ce9c7d640c071e139653820e2ab`**, the
same commit as the first port's pin. The first port's spec records it as the
last commit on the origin's `main` that carries the single-port instruction
SRAM. Verified here: the pin carries the parameter and the origin's head does
not. Not verified here: that no commit between the two does.

| Alternative | Verdict |
|---|---|
| Pin the origin's head and keep a local fabric fork | rejected: a stamped file is never edited, and a fork makes this port the master of a second fabric |
| Pin the head and wait for the origin to offer the shape again | not now: it has no date. It is the **re-pin path**, by a new record here, when the origin's own new record lands |
| Emulate the second port with two single-port banks | rejected: it changes the memory map and doubles the instruction-side macros |

**Consequence.** Origin changes after the pin, starting with its record 0006,
are not inherited by stamping. Each is adopted by a new record when this port
needs it. The first port handled its architecture-test harness that way: it is not in
the `e0a4e18` tree, so this port does not stamp it. Adopting it is future work,
a separate import, by a new record, with their test configuration, of the
harness stamped from `2AMLogic/sky130-riscv-soc` commit
`92cc92ea21f1e17e2dec0095e897c367c7329da3` (a later origin commit than the RTL
pin; the first port did the same and kept its RTL edge at `e0a4e18`) and the
suite imported whole from `riscv-non-isa/riscv-arch-test` commit
`9929db1c3a84f90f808f39f21678d9cd98776147`. Both are listed in `spec/soc.md`
§ Sources.

**Cost, accepted.** A fetch from the instruction SRAM waits while any data
access, read or write, targets the instruction SRAM. That includes steady
state, not only the boot loader. A fetch from the boot ROM is not held. No
performance figure is claimed without a simulation.

### 4. GPIO width and the SPI master are origin changes

**Decision.** The two `README.md` rows the origin does not deliver, 16-bit
GPIO and an SPI master, are added at the origin, once, and stamped here by
re-pin. `spec/soc.md` § Peripherals carries this port's proposal for each:
the GPIO register layout widened from 8 to 16 bits, and a register map and a
page for the SPI master.

**Why.** The processor, interconnect and peripheral RTL stay single-sourced.
A 16-bit GPIO written here, or an SPI master written here, would exist in one
port only and the three SoCs would diverge. The origin's own history is the
pattern: it reserved the UART page as an OBI error until its UART landed with
a register record.

**Consequence.** At the pin the GPIO page is the origin's 8-bit GPIO and the
proposed SPI page, `0x4000_4000`, is an OBI error. Page `0x4000_3000` stays
unmapped on purpose: the single-sourced boot firmware reads it and requires a
fault.

**Not decided here.** Whether the origin takes the proposals as written.

### 5. The SRAM seam is local, and hard macros only

**Decision.** The wrapper between the stamped fabric and the macro is this
repo's own: `soc_sram_i(AW, USE_PORT1)` on the origin's interface, the bank
array behind it, and the macro's black-box declaration. It follows the first
port's seam in shape but copies none of its bytes: its bank decode and write
mask are this macro's.

Rules for the seam:

1. Same module name and ports as the origin's `soc_sram_i`, so the stamped
   fabric instantiates it unmodified.
2. In synthesis and place-and-route it instantiates `sg13g2-sram` macros as
   hard black boxes, one per bank. The behavioural array is simulation-only
   and outside the synthesis source set. A run that infers a memory bit array
   in an SRAM's place is a failed run.
3. Each build compiles one `soc_sram_i` provider. Behavioural simulation
   uses the origin's stamped `verification/models/soc_sram_i_behavioural.sv`.
   Synthesis and hard-macro simulation use the local `rtl/soc_sram_i.sv`.
   Hard-macro simulation and timing require the macro provider's Verilog
   model and Liberty views, respectively.
4. `USE_PORT1 = 1` is an elaboration error: the macro has one port.

**If both ports end with the same wrapper**, the designed-once home for it is
the origin, not either port. Recorded, not decided.

### 6. Macro views: adopt what exists, and the rule for what does not

**Decision.** Adopted at the macro pin, by sha256: the LEF
(`f70241c171901be7c536614ea64c59b2061f7c3d0f9693b28ae4117add2a4907`) and the
GDS (`abf46bc3386b691810b88bfad498738dc9c260b2fec498512bdaf52f97bbcf00`).

Not adopted, because it does not exist at the pin: Liberty, a Verilog model,
CDL, a per-byte write mask, connected pins, an LVS-clean macro, one supply
island per rail. Each is tracked at the macro repo (`#126`, `#108`, `#30`,
`#31`).

**Rules until each is delivered at a pinned commit.**

1. No local stand-in is written for a missing view.
2. An STA run without the macro Liberty is "logic only, macro paths
   unconstrained". It is not a signoff Fmax and not a hold result.
3. A layout whose macros are not connected to the supply network is a
   floorplan experiment, not a signoff layout.
4. A pin is recorded in `reuse.lock.json` only for bytes that exist at the
   pinned commit. A missing view is never declared imported.

### 7. One 1.2 V rail on `sg13g2_stdcell`, three corners

**Decision.** Standard cells `sg13g2_stdcell`, variant `ihp-sg13g2`. One
supply rail at 1.20 V ± 10 %, shared by the logic and every macro, with no
level shifter inside the block. STA corners: `sg13g2_stdcell_slow_1p08V_125C`,
`sg13g2_stdcell_typ_1p20V_25C` and `sg13g2_stdcell_fast_1p32V_m40C`. The `>= 50 MHz` target is judged post-route at a 20 ns period with
setup and hold both required at all three corners (slow, typical and fast),
every macro path constrained. A corner without a macro Liberty view prevents
signoff; it is not skipped. 50 MHz stays open until a routed STA that includes
the SRAM timing arcs closes.

**PDK release.** `sg13g2-noc` and `sg13g2-sram` pin IHP-Open-PDK release
`v0.3.0`. This proposal pins the same release commit and the three
standard-cell Liberty files in [the STA corner table](../soc.md#part-b--sta-corners).
The RTL issue wires the pins into the build.

**Not decided here.** No fallback frequency. `README.md` gives a target and a
stretch.

### 8. Power delivery across hard macros

**Decision.** Each macro instance is placed from its LEF with a routing halo
on all four sides. `VDD` and `VSS` straps on `TopMetal1` and `TopMetal2`, the
two layers the macro's LEF leaves unobstructed, run continuously across every
macro and connect to it. A macro is accepted as connected only when `klt lvs`
against a gate-level Verilog reference reports `power_connectivity.status:
"match"` and `klt erc` reports one island per supply over the whole SoC.

**What the macro must provide, and does not at the pin.** `VDD` and `VSS`
terminals that are connected to its internal rails and that the SoC may land
on. Today its rails are `Metal4` lanes and `Metal5` trunks behind LEF
obstructions, and its `VDD` and `VSS` pins are unconnected `Metal2` squares.
The hookup is therefore a prerequisite tracked at the macro repo (`#108`,
`#31`). It is not worked around: no strap is drawn to an unconnected pin
square and called a hookup, and a signal-only LVS `match` is not a power
match.

### 9. Area: the conflict is recorded, not resolved

**Decision.** No decision. `README.md` row 6 bounds the placed-and-routed core
at `<= 1.20 mm²` with the SRAM macros, halo and PDN included. Row 4 needs
eight macros. At the macro pin the eight outlines alone are 2.06 mm², 1.72
times the bound, before any halo, power grid or logic. The bound was set in
this repository's initial commit, before any floorplan existed.

Neither row is changed by this record. A row is not relaxed to make a result
pass, and this is a conflict between two rows, for ratification to settle.

| Option for ratification | Effect |
|---|---|
| Keep 8 KiB; re-bound the area from a floorplan | the area row follows the layout. The origin took this shape on sky130: a 3.8 mm² die budget that P&R reports against, not a measured result |
| Keep the bound; reduce the SRAM | 4 macros leave 0.17 mm² for logic, halo and power grid at this outline. A 5 µm halo on four macros is about 0.04 mm² of that, before CVE2, a 32 kbit synthesized boot ROM and the power grid; no logic-area estimate exists yet, so feasibility is unproven |
| Wait for a smaller macro | the macro's own record shows its outline growing while it is routed, 176,848 to 257,579 µm² |

Until it is settled, no area result is claimed against row 6.

## Consequences

- `spec/soc.md` is the proposed spec; this record is its only decision record.
- `REUSE.md` is the reuse boundary: the pins, the stamped set, the local
  seam, and the two rows that wait on the origin.
- The RTL issue stamps the origin at the pin, writes the seam, and records
  each pin in `reuse.lock.json` as its bytes land.
- The physical issue is gated on decision 6: no signoff Fmax, no power match
  and no signoff layout before the macro views exist at a pinned commit.

## Evidence

Checks run for this record on 2026-12-20.

**Pins.** `git ls-remote` of the four sibling repositories' `main`, then a
shallow clone at each head: `sg13g2-sram` `ac268711…` (2026-12-19),
`sky130-riscv-soc` `7a39781…` (2026-12-20), `gf180-riscv-soc` `0dcb2ab9…`
(2026-12-18), `sg13g2-noc` `40b5104a…` (2026-12-18). The origin pin
`e0a4e18…` was fetched on its own; it is committed 2026-11-15T11:31:06Z.

**`ISRAM_1RW` at the origin.** Occurrences of the string in
`rtl/soc_fabric.sv`, `rtl/soc_top.sv`, `rtl/obi_xbar.sv`: 5, 2 and 1 at the
pin; 1, 0 and 1 at the head, both of which are comments recording the
removal.

**Stamps agree across ports.** `sha256sum` of the eight RTL files at the pin
(`boot_rom`, `gpio`, `obi_xbar`, `rst_sync`, `soc_fabric`, `soc_top`,
`timer`, `uart`) equals `sha256sum` of the first port's `rtl/common/` copies,
all eight.

**GPIO at the origin.** `rtl/gpio.sv` has the same md5 at the pin and at the
head; its header reads "8-bit GPIO" and it has no parameter.

**The macro at the pin.** `macro.lef` parsed: `SIZE 417.88 BY 616.395`, 78
pins all on `Metal2`, `OBS` on `Metal1`, `Metal2`, `Metal3`, `Metal4` and
`Metal5`, none on `TopMetal1` or `TopMetal2`. `git ls-files` matches no
`.lib`, `.v` or `.cdl`. The committed LEF, GDS and socket hash to the values
in `layout/reports/macro-record-supply-terminals.json`. Polarity read from
`design/macro/macro.spice`, subcircuit `control`: `ACT = CLK & ~CEN`,
`WRITE = ~(GWEN or WEN)`.

**Area.** 417.88 × 616.395 = 257,579.1 µm², which is the macro record's own
figure. Eight times that is 2.0606 mm²; divided by 1.20 mm² it is 1.72.

**Corners.** `sg13g2_stdcell_{slow_1p08V_125C,typ_1p20V_25C,fast_1p32V_m40C}.lib`
appear in `sg13g2-noc` `spec/noc.md` § 4 and `layout/pdk.json`; the release
`v0.3.0` and its tarball sha256 are the same in `layout/pdk.json` there and
in `sg13g2-sram` `sim/pdk.json`.

**Core facts.** At `openhwgroup/cve2` `d7f21568…`: `RV32MFast = 2`
(`rtl/cve2_pkg.sv:38`), `EXC_CAUSE_IRQ_TIMER_M` cause 7 and fast interrupts
causes 16 to 31 (`rtl/cve2_pkg.sv`), `mtvec` initialized to
`{boot_addr_i[31:8], 6'b0, 2'b01}` (`rtl/cve2_cs_registers.sv:520`), interrupt
entry at `mtvec` base + 4 × cause (`rtl/cve2_if_stage.sv:127`).

The standard-cell files were subsequently checked directly against the release
commit. Their SHA-256 digests and nominal PVT points are in the STA corner
table. Integrated timing and supply qualification remain open.
