# verification

cocotb testbenches. Recorded results are append-only evidence.

- [`footprint/`](footprint/): firmware footprint harness. Measures a firmware image against each
  on-die SRAM of the proposed memory map; its records are under `records/footprint/`.
- [`records/area/`](records/area/): area-budget records, made by [`flow/area/`](../flow/area/). Estimates
  of the core area at eight SRAM banks and of the capacity that fits under `1.20 mm²`.
  The [whole-site floorplan estimates](records/area/20261221T223810Z-9e438af/README.md) supersede both earlier records.
  The [current record](records/area/20261222T045934Z-d245042/README.md) corrects the routing-layer widths and reproduces those estimates.
  At nominal utilisation, eight banks need 3.196 mm² and one bank needs 1.218 mm².
