# Work Log

Chronological record of completed work in this repository, maintained by the Guide role.

Entries are grouped by date, newest first. Each entry references the merged PR or closed issue.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

## Archives

## Entries

### 2026-12-31

- **PR #58**: Strip SRAM parameter overrides inside reset buffering
- **PR #57**: Construct area input provenance once per verified file
- **Issue #52** (closed): Remove the fixed SRAM override callback from reset buffering
- **Issue #50** (closed): Construct area input provenance once when staging each file

### 2026-12-30

- **PR #55**: Remove the test-only SRAM floorplan search wrapper
- **PR #54**: Full curated DRC and same-build checks for the standalone CVE2 trial
- **PR #51**: Standalone CVE2 place-and-route trial at 20 ns (DRC incomplete)
- **Issue #39** (closed): Remove the test-only largest_under wrapper from the SRAM floorplan harness
- **Issue #48** (closed): Place and route the CVE2 core alone to learn its real timing and area

### 2026-12-29

- **PR #47**: Buffer the reset fan-out and re-time the SoC logic before placement
- **PR #45**: fix: accept the area study's open inputs by name with evidence; record with klt 0.10.15
- **PR #42**: flow(power-smoke): rerun the SRAM power-grid trial with klt 0.10.14
- **PR #44**: Estimate pre-route logic timing at 20 ns across the three SG13G2 corners
- **Issue #46** (closed): Buffer the reset fan-out and re-time the SoC logic before placement
- **Issue #43** (closed): Area harness fails 'the structural report is clean' with newer klt on an unchanged netlist
- **Issue #38** (closed): Rerun the SRAM power-grid trial with klt 0.10.14 and its macro supply-pin connection
- **Issue #37** (closed): Estimate pre-route logic timing at 20 ns across the three SG13G2 corners
- **PR #40**: Import the SoC RTL, firmware and benches and boot them with behavioural SRAM
- **Issue #36** (closed): Import the SoC RTL, firmware and benches and boot them with behavioural SRAM (first split of #3)

### 2026-12-25

- **PR #9**: docs: propose SG13G2 SoC spec, SRAM porting record and reuse boundary
- **Issue #2** (closed): Draft SG13G2 RV32IMC SoC specification, memory map, and sg13g2-sram macro-integration porting plan
- **PR #32**: ci: run the area and footprint test suites and wire the npm check scripts
- **PR #31**: flow: prove whether a P&R power grid reaches one SRAM macro's supply pins
- **Issue #28** (closed): Run the area and firmware-footprint test suites in CI and wire the npm check scripts to them
- **Issue #29** (closed): Prove a place-and-route power grid that reaches one SRAM macro's supply pins on SG13G2

### 2026-12-22

- **PR #20**: feat: add rerunnable area-budget study for SRAM banks and core area
- **PR #25**: refactor: use one strict-link overflow parser in the footprint harness
- **PR #26**: fix: take footprint report SRAM labels and stack top from the record
- **Issue #10** (closed): Decision: settle SRAM capacity vs core area (rows 4/6) for SG13G2 SoC spec (PR #9)
- **Issue #18** (closed): Produce a dimensioned area budget for the SRAM capacity and core area ruling
- **Issue #21** (closed): Share the strict-link overflow parser in the firmware footprint harness
- **Issue #23** (closed): Remove hardcoded SRAM geometry from firmware footprint report labels

### 2026-12-21

- **PR #22**: fix: report static coverage and source references from the record
- **PR #17**: feat: add per-SRAM firmware footprint harness and first record
- **PR #13**: docs: write the roadmap
- **Issue #19** (closed): Keep firmware footprint record prose consistent with measured inputs and coverage
- **Issue #16** (closed): Measure firmware fit in the proposed 4 KiB instruction and data SRAMs

### 2026-12-20

- **PR #12**: chore: sync reuse-check.py to the standalone per-repo checker
- **Issue #8** (closed): Sync the SoC reuse checker to the standalone version
