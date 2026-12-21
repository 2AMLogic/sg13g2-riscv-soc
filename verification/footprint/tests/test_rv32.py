"""The instruction decoder and the CPU model's trap behaviour."""

import unittest

from harness import rv32
from harness.rv32 import Cpu, Fault, IllegalInstruction, decode

from . import support
from .support import FlatBus, addi, csrrs, csrrsi, csrrw, jal, lui, lw, sw, words

# Encodings with the meaning GNU objdump gives them, taken from a compiled
# listing. Registers: ra=1 sp=2 a0=10 a4=14 a5=15.
OBJDUMP_VECTORS = [
    (0x1101, ("addi", 2, 2, 0, -32, 2)),  # addi sp,sp,-32
    (0x00757793, ("andi", 15, 10, 0, 7, 4)),  # andi a5,a0,7
    (0x1018, ("addi", 14, 2, 0, 32, 2)),  # addi a4,sp,32
    (0x078A, ("slli", 15, 15, 0, 2, 2)),  # slli a5,a5,0x2
    (0x97BA, ("add", 15, 15, 14, 0, 2)),  # add a5,a5,a4
    (0xFEA7A023, ("sw", 0, 15, 10, -32, 4)),  # sw a0,-32(a5)
    (0x4792, ("lw", 15, 2, 0, 4, 2)),  # lw a5,4(sp)
    (0x00156513, ("ori", 10, 10, 0, 1, 4)),  # ori a0,a0,1
    (0x4729, ("addi", 14, 0, 0, 10, 2)),  # li a4,10
    (0x02A7D533, ("divu", 10, 15, 10, 0, 4)),  # divu a0,a5,a0
    (0x6105, ("addi", 2, 2, 0, 32, 2)),  # addi sp,sp,32
    (0x02E7F7B3, ("remu", 15, 15, 14, 0, 4)),  # remu a5,a5,a4
    (0x953E, ("add", 10, 10, 15, 0, 2)),  # add a0,a0,a5
    (0x8082, ("jalr", 0, 1, 0, 0, 2)),  # ret
    (0x7139, ("addi", 2, 2, 0, -64, 2)),  # addi sp,sp,-64
    (0xCC3E, ("sw", 0, 2, 15, 24, 2)),  # sw a5,24(sp)
    (0x000007B7, ("lui", 15, 0, 0, 0, 4)),  # lui a5,0x0
    (0x0007A703, ("lw", 14, 15, 0, 0, 4)),  # lw a4,0(a5)
    (0xDE06, ("sw", 0, 2, 1, 60, 2)),  # sw ra,60(sp)
    (0x0705, ("addi", 14, 14, 0, 1, 2)),  # addi a4,a4,1
    (0x00E7A023, ("sw", 0, 15, 14, 0, 4)),  # sw a4,0(a5)
    (0x00000097, ("auipc", 1, 0, 0, 0, 4)),  # auipc ra,0x0
    (0x000080E7, ("jalr", 1, 1, 0, 0, 4)),  # jalr ra
    (0x50F2, ("lw", 1, 2, 0, 60, 2)),  # lw ra,60(sp)
    (0x6121, ("addi", 2, 2, 0, 64, 2)),  # addi sp,sp,64
    (0x30200073, ("mret", 0, 0, 0, 0, 4)),  # mret
    (0x100002B7, ("lui", 5, 0, 0, 0x10000000, 4)),  # lui t0,0x10000
    (0x08028067, ("jalr", 0, 5, 0, 128, 4)),  # jr 128(t0)
]


