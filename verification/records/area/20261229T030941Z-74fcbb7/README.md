# Area budget for the SRAM capacity and core area ruling

Record `20261229T030941Z-74fcbb7`. **Both figures below are estimates.** They come from the inputs named in this record, at the revisions named with them: a synthesis of the origin RTL and a floorplan model. Nothing here is placed, routed or measured, and none of it is a result against row 6 of the target table.

The pins were read from PR #9 at `39e93f8`, which is `Status: proposed` and not ratified. The ruling on the capacity against the area, and any change to a target row, stay with the operator.

## Record history

- Supersedes [20261222T045934Z-d245042](../20261222T045934Z-d245042/README.md). Re-measured with klt `0.10.15.dev766+gf8010b904faa`, which reports the open inputs of the mapped netlist that the earlier build did not. Every netlist hash, cell area and estimate reproduces; the eight findings are accepted by name in this record, each with the evidence the netlist shows for it, under the same latch map.

## The two estimates

Low and high show one-at-a-time sensitivity. All other parameters stay at their nominal values.

| Figure | Low | Nominal | High | Unit |
|---|---:|---:|---:|---|
| Minimum core area at eight banks | 2.809 | 3.196 | 3.288 | mm² |
| Largest capacity under 1.20 mm² | 0 | 0 | 2 | KiB, in banks of 1 KiB |

- **Eight banks need at least 3.196 mm² of core** (estimate), 2.66 times the 1.20 mm² row, and 1.55 times the 2.0606 mm² of the eight macro outlines alone. Varying one parameter at a time, the figure runs from 2.809 to 3.288 mm².
- With no SRAM at all the core is 0.932 mm²: at the nominal utilisation the logic alone takes 78 % of the 1.20 mm² row.
- **Under 1.20 mm² the largest capacity is 0 KiB, 0 banks** (estimate). 1 bank needs 1.218 mm², 1.5 % over the bound. Varying one parameter at a time, the answer runs from 0 to 2 banks.

## Inputs

Every file was checked against its pinned sha256 before it was used. The core files are the `openhwgroup/cve2` import of the origin's `reuse.lock.json`, at the core pin.

