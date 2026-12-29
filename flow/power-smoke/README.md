# power-smoke: can the power grid reach one SRAM macro?

**A flow test, not design.** One pinned `sram_256x32` macro and a few registers
(`rtl/power_smoke.v`) on IHP SG13G2 `sg13g2_stdcell`. No area, timing or
signoff figure comes out of it, and nothing under `reports/` depends on it.

## Result (klt 0.10.14, issue #38)

**With `macros[].pg_pin_stubs` and a PDN-drawn Metal2 stripe pair, the grid
reaches both of the macro's external Metal2 supply pins**, and the curated DRC
deck reports nothing at the two connection sites. **This does not power the
macro:** the pins are connected to nothing inside it
([sg13g2-sram#108](https://github.com/2AMLogic/sg13g2-sram/issues/108)).

Records are in `results/klt-0.10.14/`; its `summary.json` holds the tool
revisions, input, request, layout and DRC deck hashes, and the measurements.
No layout here has a hand-drawn stripe or bridge.

| Case | Request (`requests/`) | klt | Place-and-route | VDD reaches pin | VSS reaches pin | Metal2 gap to pin |
|---|---|---|---|---|---|---|
| `preset-r0-klt-0.10.9` (control) | `preset-r0` | 0.10.9 | routed | no | no | 23.28 um (`VDD`), 29.58 um (`VSS`) |
| `preset-r0` | `preset-r0` | 0.10.14 | routed | no | no | 23.28 um, 29.58 um |
| `preset-halo` | `preset-halo` | 0.10.14 | rejected: `floorplan`, `PDN-0006` | - | - | no layout to measure |
| `m2-pinlayer-r90` | `m2-pinlayer-r90` | 0.10.14 | routed | no | no | 0.45 um, 0.45 um |
| `m2-stub-r90` | `m2-stub-r90` | 0.10.14 | routed | **yes** | **yes** | 0 |

- "Reaches" is the label-stripped Metal2 `klt erc` probe (below). Every routed
  case uses its own klt version for ERC. No case reaches the Metal5 trunk.
- The control's merged layout has the same hash as the 0.10.9 record.
- `m2-stub-r90` differs from `m2-pinlayer-r90` only in `pg_pin_stubs`.
- `preset-halo` now passes klt's layer ordering
  ([#11123](https://github.com/2AMLogic/klayout-tools/issues/11123)). pdngen
  then rejects the via stack: `VDD on Metal2 is blocked by obstructions on
  Metal3, Metal4 for u_sram`.
- The preset has no Metal2 strap, so its gap is to the nearest Metal2 via pad.
  Its nearest wiring on any layer is a Metal1 shape, 0.355 um (`VDD`) and
  2.396 um (`VSS`) away in plan view. That is not a connection.

### `power.macro_pg_pins`

The stub case reports both stubs `drawn`, on Metal2, 0.5 um wide, from y =
159.05 to 160.0 um. Its contact check reports **`unmeasured`** ("the LEF reader
resolved no pin geometry for instance u_sram"), as do the other 0.10.14 routed
cases. The cause is the `FOREIGN` statement in the macro LEF
([klayout-tools#11837](https://github.com/2AMLogic/klayout-tools/issues/11837)).
The contact result above therefore rests on ERC and the DEF distance, not on
klt's own check.

### DRC at the connection sites

`klt drc --deck sg13g2` (klt 0.10.14, deck
`sha256:789879d45726d1c53e23e10c81beadab09be23121de330965428cb7df882d592`).
A finding is at a site if its bounding box touches the pin-plus-stub box grown
by 2 um:

| Site | Bounds (um: x1, y1, x2, y2) | Findings, `m2-stub-r90` |
|---|---|---|
| `VDD` | 640.185, 157.05, 644.685, 162.5 | none |
| `VSS` | 639.185, 157.05, 643.685, 162.5 | none |

The whole layout is **not** clean: 125 findings (`psd.space.1` 74,
`nwell.space.pactiv.1` 25, `metal1.space.1` 18, `metal5.space.1` 8), with the
same per-rule counts without stubs (`m2-pinlayer-r90`). They are not
investigated here. This is klt's curated deck, which lists unmodeled and
unchecked rules in `drc.json`; it is not a foundry signoff deck.

### Setup for #6

Use klt 0.10.14 (`06e558f0`) and [`requests/m2-stub-r90.json`](requests/m2-stub-r90.json):

- macro: `orientation: "R90"` (supply pins on the bottom edge),
  `"keepout": 4.0`, `"pg_pin_stubs": true`;
- `power.straps`, in this order: the `sg13g2` preset's Metal1, TopMetal1 and
  TopMetal2 entries written out, then
  `{"layer": "Metal2", "width_um": 0.5, "spacing_um": 0.5, "pitch_um": 2000, "offset_um": ...}`;
- `offset_um` = macro `x_um` + 601.435 - core area left edge, in um (636.635
  here). It centres the `VSS` stripe under the `VSS` pin, and `VDD` follows
  1.0 um to the right. Moving the macro means recomputing it.

Limits of this result:

- One macro, one placement, one orientation. The large pitch draws one stripe
  pair, so several macros need more than this, and `R0` was not tried with
  stubs.
- The whole macro supply passes through 0.5 um of Metal2. No current or IR
  figure is established.
- No `klt lvs` run.
- The macro stays unpowered until
  [sg13g2-sram#108](https://github.com/2AMLogic/sg13g2-sram/issues/108).

## Baseline (klt 0.10.9, issue #29)

The first trial, kept as recorded. Its statements about missing capability are
about klt 0.10.9.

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

## Path from the grid to the pin at 0.10.9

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
  klt tests a probe box against every island carrying the supply's name, so
  reach counts only if the probe resolves that supply to exactly one labelled
  island. This does not show which labelled shapes are on the island: a break
  that cuts the pin and every label off from an unlabelled part of the grid
  would not be seen.

A clean tie read in `erc.json` is matched by label. It is not evidence that the
macro's wells are powered.

## Other findings

- **Macro GDS and LEF frames differ.** The GDS origin is offset from the LEF's
  by (230.9, 154.81) um. `run.py` translates the GDS into the LEF frame before
  the merge and hashes both files
  ([sg13g2-sram#391](https://github.com/2AMLogic/sg13g2-sram/issues/391)).
- **The baseline klt pin is 0.10.9 (`af426809`).** The fleet klt at the time, `9ff9a576`,
  aborts floorplan with `ORD-2008` on `preset-r0`
  (`results/preset-r0/place-and-route.klt-9ff9a576.json`,
  [#11124](https://github.com/2AMLogic/klayout-tools/issues/11124)).
- `klt place-and-route --format json` can print a warning ahead of the JSON
  ([#11125](https://github.com/2AMLogic/klayout-tools/issues/11125)).
- `R90` is used to turn the supply pins to an edge a vertical Metal2 stripe
  meets. It is not a floorplan recommendation.

## Run it

```
python3 flow/power-smoke/compare.py   # klt 0.10.14 comparison, about 35 minutes
python3 flow/power-smoke/run.py       # 0.10.9 baseline, about 25 minutes
```

Each rewrites only its own records, and both clear `build/`, so do not run them
at the same time. `compare.py` needs the same tools as `run.py`. It exits
non-zero if a case's outcome or reach verdict differs from what it expects, if
either ERC read of a routed case reports `erc.supply_short`, if the probe of one
does not resolve each supply to exactly one labelled island, or if the DRC deck
reports anything at a connection site of `m2-stub-r90`. DRC findings elsewhere
do not affect it. `klt erc` lists `erc.supply_short` as `inapplicable`
(`substrate_isolation_undecidable`) for these layouts, so a pass excludes no
short through the substrate or wells. `test_compare.py` replays the committed
records to test these exit conditions.

Needs `openroad` and `yosys` at the versions in `pins.json`, `uv` (klt is fetched
at the pinned commit, nothing is installed), and IHP-Open-PDK v0.3.0 under
`$PDK_ROOT` (default `~/share/pdk`). The macro files come from a sibling
`sg13g2-sram` checkout, or else from the pinned commit on GitHub. Everything
runs locally; most of the time is the ERC reads. `run.py` exits
non-zero if a variant's outcome or a reach verdict differs from what it expects,
so a change upstream that connects the pin shows up as a failure to update.

Committed evidence: requests, responses, ERC reports, the synthesized netlist
and, in `results/summary.json`, tool versions and input hashes. DEF and GDS are
not committed. Absolute host paths are rewritten, engine logs are dropped, and
repeated `missing_tie` findings are cut to five with the total kept.
