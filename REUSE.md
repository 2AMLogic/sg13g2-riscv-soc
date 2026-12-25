# REUSE.md — reuse boundary for `sg13g2-riscv-soc`

**Status**: proposed 2026-12-20, with [`spec/soc.md`](spec/soc.md)
(`Status: proposed`). Not ratified.

## The rule

A block is designed once. A block that a sibling repository already designs
for this PDK, or that every PDK port of this SoC needs unchanged, is adopted
by pinned reference, or the reason it is not is recorded. It is not designed
again here. The rule is the one `2AMLogic/sky130-riscv-soc` records in
`spec/decision-records/0002-sram-source.md`.

Content in this repo is of three kinds, and they follow different rules:

| Kind | Designed in | Edited here |
|---|---|---|
| **stamped**: copied byte for byte from a pinned upstream commit | the upstream repository | never. A change goes upstream, then the pin moves |
| **fetched**: downloaded at build time and checked against a recorded hash | the upstream repository | never |
| **local**: this PDK's share of the SoC | this repository | yes |

## Pinned upstream references

Every reference is a full commit on the repository's `main`. A pin moves only
by a decision record in [`spec/decision-records/`](spec/decision-records/).

| Repository | Role | Commit | What this repo takes from it |
|---|---|---|---|
| `2AMLogic/sky130-riscv-soc` | **origin**: master for everything in the SoC that is PDK-independent | `e0a4e189e3d26ce9c7d640c071e139653820e2ab` (2026-11-15) | the integration RTL, the boot and SoC firmware, the cocotb benches, the CVE2 fetch and conversion scripts, and the memory map and register maps they implement |
| `2AMLogic/gf180-riscv-soc` | **first port**: the precedent for how a port stamps the origin | `0dcb2ab9937b249b40fe5de7cbfe5f74aace2f42` (2026-12-18) | no bytes. Its stamping and SRAM-seam decisions are the pattern this port follows, and its `rtl/common/` is the byte-for-byte reference this port's stamps must equal |
| `2AMLogic/sg13g2-sram` | **SRAM macro**: the same-PDK sibling, adopted | `ac268711f2e14d037813e2f638e1d40fde4fa1a8` (2026-12-19) | the 256 × 32 macro's LEF and GDS, and each further view as the macro repo delivers it |
| `2AMLogic/sg13g2-noc` | **SG13G2 reference** for the standard-cell library | `40b5104a8800a1340546712165d5ad118400714a` (2026-12-18) | no bytes. Its `sg13g2_stdcell` corner names and its IHP-Open-PDK release are the ones this repo follows |
| `openhwgroup/cve2` | **core**, reached through the origin's lock | `d7f21568028a1114be663599bd42145dccf28928` (2026-10-09) | fetched, never committed: the 32 files the origin's `imports` entry lists |

### Why the origin pin is not its head

The origin's `main` head on 2026-12-20 is
`7a3978160ce3e886c82df0b2b494ca696d09f810`. After the pin, the origin removed
the single-port instruction SRAM option from its fabric
(`spec/decision-records/0006-drop-isram-1rw-option.md`), because no sky130
macro view existed for it, and it recorded that needing the shape again is a
new decision record there. `sg13g2-sram` is single-port, so this port needs
that option. The pin carries it; the head does not. The first port's spec
records the pin as the last origin commit that does.

**Consequence.** This port does not inherit origin changes after the pin,
starting with its record 0006, by stamping. The pin moves forward by a new
decision record here, when the origin again offers a single-port instruction
SRAM.

## Stamped: single-sourced from the origin

Copied unmodified at the origin pin, one file per upstream file. A stamped
file is never edited here.

| Upstream path at the pin | Lands in | What it is |
|---|---|---|
| `rtl/soc_top.sv`, `rtl/soc_fabric.sv`, `rtl/obi_xbar.sv`, `rtl/rst_sync.sv`, `rtl/boot_rom.sv`, `rtl/uart.sv`, `rtl/gpio.sv`, `rtl/timer.sv` | `rtl/common/` | integration RTL: top, fabric, crossbar, reset synchronizer, boot ROM, UART, GPIO, timer |
| `firmware/boot/` (`boot.S`, `boot_rom.hex`, `build.sh`, `link.ld`), `firmware/build-image.sh` | `firmware/boot/`, `firmware/` | boot ROM firmware and the image build |
| `firmware/soc/` | `firmware/soc/` | SoC firmware images, their sources and the golden UART transcripts |
| `scripts/fetch-cve2.sh`, `scripts/fetch-import.sh`, `scripts/convert-cve2.sh` | `scripts/` | CVE2 fetch entry point, its executable hash-checking helper, and sv2v conversion |
| the `verification/` benches, models and runner | `verification/` | the cocotb harness, with a local runner layer that points it at this repo. The tree at the pin has no `verification/tests/archtest/`: the architecture-test harness is not stamped here. Adopting it is future work, a separate import by a new record: the harness stamped from `2AMLogic/sky130-riscv-soc` commit `92cc92ea21f1e17e2dec0095e897c367c7329da3` (later than the RTL pin, which stays at `e0a4e18`, as the first port did) and the suite imported whole from `riscv-non-isa/riscv-arch-test` commit `9929db1c3a84f90f808f39f21678d9cd98776147`. Its 512 KiB two-port test RAM stands in for the instruction SRAM, so its signatures prove ISA behaviour only; the 4 KiB single-port instruction path is tested separately (`spec/soc.md` § Verification plan) |
| `rtl/soc_sram_i.sv` | `verification/models/soc_sram_i_behavioural.sv` | simulation-only provider of `soc_sram_i` with the origin's behavioural implementation selected |

