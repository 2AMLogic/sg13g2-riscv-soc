# Standalone `cve2_top` place-and-route trial, 20 ns

A **standalone core trial**. It is not SoC physical implementation or signoff; those are #6 and #7.
Flow, assumptions and reproduction commands: [`flow/cve2-par/`](../../../../flow/cve2-par/README.md).

## Result

- The core routes to detailed route with a power grid (`power.pdn: true`) and 0 route DRC violations.
- **50 MHz is not met at the slow corner**: setup slack −2.781 ns, 975 violating endpoints. It is met at typ and fast.
- No hold or minimum pulse-width violations at any corner, the gated clock included.
- LVS (signal and power) is `match` and ERC is clean. **DRC is incomplete**: 51 of 68 curated rules run, 0 violations; 17 rules not run

## Revisions

| | |
|---|---|
| Core | `openhwgroup/cve2` `d7f21568028a1114be663599bd42145dccf28928`, `u_core` parameters |
| PDK | IHP-Open-PDK `v0.3.0` (`5cccb161`), `sg13g2_stdcell` |
| Tools and input hashes | [`provenance.json`](provenance.json) |
| Requests | [`requests/`](../../../../flow/cve2-par/requests/) (hashed in `provenance.json`) |

## Area

| | |
|---|---|
| Die | 811.86 × 811.86 µm (0.6591 mm²) |
| Core (row area) | 791.52 × 790.02 µm (625,317 µm²) |
| Synthesized | 20,496 cells, 313,461 µm² |
| Routed, fill excluded | 22,193 instances, 340,884 µm² |
| Placed utilization | 54.51 % = routed cell area without fill ÷ row area |

The die size follows from the requested 50 % floorplan utilization and 10 µm margin. It is not a minimum.
The area study's figure for `u_core` inside `soc_top` is 20,497 cells and 318,414 µm².

## Timing

20 ns, clock propagated through the built tree, parasitics extracted from the routed database (OpenRCX,
one nominal interconnect corner for all three Liberty corners). All 21,362 nets of the SPEF are in the design
and annotation is complete by `klt sta`'s measure, which exempts 1,012 design nets from needing parasitics
(`spef_annotation.design_nets_exempt`). There are 0 unconstrained endpoints, 0 unclocked registers and 0 inputs without
an arrival. There are no false or multicycle paths. I/O: 4 ns input delay, 4 ns output delay,
`sg13g2_buf_1` driver, 0.02 pF load. Source: [`sta-response.json`](sta-response.json),
[`pulse-width.json`](pulse-width.json).

| Corner | Setup slack (ns) | Setup violations | TNS (ns) | Hold slack (ns) | Hold violations | Min pulse-width slack, gated / ungated (ns) | Pulse-width violations |
|---|---|---|---|---|---|---|---|
| `typ_1p20V_25C` | 4.451 | 0 | 0 | 0.207 | 0 | 9.847 / 9.796 | 0 |
| `slow_1p08V_125C` | −2.781 | 975 | −1208.17 | 0.361 | 0 | 9.760 / 9.677 | 0 |
| `fast_1p32V_m40C` | 5.520 | 0 | 0 | 0.143 | 0 | 9.903 / 9.888 | 0 |

The slow corner also has 88 max-transition violations on 20 nets. Max capacitance has none at any corner.

### Worst paths

| Corner | Check | Start → end | Slack (ns) |
|---|---|---|---|
| typ | setup | `u_cve2_core/if_stage_i/_696_/Q` (`instr_rdata_alu_id[22]`) → `instr_addr_o[31]` | 4.451 |
| slow | setup | `u_cve2_core/if_stage_i/_696_/Q` (`instr_rdata_alu_id[22]`) → `u_cve2_core/cs_registers_i/gen_cntrs[2].gen_imp.mcounters_variable_i/_504_/D` (`mhpmcounter_raw[14]`) | −2.781 |
| fast | setup | `irq_fast_i[6]` → `core_clock_gate_i/_4_/D` | 5.520 |
| all | hold | `_6_/Q` (`fetch_enable_q`) → `u_cve2_core/id_stage_i/controller_i/_706_/D` | 0.207 / 0.361 / 0.143 (typ / slow / fast) |