| Repository | Commit | Role | Path | sha256 | Arrived by |
|---|---|---|---|---|---|
| `origin` | `e0a4e189e3d2` | rtl | `rtl/rst_sync.sv` | `4dce9a6ba45905a9` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/obi_xbar.sv` | `b6b0ad1a10b6b3a1` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/boot_rom.sv` | `c916354996771d10` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/uart.sv` | `446c2cd6fb645688` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/gpio.sv` | `a7800f53030b5699` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/timer.sv` | `894cdf96da88cba8` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/soc_fabric.sv` | `a2041aee25bab15a` | pinned URL |
| `origin` | `e0a4e189e3d2` | rtl | `rtl/soc_top.sv` | `64665a2dc88778ce` | pinned URL |
| `origin` | `e0a4e189e3d2` | wrapper-standin | `rtl/soc_sram_i.sv` | `b81749981c6d4d1e` | pinned URL |
| `origin` | `e0a4e189e3d2` | rom-image-banner | `firmware/soc/banner.hex` | `2011a7b95b82a11e` | pinned URL |
| `origin` | `e0a4e189e3d2` | rom-image-boot | `firmware/boot/boot_rom.hex` | `e775e123d30f5154` | pinned URL |
| `origin` | `e0a4e189e3d2` | core-lock | `reuse.lock.json` | `f218ceeea54ed11f` | pinned URL |
| `origin` | `e0a4e189e3d2` | reference-convert | `scripts/convert-cve2.sh` | `c2019952553730fd` | pinned URL |
| `origin` | `e0a4e189e3d2` | reference-request | `flow/soc/synth_request.json` | `9ccd658756f7e5fa` | pinned URL |
| `macro` | `ac268711f2e1` | macro-lef | `layout/sram_256x32/macro.lef` | `f70241c171901be7` | pinned URL |
| `pdk` | `5cccb161f749` | liberty | `ihp-sg13g2/libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib` | `7677a8918689f452` | PDK install |
| `pdk` | `5cccb161f749` | tech-lef | `ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` | `a12fecdead5721dc` | PDK install |
| `pdk` | `5cccb161f749` | cell-lef | `ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef` | `c9bbc02d0c2cba3b` | PDK install |
| `core` | `d7f21568028a` | core | `LICENSE` | `cfc7749b96f63bd3` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_alu.sv` | `756fd26f1bfc3996` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_clock_gate.sv` | `10c5666623b9e1eb` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_compressed_decoder.sv` | `c872067466e64789` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_controller.sv` | `5f5a05d177ed7e50` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_core.sv` | `abc24c7b17f3aa1b` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_counter.sv` | `1ab6bb193cb75c9e` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_cs_registers.sv` | `5169cb70fc491b48` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_csr.sv` | `453d45844fe57004` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_decoder.sv` | `c5291a98e2b8b20b` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_ex_block.sv` | `2437e51c3725c781` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_fetch_fifo.sv` | `2f8c0df3b28c3616` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_id_stage.sv` | `76d9f38e21d66d71` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_if_stage.sv` | `c42468e108838a1c` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_load_store_unit.sv` | `d7f23ac068c9ef6a` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_multdiv_fast.sv` | `0dc472630421e02d` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_multdiv_slow.sv` | `9ef95c2abd6bdd8a` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_pkg.sv` | `b656d1bae7dd486e` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_pmp.sv` | `fa63493ce456cd68` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_pmp_reset_default.svh` | `a557eeec799ae8e1` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_prefetch_buffer.sv` | `345ff7275ee8e0cd` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_register_file_ff.sv` | `4eeb8486f78d4c64` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_top.sv` | `d7bdb559738c0ccb` | pinned URL |
| `core` | `d7f21568028a` | core | `rtl/cve2_wb.sv` | `77157d52a21daaac` | pinned URL |
| `core` | `d7f21568028a` | core | `syn/README.md` | `f109a143f2cdd4d9` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/dv/sv/dv_utils/dv_fcov_macros.svh` | `b07af285c90c267c` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_assert.sv` | `616924f28816e80c` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_assert_dummy_macros.svh` | `e8a3676be9a8d0ee` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_assert_sec_cm.svh` | `2a0c8afc09650d18` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_assert_standard_macros.svh` | `d0b543e7f5aa0bee` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_assert_yosys_macros.svh` | `37144f4341f844d7` | pinned URL |
| `core` | `d7f21568028a` | core | `vendor/lowrisc_ip/ip/prim/rtl/prim_ram_1p_pkg.sv` | `4492e3f0a6615703` | pinned URL |

## Logic area

- **Total: 357,606.14 µm² of `sg13g2_stdcell` in 23,093 standard cells** (23,095 instances including 2 black boxes). Of the cell area, 137,756.51 µm² are flip-flops and latches. Mapped with `klt synthesize` (Yosys 0.67+post) at corner `typ_1p20V_25C`, Liberty sha256 `7677a8918689f452`.
- The fabric is built with `ISRAM_1RW = 1` and `ISRAM_AW = DSRAM_AW = 10`: one single-port instruction SRAM and one data SRAM, 4 banks each. Both `soc_sram_i` wrappers are black boxes: two instances, no logic counted.

### Cell area per block

| Block | Instance path | Cell area (µm²) | Cells | Note |
|---|---|---:|---:|---|
| CVE2 core (`cve2_top`) | `u_core` | 318,414.05 | 20,497 | with everything below it |
| Boot ROM | `u_fabric.u_rom` | 3,376.30 | 247 | with the `banner.hex` image |
| OBI crossbar | `u_fabric.u_xbar` | 3,093.36 | 284 |  |
| UART | `u_fabric.u_uart` | 10,030.95 | 558 |  |
| GPIO, 8 bit | `u_fabric.u_gpio` | 4,709.73 | 214 | the 16 bit port is not at the pin |
| Timer | `u_fabric.u_timer` | 15,122.27 | 966 |  |
| Reset synchroniser | `u_rst_sync` | 105.24 | 3 |  |
| Fabric glue | `u_fabric` | 1,012.44 | 84 | its own cells, not the blocks above |
| Top glue | `soc_top` | 1,741.82 | 240 | its own cells |
| SRAM wrapper, black box | `u_fabric.g_isram_1rw.u_isram` | 0 | 0 | the banks are floorplan, not logic |
| SRAM wrapper, black box | `u_fabric.u_dsram` | 0 | 0 | the banks are floorplan, not logic |

The rows add up to the total above: each block with everything below it, each glue row with its own cells only.

