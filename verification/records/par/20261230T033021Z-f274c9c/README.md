# Standalone `cve2_top` trial: full curated DRC, and checks and controls under one `klt` build

A **standalone core trial**. It is not SoC physical implementation or signoff; those are #6 and #7.
Flow and assumptions: [`flow/cve2-par/`](../../../../flow/cve2-par/README.md).

## Why this record exists

The [first record](../20261230T003100Z-81ff971/README.md) ran 51 of 68 curated DRC rules, and its DRC and ERC
fault controls used other `klt` builds than the checks they controlled. This record supersedes its
**physical checks** and the matching Limits. The layout was regenerated from the same inputs and is the same:
the routed GDS, netlist and DEF hash identically to the first record's. Area and timing are therefore
unchanged, and this run's STA reports the same values.

## Result

| Check | Baseline routed layout | Fault control | Control result |
|---|---|---|---|
| DRC, curated `sg13g2` deck | **0 violations**; 68 of 68 rules completed (60 on geometry, 8 found none, below) | 0.05 µm Metal2 bar, `--rules metal2.width.1` | one `metal2.width.1` |
| LVS, signal | `match`, 0 errors (644 warnings) | two gates' `A` nets swapped in the reference | `mismatch`, 2 `topology` errors |
| LVS, power connectivity | `match` | one `VDD` pin moved to a signal net in the layout netlist | `mismatch` |
| ERC, all strap layers | 1 island for `VDD`, 1 for `VSS`, 0 findings | floating labelled `VDD` square on Metal1 | `erc.unconnected_net` |
| ERC, `missing_tie` | 0, with both tie checks active (`nwell_vdd`, `psub_vss`) | none | see below |

- The LVS signal control exercises the signal comparison and the power control exercises the power-connectivity
  verdict. The DRC control exercises `metal2.width.1` only. It does not show that any other rule fires.
- The ERC control exercises supply connectivity only. It ran without the `ties` section. Tie coverage rests on
  the baseline response ([`erc.json`](erc.json), `erc_coverage`), and `missing_tie` has no control of its own.
- The ERC `status` is `not_checked`, with `erc_status: clean`, because `erc.supply_short` was inapplicable
  (the request names no `--deck`). Antenna was not graded.

## DRC coverage

The inventory is [`drc-rules.json`](drc-rules.json) (`klt drc --deck sg13g2 --list-rules`, 68 rules), and
[`drc.json`](drc.json) is one un-selected run over the whole deck (1408 s). The union of its `coverage.checked`
(60) and `coverage.rules_skipped` (8) equals the inventory; the 17 rules the first record omitted are among the
completed ones. There are no findings for any rule.

The 8 rules with `no_applicable_geometry`:

| Rules | What they did not examine |
|---|---|
| `metal5.enclosing.mim.1`, `mim.enclosing.topvia1.1` | MIM capacitors; the core has none |
| `nwell.enclosing.nactiv.1`, `.hv.1`, `.dig.1`; `nwell.space.nactiv.1`, `.hv.1`, `.dig.1` | **n-well tie enclosure and N+ spacing** |

The second group is a gap in the deck, not an absence of ties: it derives N+ Activ from drawn `nSD` (7/0), which
this layout does not draw ([klayout-tools#12205](https://github.com/2AMLogic/klayout-tools/issues/12205)). ERC
finds the n-well ties, but that is a connectivity check and says nothing about their enclosure.

`klt` also lists 7 constraints of the rules it models that it cannot check (`coverage.unchecked_rules`: `Cnt.g1`,
`Cnt.g2`, `NW.b1`, `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`) and many DRM rules the curated deck does not model
(`coverage.unmodeled_rules`, including density fill, antenna, latch-up and seal ring). `drc.json` carries an
implant warning about Activ in NWell without drawn pSD or nSD. **This is not signoff DRC**: the PDK's full deck
was not run.

## Timing and area (unchanged)

| Corner | Setup slack (ns) | Setup violations | Hold slack (ns) | Hold violations |
|---|---|---|---|---|
| `typ_1p20V_25C` | 4.451 | 0 | 0.207 | 0 |
| `slow_1p08V_125C` | −2.781 | 975 | 0.361 | 0 |
| `fast_1p32V_m40C` | 5.520 | 0 | 0.143 | 0 |

**20 ns is still not met at the slow corner.** Die 811.86 µm square, placed utilization 54.51 %. The caveats on
these figures in the first record (wire model used by repair, one extraction corner, 3 router antenna
violations) still apply.

## Provenance

[`provenance.json`](provenance.json) has the tool builds, input hashes and, under `checks`, each check's command,
input file hashes, deck identity and LVS request. The ERC requests are
[`erc-supply.json`](../../../../flow/cve2-par/requests/erc-supply.json); the control's copy drops `ties`.
[`faults.json`](faults.json) says what each fault changed.

| | |
|---|---|
| `klt` (all artifacts) | `0.10.16.dev580+g6ee8a0b20c5a`, KLayout 0.30.14 |
| DRC deck | `sha256:d90f217c3d428d3fa561e77ed43c34ed5671f5b085ee0f97c0896bdf2b4ccc40` (same for check and control) |
| Core | `openhwgroup/cve2` `d7f21568028a1114be663599bd42145dccf28928` |
| PDK | IHP-Open-PDK `v0.3.0` (`5cccb161`) |

`prepare` and `par` ran from commit `007f423`'s stage code, and the P&R used `--threads 2`.

## Replay

From the repository root, at commit `f274c9c`:

```sh
uv venv flow/build/klt-venv
VIRTUAL_ENV=flow/build/klt-venv uv pip install \
  "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@6ee8a0b20c5a8ee70dacbf63fc5c456dd531663b"
export PATH="$PWD/flow/build/klt-venv/bin:$PATH"
cd flow/cve2-par
python3 cve2par.py all       # prepare, par, sta, checks
python3 cve2par.py record
```

This run used the host's installed copy of that build, not a venv made by these commands.
