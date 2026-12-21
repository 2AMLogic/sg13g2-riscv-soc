"""RV32IMC + Zicsr decoder and a machine-mode CPU model.

The model follows the CVE2 core at the pinned commit (openhwgroup/cve2
d7f2156) where the workload can observe the difference:

- ``mtvec`` is written as ``{wdata[31:8], 6'b0, 2'b01}``: vectored, base
  aligned to 256 bytes (``rtl/cve2_cs_registers.sv:520-521``).
- An interrupt is taken when ``mstatus.MIE`` is set and ``mip & mie`` is not
  zero; fast interrupts win, lowest index first, then external, software and
  timer (``rtl/cve2_controller.sv:321-335, 524-535``).
- ``wfi`` wakes on ``mip & mie`` whatever ``mstatus.MIE`` is
  (``rtl/cve2_cs_registers.sv:771-772``).

It is an instruction-level model, not a cycle model of CVE2. The cycle costs
below are approximations; they set only where in the program an interrupt
lands, which the harness varies on purpose.

A synchronous exception is never entered: it ends the run with a Fault,
because for a footprint measurement any exception is a failed run.
"""

MASK = 0xFFFFFFFF

# Extra cycles on top of one per instruction.
COST_MEM = 1
COST_JUMP = 1
COST_BRANCH_TAKEN = 2
COST_MUL = 2
COST_DIV = 36
COST_TRAP = 2

MIE_WRITABLE = 0xFFFF0888  # MSIE, MTIE, MEIE and the 16 fast interrupts
MISA = 0x40001104  # RV32IMC

CSR_MSTATUS = 0x300
CSR_MISA = 0x301
CSR_MIE = 0x304
CSR_MTVEC = 0x305
CSR_MSCRATCH = 0x340
CSR_MEPC = 0x341
CSR_MCAUSE = 0x342
CSR_MTVAL = 0x343
CSR_MIP = 0x344


