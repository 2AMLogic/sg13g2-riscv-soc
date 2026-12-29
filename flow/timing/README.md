# Pre-route timing estimate

Times the area study's SoC netlist, with its reset net buffered, at 20 ns at `slow_1p08V_125C`, `typ_1p20V_25C` and
`fast_1p32V_m40C`, to show early whether the logic is near 50 MHz on SG13G2. It is **not signoff
evidence**: nothing is placed or routed. Routed three-corner timing is #6.

Records are under [`verification/records/timing/`](../../verification/records/timing/) and are
append-only.

```
make -C flow/timing test     # unit tests; needs no tools
make -C flow/timing measure  # measure into flow/build/timing/report/
make -C flow/timing record   # append a new record (needs a clean flow/area and flow/timing)
make -C flow/timing check    # each record's README matches its timing.json; needs no tools
# a record that replaces an earlier one says so, and why, only when told:
make -C flow/timing record SUPERSEDES=<record-id> REASON='<why>'
```

`measure` and `record` need `klt`, `openroad`, `yosys`, `sv2v` and IHP-Open-PDK `v0.3.0`
(`PDK_ROOT`, or wherever `klt pdk find` looks), and take about ten minutes.

## What it does

1. Runs `harness measure` of [`flow/area`](../area/README.md) and takes the `soc_boot` netlist (the
   origin's boot image). It does not start a second synthesis flow. A failed area check stops the run;
   the open inputs of the mapped netlist are accepted by name there, each with its evidence.
2. `reset_buffer.py`: flattens that netlist with Yosys, removes the `#(...)` override from the two
   `soc_sram_i` instances (OpenSTA cannot read it), and runs OpenROAD `repair_design -pre_placement` on the
   reset synchronizer's output net only, then puts the `soc_top` port list back in its original order (OpenROAD
   reorders it). `rtl/` is not touched. `klt synthesize`'s `preplacement_repair` is not
   used: it fails on those overrides
   ([klayout-tools#11877](https://github.com/2AMLogic/klayout-tools/issues/11877)).
3. Checks the result: `klt equiv`, whose verdict the record quotes, and a structural comparison that the
   buffered netlist is the unbuffered one plus buffers, with the same ordered top ports and bit indices.
   The whole-design check must return a verdict. After an inconclusive verdict, the SRAM `opaque_cut`
   refusal ([klayout-tools#12039](https://github.com/2AMLogic/klayout-tools/issues/12039)) still allows
   the structural check. A tool failure, a counterexample, any structural difference or a repair that
   adds no buffer stops the run.
4. Measures the reset network's fan-out, slew, load and violations at each corner with OpenROAD.
5. Runs one `klt sta` request over the three corners: ideal clock on `clk_i`, no wire-load model, no
   I/O delays, `soc_sram_i` an untimed black box.
6. Counts the black box's pins, reduces the response and writes the record. It stops if a corner is
   unconstrained, a violator list is truncated or a failing group has no stage table.

The netlists and scripts of a run are under `flow/build/timing/buffer/`; a record keeps hashes and figures.
The attribution rule is stated in each record.
