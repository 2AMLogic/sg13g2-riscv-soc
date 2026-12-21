# Roadmap

`sg13g2-riscv-soc` is an open-source canary block: an `RV32IMC` microcontroller
SoC core (Ibex/CVE2 core, OBI crossbar, banked `sg13g2-sram` hard macros,
UART/GPIO/SPI/timer peripherals, debug/boot control) on the IHP SG13G2 open PDK,
designed and verified by AI agents through klayout-tools and the open-source
flow. It is driving toward a macro-floorplanned, DRC-clean and LVS-matched core
that meets the target table in [`README.md`](README.md) §Target specification:
`>= 50 MHz` closed at three corners, `>= 8 KiB` of on-die SRAM as real hard
macros, and `<= 1.20 mm²` placed-and-routed area, with every claim traced to a
committed result. Its second job is the friction protocol: each klayout-tools
gap it hits is filed generically against that tool ([`CLAUDE.md`](CLAUDE.md)).

Status as of 2026-12-21, `main` @ `289463c`. This file orders the work; it is
not evidence. The evidence of record is the `Status` block in
[`README.md`](README.md), the spec and decision records under [`spec/`](spec/),
and the generated results under [`reports/`](reports/). `WORK_PLAN.md` is a
generated snapshot of the tracker, not direction.

## Where it stands

- **Design stage: `spec`; area not yet measured** ([`README.md`](README.md)
  §Status). Nothing is designed, taped out or measured.
- **The repository is a scaffold.** [`spec/`](spec/), [`rtl/`](rtl/) and
  [`verification/`](verification/) each hold only a README. [`flow/`](flow/)
  holds the structural-power-delivery rules but no place-and-route request.
  [`reports/sg13g2/report.json`](reports/sg13g2/report.json) has every
  measurement `null` and `drc` / `lvs` at `not-run`.