class Fault(Exception):
    """A condition that ends the run: an exception, a bus error or a harness limit."""

    def __init__(self, kind, message, pc=None, addr=None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.pc = pc
        self.addr = addr

    def as_dict(self):
        return {
            "kind": self.kind,
            "message": self.message,
            "pc": None if self.pc is None else f"{self.pc:#010x}",
            "address": None if self.addr is None else f"{self.addr:#010x}",
        }


class IllegalInstruction(Exception):
    pass


def sext(value, bits):
    sign = 1 << (bits - 1)
    return (value & (sign - 1)) - (value & sign)


def _signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


# ---- decoding --------------------------------------------------------------
# A decoded instruction is (op, rd, rs1, rs2, imm, size). Compressed
# instructions decode to the base instruction they expand to.

_BRANCH = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
_LOAD = {0: "lb", 1: "lh", 2: "lw", 4: "lbu", 5: "lhu"}
_STORE = {0: "sb", 1: "sh", 2: "sw"}
_OP_IMM = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
_OP = {0: "add", 1: "sll", 2: "slt", 3: "sltu", 4: "xor", 5: "srl", 6: "or", 7: "and"}
_OP_M = {0: "mul", 1: "mulh", 2: "mulhsu", 3: "mulhu", 4: "div", 5: "divu", 6: "rem", 7: "remu"}
_CSR = {1: "csrrw", 2: "csrrs", 3: "csrrc", 5: "csrrwi", 6: "csrrsi", 7: "csrrci"}
_SYSTEM = {0x00000073: "ecall", 0x00100073: "ebreak", 0x30200073: "mret", 0x10500073: "wfi"}


def decode32(w):
    opcode = w & 0x7F
    rd = (w >> 7) & 31
    f3 = (w >> 12) & 7
    rs1 = (w >> 15) & 31
    rs2 = (w >> 20) & 31
    f7 = w >> 25

    if opcode == 0x37:
        return ("lui", rd, 0, 0, w & 0xFFFFF000, 4)
    if opcode == 0x17:
        return ("auipc", rd, 0, 0, w & 0xFFFFF000, 4)
    if opcode == 0x6F:
        imm = ((w >> 31) << 20) | (((w >> 12) & 0xFF) << 12) | (((w >> 20) & 1) << 11) | (((w >> 21) & 0x3FF) << 1)
        return ("jal", rd, 0, 0, sext(imm, 21), 4)
    if opcode == 0x67 and f3 == 0:
        return ("jalr", rd, rs1, 0, sext(w >> 20, 12), 4)
    if opcode == 0x63 and f3 in _BRANCH:
        imm = ((w >> 31) << 12) | (((w >> 7) & 1) << 11) | (((w >> 25) & 0x3F) << 5) | (((w >> 8) & 0xF) << 1)
        return (_BRANCH[f3], 0, rs1, rs2, sext(imm, 13), 4)
    if opcode == 0x03 and f3 in _LOAD:
        return (_LOAD[f3], rd, rs1, 0, sext(w >> 20, 12), 4)
    if opcode == 0x23 and f3 in _STORE:
        return (_STORE[f3], 0, rs1, rs2, sext((f7 << 5) | rd, 12), 4)
    if opcode == 0x13:
        if f3 in _OP_IMM:
            return (_OP_IMM[f3], rd, rs1, 0, sext(w >> 20, 12), 4)
        if f3 == 1 and f7 == 0:
            return ("slli", rd, rs1, 0, rs2, 4)
        if f3 == 5 and f7 == 0:
            return ("srli", rd, rs1, 0, rs2, 4)
        if f3 == 5 and f7 == 0x20:
            return ("srai", rd, rs1, 0, rs2, 4)
    if opcode == 0x33:
        if f7 == 0:
            return (_OP[f3], rd, rs1, rs2, 0, 4)
        if f7 == 0x20 and f3 == 0:
            return ("sub", rd, rs1, rs2, 0, 4)
        if f7 == 0x20 and f3 == 5:
            return ("sra", rd, rs1, rs2, 0, 4)
        if f7 == 1:
            return (_OP_M[f3], rd, rs1, rs2, 0, 4)
    if opcode == 0x0F and f3 in (0, 1):
        return ("fence", 0, 0, 0, 0, 4)
    if opcode == 0x73:
        if w in _SYSTEM:
            return (_SYSTEM[w], 0, 0, 0, 0, 4)
        if f3 in _CSR:
            # rs1 is a register for csrrw/s/c and a 5-bit immediate for the *i forms.
            return (_CSR[f3], rd, rs1, 0, w >> 20, 4)
    raise IllegalInstruction(f"{w:#010x}")


def decode16(c):
    quadrant = c & 3
    f3 = (c >> 13) & 7
    rd = (c >> 7) & 31  # also rs1 in the full-register forms
    rs2 = (c >> 2) & 31
    rdp = ((c >> 2) & 7) + 8  # rd' / rs2'
    rs1p = ((c >> 7) & 7) + 8  # rs1' / rd'
    imm6 = sext(((c >> 7) & 0x20) | ((c >> 2) & 0x1F), 6)

    if quadrant == 0:
        if f3 == 0:
            imm = (((c >> 11) & 3) << 4) | (((c >> 7) & 0xF) << 6) | (((c >> 6) & 1) << 2) | (((c >> 5) & 1) << 3)
            if imm:
                return ("addi", rdp, 2, 0, imm, 2)  # c.addi4spn
        elif f3 in (2, 6):
            imm = (((c >> 10) & 7) << 3) | (((c >> 6) & 1) << 2) | (((c >> 5) & 1) << 6)
            if f3 == 2:
                return ("lw", rdp, rs1p, 0, imm, 2)  # c.lw
            return ("sw", 0, rs1p, rdp, imm, 2)  # c.sw
    elif quadrant == 1:
        if f3 == 0:
            return ("addi", rd, rd, 0, imm6, 2)  # c.addi / c.nop
        if f3 in (1, 5):
            imm = (
                (((c >> 12) & 1) << 11)
                | (((c >> 11) & 1) << 4)
                | (((c >> 9) & 3) << 8)
                | (((c >> 8) & 1) << 10)
                | (((c >> 7) & 1) << 6)
                | (((c >> 6) & 1) << 7)
                | (((c >> 3) & 7) << 1)
                | (((c >> 2) & 1) << 5)
            )
            return ("jal", 1 if f3 == 1 else 0, 0, 0, sext(imm, 12), 2)  # c.jal / c.j
        if f3 == 2:
            return ("addi", rd, 0, 0, imm6, 2)  # c.li
        if f3 == 3:
            if rd == 2:
                imm = (
                    (((c >> 12) & 1) << 9)
                    | (((c >> 6) & 1) << 4)
                    | (((c >> 5) & 1) << 6)
                    | (((c >> 3) & 3) << 7)
                    | (((c >> 2) & 1) << 5)
                )
                if imm:
                    return ("addi", 2, 2, 0, sext(imm, 10), 2)  # c.addi16sp
            elif imm6:
                return ("lui", rd, 0, 0, (imm6 << 12) & MASK, 2)  # c.lui
        elif f3 == 4:
            kind = (c >> 10) & 3
            shamt = ((c >> 7) & 0x20) | ((c >> 2) & 0x1F)
            if kind == 0 and shamt < 32:
                return ("srli", rs1p, rs1p, 0, shamt, 2)
            if kind == 1 and shamt < 32:
                return ("srai", rs1p, rs1p, 0, shamt, 2)
            if kind == 2:
                return ("andi", rs1p, rs1p, 0, imm6, 2)
            if kind == 3 and not (c >> 12) & 1:
                return (("sub", "xor", "or", "and")[(c >> 5) & 3], rs1p, rs1p, rdp, 0, 2)
        elif f3 in (6, 7):
            imm = (
                (((c >> 12) & 1) << 8)
                | (((c >> 10) & 3) << 3)
                | (((c >> 5) & 3) << 6)
                | (((c >> 3) & 3) << 1)
                | (((c >> 2) & 1) << 5)
            )
            return ("beq" if f3 == 6 else "bne", 0, rs1p, 0, sext(imm, 9), 2)  # c.beqz / c.bnez
    elif quadrant == 2:
        bit12 = (c >> 12) & 1
        if f3 == 0 and not bit12:
            return ("slli", rd, rd, 0, rs2, 2)  # c.slli
        if f3 == 2 and rd:
            imm = (bit12 << 5) | (((c >> 4) & 7) << 2) | (((c >> 2) & 3) << 6)
            return ("lw", rd, 2, 0, imm, 2)  # c.lwsp
        if f3 == 4:
            if not bit12:
                if rs2 == 0:
                    if rd:
                        return ("jalr", 0, rd, 0, 0, 2)  # c.jr
                else:
                    return ("add", rd, 0, rs2, 0, 2)  # c.mv
            elif rs2 == 0:
                if rd == 0:
                    return ("ebreak", 0, 0, 0, 0, 2)
                return ("jalr", 1, rd, 0, 0, 2)  # c.jalr
            else:
                return ("add", rd, rd, rs2, 0, 2)  # c.add
        if f3 == 6:
            imm = (((c >> 9) & 0xF) << 2) | (((c >> 7) & 3) << 6)
            return ("sw", 0, 2, rs2, imm, 2)  # c.swsp
    raise IllegalInstruction(f"{c:#06x}")


def decode(parcel_lo, parcel_hi=0):
    """Decode from one or two 16-bit parcels."""
    if parcel_lo & 3 == 3:
        return decode32(parcel_lo | (parcel_hi << 16))
    return decode16(parcel_lo)


# ---- execution -------------------------------------------------------------
# Each handler takes (cpu, rd, rs1, rs2, imm, pc, size) and returns the next pc.


def _op_lui(c, rd, rs1, rs2, imm, pc, size):
    if rd:
        c.x[rd] = imm
    return pc + size


def _op_auipc(c, rd, rs1, rs2, imm, pc, size):
    if rd:
        c.x[rd] = (pc + imm) & MASK
    return pc + size


def _op_jal(c, rd, rs1, rs2, imm, pc, size):
    if rd:
        c.x[rd] = pc + size
    c.cycles += COST_JUMP
    return (pc + imm) & MASK


def _op_jalr(c, rd, rs1, rs2, imm, pc, size):
    target = (c.x[rs1] + imm) & 0xFFFFFFFE
    if rd:
        c.x[rd] = pc + size
    c.cycles += COST_JUMP
    return target


def _branch(test):
    def op(c, rd, rs1, rs2, imm, pc, size):
        if test(c.x[rs1], c.x[rs2]):
            c.cycles += COST_BRANCH_TAKEN
            return (pc + imm) & MASK
        return pc + size

    return op


def _load(nbytes, signed):
    bits = 8 * nbytes

    def op(c, rd, rs1, rs2, imm, pc, size):
        value = c.bus.read((c.x[rs1] + imm) & MASK, nbytes)
        if signed:
            value = sext(value, bits) & MASK
        if rd:
            c.x[rd] = value
        c.cycles += COST_MEM
        return pc + size

    return op


def _store(nbytes):
    mask = (1 << (8 * nbytes)) - 1

    def op(c, rd, rs1, rs2, imm, pc, size):
        c.bus.write((c.x[rs1] + imm) & MASK, nbytes, c.x[rs2] & mask)
        c.cycles += COST_MEM
        return pc + size

    return op


def _imm_op(fn):
    def op(c, rd, rs1, rs2, imm, pc, size):
        if rd:
            c.x[rd] = fn(c.x[rs1], imm) & MASK
        return pc + size

    return op


def _reg_op(fn, cost=0):
    def op(c, rd, rs1, rs2, imm, pc, size):
        if rd:
            c.x[rd] = fn(c.x[rs1], c.x[rs2]) & MASK
        c.cycles += cost
        return pc + size

    return op


def _div(a, b):
    a, b = _signed(a), _signed(b)
    if b == 0:
        return -1
    if a == -0x80000000 and b == -1:
        return a
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def _rem(a, b):
    a, b = _signed(a), _signed(b)
    if b == 0:
        return a
    if a == -0x80000000 and b == -1:
        return 0
    r = abs(a) % abs(b)
    return -r if a < 0 else r


def _csr(mode, immediate):
    def op(c, rd, rs1, rs2, imm, pc, size):
        source = rs1 if immediate else c.x[rs1]
        old = c.csr_read(imm, pc)
        # csrrs/csrrc with a zero source register (or zero immediate) do not write.
        if mode == "w":
            c.csr_write(imm, source, pc)
        elif rs1:
            c.csr_write(imm, (old | source) if mode == "s" else (old & ~source & MASK), pc)
        if rd:
            c.x[rd] = old
        return pc + size

    return op


def _op_fence(c, rd, rs1, rs2, imm, pc, size):
    return pc + size


def _op_ecall(c, rd, rs1, rs2, imm, pc, size):
    raise Fault("ecall", "environment call", pc=pc)


def _op_ebreak(c, rd, rs1, rs2, imm, pc, size):
    raise Fault("ebreak", "breakpoint", pc=pc)


def _op_mret(c, rd, rs1, rs2, imm, pc, size):
    c.mstatus_mie = c.mstatus_mpie
    c.mstatus_mpie = 1
    if c.irq_depth:
        c.irq_depth -= 1
    c.cycles += COST_JUMP
    return c.mepc


def _op_wfi(c, rd, rs1, rs2, imm, pc, size):
    c.bus.wait_for_interrupt()
    return pc + size


HANDLERS = {
    "lui": _op_lui,
    "auipc": _op_auipc,
    "jal": _op_jal,
    "jalr": _op_jalr,
    "beq": _branch(lambda a, b: a == b),
    "bne": _branch(lambda a, b: a != b),
    "blt": _branch(lambda a, b: _signed(a) < _signed(b)),
    "bge": _branch(lambda a, b: _signed(a) >= _signed(b)),
    "bltu": _branch(lambda a, b: a < b),
    "bgeu": _branch(lambda a, b: a >= b),
    "lb": _load(1, True),
    "lh": _load(2, True),
    "lw": _load(4, False),
    "lbu": _load(1, False),
    "lhu": _load(2, False),
    "sb": _store(1),
    "sh": _store(2),
    "sw": _store(4),
    "addi": _imm_op(lambda a, i: a + i),
    "slti": _imm_op(lambda a, i: int(_signed(a) < i)),
    "sltiu": _imm_op(lambda a, i: int(a < (i & MASK))),
    "xori": _imm_op(lambda a, i: a ^ (i & MASK)),
    "ori": _imm_op(lambda a, i: a | (i & MASK)),
    "andi": _imm_op(lambda a, i: a & (i & MASK)),
    "slli": _imm_op(lambda a, i: a << i),
    "srli": _imm_op(lambda a, i: a >> i),
    "srai": _imm_op(lambda a, i: _signed(a) >> i),
    "add": _reg_op(lambda a, b: a + b),
    "sub": _reg_op(lambda a, b: a - b),
    "sll": _reg_op(lambda a, b: a << (b & 31)),
    "slt": _reg_op(lambda a, b: int(_signed(a) < _signed(b))),
    "sltu": _reg_op(lambda a, b: int(a < b)),
    "xor": _reg_op(lambda a, b: a ^ b),
    "srl": _reg_op(lambda a, b: a >> (b & 31)),
    "sra": _reg_op(lambda a, b: _signed(a) >> (b & 31)),
    "or": _reg_op(lambda a, b: a | b),
    "and": _reg_op(lambda a, b: a & b),
    "mul": _reg_op(lambda a, b: a * b, COST_MUL),
    "mulh": _reg_op(lambda a, b: (_signed(a) * _signed(b)) >> 32, COST_MUL),
    "mulhsu": _reg_op(lambda a, b: (_signed(a) * b) >> 32, COST_MUL),
    "mulhu": _reg_op(lambda a, b: (a * b) >> 32, COST_MUL),
    "div": _reg_op(_div, COST_DIV),
    "divu": _reg_op(lambda a, b: a // b if b else MASK, COST_DIV),
    "rem": _reg_op(_rem, COST_DIV),
    "remu": _reg_op(lambda a, b: a % b if b else a, COST_DIV),
    "csrrw": _csr("w", False),
    "csrrs": _csr("s", False),
    "csrrc": _csr("c", False),
    "csrrwi": _csr("w", True),
    "csrrsi": _csr("s", True),
    "csrrci": _csr("c", True),
    "fence": _op_fence,
    "ecall": _op_ecall,
    "ebreak": _op_ebreak,
    "mret": _op_mret,
    "wfi": _op_wfi,
}


class Cpu:
    """Machine-mode RV32IMC hart.

    ``bus`` provides ``fetch16(addr)``, ``read(addr, nbytes)``,
    ``write(addr, nbytes, value)``, ``wait_for_interrupt()``, ``run_events()``,
    and the attributes ``mip`` and ``next_event``.
    """

    def __init__(self, bus, reset_pc=0, sp_window=(0, 0)):
        self.bus = bus
        self.x = [0] * 32
        self.pc = reset_pc
        self.cycles = 0
        self.instret = 0
        self.mstatus_mie = 0
        self.mstatus_mpie = 0
        self.mie = 0
        self.mtvec = (reset_pc & 0xFFFFFF00) | 1
        self.mscratch = 0
        self.mepc = 0
        self.mcause = 0
        self.mtval = 0
        self.irq_depth = 0
        self.max_irq_depth = 0
        self.irq_taken = {}
        self.cache = {}
        # The stack pointer is tracked from the first time it lands in this window.
        self.sp_window = sp_window
        self.sp_armed = False
        self.min_sp = 1 << 32

    # -- CSRs --

    def csr_read(self, csr, pc):
        if csr == CSR_MSTATUS:
            return (self.mstatus_mie << 3) | (self.mstatus_mpie << 7) | (3 << 11)
        if csr == CSR_MISA:
            return MISA
        if csr == CSR_MIE:
            return self.mie
        if csr == CSR_MTVEC:
            return self.mtvec
        if csr == CSR_MSCRATCH:
            return self.mscratch
        if csr == CSR_MEPC:
            return self.mepc
        if csr == CSR_MCAUSE:
            return self.mcause
        if csr == CSR_MTVAL:
            return self.mtval
        if csr == CSR_MIP:
            return self.bus.mip
        raise Fault("illegal-instruction", f"access to CSR {csr:#05x}, which the harness does not model", pc=pc)

    def csr_write(self, csr, value, pc):
        value &= MASK
        if csr == CSR_MSTATUS:
            self.mstatus_mie = (value >> 3) & 1
            self.mstatus_mpie = (value >> 7) & 1
        elif csr == CSR_MIE:
            self.mie = value & MIE_WRITABLE
        elif csr == CSR_MTVEC:
            self.mtvec = (value & 0xFFFFFF00) | 1
        elif csr == CSR_MSCRATCH:
            self.mscratch = value
        elif csr == CSR_MEPC:
            self.mepc = value & 0xFFFFFFFE
        elif csr == CSR_MCAUSE:
            self.mcause = value & 0x8000003F
        elif csr == CSR_MTVAL:
            self.mtval = value
        elif csr in (CSR_MISA, CSR_MIP):
            pass  # no writable bits
        else:
            raise Fault("illegal-instruction", f"write to CSR {csr:#05x}, which the harness does not model", pc=pc)

    # -- interrupts --

    def take_interrupt(self, pending):
        fast = pending >> 16
        if fast:
            cause = 16 + (fast & -fast).bit_length() - 1
        elif pending & (1 << 11):
            cause = 11
        elif pending & (1 << 3):
            cause = 3
        else:
            cause = 7
        self.mepc = self.pc
        self.mcause = 0x80000000 | cause
        self.mstatus_mpie = self.mstatus_mie
        self.mstatus_mie = 0
        self.pc = (self.mtvec & 0xFFFFFF00) + 4 * cause
        self.cycles += COST_TRAP
        self.irq_depth += 1
        self.max_irq_depth = max(self.max_irq_depth, self.irq_depth)
        self.irq_taken[cause] = self.irq_taken.get(cause, 0) + 1

    # -- execution --

    def decode_at(self, pc):
        if pc & 1:
            raise Fault("fetch-access", f"misaligned program counter {pc:#010x}", pc=pc, addr=pc)
        lo = self.bus.fetch16(pc)
        hi = self.bus.fetch16(pc + 2) if lo & 3 == 3 else 0
        try:
            op, rd, rs1, rs2, imm, size = decode(lo, hi)
        except IllegalInstruction as exc:
            raise Fault("illegal-instruction", f"illegal instruction {exc} at {pc:#010x}", pc=pc) from None
        return (HANDLERS[op], rd, rs1, rs2, imm, size)

    def run(self, halt_pc, max_instructions):
        """Run until the program counter reaches halt_pc."""
        bus = self.bus
        x = self.x
        cache = self.cache
        lo, hi = self.sp_window
        while True:
            if self.cycles >= bus.next_event:
                bus.run_events()
            if self.mstatus_mie:
                pending = bus.mip & self.mie
                if pending:
                    self.take_interrupt(pending)
            pc = self.pc
            if pc == halt_pc:
                return
            entry = cache.get(pc)
            if entry is None:
                entry = cache[pc] = self.decode_at(pc)
            try:
                self.pc = entry[0](self, entry[1], entry[2], entry[3], entry[4], pc, entry[5])
            except Fault as fault:
                if fault.pc is None:
                    fault.pc = pc
                raise
            self.cycles += 1
            self.instret += 1
            sp = x[2]
            if sp < self.min_sp and (self.sp_armed or lo < sp <= hi):
                self.sp_armed = True
                self.min_sp = sp
            if self.instret >= max_instructions:
                raise Fault("limit", f"no completion within {max_instructions} instructions", pc=self.pc)
