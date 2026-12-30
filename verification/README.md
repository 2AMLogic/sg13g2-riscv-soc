# verification

cocotb testbenches. Recorded results are append-only evidence.

## SoC simulation

```sh
python3 -m venv .venv && .venv/bin/pip install cocotb==2.0.1
scripts/sim.sh
```

It checks the tools against [`scripts/setup-env.sh`](../scripts/setup-env.sh) (Icarus, sv2v, cocotb;
Verilator must be present), fetches and hash-checks CVE2 (network access needed), converts it, and runs
the boot, banner, echo, GPIO, timer, crossbar, reset-synchronizer and peripheral benches, then a negative
control with one expected banner byte perturbed. CI runs the same script
([`sim.yml`](../.github/workflows/sim.yml)).

**The SRAM is behavioural** ([`models/soc_sram_i_behavioural.sv`](models/soc_sram_i_behavioural.sv)).
No `sg13g2-sram` macro is used, so these results say nothing about the macro, its write mask, bank
decode or timing. `soc_top` and `soc_fabric` are built with `ISRAM_1RW=1` and `ISRAM_AW=DSRAM_AW=10`.
GPIO is the origin's 8 bits and there is no SPI master.

The benches, [`Makefile`](Makefile) and [`cocotb.mk`](cocotb.mk) are stamped from `sky130-riscv-soc`
([`REUSE.md`](../REUSE.md)) and are not edited here; their comments describe the origin.
[`GNUmakefile`](GNUmakefile) is this repo's layer over them. With CVE2 converted and cocotb on `PATH`,
`make -C verification soc-echo` (or any other target) runs one bench; remove `sim_build/` after changing
parameters. `soc-negative` here replaces the stamped recipe (make warns about the override) and passes
only on the transcript mismatch. The `soc-gate` target belongs to the sky130 netlist and does not work here.

## Other harnesses and records

- [`footprint/`](footprint/): firmware footprint harness. Measures a firmware image against each
  on-die SRAM of the proposed memory map; its records are under `records/footprint/`.
- [`records/area/`](records/area/): area-budget records, made by [`flow/area/`](../flow/area/). Estimates
  of the core area at eight SRAM banks and of the capacity that fits under `1.20 mm²`.
  The [whole-site floorplan estimates](records/area/20261221T223810Z-9e438af/README.md) supersede both earlier records.
  The [whole-site record](records/area/20261222T045934Z-d245042/README.md) corrects the routing-layer widths and reproduces those estimates.
  The [current record](records/area/20261229T030941Z-74fcbb7/README.md) reproduces them with klt `0.10.15.dev766+gf8010b904faa`
  and dispositions the eight open inputs that build reports in the mapped netlist, each by name with its evidence.
  At nominal utilisation, eight banks need 3.196 mm² and one bank needs 1.218 mm².
- [`records/par/`](records/par/): standalone CVE2 core place-and-route trial, made by
  [`flow/cve2-par/`](../flow/cve2-par/). Not SoC signoff. The
  [current record](records/par/20261230T033021Z-f274c9c/README.md) misses 20 ns at the slow corner only and has no curated-deck
  DRC violations; it supersedes the physical checks of the [first record](records/par/20261230T003100Z-81ff971/README.md).
- [`records/timing/`](records/timing/): pre-route timing estimate records, made by [`flow/timing/`](../flow/timing/).
  Not signoff evidence. The [current record](records/timing/20261229T014702Z-37fd060/README.md) times the area netlist
  at 20 ns at three corners: the unbuffered reset net misses recovery at all three; no other path group fails.
