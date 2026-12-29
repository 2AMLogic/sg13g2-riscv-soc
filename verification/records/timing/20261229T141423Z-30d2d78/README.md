# Pre-route logic timing estimate at 20 ns: `20261229T141423Z-30d2d78`

**This is a pre-route estimate and not signoff evidence.** Nothing is placed or routed, no net has wire
parasitics, the clock is ideal and only the reset net is buffered. Nothing else is buffered or sized.

Supersedes `20261229T133501Z-124f0bf`: its timed netlist lists the `soc_top` ports in another order than the synthesis netlist (OpenROAD's `write_verilog` reorders them), so its statement that the top ports are the same is wrong for a positional instance. Its check also skipped electrical violations on buffer inputs.

## Netlist

All three corners time one file.

- Timed netlist sha256: `c56c5567419ebcba0bf919f7b08702e729e447738deaefbbcc76bd9671889922`
- Boot-ROM image: `boot` (`firmware/boot/boot_rom.hex`, sha256 `e775e123d30f51545700f445ac3b56b2f9540ccdaf5616410c029a87714961b2`)
- Synthesis netlist sha256 (`flow/area`, run `soc_boot`): `11790b3fe6849e1aab8a7d550918a3e526764853d2edddb662106adeaeff726c`
- Area record `20261229T030941Z-74fcbb7` gives `11790b3fe6849e1aab8a7d550918a3e526764853d2edddb662106adeaeff726c` for that run: **the same**.
- The timed file is the synthesis netlist flattened by Yosys, with the `#(...)` override removed from the 2 `soc_sram_i` instances, then given buffers on the reset net by OpenROAD `repair_design -pre_placement` (typical corner Liberty; every other net `dont_touch`). `rtl/` is unchanged. Two repair runs gave the same file.
- OpenROAD reorders the `soc_top` port list; the timed file has it back in the synthesis netlist's order.

## Boundary conditions

- Clock: `clk_i`, 20 ns, ideal (no latency, skew or uncertainty), also through the core's clock gate.
- Wire-load model: none. A net carries only the pin capacitance on it.
- I/O delays: none. **Paths from input ports and to output ports are unconstrained** and have no slack.
- Unconstrained endpoints: 27 at `slow_1p08V_125C`, 27 at `typ_1p20V_25C`, 27 at `fast_1p32V_m40C`. Inputs without an arrival: 10. Unclocked registers: 0.

## Memory paths excluded

`soc_sram_i` is an untimed black box, so no path starts or ends at it. The counts below are **connected pin bits** read from the netlist, not paths.

| Instance | Input bits (endpoints) | of which tied to a constant | Output bits (startpoints) | Clock pins |
|---|---|---|---|---|
| `g_isram_1rw.u_isram` | 59 | 11 | 32 | 2 |
| `u_dsram` | 59 | 11 | 32 | 2 |
| **total** | **118** | **22** | **64** | **4** |

The black box also drops its pins' capacitance, so cells that drive a memory pin are optimistic here.

## Equivalence before and after buffering

**Equivalence is not proven by `klt equiv`.** Its verdicts, as reported:

- whole design, `yosys-sequential`: `inconclusive`
  - cell 'gate.u_fabric/g_isram_1rw.u_isram' instantiates 'soc_sram_i', a declared blackbox with no logic model (a hard macro): the proof cannot reason through it, so equivalence is neither proven nor refuted -- inconclusive, not 'equivalent'; to prove the logic around one macro, use yosys-sequential with opaque_cut
  - cell 'gold.u_fabric/g_isram_1rw.u_isram' instantiates 'soc_sram_i', a declared blackbox with no logic model (a hard macro): the proof cannot reason through it, so equivalence is neither proven nor refuted -- inconclusive, not 'equivalent'; to prove the logic around one macro, use yosys-sequential with opaque_cut
- memory instances cut, `yosys-sequential`: `error`
  - request.opaque_cut 'u_fabric/g_isram_1rw.u_isram': on gold, a macro output reaches a flip-flop or latch control. A released ('z') or unknown macro output can decide it differently from any 0 or 1, which the two-state proof cannot model. Use logic operators, '==' or '?:' on the macro's outputs instead

Checked instead, structurally (`reset_buffer.compare_connectivity`), on Yosys's netlists of the two files: every instance before buffering is present with the same cell, every added instance is a library buffer, the top ports are the same, and every input pin and output port has the same driver once the added buffers are looked through. **57560 loads compared, 0 differences**; 397 added instances. This is not a logic proof: it rests on the buffers' Liberty function and on Yosys reading both netlists. The flattening of the synthesis netlist is Yosys's and is not checked.

## Reset network

The net driven by `u_rst_sync/_1_/Q` and every buffer below it: 398 driver pins, 2778 sinks. Before buffering that pin drove 2778 loads.

| Corner | Largest fan-out | Largest slew (ns) | Largest load (pF) | `max_transition` violations | `max_capacitance` violations |
|---|---|---|---|---|---|
| `slow_1p08V_125C` | 8 | 0.075 | 0.069 | 0 | 0 |
| `typ_1p20V_25C` | 8 | 0.051 | 0.074 | 0 | 0 |
| `fast_1p32V_m40C` | 8 | 0.036 | 0.081 | 0 | 0 |

No `max_capacitance` or `max_transition` violation is left on the reset network at any corner.

Cells added:

| Cell | Count | Area (µm²) |
|---|---|---|
| `sg13g2_buf_8` | 397 | 9364.12 |
| **total** | **397** | **9364.12** |

## Other electrical and pulse-width findings

From `klt sta`, over the whole netlist. None of these is on the reset network unless listed above.

| Corner | `max_transition` nets | `max_capacitance` nets | Worst capacitance pin | `min_pulse_width` checks violated | Worst (ns), pin |
|---|---|---|---|---|---|
| `slow_1p08V_125C` | 0 | 0 | none | 4842 | -61.964, `u_core/u_cve2_core/cs_registers_i/_3709_/CLK` |
| `typ_1p20V_25C` | 0 | 0 | none | 4842 | -39.183, `u_core/u_cve2_core/cs_registers_i/_3709_/CLK` |
| `fast_1p32V_m40C` | 0 | 1 | `u_core/u_cve2_core/if_stage_i/_705_/Q` | 4842 | -25.326, `u_core/u_cve2_core/cs_registers_i/_3709_/CLK` |

The `min_pulse_width` violations are not analysed here and this run changes nothing on the clock. The clock gate's output has no clock tree.

## Results

Worst slack in ns, then violating endpoints. Recovery and removal are the asynchronous path group; setup and hold are every other group.

| Corner | Setup | Hold | Recovery | Removal |
|---|---|---|---|---|
| `slow_1p08V_125C` | 5.145 (0) | 0.239 (0) | 18.921 (0) | 0.853 (0) |
| `typ_1p20V_25C` | 7.379 (0) | 0.152 (0) | 19.321 (0) | 0.534 (0) |
| `fast_1p32V_m40C` | 8.282 (0) | 0.102 (0) | 19.545 (0) | 0.355 (0) |

## Path groups

| Corner | Side | Group | Worst check | Slack (ns) | Violating endpoints | Result |
|---|---|---|---|---|---|---|
| `slow_1p08V_125C` | setup | clk_i | setup | 5.145 | 0 | does not fail |
| `slow_1p08V_125C` | setup | asynchronous | recovery | 18.921 | 0 | does not fail |
| `slow_1p08V_125C` | setup | gated clock | clock_gating_setup | 9.677 | 0 | does not fail |
| `slow_1p08V_125C` | hold | clk_i | hold | 0.289 | 0 | does not fail |
| `slow_1p08V_125C` | hold | asynchronous | removal | 0.853 | 0 | does not fail |
| `slow_1p08V_125C` | hold | gated clock | clock_gating_hold | 0.239 | 0 | does not fail |
| `typ_1p20V_25C` | setup | clk_i | latch_setup | 7.379 | 0 | does not fail |
| `typ_1p20V_25C` | setup | asynchronous | recovery | 19.321 | 0 | does not fail |
| `typ_1p20V_25C` | setup | gated clock | clock_gating_setup | 9.794 | 0 | does not fail |
| `typ_1p20V_25C` | hold | clk_i | hold | 0.184 | 0 | does not fail |
| `typ_1p20V_25C` | hold | asynchronous | removal | 0.534 | 0 | does not fail |
| `typ_1p20V_25C` | hold | gated clock | clock_gating_hold | 0.152 | 0 | does not fail |
| `fast_1p32V_m40C` | setup | clk_i | latch_setup | 8.282 | 0 | does not fail |
| `fast_1p32V_m40C` | setup | asynchronous | recovery | 19.545 | 0 | does not fail |
| `fast_1p32V_m40C` | setup | gated clock | clock_gating_setup | 9.863 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | clk_i | hold | 0.123 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | asynchronous | removal | 0.355 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | gated clock | clock_gating_hold | 0.102 | 0 | does not fail |

## Misses and their attribution

Nothing misses.

## The latch

The netlist holds one latch (`sg13g2_dllrq_1`, the core's clock gate) with `RESET_B` open, so that pin has no recovery or removal check. The paths into and out of the latch are constrained:

| Corner | Path | Check | Slack (ns) |
|---|---|---|---|
| `slow_1p08V_125C` | into `u_core/core_clock_gate_i/_3_` | latch_setup | 5.851 |
| `slow_1p08V_125C` | into `u_core/core_clock_gate_i/_3_` | hold | 0.612 |
| `slow_1p08V_125C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_setup | 9.677 |
| `slow_1p08V_125C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_hold | 0.239 |
| `typ_1p20V_25C` | into `u_core/core_clock_gate_i/_3_` | latch_setup | 7.379 |
| `typ_1p20V_25C` | into `u_core/core_clock_gate_i/_3_` | hold | 0.384 |
| `typ_1p20V_25C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_setup | 9.794 |
| `typ_1p20V_25C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_hold | 0.152 |
| `fast_1p32V_m40C` | into `u_core/core_clock_gate_i/_3_` | latch_setup | 8.282 |
| `fast_1p32V_m40C` | into `u_core/core_clock_gate_i/_3_` | hold | 0.256 |
| `fast_1p32V_m40C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_setup | 9.863 |
| `fast_1p32V_m40C` | out of `u_core/core_clock_gate_i/_3_` | clock_gating_hold | 0.102 |

## What this does not show

- Wire delay, clock-tree skew and latency, and the memory's own arcs. All are left out.
- The clock gate's output drives its registers with no clock tree. The ideal clock hides that load. The
  response's `clock_skew_ns` comes from a skew report that propagates through it, and is not a result.
- A group that does not fail here can fail once placed and routed.

## Regenerate

`make -C flow/timing record` from a clean `flow/area` and `flow/timing` (see `flow/timing/README.md`).

## Tools and inputs

- klt: `klt 0.10.16.dev180+g0710e2eb06af`
- yosys: `Yosys 0.67+post (git sha1 b8e7da6f40ae8f552c116bf6c359b07c6533e159, Release, GNU /usr/bin/c++ 13.3.0)`
- sv2v: `sv2v v0.0.13`
- openroad: `26Q3-1510-g6cb3f2b704`
- PDK: IHP-Open-PDK `v0.3.0`, commit `5cccb161f7492697cfa52eb14dc03beb00bdca9e`
- Liberty `slow_1p08V_125C` sha256: `1ac6a0301184b3a8aa1a4a01910967f624c8e869517777f529985f11f04588c3`
- Liberty `typ_1p20V_25C` sha256: `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`
- Liberty `fast_1p32V_m40C` sha256: `f191a3132d0f2f59ca2721884cdb1d8360c8fbf3e0012056af62583dd69ae701`

The full figures are in `timing.json`, the request and trimmed response under `sta/`.
