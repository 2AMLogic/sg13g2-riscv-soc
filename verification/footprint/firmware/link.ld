/*
 * Linker script for the footprint workload.
 *
 * It is run through the C preprocessor. ISRAM_LEN and DSRAM_LEN default to
 * the proposed 4 KiB. The measurement build passes larger lengths so that an
 * image that does not fit still links and its overflow can be reported in
 * bytes; the limits are then enforced by harness/account.py and by the
 * simulator, never by this script alone. SRAM_BYTES is always the real size:
 * the stack starts at the true top of the data SRAM.
 */
#ifndef ISRAM_LEN
#define ISRAM_LEN 0x1000
#endif
#ifndef DSRAM_LEN
#define DSRAM_LEN 0x1000
#endif
#define SRAM_BYTES 0x1000

OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY
{
    ISRAM (rwx) : ORIGIN = 0x10000000, LENGTH = ISRAM_LEN
    DSRAM (rw)  : ORIGIN = 0x20000000, LENGTH = DSRAM_LEN
}

SECTIONS
{
    .vectors : { KEEP(*(.vectors)) } > ISRAM
    .text : {
        KEEP(*(.text.start))
        *(.text .text.*)
    } > ISRAM
    /* Constants stay in the instruction SRAM; the data port can read it. */
    .rodata : ALIGN(4) {
        *(.rodata .rodata.* .srodata .srodata.*)
    } > ISRAM

    /* Runs in the data SRAM; its initial values load from the instruction SRAM. */
    .data : ALIGN(4) {
        __data_start = .;
        *(.data .data.*)
        __global_pointer$ = . + 0x800;
        *(.sdata .sdata.*)
        . = ALIGN(4);
        __data_end = .;
    } > DSRAM AT > ISRAM
    __data_load = LOADADDR(.data);

    .bss (NOLOAD) : ALIGN(4) {
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > DSRAM

    __static_end = .;
    __stack_top = ORIGIN(DSRAM) + SRAM_BYTES;

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note.*) *(.eh_frame) }
}

ASSERT(_vectors == ORIGIN(ISRAM), "vector table must sit at the instruction SRAM base")
ASSERT(_start == ORIGIN(ISRAM) + 0x80, "entry must follow the 32-slot vector table")
