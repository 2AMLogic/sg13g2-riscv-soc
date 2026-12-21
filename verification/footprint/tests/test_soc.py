"""The SoC model: both SRAM limits are hard, and the peripherals follow the register tables."""

import unittest

from harness import memmap
from harness.elf32 import Elf
from harness.memmap import DSRAM, ISRAM, ROM
from harness.rv32 import CSR_MIE, Fault
from harness.soc import Soc, describe_address

from . import support
from .support import addi, csrrw, jal, lui, sb, sw, words

UART, GPIO, TIMER = memmap.UART_BASE, memmap.GPIO_BASE, memmap.TIMER_BASE


class RegionLimits(unittest.TestCase):
    """A larger test RAM would accept these accesses; this model must not."""

    def setUp(self):
        self.soc = Soc()

    def assertFault(self, kind, call, *args):
        with self.assertRaises(Fault) as caught:
            call(*args)
        self.assertEqual(caught.exception.kind, kind)
        return caught.exception

    def test_last_byte_of_each_sram_is_valid(self):
        for region in (ISRAM, DSRAM):
            self.soc.write(region.end - 1, 1, 0x5A)
            self.assertEqual(self.soc.read(region.end - 1, 1), 0x5A)
            self.soc.write(region.end - 4, 4, 0x11223344)
            self.assertEqual(self.soc.read(region.end - 4, 4), 0x11223344)

    def test_first_byte_past_each_sram_faults(self):
        for region in (ISRAM, DSRAM):
            fault = self.assertFault("store-access", self.soc.write, region.end, 1, 0)
            self.assertEqual(fault.addr, region.end)
            self.assertIn(f"the first byte past the end of the {region.noun}", fault.message)
            self.assertFault("load-access", self.soc.read, region.end, 1)

    def test_word_straddling_the_end_faults(self):
        for region in (ISRAM, DSRAM):
            self.assertFault("store-access", self.soc.write, region.end - 2, 4, 0)
            self.assertFault("load-access", self.soc.read, region.end - 1, 2)

    def test_nothing_aliases_above_a_region(self):
        self.soc.write(DSRAM.base, 4, 0xCAFEF00D)
        self.assertFault("load-access", self.soc.read, DSRAM.base + DSRAM.size, 4)
        self.assertFault("load-access", self.soc.read, DSRAM.base + 0x2000, 4)
        self.assertFault("load-access", self.soc.read, DSRAM.base - 4, 4)

    def test_boot_rom_is_read_only_to_the_data_side(self):
        self.assertEqual(self.soc.read(ROM.base, 4), 0)
        self.assertFault("store-access", self.soc.write, ROM.base, 4, 1)

    def test_fetch_reaches_only_the_boot_rom_and_instruction_sram(self):
        self.soc.fetch16(ROM.base)
        self.soc.fetch16(ISRAM.end - 2)
        for addr in (ISRAM.end, DSRAM.base, UART, 0x3000_0000, ROM.end):
            fault = self.assertFault("fetch-access", self.soc.fetch16, addr)
            self.assertEqual(fault.addr, addr)

    def test_unused_peripheral_pages_and_offsets_fault(self):
        self.assertFault("load-access", self.soc.read, 0x4000_3000, 4)  # reserved page 3
        self.assertFault("load-access", self.soc.read, 0x4000_4000, 4)  # SPI, not there yet
        self.assertFault("store-access", self.soc.write, UART + 0x10, 4, 0)
        self.assertFault("load-access", self.soc.read, GPIO + 0x14, 4)
        self.assertFault("load-access", self.soc.read, TIMER + 0x10, 4)
        self.assertFault("unsupported", self.soc.read, UART + 1, 1)

    def test_data_sram_powers_up_non_zero(self):
        self.assertNotEqual(self.soc.read(DSRAM.base + 100, 4), 0)

    def test_data_sram_accesses_are_tracked(self):
        self.soc.read(DSRAM.base + 8, 2)
        self.soc.write(DSRAM.base + 16, 1, 1)
        touched = [i for i, flags in enumerate(self.soc.dsram_touched) if flags]
        self.assertEqual(touched, [8, 9, 16])

    def test_describe_address(self):
        self.assertIn("inside the data SRAM", describe_address(DSRAM.base + 10))
        self.assertIn("16 bytes past the end of the instruction SRAM", describe_address(ISRAM.end + 16))
        self.assertIn("unmapped", describe_address(0x9000_0000))


