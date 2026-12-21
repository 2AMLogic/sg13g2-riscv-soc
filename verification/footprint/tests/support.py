"""Helpers shared by the tests: synthetic images, an instruction encoder, a flat bus."""

import struct

from harness import elf32
from harness.elf32 import (
    PT_LOAD,
    SHF_ALLOC,
    SHF_EXECINSTR,
    SHF_WRITE,
    SHT_NOBITS,
    SHT_PROGBITS,
    Elf,
    Section,
    Segment,
)

ISRAM_BASE = 0x1000_0000
DSRAM_BASE = 0x2000_0000


def image(code, data, bss, code_align=2, data_gap=0):
    """A synthetic linked image: code in the instruction SRAM, .data and .bss in the data SRAM.

    ``.data`` loads from the instruction SRAM right after the code, as a ROMable link does.
    """
    sections = [Section(".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, ISRAM_BASE, 0x1000, code, code_align)]
    segments = [Segment(PT_LOAD, 0x1000, ISRAM_BASE, ISRAM_BASE, code, code, 5)]
    data_addr = DSRAM_BASE + data_gap
    if data:
        sections.append(Section(".data", SHT_PROGBITS, SHF_ALLOC | SHF_WRITE, data_addr, 0x1000 + code, data, 4))
    if bss:
        sections.append(Section(".bss", SHT_NOBITS, SHF_ALLOC | SHF_WRITE, data_addr + data, 0, bss, 4))
    if data or bss:
        segments.append(Segment(PT_LOAD, 0x1000 + code, data_addr, ISRAM_BASE + code, data, data + bss, 6))
    return Elf(sections, segments, [], ISRAM_BASE)


def elf_bytes(text, text_addr, symbols=()):
    """A minimal ELF32 RISC-V executable with one loadable .text section and a symbol table."""
    names = b"\0.text\0.symtab\0.strtab\0.shstrtab\0"
    strtab = b"\0" + b"".join(name.encode() + b"\0" for name, _, _, _ in symbols)
    symtab, offset = bytes(16), 1
    for name, value, size, type_ in symbols:
        symtab += struct.pack("<IIIBBH", offset, value, size, (1 << 4) | type_, 0, 1)
        offset += len(name) + 1
    text_off = 52 + 32
    symtab_off = text_off + len(text)
    strtab_off = symtab_off + len(symtab)
    shstr_off = strtab_off + len(strtab)
    shoff = shstr_off + len(names)
    header = (
        b"\x7fELF"
        + bytes([1, 1, 1])
        + bytes(9)
        + struct.pack("<HHIIIIIHHHHHH", 2, elf32.EM_RISCV, 1, text_addr, 52, shoff, 0, 52, 32, 1, 40, 5, 4)
    )
    program = struct.pack("<IIIIIIII", PT_LOAD, text_off, text_addr, text_addr, len(text), len(text), 5, 4)

    def section(name, type_, flags, addr, off, size, link=0, info=0, align=1, entsize=0):
        return struct.pack("<IIIIIIIIII", names.index(name), type_, flags, addr, off, size, link, info, align, entsize)

    headers = (
        bytes(40)
        + section(b".text\0", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, text_addr, text_off, len(text), align=2)
        + section(b".symtab\0", elf32.SHT_SYMTAB, 0, 0, symtab_off, len(symtab), link=3, info=1, align=4, entsize=16)
        + section(b".strtab\0", 3, 0, 0, strtab_off, len(strtab))
        + section(b".shstrtab\0", 3, 0, 0, shstr_off, len(names))
    )
    return header + program + text + symtab + strtab + names + headers


# ---- a few RV32 encodings, written out from the instruction formats ----


def _i(opcode, f3, rd, rs1, imm):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opcode


def _s(f3, rs1, rs2, imm):
    return (((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | 0x23


def addi(rd, rs1, imm):
    return _i(0x13, 0, rd, rs1, imm)


def lui(rd, upper):
    return (upper << 12) | (rd << 7) | 0x37


def lw(rd, rs1, imm):
    return _i(0x03, 2, rd, rs1, imm)


def sw(rs2, rs1, imm):
    return _s(2, rs1, rs2, imm)


def sb(rs2, rs1, imm):
    return _s(0, rs1, rs2, imm)


def jal(rd, offset):
    imm = (
        (((offset >> 20) & 1) << 31)
        | (((offset >> 1) & 0x3FF) << 21)
        | (((offset >> 11) & 1) << 20)
        | (((offset >> 12) & 0xFF) << 12)
    )
    return imm | (rd << 7) | 0x6F


def csrrw(rd, csr, rs1):
    return _i(0x73, 1, rd, rs1, csr)


def csrrs(rd, csr, rs1):
    return _i(0x73, 2, rd, rs1, csr)


def csrrsi(rd, csr, uimm):
    return _i(0x73, 6, rd, uimm, csr)


MRET = 0x30200073
WFI = 0x10500073
ECALL = 0x00000073


def words(*instructions):
    return b"".join(struct.pack("<I", w) for w in instructions)


class FlatBus:
    """A bus with one flat memory and settable interrupt lines, for CPU tests."""

    def __init__(self, program, base=0):
        self.base = base
        self.memory = bytearray(program) + bytearray(4096)
        self.mip = 0
        self.next_event = 1 << 62
        self.waits = 0
        self.on_wait = None

    def fetch16(self, addr):
        offset = addr - self.base
        return self.memory[offset] | (self.memory[offset + 1] << 8)

    def read(self, addr, nbytes):
        offset = addr - self.base
        return int.from_bytes(self.memory[offset : offset + nbytes], "little")

    def write(self, addr, nbytes, value):
        offset = addr - self.base
        self.memory[offset : offset + nbytes] = value.to_bytes(nbytes, "little")

    def run_events(self):
        pass

    def wait_for_interrupt(self):
        self.waits += 1
        if self.on_wait:
            self.on_wait()
