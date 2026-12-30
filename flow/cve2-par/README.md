# Standalone `cve2_top` place-and-route trial

Places and routes the pinned CVE2 core alone, at 20 ns, to measure its routed footprint and timing (#48).
It is a **standalone core trial**. SoC physical implementation and signoff are #6 and #7.

Records are under [`verification/records/par/`](../../verification/records/par/) and are append-only.

## Reproduce

Needs `klt`, `openroad`, `yosys`, `sv2v` and IHP-Open-PDK `v0.3.0` in `$PDK_ROOT` (default `~/share/pdk`).
The versions a record used are in its `provenance.json`. Network access is needed to fetch CVE2.

```sh
cd flow/cve2-par
python3 -m unittest -q          # netlist-reading tests; needs no tools
python3 cve2par.py prepare      # fetch and hash-check CVE2, sv2v, klt synthesize
python3 cve2par.py par          # klt place-and-route to detailed route (the long step)
python3 cve2par.py sta          # OpenRCX extraction, klt sta at three corners, clock trace
python3 cve2par.py checks       # klt extract/lvs/drc/erc and their fault controls
python3 cve2par.py record       # append a record from flow/build/cve2-par/
```

`record` takes tool builds from the artifacts and refuses a run that mixes two builds of one tool. It also refuses
a check whose reported input hash is not the file on disk, and writes each check's command and input hashes to
`provenance.json`. If the host's `klt` may be upgraded during a run, put one build first in `PATH` for all stages.

Work files go to `flow/build/cve2-par/` (git-ignored). `prepare` deletes that directory first.
The P&R runs on this host (`--backend local`); `--threads` defaults to 2.

## Inputs

| | |
|---|---|
| Core | `openhwgroup/cve2` at the revision in [`reuse.lock.json`](../../reuse.lock.json) |
| Parameters | those of `u_core` in [`rtl/common/soc_top.sv`](../../rtl/common/soc_top.sv) |
| Synthesis | the area study's sv2v command and latch map ([`flow/area`](../area/README.md)) |
| P&R | [`requests/place-and-route.json`](requests/place-and-route.json) |
| STA | [`requests/sta.json`](requests/sta.json) |
| ERC | [`requests/erc-supply.json`](requests/erc-supply.json), a copy of the power-smoke supply spec |

## Choices and assumptions

- **Clock gate.** `cve2_clock_gate` maps to `sg13g2_dllrq_1` and an AND gate, as in the area study.
  `klt synthesize` ties the latch's `RESET_B` high with `sg13g2_tiehi`. `prepare` stops if the mapped netlist
  has an open or undriven input, and the clock trace checks the tie again on the routed netlist.
- **I/O timing.** Every input except `clk_i` arrives 4 ns after the clock edge and every output must be ready
  4 ns before the next one (20 % of the period each). Inputs are driven by `sg13g2_buf_1`; outputs carry 0.02 pF.
  These are trial assumptions, not an interface contract. There are no false paths, multicycle paths or
  clock uncertainty.
- **Parasitics.** `klt sta` reads a SPEF that OpenRCX extracts from the routed database with the PDK's
  `IHP_rcx_patterns.rules`. That is one nominal interconnect corner, used with all three Liberty corners.
  `klt` has no OpenRCX route ([klayout-tools#12076](https://github.com/2AMLogic/klayout-tools/issues/12076)),
  so `cve2par.py` calls OpenROAD for this one step.
- **Implementation corner.** Placement and repair run at `slow_1p08V_125C`.
- **In-flow timing is optimistic.** `klt place-and-route` estimates wires from the tech LEF's Metal2 values
  without vias. The PDK's LibreLane `LAYERS_RC` fit and the OpenRCX extraction are several times more resistive
  ([klayout-tools#12167](https://github.com/2AMLogic/klayout-tools/issues/12167)). Read timing from `sta`, not from
  the P&R response. A next trial can pass `request.library.wire_rc` so that repair sees realistic wires.
- **No `post_route_spef`.** `klt`'s own extraction pass did not finish within 27 minutes on a loaded host
  ([klayout-tools#12168](https://github.com/2AMLogic/klayout-tools/issues/12168)), and `klt sta` here does not use it.
- **DRC deck.** `klt drc --deck sg13g2` is `klt`'s curated deck, not the PDK's full signoff deck. `checks` runs
  the whole deck in one process, beside the other checks; it takes many minutes. `drc.log` in the run directory
  keeps its stderr. `checks` and `record` both stop unless the completed rule IDs equal `klt drc --list-rules`.
- **`openroad` wrapper.** On a container-wrapped `openroad` only `$PDK_ROOT` and the working directory are
  visible, so the netlist is copied into the run directory and `PDK_ROOT` is always exported.

## Fault controls

Each is run by `checks` on a corrupted copy and must be caught.

| Check | Fault | Expected diagnostic |
|---|---|---|
| LVS, signal | the `A` nets of two gates swapped in the reference netlist | `status: "mismatch"` |
| LVS, power | one gate's `VDD` pin moved onto a signal net in the layout netlist | `power_connectivity.status: "mismatch"` |
| DRC | a 0.05 µm wide Metal2 bar in the die margin, run with `--rules metal2.width.1` | a `metal2.width.1` violation |
| ERC, supply | a floating Metal1 square labelled `VDD` in the die margin, run without the `ties` section | `erc.unconnected_net` on `VDD` |

The `missing_tie` check has no fault control of its own.
