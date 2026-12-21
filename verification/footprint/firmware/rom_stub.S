# Reset stub for the footprint harness. It lives in the boot ROM and is not
# part of the workload's SRAM footprint.
#
# The proposed spec has no loader: the pinned boot image is a fault self-test
# that never enters the instruction SRAM (spec/soc.md, open item 8, at PR #9
# head 39e93f8). The harness preloads the instruction SRAM the way a loader
# would, and this stub does the one thing left: jump to the application entry,
# which is fixed at the instruction SRAM base + 0x80, after the vector table.
    .equ APP_ENTRY, 0x10000080

    .section .text.reset, "ax"
    .option norvc
    .globl _reset
_reset:
    lui  t0, %hi(APP_ENTRY)
    jr   %lo(APP_ENTRY)(t0)
