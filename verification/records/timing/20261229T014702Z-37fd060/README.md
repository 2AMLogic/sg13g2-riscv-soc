# Pre-route logic timing estimate at 20 ns: `20261229T014702Z-37fd060`

**This is a pre-route estimate and not signoff evidence.** Nothing is placed or routed, no net has wire
parasitics, the clock is ideal and the netlist is raw synthesis output without buffering or sizing.

## Netlist

All three corners time one file.

- Timed netlist sha256: `1579ad02076ad2f35b4a697f48550f7e36b3e24250ee78fe5137091e9746115b`
- Boot-ROM image: `boot` (`firmware/boot/boot_rom.hex`, sha256 `e775e123d30f51545700f445ac3b56b2f9540ccdaf5616410c029a87714961b2`)
- Synthesis netlist sha256 (`flow/area`, run `soc_boot`): `11790b3fe6849e1aab8a7d550918a3e526764853d2edddb662106adeaeff726c`
- Area record `20261222T045934Z-d245042` gives `11790b3fe6849e1aab8a7d550918a3e526764853d2edddb662106adeaeff726c` for that run: **the same**.
- The timed file is the synthesis netlist with the `#(...)` parameter override removed from the 2 `soc_sram_i` instances, which OpenSTA cannot read. No connection changes.
- The area harness exited 1 with this `klt`: the structural report is clean. The netlist reports 1 open input pin and 7 undriven nets, which newer `klt` calls critical.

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

## Results

| Corner | Worst setup slack (ns) | Setup violating endpoints | Worst hold slack (ns) | Hold violating endpoints |
|---|---|---|---|---|
| `slow_1p08V_125C` | -60.520 | 2778 | 0.239 | 0 |
| `typ_1p20V_25C` | -35.115 | 2778 | 0.152 | 0 |
| `fast_1p32V_m40C` | -16.314 | 2778 | 0.102 | 0 |

## Path groups

| Corner | Side | Group | Worst check | Slack (ns) | Violating endpoints | Result |
|---|---|---|---|---|---|---|
| `slow_1p08V_125C` | setup | clk_i | setup | 5.145 | 0 | does not fail |
| `slow_1p08V_125C` | setup | asynchronous | recovery | -60.520 | 2778 | **fails** |
| `slow_1p08V_125C` | setup | gated clock | clock_gating_setup | 9.677 | 0 | does not fail |
| `slow_1p08V_125C` | hold | clk_i | hold | 0.289 | 0 | does not fail |
| `slow_1p08V_125C` | hold | asynchronous | removal | 64.367 | 0 | does not fail |
| `slow_1p08V_125C` | hold | gated clock | clock_gating_hold | 0.239 | 0 | does not fail |
| `typ_1p20V_25C` | setup | clk_i | latch_setup | 7.379 | 0 | does not fail |
| `typ_1p20V_25C` | setup | asynchronous | recovery | -35.115 | 2778 | **fails** |
| `typ_1p20V_25C` | setup | gated clock | clock_gating_setup | 9.794 | 0 | does not fail |
| `typ_1p20V_25C` | hold | clk_i | hold | 0.184 | 0 | does not fail |
| `typ_1p20V_25C` | hold | asynchronous | removal | 40.815 | 0 | does not fail |
| `typ_1p20V_25C` | hold | gated clock | clock_gating_hold | 0.152 | 0 | does not fail |
| `fast_1p32V_m40C` | setup | clk_i | latch_setup | 8.282 | 0 | does not fail |
| `fast_1p32V_m40C` | setup | asynchronous | recovery | -16.314 | 2778 | **fails** |
| `fast_1p32V_m40C` | setup | gated clock | clock_gating_setup | 9.863 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | clk_i | hold | 0.123 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | asynchronous | removal | 26.242 | 0 | does not fail |
| `fast_1p32V_m40C` | hold | gated clock | clock_gating_hold | 0.102 | 0 | does not fail |

## Misses and their attribution

A stage is overloaded when its driver's fanout exceeds the Liberty's `default_max_fanout` (8). A miss is put to **load** if the path would meet with the whole delay of its overloaded stages removed. Logic depth counts the cells between the launching and capturing pins.

| Corner | Group, side | Top path | Logic depth | Largest fanout | Load on it (pF) | Its delay (ns) | Arrival (ns) | Endpoint requirement (ns) | Slack (ns) | Slack without overloaded delay (ns) | Attribution |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `slow_1p08V_125C` | asynchronous, setup | `u_rst_sync/_1_/Q` to `u_core/_6_/RESET_B` | 0 | 2778 | 14.758 | 64.063 | 64.063 | 16.457 | -60.520 | 3.543 | load |
| `typ_1p20V_25C` | asynchronous, setup | `u_rst_sync/_1_/Q` to `u_core/_6_/RESET_B` | 0 | 2778 | 16.682 | 46.321 | 46.321 | 8.795 | -35.115 | 11.205 | load |
| `fast_1p32V_m40C` | asynchronous, setup | `u_rst_sync/_1_/Q` to `u_core/_6_/RESET_B` | 0 | 2778 | 17.860 | 31.497 | 31.497 | 4.816 | -16.314 | 15.184 | load |

The Liberty tables do not reach loads and slews this large (`max_capacitance` violating nets: 1 at `slow_1p08V_125C`, 1 at `typ_1p20V_25C`, 2 at `fast_1p32V_m40C`), so the failing delays and endpoint requirements are extrapolations. Read them as "this net needs a buffer tree", not as nanoseconds.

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

- klt: `klt 0.10.15.dev766+gf8010b904faa`
- yosys: `Yosys 0.67+post (git sha1 b8e7da6f40ae8f552c116bf6c359b07c6533e159, Release, GNU /usr/bin/c++ 13.3.0)`
- sv2v: `sv2v v0.0.13`
- openroad: `26Q3-1510-g6cb3f2b704`
- PDK: IHP-Open-PDK `v0.3.0`, commit `5cccb161f7492697cfa52eb14dc03beb00bdca9e`
- Liberty `slow_1p08V_125C` sha256: `1ac6a0301184b3a8aa1a4a01910967f624c8e869517777f529985f11f04588c3`
- Liberty `typ_1p20V_25C` sha256: `7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396`
- Liberty `fast_1p32V_m40C` sha256: `f191a3132d0f2f59ca2721884cdb1d8360c8fbf3e0012056af62583dd69ae701`

The full figures are in `timing.json`, the request and trimmed response under `sta/`.
