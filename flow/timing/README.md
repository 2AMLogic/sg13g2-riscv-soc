# Pre-route timing estimate

Times the area study's SoC netlist at 20 ns at `slow_1p08V_125C`, `typ_1p20V_25C` and
`fast_1p32V_m40C`, to show early whether the logic is near 50 MHz on SG13G2. It is **not signoff
evidence**: nothing is placed or routed. Routed three-corner timing is #6.

Records are under [`verification/records/timing/`](../../verification/records/timing/) and are
append-only.

```
make -C flow/timing test     # unit tests; needs no tools
make -C flow/timing measure  # measure into flow/build/timing/report/
make -C flow/timing record   # append a new record (needs a clean flow/area and flow/timing)
make -C flow/timing check    # each record's README matches its timing.json; needs no tools
```

`measure` and `record` need `klt`, `openroad`, `yosys`, `sv2v` and IHP-Open-PDK `v0.3.0`
(`PDK_ROOT`, or wherever `klt pdk find` looks), and take about ten minutes.

## What it does

1. Runs `harness measure` of [`flow/area`](../area/README.md) and takes the `soc_boot` netlist (the
   origin's boot image). It does not start a second synthesis flow. A failure of the area check "the
   structural report is clean" is tolerated and recorded; any other failed check stops the run.
2. Removes the `#(...)` override from the two `soc_sram_i` instances, which OpenSTA cannot read.
3. Runs one `klt sta` request over the three corners: ideal clock on `clk_i`, no wire-load model, no
   I/O delays, `soc_sram_i` an untimed black box.
4. Counts the black box's pins from the netlist, reduces the response and writes the record. It stops
   if a corner is unconstrained, a violator list is truncated or a failing group has no stage table.

The attribution rule is stated in each record.