class Decoder(unittest.TestCase):
    def test_matches_objdump_on_known_encodings(self):
        for word, expected in OBJDUMP_VECTORS:
            with self.subTest(word=hex(word)):
                self.assertEqual(decode(word & 0xFFFF, word >> 16), expected)

    def test_all_zero_and_all_ones_parcels_are_illegal(self):
        for parcel in (0x0000, 0xFFFF):
            with self.assertRaises(IllegalInstruction):
                decode(parcel, 0xFFFF)

    def test_rv64_and_float_compressed_forms_are_illegal(self):
        for parcel in (
            0x2000,
            0x6000,
            0xA000,
            0xE000,  # c.fld, c.flw, c.fsd, c.fsw
            0x9C01,  # c.subw
            0x1002,
        ):  # c.slli with shamt[5]
            with self.subTest(parcel=hex(parcel)), self.assertRaises(IllegalInstruction):
                decode(parcel)

    def test_branch_and_jump_offsets(self):
        self.assertEqual(decode(jal(1, -8) & 0xFFFF, jal(1, -8) >> 16), ("jal", 1, 0, 0, -8, 4))
        self.assertEqual(decode(jal(0, 2046) & 0xFFFF, jal(0, 2046) >> 16), ("jal", 0, 0, 0, 2046, 4))
        self.assertEqual(decode(0xBFFD), ("jal", 0, 0, 0, -2, 2))  # c.j .-2
        self.assertEqual(decode(0xDFE5), ("beq", 0, 15, 0, -8, 2))  # c.beqz a5,.-8
        self.assertEqual(decode(0xFFE5), ("bne", 0, 15, 0, -8, 2))  # c.bnez a5,.-8


class Arithmetic(unittest.TestCase):
    def run_op(self, op, a, b):
        cpu = Cpu(FlatBus(b""))
        cpu.x[5], cpu.x[6] = a & rv32.MASK, b & rv32.MASK
        rv32.HANDLERS[op](cpu, 7, 5, 6, 0, 0, 4)
        return cpu.x[7]

    def test_division_by_zero(self):
        self.assertEqual(self.run_op("div", 7, 0), 0xFFFFFFFF)
        self.assertEqual(self.run_op("divu", 7, 0), 0xFFFFFFFF)
        self.assertEqual(self.run_op("rem", -7, 0), (-7) & rv32.MASK)
        self.assertEqual(self.run_op("remu", 7, 0), 7)

    def test_signed_overflow(self):
        self.assertEqual(self.run_op("div", -0x80000000, -1), 0x80000000)
        self.assertEqual(self.run_op("rem", -0x80000000, -1), 0)

    def test_division_truncates_toward_zero(self):
        self.assertEqual(self.run_op("div", -7, 2), (-3) & rv32.MASK)
        self.assertEqual(self.run_op("rem", -7, 2), (-1) & rv32.MASK)
        self.assertEqual(self.run_op("div", 7, -2), (-3) & rv32.MASK)
        self.assertEqual(self.run_op("rem", 7, -2), 1)
        self.assertEqual(self.run_op("divu", 0xFFFFFFFE, 2), 0x7FFFFFFF)

    def test_multiply_high(self):
        self.assertEqual(self.run_op("mul", 0x10000, 0x10000), 0)
        self.assertEqual(self.run_op("mulhu", 0xFFFFFFFF, 0xFFFFFFFF), 0xFFFFFFFE)
        self.assertEqual(self.run_op("mulh", -1, -1), 0)
        self.assertEqual(self.run_op("mulh", -2, 3), 0xFFFFFFFF)
        self.assertEqual(self.run_op("mulhsu", -1, 0xFFFFFFFF), 0xFFFFFFFF)

    def test_shifts_and_compares(self):
        self.assertEqual(self.run_op("sra", -16, 2), (-4) & rv32.MASK)
        self.assertEqual(self.run_op("srl", -16, 2), 0x3FFFFFFC)
        self.assertEqual(self.run_op("sll", 1, 33), 2)  # shift amount uses the low 5 bits
        self.assertEqual(self.run_op("slt", -1, 1), 1)
        self.assertEqual(self.run_op("sltu", -1, 1), 0)

    def test_x0_stays_zero(self):
        cpu = Cpu(FlatBus(b""))
        cpu.x[5] = 9
        rv32.HANDLERS["addi"](cpu, 0, 5, 0, 1, 0, 4)
        self.assertEqual(cpu.x[0], 0)


