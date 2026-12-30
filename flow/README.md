# flow

Synthesis and place-and-route recipes (Yosys, OpenROAD), driven through klt.

[`area/`](area/) is the area-budget study: logic area from a `klt synthesize` of the origin RTL on `sg13g2_stdcell`, and a dimensioned floorplan per bank count. Its records are under `verification/records/area/`.

[`power-smoke/`](power-smoke/) is a flow test of the power grid around one SRAM
macro. It makes no area, timing or signoff claim.

[`cve2-par/`](cve2-par/) places and routes the pinned CVE2 core alone, for its routed footprint and its timing
at 20 ns. A standalone core trial, not SoC signoff. Its records are under `verification/records/par/`.

## Structural power delivery (T1 item 11)

**Every `klt place-and-route` request in this directory carries a `power`
block, and every digital claim built on one is gated on three reads, not
one.** Without `request.power`, `klt place-and-route` still reaches
`target_stage: "route"` and reports `status: "ok"` having run no `tapcell`,
no `global_connect`, no `pdngen` and no filler placement — the routed DEF
has no `SPECIALNETS` section at all, and gate-level LVS still reports
`match`, because a signal-only compare has nothing to say about power. That
is the exact shape `sky130-fpga#41` and `sky130-usb2-phy#59` shipped with.

**`power.row_rail.emitted: true` in a response is not evidence of a PDN
either.** It is a `sky130_fd_sc_hd`-only routing-obstruction fallback
(klayout-tools issue #1442): a real, drawn row-rail shape that keeps the
router from treating a standard cell's own `VPWR`/`VGND` rail as open space
even when `request.power` was omitted entirely. It draws no strap grid, runs
no `tapcell`, and inserts no filler — `emitted: true` only means the
fallback fired, never that a PDN exists.

The three gates, and where each is read:

1. **`power.pdn: true`** in the P&R response. No tapcell master is required:
   `sg13g2_stdcell` has no tap or endcap masters, so `tapcell_master: null` and
   `endcap_master: null` are the expected values.
2. **`power_connectivity.status: "match"`** in a `klt lvs` response — which
   requires `reference.form: "gate-level-verilog"`, the only reference form
   for which `klt lvs` runs the power/ground half of the compare at all.
   Gate on **both** `status` and `power_connectivity.status`; the exit code
   reflects the signal verdict only.
3. **A `klt erc` supply read** declaring `power_net`/`ground_net` as
   `"kind": "supply"` over every strap layer, reporting one electrical
   island per supply and zero `missing_tie`.

### The `power` block on this PDK: what is verified

From [`power-smoke/`](power-smoke/), with OpenROAD 26Q3-1510-g6cb3f2b704,
IHP-Open-PDK v0.3.0 and klt 0.10.14:

- **Tap and endcap:** `sg13g2_stdcell` ships no tap or endcap masters. Leave
  `tapcell` out; fillers are `sg13g2_fill_1` and `sg13g2_fill_2`.
- **Standard cells:** `{"power_net": "VDD", "ground_net": "VSS", "preset":
  "sg13g2"}` routes with `power.pdn: true`. It draws Metal1 row rails and
  TopMetal1/TopMetal2 straps.
- **The preset alone does not reach the SRAM macro's supply pins**, and with a
  macro halo it fails with `PDN-0006`. A run can report `power.pdn: true` with
  the macro unconnected, so gate 1 says nothing about a macro. Gate 3 does:
  check the macro's pins with its GDS merged into the layout.
- **External pin contact works with a stub:** one `R90` macro with
  `pg_pin_stubs` and a PDN-drawn Metal2 stripe pair reaches `VDD` and `VSS`,
  with no curated-deck DRC finding at the connection sites. The setup and its
  limits are in [`power-smoke/README.md`](power-smoke/README.md#setup-for-6).
- **klt's own macro contact check is `unmeasured` for this macro**
  ([klayout-tools#11837](https://github.com/2AMLogic/klayout-tools/issues/11837)).

The macro is still **not powered**: its pins connect to nothing inside it
([sg13g2-sram#108](https://github.com/2AMLogic/sg13g2-sram/issues/108)). No
`request-par.json` is scaffolded for the SoC here.
