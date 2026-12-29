# sg13g2-riscv-soc

An RV32 microcontroller SoC with Ibex/CVE2 core, OBI crossbar, SG13G2 SRAM macros, and peripherals on the [IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — cocotb + Icarus for verification, Yosys and OpenROAD for implementation.

It integrates a 32-bit RISC-V microcontroller core (`RV32IMC`), deterministic OBI bus interconnect, banked on-die IHP SG13G2 SRAM macros, UART/GPIO/SPI/timer peripherals, and debug/boot control into a complete macro-floorplanned SoC core.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: spec
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**Specification phase.** The draft specification and reuse boundary have landed.
The [single-SRAM power-grid smoke test](flow/power-smoke/README.md) measured
connectivity on a test design. The SoC itself has no post-layout results.

The SoC RTL, firmware and cocotb benches are imported from
[`sky130-riscv-soc`](https://github.com/2AMLogic/sky130-riscv-soc) and simulate
here with a **behavioural SRAM model; no SRAM macro is used yet**. The build has
a single-port instruction SRAM and 4 KB per SRAM. GPIO is the origin's 8 bits,
not the 16 of the target table, and there is no SPI master. Run it with
[`scripts/sim.sh`](verification/README.md#soc-simulation).

**Not being built yet:**
- **On-die PLL clock generator, POR/brownout analog supervisor, and full bond-pad ring.** System clock and reset inputs arrive at the core macro boundary, pairing at chip level with [`sg13g2-pll`](https://github.com/2AMLogic/sg13g2-pll), [`sg13g2-temp-por`](https://github.com/2AMLogic/sg13g2-temp-por), and [`sg13g2-io-ring`](https://github.com/2AMLogic/sg13g2-io-ring).
- **External flash XIP PHY characterization beyond digital SPI controller timing.**

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using IHP SG13G2, not just this repo.

## Target specification (DRAFT — engineering to ratify, see issue #2)

| Parameter | Target | Stretch |
|---|---|---|
| Core supply (`VDD` thin-oxide `sg13g2_stdcell`) | 1.20 V ± 10% (`1.08–1.32 V`) across `-40 °C` to `125 °C` | — |
| ISA & CPU pipeline | `RV32IMC` (Ibex / CVE2 2-stage pipeline, machine-mode CSR & vectored interrupts) | — |
| System clock frequency (post-route multi-corner STA closed) | `>= 50 MHz` across slow/typ/fast SG13G2 corners (`setup & hold slack >= 0`) | `>= 100 MHz` |
| Integrated on-die SRAM capacity | `>= 8 KiB` (`2 × 1024×32` or `8 × 256×32` banked [`sg13g2-sram`](https://github.com/2AMLogic/sg13g2-sram) hard macros) | `32 KiB` |
| Peripherals & external bus | UART, 16-bit GPIO, SPI master, 64-bit timer, boot-ROM / external memory interface | JTAG debug TAP |
| Placed-and-routed SoC core area (including SRAM macros & halo/PDN) | `<= 1.20 mm²` | `<= 0.75 mm²` |

[PR #9](https://github.com/2AMLogic/sg13g2-riscv-soc/pull/9) closed issue #2
by merging the draft.
The [specification](spec/soc.md) is proposed and awaits ratification. The reuse boundary that
keeps the RTL and firmware single-sourced is [`REUSE.md`](REUSE.md). A
separate EE reviewer and a separate market reviewer, neither the author of
the PR or of the design, read centrally pinned instructions and record their
reviews against the PR's current head; the operator then ratifies, and the
ratification status check turns green. The review instructions are not
stored in this repo, and a new push to the PR starts the reviews over.

## Repo layout

```
constraints/   PDK-independent timing constraints
flow/          synthesis + place-and-route (Yosys, OpenROAD)
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
reports/       generated per-PDK results + cross-node scoring
retarget/      per-PDK flow config, pins, retarget.py
rtl/           Verilog sources
spec/          proposed SoC specification and decision records
verification/  cocotb testbenches
WORK_LOG.md    merged pull requests and closed issues
WORK_PLAN.md   snapshot of GitHub backlog labels
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