At the slow corner 961 register-to-register and 14 register-to-output endpoints fail setup. Input-to-register
and asynchronous paths meet timing.

**This is not the core's frequency limit.** `klt place-and-route` repaired timing against a wire model that is
several times less resistive than the extraction
([klayout-tools#12167](https://github.com/2AMLogic/klayout-tools/issues/12167)). Its own estimate for the same
layout is +0.667 ns at the slow corner with no violations ([`place-and-route.json`](place-and-route.json)).
A run with a realistic `request.library.wire_rc` has not been made.

## Clock

`clk_i` → `core_clock_gate_i` (`sg13g2_dllrq_1` latch, `RESET_B` tied high, and `sg13g2_and2_1`) → 2,421
flip-flops. Two more flip-flops and the latch are on the ungated clock. Traced on the routed netlist
([`clock-trace.json`](clock-trace.json)). STA reports 2,424 propagated clock sinks and 0 unclocked registers.
Clock-gating setup and hold checks are met at all three corners.

## Physical checks

| Check | Routed layout | Fault control and result |
|---|---|---|
| LVS, signal | `match`, 0 errors (644 warnings, mostly nets paired ambiguously) | two gates' `A` nets swapped: `mismatch`, caught |
| LVS, power connectivity | `match`, 105,043 instances | one `VDD` pin moved to a signal net: `mismatch` (`power.inconsistent_pin_net`), caught |
| ERC, all strap layers | 1 island per supply, 0 `missing_tie`, 0 findings (antenna not graded) | floating labelled `VDD` square: 2 `VDD` islands, `erc.unconnected_net`, caught |
| DRC (**incomplete**) | 51 of 68 curated rules run, 0 violations; 17 rules not run | 0.05 µm Metal2 bar: one `metal2.width.1`, caught |

Results: [`lvs.json`](lvs.json), [`erc.json`](erc.json), [`drc.json`](drc.json) and the `*-fault*.json` files;
[`faults.json`](faults.json) says what each fault changed. `drc.json` lists the rules run and not run.
**Neither the DRC nor the ERC control ran under the same `klt` build as its check** (see Limits).
The ERC control ran without the `ties` section, and the `missing_tie` check has no control of its own.
`erc.supply_short` was inapplicable (the request names no `--deck`).

## Limits

- **DRC did not cover the whole deck.** A single full-deck run had not finished after more than 22 CPU-minutes
  on a one-CPU session when the session's time limit stopped it. The rules were then run in batches until time ran
  out. A clean result here says nothing about the rules not run.
  Not run: all `metal1`, `cont`, `gatpoly` and `activ` rules and three `nwell` rules (17 in all). `metal1` carries
  the power rails, so this gap includes routed geometry.
- `klt drc` ran its curated `sg13g2` deck, not the PDK's signoff deck. No metal density fill, density check or
  antenna signoff. The router's own check reports 3 antenna violations.
- The P&R was run with `--threads 4`. Its `post_route_spef` pass was stopped by the session's time limit, so the
  request no longer asks for it and `place-and-route.json` is the `--resume` response over the same stages.
  The routed DEF, netlist, GDS and database hashed identically before and after the resume.
- The DRC fault control ran only the targeted rule.
- **The artifacts come from two `klt` builds**, because `klt` was upgraded on the host partway through.
  `provenance.json` lists the build of each (`klt_by_artifact`).
  `0.10.16.dev454+g230a4c88fe52`: synthesis, P&R, STA, extraction, the three LVS runs, `erc.json`, `drc-fault.json`.
  `0.10.16.dev562+g112e1aafc092`: `drc.json`, `erc-fault-island.json`. `drc.json` kept the build of its last batch
  only, so the builds of its earlier batches are not recorded.
- **So the DRC and ERC controls do not show that the build behind the clean verdict catches the fault.**
  `drc.json` and `drc-fault.json` report the same deck hash and KLayout 0.30.14; `erc.json` and
  `erc-fault-island.json` report KLayout 0.30.14. That narrows the gap but does not close it. The controls were not
  re-run: the routed layout was not kept. A next record needs each control and its check under one build, which
  `cve2par.py record` now requires.