Inside the CVE2 core (`cve2_core`):

| Sub-block | Instances | Cell area (µm²) |
|---|---:|---:|
| `cve2_cs_registers` | 1 | 111,578.91 |
| `cve2_register_file_ff` | 1 | 97,981.64 |
| `cve2_ex_block` | 1 | 51,526.88 |
| `cve2_if_stage` | 1 | 29,791.28 |
| `cve2_id_stage` | 1 | 17,956.40 |
| `cve2_load_store_unit` | 1 | 8,520.54 |
| `cve2_wb` | 1 | 679.19 |
| core glue |  | 185.07 |

### The boot ROM depends on its image

A synthesized ROM is logic, and its cell area follows its content. The SoC was mapped once per image of the 1024-word ROM:

| Image | Source | Words set | Boot ROM (µm²) | SoC total (µm²) |
|---|---|---:|---:|---:|
| banner | origin | 48 | 3,376.30 | 357,606.14 |
| boot | origin | 66 | 3,987.86 | 358,373.64 |
| dense | synthetic | 512 | 26,807.68 | 381,073.78 |

### Open inputs of the mapped netlist

`klt synthesize` reports every instance input pin nothing connects and every net a cell or an `assign` reads and nothing drives, and sets `has_critical` for each. The study fails on any finding it has not accepted by name, and accepts one only while the netlist still shows why it is benign. The accepted findings, each of which costs no area:

