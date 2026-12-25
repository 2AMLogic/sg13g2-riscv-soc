# power-smoke: can the power grid reach one SRAM macro?

**A flow test, not design.** One pinned `sram_256x32` macro and a few registers
(`rtl/power_smoke.v`) on IHP SG13G2 `sg13g2_stdcell`. No area, timing or
signoff figure comes out of it, and nothing under `reports/` depends on it.

## Result

**No grid tried here connects to the macro's `VDD`/`VSS` LEF pins, so the macro
is not powered.** The missing capability is a same-layer (Metal2) stub or
abutment from the grid into a boundary supply pin:
[klayout-tools#11122](https://github.com/2AMLogic/klayout-tools/issues/11122).
The LEF obstructs Metal1, Metal3 and Metal4 over the pins, so no via stack can
land on them. The only way in is sideways on Metal2.

The pins are also not connected to anything inside the macro
([sg13g2-sram#108](https://github.com/2AMLogic/sg13g2-sram/issues/108)), so
reaching them would still not power it.

| Request (`requests/`) | Grid | Place-and-route | (a) LEF pin | (b) Metal5 trunk |
|---|---|---|---|---|
| `preset-halo` | `sg13g2` preset, macro halo | rejected by klt ([#11123](https://github.com/2AMLogic/klayout-tools/issues/11123)) | - | - |
| `preset-r0` | preset, no halo, `R0` | routed | no | no |
| `preset-r90` | preset, no halo, `R90` | routed | no | no |
| `m5-halo-r0` | **hand-written** straps with Metal5, halo | `PDN-0006` | - | - |
| `m2-halo0-r90` | **hand-written** Metal2 stripe, zero halo | `PDN-0006` | - | - |
| `m2-abut-r90` | **hand-written**, Metal2 stripe listed first | routed; stripe ends 4.80 um (`VDD`) / 1.02 um (`VSS`) short | no | no |
| `m2-pinlayer-r90` | **hand-written**, Metal2 stripe listed last | routed; stripe ends 0.45 um short | no | no |
| `nopower-r90` | no `power` block (negative control) | routed | no | no |
| `control-bridged` | `m2-pinlayer-r90` with the 0.45 um drawn in by hand (positive control) | not a flow result | **yes** | no |

(a) and (b) are reported per supply in `results/summary.json`
(`grid_reaches`); `VDD` and `VSS` agree in every row. The positive control shows
that check (a) can pass, so its failures are not an artefact of the check. The
negative control and both preset runs, which have no macro connection, fail it.

The preset usage is that of `2AMLogic/sg13g2-noc`
`layout/smoke/requests/place-and-route.json` at `4420359`.

## Current path from the grid to the pin

There is none in any flow result. In the closest case (`m2-pinlayer-r90`, per
supply, below the macro):

- TopMetal2 strap, 2.2 um wide;
- two via stacks onto the stripe, each TopVia2 1 cut, TopVia1 2 cuts, Via4,
  Via3 and Via2 5 cuts each;
- Metal2 stripe, 0.5 um wide;
- **a 0.45 um gap**;
- the 0.5 x 0.5 um Metal2 pin.

`results/summary.json` (`closest_grid_to_pin`) holds the DEF counts. Even with
the gap closed, the whole macro supply would pass through 0.5 um of Metal2. No
current or IR figure is established here. If that proves too small, it belongs
on `sg13g2-sram`.

## How the ERC reads (a) and (b)

Every routed layout includes the macro GDS and gets two `klt erc` reads:

- `results/<name>/erc.json`: the layout as built, supply spec `erc/supply.json`
  (hand-written; layer map and ties from the macro's `macro.supply.json`,
  extended to TopMetal2). Each supply's island count is here.
- `results/<name>/erc-probe.json`: the macro's own `VDD`/`VSS` texts are removed
  (no conductor changes), so only the grid's and rails' labels remain.
  `erc.unreachable_conductor` on `metal2` means the grid does not reach the pin;
  on `metal5`, that it does not reach the trunk. The probe spec declares no
  ties, because removing the labels would make every tie inside the macro fail.

A clean tie read in `erc.json` is matched by label. It is not evidence that the
macro's wells are powered.

## Other findings

- **Macro GDS and LEF frames differ.** The GDS origin is offset from the LEF's
  by (230.9, 154.81) um. `run.py` translates the GDS into the LEF frame before
  the merge and hashes both files
  ([sg13g2-sram#391](https://github.com/2AMLogic/sg13g2-sram/issues/391)).
- **The klt pin is 0.10.9 (`af426809`).** The fleet klt at the time, `9ff9a576`,
  aborts floorplan with `ORD-2008` on `preset-r0`
  (`results/preset-r0/place-and-route.klt-9ff9a576.json`,
  [#11124](https://github.com/2AMLogic/klayout-tools/issues/11124)).
- `klt place-and-route --format json` can print a warning ahead of the JSON
  ([#11125](https://github.com/2AMLogic/klayout-tools/issues/11125)).
- `R90` is used to turn the supply pins to an edge a vertical Metal2 stripe
  meets. It is not a floorplan recommendation.

## Run it

```
python3 flow/power-smoke/run.py
```

Needs `openroad` and `yosys` at the versions in `pins.json`, `uv` (klt is fetched
at the pinned commit, nothing is installed), and IHP-Open-PDK v0.3.0 under
`$PDK_ROOT` (default `~/share/pdk`). The macro files come from a sibling
`sg13g2-sram` checkout, or else from the pinned commit on GitHub. Everything
runs locally, in about 25 minutes; most of it is the ERC reads. `run.py` exits
non-zero if a variant's outcome or a reach verdict differs from what it expects,
so a change upstream that connects the pin shows up as a failure to update.

Committed evidence: requests, responses, ERC reports, the synthesized netlist
and, in `results/summary.json`, tool versions and input hashes. DEF and GDS are
not committed. Absolute host paths are rewritten, engine logs are dropped, and
repeated `missing_tie` findings are cut to five with the total kept.