- **No SoC RTL or SRAM macro view is pinned yet.**
  [`reuse.lock.json`](reuse.lock.json) carries no import from the sibling SoC
  or SRAM repositories (#3 adds them), and the `REUSE.md` that
  [`CLAUDE.md`](CLAUDE.md) §Harness bootstrap cites does not exist on `main`
  (PR #9 adds it).
- **The toolchain pin is a bootstrap starter.**
  [`layout/toolchain.json`](layout/toolchain.json) says this repo has not yet
  chosen its `klt` pin and lists only `drc` as a required command.
- **The target table is a draft awaiting ratification.** Its "issue #1"
  reference is stale: #2 is the specification issue (#2, curator notes), and
  PR #9 repoints it.
- Merged so far: the reuse checker was synced to the standalone per-repo
  version (#8, PR #12).

## Now

1. **Land the proposed specification** (#2, PR #9, `loom:important`):
   `spec/soc.md`, decision record 0001 (SRAM and PDK porting) and `REUSE.md`,
   all at `Status: proposed`. PR #9 is open with `loom:changes-requested` and
   `loom:operator`.
2. **Settle SRAM capacity against core area** (#10, `loom:important`). #10
   records that eight banks of the selected macro occupy about 2.06 mm² of
   outline before halo, PDN or logic, against the `<= 1.20 mm²` row. PR #9
   records the conflict and relaxes neither row. See
   [Open direction questions](#open-direction-questions).

## Next

3. **Ratify the specification and confirm the SRAM write interface.** After
   the area decision, #2 needs EE and market reviews on the final PR head,
   operator ratification and a merged PR ([`CLAUDE.md`](CLAUDE.md)). The
   wrapper also depends on [sg13g2-sram#126](https://github.com/2AMLogic/sg13g2-sram/issues/126)
   to settle whether the macro write enable is scalar or per-bit. Once that
   issue lands, recheck the required Verilog and Liberty views at the selected
   SRAM revision.
4. **Pin the SoC RTL and firmware suite, then integrate the banked SRAM
   wrapper** ([issue #3](https://github.com/2AMLogic/sg13g2-riscv-soc/issues/3)).
   Use the ratified memory map and porting contract. Verify that byte writes
   through the wrapper preserve the other bytes in the addressed word.

   The shared SoC currently has 8-bit GPIO and no SPI master. Pending
   ratification, PR #9 proposes widening GPIO to 16 bits and adding the SPI
   master in `2AMLogic/sky130-riscv-soc`, then updating this port's RTL pin
   ([proposed decision 4](https://github.com/2AMLogic/sg13g2-riscv-soc/blob/39e93f85d59cb97b48c39233f0c9aba31ef9dc13/spec/decision-records/0001-sg13g2-sram-and-pdk-porting.md#L145-L149)).
   This port integrates the peripherals and records their reuse or divergence.
   Its cocotb regression must cover boot, banked SRAM read-modify-write,
   16-bit GPIO loopback, SPI transfers, UART and timer interrupts. CI must
   also pass `scripts/reuse-check.py` and `retarget/retarget.py check`.

## Later

Physical implementation, tracked by parent #4 and staged by artifact handoff:

5. **Yosys mapping** with the banked SRAMs kept as hard blackboxes: zero
   inferred latches, zero synthesized bitarrays (#5, blocked on #3).
6. **Macro floorplan, PDN, routing and three-corner timing closure** at
   `>= 50 MHz`, setup and hold slack `>= 0` at `typ_1p20V_25C`,
   `slow_1p08V_125C` and `fast_1p32V_m40C` (#6, blocked on #5). This needs a
   `power` block for this PDK first; [`flow/README.md`](flow/README.md) says
   the scaffold supplies none.
7. **Physical signoff and scoring**: clean `klt drc`, gate-level `klt lvs` with
   `power_connectivity.status: "match"`, `klt erc` with one island per supply,
   then a provenance-bound `reports/sg13g2/report.json` (#7, blocked on #6).
   This is what moves the README `Design stage` to `layout-DRC-LVS-clean` and
   fills in the measured area.

## Blocked and waiting

| Item | Waiting on |
|---|---|
| PR #9 (spec, `Status: proposed`) | Requested changes, and the operator hold on the PR |
| #10 area vs capacity | An operator ruling; then a dimensioned floorplan and a separate decision record (#10) |
| Spec ratification | #10, then EE and market reviews and the operator |
| #3 RTL and SRAM wrapper | Ratified #2 memory map and porting contract, plus the write-enable decision in [sg13g2-sram#126](https://github.com/2AMLogic/sg13g2-sram/issues/126) and a recheck of the required Verilog and Liberty views |
| #5 | #3 |
| #6 | #5, and a verified tap/endcap/strap `power` block ([`flow/README.md`](flow/README.md)) |
| #7 | #6 |

## Not planned

- **On-die PLL, POR/brownout supervisor and the full bond-pad ring.** Clock and
  reset arrive at the core macro boundary; these pair at chip level with
  separate blocks ([`README.md`](README.md) §Status).
- **External flash XIP PHY characterization** beyond digital SPI controller
  timing ([`README.md`](README.md) §Status).
- **SRAM as synthesized flip-flop arrays in any final P&R claim.** The macros
  are real LEF/Liberty/GDS hard blocks ([`CLAUDE.md`](CLAUDE.md)).
- **Relaxing a ratified spec row to make a result pass.** Spec changes go
  through `spec/` with a decision record ([`CLAUDE.md`](CLAUDE.md)).
- **Silicon characterization before tape-out.**
  [`measurements/`](measurements/) stays empty until then.

## Open direction questions

1. Rows 4 and 6 of the target table conflict (#10): which gives, the `>= 8 KiB`
   SRAM capacity or the `<= 1.20 mm²` core area? #10's selection of "keep both
   rows, land PR #9 as proposed" was automatic and says it awaits an operator
   ruling.
2. Are the stretch targets (`>= 100 MHz`, `32 KiB`, `<= 0.75 mm²`, JTAG debug
   TAP) planned work after the base targets close, or recorded only as
   aspiration? No issue covers any of them.
3. Which flow is the flow of record? [`retarget/pdk/sg13g2.yml`](retarget/pdk/sg13g2.yml)
   and `reports/sg13g2/report.json` say `librelane`, while the README, #5 and
   #6 describe Yosys and OpenROAD driven through `klt`.
4. Does this block go past `layout-DRC-LVS-clean`? The README stage ladder
   continues to `extracted-verified` and `silicon`, but no issue plans
   extraction-based verification or a tape-out.
5. Where is chip-level integration with the PLL, POR and I/O-ring blocks
   tracked, and does this repo owe it anything beyond the core macro boundary?
