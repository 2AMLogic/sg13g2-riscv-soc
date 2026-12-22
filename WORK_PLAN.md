# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot. Run `git log -1 -- WORK_PLAN.md` to find the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-22T00:28:49Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Draft SG13G2 RV32IMC SoC specification, memory map, and sg13g2-sram macro-integration porting plan
- **#10**: Decision: settle SRAM capacity vs core area (rows 4/6) for SG13G2 SoC spec (PR #9) *(held)*
- **#18**: Produce a dimensioned area budget for the SRAM capacity and core area ruling

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#2**: Draft SG13G2 RV32IMC SoC specification, memory map, and sg13g2-sram macro-integration porting plan
- **#18**: Produce a dimensioned area budget for the SRAM capacity and core area ruling

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#20**: feat: add rerunnable area-budget study for SRAM banks and core area

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#2**: Draft SG13G2 RV32IMC SoC specification, memory map, and sg13g2-sram macro-integration porting plan *(curated)*

## Proposed (Architect / Hermit)

- **#14**: Run RV32IMC architecture tests on the SG13G2 SoC simulation *(architect)* *(held)*
- **#15**: Replay the boot regression on the mapped SG13G2 netlist *(architect)* *(held)*
- **#21**: Share the strict-link overflow parser in the firmware footprint harness *(hermit)*
- **#23**: Remove hardcoded SRAM geometry from firmware footprint report labels *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 6 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 0 |
| Curated | 1 |
| Architect / Hermit proposals | 4 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
