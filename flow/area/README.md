# Area-budget study

Estimates the two figures the SRAM capacity ruling needs (#10): the minimum
core area at eight banks of the pinned `sg13g2-sram` macro, and the largest
capacity whose core stays under the `1.20 mm²` row of the target table. Both
are estimates from pinned inputs, logic synthesis and a floorplan model. Nothing
here is placed, routed or measured, and no row of the target table changes.

Records are under [`verification/records/area/`](../../verification/records/area/).
Measurements are append-only. When a later record corrects an estimate, its
`area.json` records the reason and links to the earlier records. The earlier
documents link to the correction through their history metadata. The harness
renders those links in each record's README.

## What is here

| Path | What it is |
|---|---|
| `pins.json` | every input with its repository, commit, path and sha256 |
| `blackbox/` | the SRAM wrapper's port list as a black box, and the sky130 macro's for the wrapper stand-in. Not the seam: `rtl/soc_sram_i.sv` is local RTL that #3 writes |
| `harness/` | the tools, Python standard library only; `structural.py` holds the findings the study accepts by name |
| `tests/` | their tests |

## Inputs

Every input is pinned in [`pins.json`](pins.json) and checked against its
sha256 before use. The pins are the ones PR #9 proposes at `39e93f8`, read on
2026-12-21 and `Status: proposed`:

- the origin RTL at `2AMLogic/sky130-riscv-soc` `e0a4e18`: the eight files
  PR #9 stamps, two boot-ROM images, the lock that reaches the core, the
  conversion script and the SoC synthesis request the study is modelled on;
- the CVE2 core at `openhwgroup/cve2` `d7f21568`, the 32 files of the origin's
  lock entry, each verified against the lock's own hashes;
- the macro LEF at `2AMLogic/sg13g2-sram` `ac26871`;
- IHP-Open-PDK release `v0.3.0`, commit `5cccb161`: the `sg13g2_stdcell`
  Liberty of the typical corner, the tech LEF and the cell LEF that carries
  the site.

A file arrives from a sibling checkout that has the pinned commit
(`<parent of this repo>/<repository>`), else from the pinned commit on
`raw.githubusercontent.com`. The three PDK files are read from the host's
install (`PDK_ROOT`) and must hash to the pinned bytes. Nothing is written
until every file has verified.

## What the tools do

1. **Logic area** (`harness/synth.py`, `harness/netlist.py`,
   `harness/liberty.py`). Converts the core with the origin's own sv2v
   command, then maps `soc_top` with `klt synthesize` onto `sg13g2_stdcell`
   at `typ_1p20V_25C`. The fabric is built as PR #9 stamps it:
   `ISRAM_1RW = 1`, `ISRAM_AW = DSRAM_AW = 10`. Both `soc_sram_i` wrappers
   are black boxes, so no memory array is inferred in an SRAM's place and no
   wrapper logic is counted. The gate-level netlist is read back and every
   block's cell area is rolled up from the Liberty; the roll-up must equal
   the area `klt` reports, instance for instance.
2. **Images** (`harness/synth.py`). A synthesized ROM is logic, so the SoC is
   mapped once per boot-ROM image: the origin's synthesis image, the origin's
   boot image, and a synthetic half-full image that shows how far the content
   moves the figure.
3. **Wrapper stand-in.** The origin's own wrapper in its macro build is
   mapped the same way, to size the glue a four-bank single-port wrapper
   needs. It is an indication, not the seam.
4. **Floorplan** (`harness/floorplan.py`). A bank array is a regular grid of
   macros, every one `R0` so that its control pins face west and its data pins
   face south, each with a halo on four sides and a routing channel beyond the
   halo on its two pin edges. For each arrangement the core is the smallest
   box on the site and row grid that holds the array, the logic at the stated
   utilisation and a power ring, inside a 2:1 aspect limit; the smallest wins.
   The geometry checks confirm that macro halos and channels are mutually
   clear, that everything lies inside the core, that the standard-cell
   region is clear of the array and has enough complete placement sites at
   the stated utilisation, and that the area budget adds up to the core.
   Sites share a grid anchored at the inner box’s southwest corner. A site
   spanning two free strips counts once if the strips cover it completely.
5. **Study** (`harness/measure.py`, `harness/report.py`). The nominal
   floorplans, then each parameter moved alone across its range, and the two
   figures with their one-at-a-time sensitivity range. Every floorplan used for
   a table or estimate must pass. The checks are also run on floorplans
   built to fail, and each must be rejected for its own reason.
6. **The structural report** (`harness/structural.py`). `klt synthesize`
   reports every instance input pin nothing connects and every net a cell or
   an `assign` reads and nothing drives, and sets `has_critical` for each, as
   for a latch, a loop or a multiply-driven net. Every run must have no
   loop, multiply-driven net or unexpected latch, no cell the scan could not
   check other than the declared black boxes, and no finding outside
   `structural.ACCEPTED`. A missing structural counter fails the run. When
   `has_critical` is set, the report must name the findings and use fields the
   harness recognizes. The table names each accepted finding by kind,
   module, net or pin and bits, with the reason it is benign, and a finding
   passes only while the netlist still shows the reason: the undriven bits
   must be read by nothing but `assign`s whose targets nothing read
   (`dead_reads`, bit by bit), and the open pin must be the reset of the
   latch cell the study's own `latch_map` names and cannot tie, in a module
   holding exactly one instance of that cell. A new or
   different finding fails the record. The latch's open `RESET_B` is accepted
   for the area figure only: nothing here simulates or places the netlist,
   and the mapping #5 does must tie it inactive or use a clock-gating cell.
   Both gaps are filed against `2AMLogic/klayout-tools`: #11883, a tie in
   `latch_map` for a pin the latch lacks, and #11884, a dead `assign` counted
   as a reader of an undriven net. When the first lands, tie `RESET_B` in the
   map and drop its acceptance.

## Running it

From the repository root. Measuring needs `klt`, `yosys`, `sv2v`, `curl` or
`git`, and an IHP-Open-PDK `v0.3.0` install of `ihp-sg13g2` (`PDK_ROOT`, or
wherever `klt pdk find` looks). `AREA_SIBLINGS_ROOT` names where sibling
checkouts live (default: this repository's parent).

```
make -C flow/area test      # the unit tests; needs no tools
make -C flow/area fetch     # fetch the pinned inputs and check their hashes
make -C flow/area measure   # measure into flow/build/area/report/
make -C flow/area record    # append a new record (needs a clean flow/area)
make -C flow/area verify    # measure again and compare with the latest record
make -C flow/area check     # re-run the floorplan checks on the latest record; needs no tools
```

`record` is the one command that regenerates the record from a clean
checkout: it fetches, checks and measures. A second `record` or `verify`
reproduces the same figures on the same tools. The structural report needs
`klt` `0.10.15.dev766+gf8010b904faa` or a later build, the first that names
the open inputs of the written netlist. Earlier builds lack the required
open-input and undriven-net counts. `measure` and `record` exit 1
when a check fails; `record` then writes nothing. `check` exits 1 when a
committed floorplan fails a check or an overlapping one is not rejected.

Synthesis runs one `klt synthesize` at a time, four in all, about two minutes
in total. Scratch goes under `flow/build/area/`, which is git-ignored.

## Limits of the method

- The logic figure is a lower bound. It leaves out the SG13G2 SRAM wrapper,
  16-bit GPIO, the SPI master, a boot loader and everything place-and-route
  adds.
- The floorplan is a model, not a placement. Halo, channel and ring widths
  are assumed; each is listed with its source, or with a range where none
  exists.
- The straps cost no area in the model because they run on `TopMetal1` and
  `TopMetal2`, which the macro's LEF leaves free.
- The study makes no timing claim.
