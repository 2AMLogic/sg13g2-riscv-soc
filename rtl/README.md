# rtl

Verilog sources.

- [`common/`](common/): the SoC integration RTL, stamped from `sky130-riscv-soc`
  ([`REUSE.md`](../REUSE.md)). Never edited here.

The SRAM wrapper around `sg13g2-sram` macros is not written yet. Simulation uses the behavioural model in
[`../verification/models/`](../verification/models/). CVE2 is fetched, not committed.