class Loading(unittest.TestCase):
    def test_image_larger_than_the_instruction_sram_is_refused(self):
        soc = Soc()
        elf = Elf.parse(support.elf_bytes(bytes(ISRAM.size + 12), ISRAM.base))
        with self.assertRaises(Fault) as caught:
            soc.load(elf, {ISRAM.key})
        self.assertEqual(caught.exception.kind, "image")
        self.assertIn(
            "needs 4108 bytes of the instruction SRAM, which has 4096: 12 bytes do not fit", caught.exception.message
        )

    def test_image_of_exactly_the_sram_size_loads(self):
        soc = Soc()
        soc.load(Elf.parse(support.elf_bytes(b"\x13" * ISRAM.size, ISRAM.base)), {ISRAM.key})
        self.assertEqual(soc.isram[-1], 0x13)

    def test_image_for_the_wrong_memory_is_refused(self):
        soc = Soc()
        with self.assertRaises(Fault):
            soc.load(Elf.parse(support.elf_bytes(bytes(8), DSRAM.base)), {ISRAM.key})
        with self.assertRaises(Fault):
            soc.load(Elf.parse(support.elf_bytes(bytes(8), ISRAM.base)), {ROM.key})


class Execution(unittest.TestCase):
    """Programs run from the instruction SRAM; the store that leaves the data SRAM stops the run."""

    def run_program(self, *program, halt_offset=None):
        soc = Soc()
        code = words(*program)
        soc.isram[: len(code)] = code
        soc.cpu.pc = ISRAM.base
        halt = ISRAM.base + (len(code) - 4 if halt_offset is None else halt_offset)
        soc.cpu.run(halt, 10_000)
        return soc

    def test_store_one_byte_past_the_data_sram(self):
        # t0 = 0x20001000 - 1; store there (fine); store at +1 (fault).
        program = [lui(5, 0x20001), addi(5, 5, -1), sb(0, 5, 0), sb(0, 5, 1), jal(0, 0)]
        with self.assertRaises(Fault) as caught:
            self.run_program(*program)
        fault = caught.exception
        self.assertEqual((fault.kind, fault.addr, fault.pc), ("store-access", DSRAM.end, ISRAM.base + 12))

    def test_stack_running_off_the_bottom_of_the_data_sram(self):
        # sp starts 8 bytes above the base and is pushed 16 bytes down.
        program = [lui(2, 0x20000), addi(2, 2, 8), addi(2, 2, -16), sw(0, 2, 0), jal(0, 0)]
        with self.assertRaises(Fault) as caught:
            self.run_program(*program)
        self.assertEqual(caught.exception.kind, "store-access")
        self.assertEqual(caught.exception.addr, DSRAM.base - 8)

    def test_running_off_the_end_of_the_instruction_sram(self):
        soc = Soc()
        soc.isram[-4:] = words(addi(0, 0, 0))
        soc.cpu.pc = ISRAM.end - 4
        with self.assertRaises(Fault) as caught:
            soc.cpu.run(0, 10)
        self.assertEqual((caught.exception.kind, caught.exception.addr), ("fetch-access", ISRAM.end))

    def test_timer_interrupt_wakes_wfi(self):
        # mtimecmp = 1000 (hi then lo), enable MTIE, wfi. MIE stays clear, so no trap is taken.
        program = [
            lui(5, 0x40002),
            sw(0, 5, 12),
            addi(6, 0, 1000),
            sw(6, 5, 8),
            addi(7, 0, 0x80),
            csrrw(0, CSR_MIE, 7),
            support.WFI,
            jal(0, 0),
        ]
        soc = self.run_program(*program)
        self.assertGreaterEqual(soc.cpu.cycles, 1000)
        self.assertLess(soc.cpu.cycles, 1010)
        self.assertTrue(soc.mip & (1 << memmap.IRQ_CAUSE_TIMER))
        self.assertEqual(soc.cpu.irq_taken, {})

    def test_wfi_with_nothing_to_wake_it_is_a_deadlock(self):
        with self.assertRaises(Fault) as caught:
            self.run_program(support.WFI, jal(0, 0))
        self.assertEqual(caught.exception.kind, "deadlock")