The eight RTL files at the pin equal the first port's `rtl/common/` byte for
byte (sha256 compared on 2026-12-20), so both ports build from the same RTL.

**Configuration at the stamp.** The stamped fabric is built with
`ISRAM_1RW = 1` and `ISRAM_AW = DSRAM_AW = 10`: a single-port instruction SRAM
and 4 KB per side. The stamped defaults, a two-port instruction SRAM and
8 KB per side, are the sky130 build, which this macro cannot serve. The
parameters are passed by the local build; the stamped files are not touched.

The behavioural benches compile the stamped SRAM model with
`SOC_SRAM_MACRO` unset. See [the local SRAM seam](#rules-for-the-local-sram-seam)
for source selection in other builds.

## Fetched, never committed

| What | From | Checked by |
|---|---|---|
| the CVE2 core: `cve2_top` and the other files of the origin's `imports` entry | `openhwgroup/cve2` at the core pin | `scripts/fetch-cve2.sh` uses the origin's `openhwgroup/cve2` import entry carried into this repo's `reuse.lock.json` to verify each file by SHA-256 |
| the converted core, the output of sv2v | generated at build time | never committed, never edited |
| `sg13g2-sram` views that do not exist at the macro pin: Liberty, a Verilog model | the macro pin | a sha256 per file in `reuse.lock.json`, written only once the bytes exist |

## Local: this PDK's share

Designed and owned here. None of it can live in the origin or in another port,
because each piece depends on SG13G2.

| What | Where | Why it is local |
|---|---|---|
| the SRAM wrapper: `soc_sram_i(AW, USE_PORT1)` on the origin's interface, the bank array behind it, the macro's black-box declaration | `rtl/` | it is the seam between the stamped fabric and `sg13g2-sram`. Its pin names, polarity and bank decode are this macro's |
| the SG13G2 timing numbers, applied to the PDK-independent SDC template: clock period and the flow settings | `retarget/`, `constraints/` | the template is shared; the numbers are PDK timing values |
| retarget configuration: targets, PDK lock, flow requests | `retarget/` | per-PDK by construction |
| synthesis and P&R recipes and requests, floorplan, power grid | `flow/` | macro placement, halo, `TopMetal1` and `TopMetal2` straps and the `power` block belong to this layout |
| DRC, LVS and ERC tooling and decks, the klt toolchain pin | `layout/` | SG13G2 decks |
| the environment script | `scripts/setup-env.sh` | it pins this repo's PDK and tools. The origin's hard-codes sky130 |
| reports and scoring | `reports/` | per-PDK results |

### Rules for the local SRAM seam

1. Same module name and ports as the origin's `soc_sram_i`, so the stamped
   fabric instantiates it unmodified.
2. In synthesis and place-and-route it instantiates `sg13g2-sram` macros as
   hard black boxes, one per bank. Never a behavioural array: `spec/soc.md`
   § SRAM.
3. Each build compiles exactly one provider of `soc_sram_i`. Behavioural
   simulation uses `verification/models/soc_sram_i_behavioural.sv`. Synthesis
   and hard-macro simulation use the local `rtl/soc_sram_i.sv`. Hard-macro
   simulation also requires the macro provider's own Verilog model. Timing
   uses the macro provider's Liberty views.
4. `USE_PORT1 = 1` is an elaboration error: the macro has one port.

## Not reused

| What | Why |
|---|---|
| the origin's sky130 SRAM macros and its OpenRAM import | wrong PDK |
| the first port's SRAM seam files | they are that port's local files, not origin files; stamping from a port would make a port the master. The pattern is followed, the bytes are not copied, because the bank decode and the write mask follow `sg13g2-sram` |
| the foundry `sg13g2_sram` macros shipped in the PDK | not what the `README.md` row names. `sg13g2-sram` keeps them as its comparison point for area and timing, and this repo follows that |
| the origin's `1rw1r` instruction SRAM contract | no such macro here. `ISRAM_1RW = 1` is this port's build |
| an IHP-Open-PDK tree inside this repository | fetched from the release tarball by the layout and verification runners |

## Reuse gaps: README rows the origin does not deliver

| `README.md` row | At the origin pin | Rule |
|---|---|---|
| 16-bit GPIO | `rtl/gpio.sv` is fixed at 8 bits | the width becomes a parameter at the origin, lands there, and is stamped here by re-pin. A local 16-bit copy would fork the peripheral across the ports |
| SPI master | no RTL, no register map, no bench | designed once, at the origin. `spec/soc.md` § Peripherals carries this port's proposal for its page and registers. The page answers an OBI error here until the re-pin |

## Checks

- A stamped file equals its upstream file at the pin, by sha256. Once files
  are stamped, CI fails on a local edit to a stamped file.
- Each pin above is written into [`reuse.lock.json`](reuse.lock.json) as its
  bytes land: the stamps, and the macro views with a sha256 per file. The
  lock and [`scripts/reuse-check.py`](scripts/reuse-check.py) are the
  mechanism; this file is the boundary of record.
- A missing view is never pinned. An upstream change this repo needs is filed
  at the upstream repository, not patched here.
