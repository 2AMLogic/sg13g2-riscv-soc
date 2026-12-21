# Startup for the footprint workload. It runs from the instruction SRAM.
#
# CVE2 at the pinned commit writes mtvec as {wdata[31:8], 6'b0, 2'b01}
# (rtl/cve2_cs_registers.sv:520-521 at openhwgroup/cve2 d7f2156): vectored
# mode, base aligned to 256 bytes. The table therefore sits at the base of the
# instruction SRAM, and its 128 bytes are charged to that SRAM. Slot 0 takes
# every synchronous exception; slot n takes the interrupt of cause n.
# 32 slots, as in the origin's boot ROM, so each of the 32 causes has a target.

    .section .vectors, "ax"
    .option push
    .option norvc
    .globl _vectors
_vectors:
    j   trap_fatal              # 0: every synchronous exception
    .rept 6
    j   trap_fatal              # 1..6: not connected
    .endr
    j   isr_timer               # 7: machine timer
    .rept 8
    j   trap_fatal              # 8..15: not connected
    .endr
    j   isr_uart                # 16: irq_fast_i[0], UART
    .rept 15
    j   trap_fatal              # 17..31: GPIO and SPI are not enabled here
    .endr
    .option pop

# Entry, at a fixed offset right after the table: the boot ROM jumps here.
    .section .text.start, "ax"
    .globl _start
    .type _start, @function
_start:
    .option push
    .option norelax
    la   gp, __global_pointer$
    .option pop
    la   sp, __stack_top
    la   t0, _vectors
    csrw mtvec, t0

    # Copy the .data initialization image from the instruction SRAM.
    la   a0, __data_load
    la   a1, __data_start
    la   a2, __data_end
1:  bgeu a1, a2, 2f
    lw   t0, 0(a0)
    sw   t0, 0(a1)
    addi a0, a0, 4
    addi a1, a1, 4
    j    1b
2:  la   a1, __bss_start
    la   a2, __bss_end
3:  bgeu a1, a2, 4f
    sw   zero, 0(a1)
    addi a1, a1, 4
    j    3b
4:  call main
    .globl _halt
_halt:
    j    _halt
    .size _start, . - _start

# An exception or an unconnected interrupt is fatal: mask interrupts and stop.
    .section .text.trap_fatal, "ax"
    .globl trap_fatal
    .type trap_fatal, @function
trap_fatal:
    csrci mstatus, 8
1:  j    1b
    .size trap_fatal, . - trap_fatal