| Finding | Where | Why it is benign | Checked against | Images |
|---|---|---|---|---|
| open_input_pin | `cve2_clock_gate`, `sg13g2_dllrq_1.RESET_B` | `always_latch` in `cve2_clock_gate` infers a negative latch with no reset; the study maps it onto `sg13g2_dllrq_1`, the library's smallest negative latch, which has one. `latch_map` ties no pin the latch lacks, so `RESET_B` is left open. It costs no area, and nothing here simulates or places the netlist. The mapping of #5 must tie `RESET_B` inactive or use a clock-gating cell. | the pin the latch map leaves open on `sg13g2_dllrq_1` | banner, boot, dense |
| undriven_net | `cve2_cs_registers.mhpmcounter_we[1]` | Counter index 1 has no counter (0 is `mcycle`, 2 is `minstret`): the RTL never sets the bit and reads it only through `unused_mhpmcounter_we_1`, its own lint silencer. | read only by `unused_mhpmcounter_we_1`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_cs_registers.mhpmcounterh_we[1]` | Counter index 1 has no counter (0 is `mcycle`, 2 is `minstret`): the RTL never sets the bit and reads it only through `unused_mhpmcounterh_we_1`, its own lint silencer. | read only by `unused_mhpmcounterh_we_1`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_fetch_fifo.rdata_d[15:0]` | The low half of a FIFO entry assembles `rdata_unaligned`, the unaligned-instruction word, which no cell reads in this core. | read only by `rdata_unaligned[31:16]`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_if_stage.fetch_addr_n[0]` | The fetch address reaches the prefetch buffer word-aligned, so bit 0 is read only through `unused_fetch_addr_n0`, the RTL's own lint silencer. | read only by `unused_fetch_addr_n0`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_load_store_unit.rdata_b_ext[8]` | The sign extension of a byte load. No cell reads `rdata_b_ext` in this core, and its sign bit is left without a driver. | read only by `rdata_b_ext[31:9]`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_load_store_unit.rdata_h_ext[16]` | The sign extension of a half-word load. No cell reads `rdata_h_ext` in this core, and its sign bit is left without a driver. | read only by `rdata_h_ext[31:17]`, which nothing reads | banner, boot, dense |
| undriven_net | `cve2_prefetch_buffer.instr_addr[1:0]` | The instruction address is aligned to a word before it is used; bits [1:0] are read only by `stored_addr_d`, which nothing reads. | read only by `stored_addr_d[1:0]`, which nothing reads | banner, boot, dense |

The seven undriven nets are dead logic the synthesizer left in place. The open pin is not: the netlist is an area figure here, and nothing simulates or places it. The mapping #5 does must tie `RESET_B` inactive or use a clock-gating cell.

- **SRAM wrapper, stand-in: 1,954.11 µm² per four-bank wrapper.** The origin's own wrapper in its macro build, mapped the same way: four bank selects, the output mux and the registered bank select. This port's wrapper is not written yet and will differ (byte mask, polarity); its glue is left out of the total above.
- With two such wrappers added (361,514.36 µm² of logic), the eight-bank core is 3.206 mm².

### What the logic figure leaves out

- The SG13G2 SRAM wrapper (the stand-in above is an indication, not the seam).
- 16-bit GPIO and the SPI master: neither exists at the origin pin.
- A boot loader: the pinned boot image is a self-test and nothing loads the instruction SRAM yet.
- Clock tree, buffers, taps, end caps, fill and hold-fixing cells that place-and-route adds.
- The SRAM macros themselves, which are floorplan, not logic.

So the logic figure is a lower bound.

## Floorplan

The macro at the pin is 417.880 × 616.395 µm, 257,579.1 µm², with 14 control and supply pins on its west edge and 64 data pins on its south edge, all on Metal2. Every bank is placed `R0`, so those edges face a channel. `Metal1`, `Metal2`, `Metal3`, `Metal4`, `Metal5` are obstructed over the macro; routing between banks goes through the channels.

A core is the smallest box that holds the bank array, its halos and channels and the logic at the stated utilisation inside a power ring of the stated width. The standard-cell region is everything inside the ring that the array does not take. Capacity and utilisation use complete placement sites in the union of the free strips.

### Core area by bank count, nominal parameters

| Banks | Core (mm²) | Against 1.20 mm² |
|---:|---:|---|
| 0 | 0.932 | fits |
| 1 | 1.218 | over |
| 2 | 1.501 | over |
| 3 | 1.785 | over |
| 4 | 2.067 | over |
| 5 | 2.351 | over |
| 6 | 2.632 | over |
| 7 | 2.915 | over |
| 8 | 3.196 | over |
| 9 | 3.481 | over |
| 10 | 3.761 | over |
| 11 | 4.046 | over |
| 12 | 4.326 | over |
| 13 | 4.608 | over |
| 14 | 4.890 | over |
| 15 | 5.170 | over |
| 16 | 5.450 | over |
| 17 | 5.732 | over |
| 18 | 6.014 | over |
| 19 | 6.294 | over |
| 20 | 6.574 | over |
| 21 | 6.857 | over |
| 22 | 7.135 | over |
| 23 | 7.417 | over |
| 24 | 7.697 | over |
| 25 | 7.977 | over |
| 26 | 8.262 | over |
| 27 | 8.539 | over |
| 28 | 8.820 | over |
| 29 | 9.099 | over |
| 30 | 9.379 | over |
| 31 | 9.666 | over |
| 32 | 9.940 | over |

### Eight banks

The smallest core for eight banks at the nominal parameters: **3.196 mm²** (estimate).

- Core box: (0, 0) to (1775.36, 1800.38) µm, 1775.36 × 1800.38 µm, 3.196 mm², aspect 1.01:1. Array of 4 × 2, ring 10 µm a side, halo 5 µm, channel 10 µm, outlines 20 µm apart.
- Area: macros 2.061, halos 0.084, channels 0.085, standard-cell region 0.896, ring 0.071; sum 3.196 mm².
- The standard-cell region contains 492,734 complete 0.48 × 3.78 µm placement sites. The mapped logic uses 40.0 % of their area.
- Standard-cell region: everything inside the ring (x 10.00–1765.36 µm, y 10.00–1790.38 µm) except the array's box, x 10.00–1761.52 µm, y 517.59–1790.38 µm.

| Bank | Memory | Origin x (µm) | Origin y (µm) | Orientation |
|---|---|---:|---:|---|
| `bank0` | instruction SRAM | 25.000 | 532.590 | R0 |
| `bank1` | instruction SRAM | 25.000 | 1168.985 | R0 |
| `bank2` | instruction SRAM | 462.880 | 532.590 | R0 |
| `bank3` | instruction SRAM | 462.880 | 1168.985 | R0 |
| `bank4` | data SRAM | 900.760 | 532.590 | R0 |
| `bank5` | data SRAM | 900.760 | 1168.985 | R0 |
| `bank6` | data SRAM | 1338.640 | 532.590 | R0 |
| `bank7` | data SRAM | 1338.640 | 1168.985 | R0 |

Every macro and halo lies inside the core, no two overlap, and the standard-cell region holds the logic: 12 of 12 checks pass.

### 0 banks under 1.20 mm²

The largest bank count whose core stays under 1.20 mm² at the nominal parameters: **0 KiB in 0 banks, 0.932 mm²** (estimate).

No bank fits under the bound at these parameters.

## Assumed parameters

| Parameter | Low | Nominal | High | Unit | Source |
|---|---:|---:|---:|---|---|
| logic area (standard cells) | 357,606.14 | 357,606.14 | 381,073.78 | µm² | this study: the lower figure is the origin's synthesis image, the upper a half-full boot ROM image |
| standard-cell utilisation | 40 | 40 | 70 | % | retarget/pdk/sg13g2.yml (`utilisation: 40`) for the nominal; the upper end has no source |
| halo around each macro | 2 | 5 | 10 | µm | PR #9 decision 9 counts a 5 µm halo; the range has no source |
| routing channel between halos | 5 | 10 | 20 | µm | no source; a 10 µm channel holds 23 tracks of Metal3 or Metal5 at the 0.42 µm pitch |
| power ring, per side | 5 | 10 | 20 | µm | no source; both rings are inside it |

The core is also held to a 2:1 aspect limit, a floorplan choice with no source: a core more elongated than that is not useful beside the IO ring. Where every arrangement of a bank count is more elongated than that, the core is widened to the limit and the surplus is wasted standard-cell area.

## Sensitivity

Each parameter moved alone across its range; everything else nominal.

| Parameter | Value | Eight-bank core (mm²) | Banks under 1.20 mm² |
|---|---:|---:|---:|
| logic area (standard cells) (low) | 357,606.14 | 3.196 | 0 |
| logic area (standard cells) (nominal) | 357,606.14 | 3.196 | 0 |
| logic area (standard cells) (high) | 381,073.78 | 3.256 | 0 |
| standard-cell utilisation (low) | 40 | 3.196 | 0 |
| standard-cell utilisation (nominal) | 40 | 3.196 | 0 |
| standard-cell utilisation (high) | 70 | 2.809 | 2 |
| halo around each macro (low) | 2 | 3.146 | 0 |
| halo around each macro (nominal) | 5 | 3.196 | 0 |
| halo around each macro (high) | 10 | 3.288 | 0 |
| routing channel between halos (low) | 5 | 3.156 | 0 |
| routing channel between halos (nominal) | 10 | 3.196 | 0 |
| routing channel between halos (high) | 20 | 3.288 | 0 |
| power ring, per side (low) | 5 | 3.161 | 1 |
| power ring, per side (nominal) | 10 | 3.196 | 0 |
| power ring, per side (high) | 20 | 3.268 | 0 |

## Checks

52 of 52 passed.

- pass: the latch map names a negative latch of the library (sg13g2_dllrq_1: Latch(enable='!GATE_N', data_in='D', pins=('Q', 'D', 'GATE_N', 'RESET_B')))
- pass: the origin's conversion script still says what the conversion command assumes
- pass: the origin's synthesis request names the sources, top and image the study synthesizes (['boot_rom.sv', 'gpio.sv', 'obi_xbar.sv', 'rst_sync.sv', 'soc_fabric.sv', 'soc_sram_i.sv', 'soc_top.sv', 'timer.sv', 'uart.sv'], top soc_top, image firmware/soc/banner.hex)
- pass: the black box has the origin wrapper's port list
- pass: soc_banner: the structural report is clean (8 findings accepted by name)
- pass: soc_banner: the netlist on disk is the one the report hashed
- pass: soc_banner: the Liberty the run used is the pinned one (7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396)
- pass: soc_banner: the block areas add up to the reported total (357606.1440000056 of 357606.144)
- pass: soc_banner: the instances read back are the instances reported (23095 of 23095)
- pass: soc_banner: every cell is a library cell except the declared black boxes (soc_sram_i)
- pass: soc_banner: no memory survives mapping
- pass: the memories are black boxes (banner: 2 wrappers (u_fabric.g_isram_1rw.u_isram, u_fabric.u_dsram), 4 banks each)
- pass: no memory array is inferred in an SRAM's place (banner: memory rows for the wrapper: [])
- pass: soc_boot: the structural report is clean (8 findings accepted by name)
- pass: soc_boot: the netlist on disk is the one the report hashed
- pass: soc_boot: the Liberty the run used is the pinned one (7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396)
- pass: soc_boot: the block areas add up to the reported total (358373.6352000055 of 358373.6352)
- pass: soc_boot: the instances read back are the instances reported (23158 of 23158)
- pass: soc_boot: every cell is a library cell except the declared black boxes (soc_sram_i)
- pass: soc_boot: no memory survives mapping
- pass: the memories are black boxes (boot: 2 wrappers (u_fabric.g_isram_1rw.u_isram, u_fabric.u_dsram), 4 banks each)
- pass: no memory array is inferred in an SRAM's place (boot: memory rows for the wrapper: [])
- pass: soc_dense: the structural report is clean (8 findings accepted by name)
- pass: soc_dense: the netlist on disk is the one the report hashed
- pass: soc_dense: the Liberty the run used is the pinned one (7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396)
- pass: soc_dense: the block areas add up to the reported total (381073.78260000615 of 381073.7826)
- pass: soc_dense: the instances read back are the instances reported (25569 of 25569)
- pass: soc_dense: every cell is a library cell except the declared black boxes (soc_sram_i)
- pass: soc_dense: no memory survives mapping
- pass: the memories are black boxes (dense: 2 wrappers (u_fabric.g_isram_1rw.u_isram, u_fabric.u_dsram), 4 banks each)
- pass: no memory array is inferred in an SRAM's place (dense: memory rows for the wrapper: [])
- pass: wrapper: the structural report is clean (0 findings accepted by name)
- pass: wrapper: the netlist on disk is the one the report hashed
- pass: wrapper: the Liberty the run used is the pinned one (7677a8918689f452e80405ad16a83e744709342574f2aedcc507c2758986b396)
- pass: wrapper: the block areas add up to the reported total (1954.1087999999957 of 1954.1088)
- pass: wrapper: the instances read back are the instances reported (97 of 97)
- pass: wrapper: every cell is a library cell except the declared black boxes (sky130_sram_2kbyte_1rw1r_32x512_8)
- pass: wrapper: no memory survives mapping
- pass: the wrapper stand-in instantiates four macro black boxes and no array (1954.1 um2 of glue)
- pass: nominal: every floorplan passes its geometry checks (33 floorplans)
- pass: logic area (standard cells) (high): every floorplan passes its geometry checks (33 floorplans)
- pass: standard-cell utilisation (high): every floorplan passes its geometry checks (33 floorplans)
- pass: halo around each macro (low): every floorplan passes its geometry checks (33 floorplans)
- pass: halo around each macro (high): every floorplan passes its geometry checks (33 floorplans)
- pass: routing channel between halos (low): every floorplan passes its geometry checks (33 floorplans)
- pass: routing channel between halos (high): every floorplan passes its geometry checks (33 floorplans)
- pass: power ring, per side (low): every floorplan passes its geometry checks (33 floorplans)
- pass: power ring, per side (high): every floorplan passes its geometry checks (33 floorplans)
- pass: the floorplan check rejects two overlapping macros (no two macro outlines overlap, no two halos overlap)
- pass: the floorplan check rejects a macro outside the core (every macro, halo and channel lies inside the core)
- pass: the floorplan check rejects too little logic area (the standard-cell region holds the logic at the stated utilisation)
- pass: wrapper stand-in: every floorplan passes its geometry checks (1 floorplans)
## What this does not cover

- **Timing.** No Fmax, no hold, no clock tree.
- **A routed result.** Congestion, pin access and the clock tree can each move the core; the channels are sized by assumption, not by a router.
- **The power hookup.** The straps cost no area in this model because they run on `TopMetal1` and `TopMetal2`, which the macro's LEF leaves free; the macro's own supply terminals are not delivered at the pin.
- **Anything the logic figure leaves out**, listed above.

## Reproduce

From a clean checkout, with `klt`, `yosys`, `sv2v` and an IHP-Open-PDK `v0.3.0` install (`PDK_ROOT`):

```
make -C flow/area record    # fetch the pinned inputs, check their hashes, measure, append a record
make -C flow/area verify    # fetch, measure again, compare with the latest record
make -C flow/area check     # re-run the floorplan checks on the latest record; needs no tools
make -C flow/area test      # the unit tests; needs no tools
```

Measured at commit `74fcbb7be11f26236dda5bd17484f99b8e4b689c`. Every number above is in [`area.json`](area.json); the synthesis requests, responses and scripts are in [`provenance.json`](provenance.json).
