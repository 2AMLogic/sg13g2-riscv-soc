# verification

cocotb testbenches. Recorded results are append-only evidence.

- [`footprint/`](footprint/): firmware footprint harness. Measures a firmware image against each
  on-die SRAM of the proposed memory map; its records are under `records/footprint/`.
- [`records/area/`](records/area/): area-budget records, made by [`flow/area/`](../flow/area/). Estimates
  of the core area at eight SRAM banks and of the capacity that fits under `1.20 mm²`.
  The [corrected grid minimum and sensitivity estimates](records/area/20261221T221603Z-ed6673c/README.md) supersede the first record.
