# This repo's runner layer over the stamped verification/Makefile (REUSE.md).
# make reads this file in preference to Makefile. The stamped file is included
# unmodified; this layer changes three things:
#
#   1. RTL is rtl/common/, and the one `soc_sram_i` provider is
#      models/soc_sram_i_behavioural.sv. No SRAM macro is used.
#   2. Every soc_top and soc_fabric build has a single-port instruction SRAM
#      and 4 KB per SRAM (ISRAM_1RW=1, ISRAM_AW=DSRAM_AW=10). The stamped
#      defaults are the sky130 build (two-port, 8 KB).
#   3. `sim` is the whole suite, and `soc-negative` accepts only the transcript
#      mismatch as a failure. Overriding that stamped target makes make print
#      an "overriding recipe" warning; it is expected.
#
# Run the suite with scripts/sim.sh, which checks the tools and fetches CVE2
# first. The stamped `soc-gate` target belongs to the sky130 netlist and does
# not work here.
HERE := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

.NOTPARALLEL:
.DEFAULT_GOAL := sim

include $(HERE)/Makefile

# Recipes expand RTL, FABRIC_SRC and SOC_SRC when they run, so these win.
RTL := $(abspath $(HERE)/../rtl/common)
SRAM := $(HERE)/models/soc_sram_i_behavioural.sv
FABRIC_SRC := $(RTL)/obi_xbar.sv $(RTL)/boot_rom.sv $(SRAM) $(RTL)/uart.sv \
              $(RTL)/gpio.sv $(RTL)/timer.sv $(RTL)/soc_fabric.sv
SOC_SRC := $(FABRIC_SRC) $(RTL)/rst_sync.sv $(CVE2_V) $(RTL)/soc_top.sv

FABRIC_ARGS := -Psoc_fabric.ISRAM_1RW=1 -Psoc_fabric.ISRAM_AW=10 -Psoc_fabric.DSRAM_AW=10
SOC_ARGS := -Psoc_top.ISRAM_1RW=1 -Psoc_top.ISRAM_AW=10 -Psoc_top.DSRAM_AW=10

xbar-fabric periph-decode: export COMPILE_ARGS = $(FABRIC_ARGS)
xbar-fabric: export FABRIC_ISRAM_1RW = 1
xbar-fabric: export FABRIC_SRAM_AW = 10
boot $(addprefix soc-,$(SOC_TESTS)): export COMPILE_ARGS = $(SOC_ARGS)

# xbar-1rw and boot-1rw set the same parameters themselves. xbar-fabric and boot
# would repeat them here, so `sim` leaves them out.
.PHONY: sim
sim: xbar-1rw xbar-rst periph boot-1rw soc soc-negative

# The stamped recipe passes on any failing make, a missing input or a compile
# error included. This one replaces it and checks which failure it was.
soc-negative:
	@SOC_NEGATIVE_MAKE="$(MAKE)" $(PYTHON_BIN) -I $(HERE)/tools/check_soc_negative.py
