/* Boot ROM at 0x0000_0000, 4 KiB. Only the harness's reset stub lives here. */
OUTPUT_ARCH(riscv)
ENTRY(_reset)
MEMORY { ROM (rx) : ORIGIN = 0x00000000, LENGTH = 0x1000 }
SECTIONS
{
    .text : { KEEP(*(.text.reset)) *(.text .text.*) } > ROM
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note.*) }
}