class Traps(unittest.TestCase):
    HALT = 0x7FC

    def cpu_for(self, *program):
        bus = FlatBus(words(*program))
        return Cpu(bus), bus

    def test_mtvec_is_forced_vectored_and_256_byte_aligned(self):
        cpu, _ = self.cpu_for(
            lui(5, 0x10000),
            addi(5, 5, 0x7FE),
            csrrw(0, rv32.CSR_MTVEC, 5),
            csrrs(6, rv32.CSR_MTVEC, 0),
            jal(0, self.HALT - 16),
        )
        self.assertEqual(cpu.mtvec, 0x00000001)  # reset value for a boot address of 0
        cpu.run(self.HALT, 100)
        self.assertEqual(cpu.x[6], 0x10000701)

    def test_interrupt_entry_and_return(self):
        # 0x00: enable the timer interrupt, then spin; the handler at 4*7 returns with mret.
        program = [
            addi(5, 0, 0x80),
            csrrw(0, rv32.CSR_MIE, 5),
            csrrsi(0, rv32.CSR_MSTATUS, 8),
            addi(6, 6, 1),
            jal(0, -4),
            0,
            0,
            addi(7, 7, 1),
            support.MRET,
        ]  # 0x1C: timer vector
        cpu, bus = self.cpu_for(*program)
        cpu.run(0x0C, 100)  # up to the spin loop, interrupts enabled
        bus.mip = 1 << 7
        cpu.run(0x20, 100)  # into the handler, before mret
        self.assertEqual(cpu.mcause, 0x80000007)
        self.assertEqual(cpu.mepc, 0x0C)
        self.assertEqual((cpu.mstatus_mie, cpu.mstatus_mpie, cpu.irq_depth), (0, 1, 1))
        bus.mip = 0
        cpu.run(0x10, 100)  # mret, then one more instruction of the loop
        self.assertEqual((cpu.mstatus_mie, cpu.irq_depth, cpu.max_irq_depth), (1, 0, 1))
        self.assertEqual(cpu.x[7], 1)
        self.assertEqual(cpu.irq_taken, {7: 1})

    def test_no_interrupt_while_globally_disabled(self):
        cpu, bus = self.cpu_for(addi(5, 0, 0x80), csrrw(0, rv32.CSR_MIE, 5), addi(6, 6, 1), jal(0, self.HALT - 12))
        bus.mip = 1 << 7
        cpu.run(self.HALT, 100)
        self.assertEqual(cpu.irq_taken, {})

    def test_fast_interrupts_win_lowest_index_first(self):
        cpu, _ = self.cpu_for()
        for pending, cause in (
            ((1 << 7) | (1 << 16) | (1 << 17), 16),
            ((1 << 7) | (1 << 17), 17),
            ((1 << 7) | (1 << 11) | (1 << 3), 11),
            ((1 << 7) | (1 << 3), 3),
            (1 << 7, 7),
        ):
            cpu.pc = 0x100
            cpu.take_interrupt(pending)
            self.assertEqual(cpu.mcause & 0x3F, cause)
            self.assertEqual(cpu.pc, 4 * cause)

    def test_wfi_asks_the_bus_even_with_interrupts_globally_disabled(self):
        cpu, bus = self.cpu_for(support.WFI, jal(0, self.HALT - 4))
        cpu.run(self.HALT, 100)
        self.assertEqual(bus.waits, 1)

    def test_synchronous_exceptions_end_the_run(self):
        cases = (
            ([support.ECALL], "ecall"),
            ([0x00100073], "ebreak"),
            ([0x00000000], "illegal-instruction"),
            ([csrrs(5, 0xF11, 0)], "illegal-instruction"),
        )
        for program, kind in cases:
            cpu, _ = self.cpu_for(*program)
            with self.subTest(kind=kind), self.assertRaises(Fault) as caught:
                cpu.run(self.HALT, 100)
            self.assertEqual(caught.exception.kind, kind)
            self.assertEqual(caught.exception.pc, 0)

    def test_instruction_budget(self):
        cpu, _ = self.cpu_for(jal(0, 0))
        with self.assertRaises(Fault) as caught:
            cpu.run(self.HALT, 50)
        self.assertEqual(caught.exception.kind, "limit")

    def test_stack_pointer_low_water_mark(self):
        # sp = 0x800, then -32, then +32: tracked only once it lands in the window.
        cpu, _ = self.cpu_for(
            lui(2, 1),
            addi(2, 2, -2048),
            addi(2, 2, -32),
            sw(0, 2, 0),
            lw(5, 2, 0),
            addi(2, 2, 32),
            jal(0, self.HALT - 24),
        )
        cpu.sp_window = (0x400, 0x800)
        cpu.run(self.HALT, 100)
        self.assertTrue(cpu.sp_armed)
        self.assertEqual(cpu.min_sp, 0x800 - 32)


if __name__ == "__main__":
    unittest.main()
