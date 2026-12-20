# spec

The SoC specification and its decision records. **Proposed, not ratified.**
Each record becomes ratified when the PR carrying it merges with its status
set to ratified, after the reviews `CLAUDE.md` requires.

- [`soc.md`](soc.md) — the SoC specification (`Status: proposed`), resolving
  issue #2: a row for every `README.md` target row, the exact 32-bit memory
  map, the peripheral register maps, the reset and boot sequence, the SRAM
  macro interface, the STA corners, and the open items for ratification.
  Part A is inherited from `sky130-riscv-soc`; Part B is re-derived for
  IHP SG13G2.
- [`decision-records/`](decision-records/) — one record per decision, numbered
  and append-only; the directory is the list.
  - [`0001-sg13g2-sram-and-pdk-porting.md`](decision-records/0001-sg13g2-sram-and-pdk-porting.md)
    — adopting the `sg13g2-sram` 256 × 32 hard macro, eight banks at 4 KB +
    4 KB, the single-port instruction SRAM and the origin pin, the local SRAM
    seam, the rule for macro views that do not exist yet, power delivery over
    hard macros, and the recorded conflict between the SRAM row and the area
    row.

Pins to sibling repositories are named in [`../REUSE.md`](../REUSE.md) and
written into [`../reuse.lock.json`](../reuse.lock.json) as each pinned
artifact lands.
