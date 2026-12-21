"""The proposed memory map the footprint is measured against.

Read from ``spec/soc.md`` (Part B, Memory map and Interrupt map) at the head
of PR #9 named in SPEC_SOURCE. The map is ``Status: proposed``, not ratified.
``firmware/soc.h`` and ``firmware/link.ld`` carry the same addresses; a change
to the map changes all three and calls for a new record.
"""

from dataclasses import dataclass

SPEC_SOURCE = {
    "repository": "2AMLogic/sg13g2-riscv-soc",
    "pull_request": 9,
    "head": "39e93f85d59cb97b48c39233f0c9aba31ef9dc13",
    "path": "spec/soc.md",
    "status": "proposed",
}

# A section is attributed to the region whose base is the nearest one below
# it, within this span. The span is far larger than any region so that an
# image that overflows its region is still attributed to it and the overflow
# is reported in bytes.
ATTRIBUTION_SPAN = 0x0100_0000


@dataclass(frozen=True)
class Region:
    key: str
    name: str
    base: int
    size: int

    @property
    def end(self) -> int:
        """One past the last valid address."""
        return self.base + self.size

    @property
    def noun(self) -> str:
        """The name as it reads inside a sentence."""
        return self.name[0].lower() + self.name[1:]

    def contains(self, addr: int, length: int = 1) -> bool:
        return self.base <= addr and addr + length <= self.end


ROM = Region("rom", "Boot ROM", 0x0000_0000, 0x1000)
ISRAM = Region("isram", "Instruction SRAM", 0x1000_0000, 0x1000)
DSRAM = Region("dsram", "Data SRAM", 0x2000_0000, 0x1000)
REGIONS = (ROM, ISRAM, DSRAM)

PERIPHERAL_BASE = 0x4000_0000
PERIPHERAL_SIZE = 0x1_0000
UART_BASE = 0x4000_0000
GPIO_BASE = 0x4000_1000
TIMER_BASE = 0x4000_2000

RESET_VECTOR = 0x0000_0000
APP_ENTRY = ISRAM.base + 0x80  # after the 32-slot vector table

IRQ_CAUSE_TIMER = 7
IRQ_CAUSE_UART = 16  # irq_fast_i[0]
IRQ_CAUSE_GPIO = 17  # irq_fast_i[1]

CLOCK_HZ = 50_000_000
UART_DIV_RESET = 433  # bit period = DIV + 1 clocks: 115200 baud at 50 MHz


def region_for(addr: int, regions=REGIONS):
    """The region an address is attributed to, or None."""
    best = None
    for region in regions:
        if region.base <= addr < region.base + ATTRIBUTION_SPAN and (best is None or region.base > best.base):
            best = region
    return best