class Peripherals(unittest.TestCase):
    def setUp(self):
        self.soc = Soc()

    def advance(self, cycles):
        self.soc.cpu.cycles += cycles
        self.soc.run_events()

    def test_uart_transmit_holding_register_and_shifter(self):
        soc, frame = self.soc, 10 * (memmap.UART_DIV_RESET + 1)
        self.assertEqual(soc.read(UART + 0xC, 4), 433)
        soc.write(UART, 4, ord("A"))
        self.assertEqual(soc.read(UART + 4, 4) & 0x11, 0x01)  # TX_BUSY until the shifter takes it
        self.advance(1)
        self.assertEqual(soc.read(UART + 4, 4) & 0x11, 0x10)  # TX_ACTIVE, holding register free
        soc.write(UART, 4, ord("B"))
        soc.write(UART, 4, ord("C"))  # dropped: holding register is full
        self.assertEqual(soc.uart.dropped_writes, 1)
        self.advance(frame)
        self.assertEqual(bytes(soc.host.transcript), b"A")
        self.advance(frame)
        self.assertEqual(bytes(soc.host.transcript), b"AB")
        self.assertTrue(soc.uart.idle())

    def test_uart_receive_overrun_and_interrupt_level(self):
        soc = self.soc
        soc.write(UART + 8, 4, 0x2)  # RX_IE
        self.assertFalse(soc.mip & (1 << memmap.IRQ_CAUSE_UART))
        soc.uart.deliver(0x31)
        soc.update_irq()
        self.assertTrue(soc.mip & (1 << memmap.IRQ_CAUSE_UART))
        soc.uart.deliver(0x32)  # not read yet: overrun, byte lost
        self.assertEqual(soc.read(UART + 4, 4) & 0x6, 0x6)
        self.assertEqual(soc.read(UART, 4), 0x31)
        self.assertFalse(soc.mip & (1 << memmap.IRQ_CAUSE_UART))
        soc.write(UART + 4, 4, 0x4)  # write 1 to clear OVERRUN
        self.assertEqual(soc.read(UART + 4, 4) & 0x6, 0)
        soc.write(UART + 8, 4, 0x1)  # TX_IE with an empty holding register
        self.assertTrue(soc.mip & (1 << memmap.IRQ_CAUSE_UART))

    def test_timer_is_64_bit_and_level(self):
        soc = self.soc
        self.assertEqual((soc.read(TIMER + 8, 4), soc.read(TIMER + 12, 4)), (0xFFFFFFFF, 0xFFFFFFFF))
        soc.write(TIMER + 12, 4, 0)
        soc.write(TIMER + 8, 4, 500)
        self.advance(499)
        self.assertFalse(soc.mip & (1 << 7))
        self.advance(1)
        self.assertTrue(soc.mip & (1 << 7))
        self.assertEqual(soc.read(TIMER, 4), 500)
        soc.write(TIMER + 8, 4, 0xFFFFFFFF)  # the re-arm order: LO = ones first
        self.assertFalse(soc.mip & (1 << 7))
        soc.write(TIMER + 4, 4, 1)  # mtime = 2^32 + 500
        self.assertEqual(soc.read(TIMER + 4, 4), 1)
        self.assertTrue(soc.mip & (1 << 7))

    def test_gpio_direction_and_inputs(self):
        soc = self.soc
        soc.write(GPIO + 4, 4, 0x00FF)
        soc.write(GPIO, 4, 0x1A5)
        self.assertEqual(soc.read(GPIO + 8, 4), 0x5AA5)  # low byte driven, high byte external
        self.assertEqual(soc.gpio.bit0_toggles, [0])


if __name__ == "__main__":
    unittest.main()
