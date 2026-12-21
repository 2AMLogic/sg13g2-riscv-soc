"""A minimal reader for 32-bit little-endian RISC-V ELF executables."""

import struct
from dataclasses import dataclass

SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_NOBITS = 8
SHF_WRITE = 0x1
SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4
PT_LOAD = 1
STT_FUNC = 2
EM_RISCV = 243


class ElfError(Exception):
    pass


@dataclass(frozen=True)
class Section:
    name: str
    type: int
    flags: int
    addr: int
    offset: int
    size: int
    align: int

    @property
    def alloc(self) -> bool:
        return bool(self.flags & SHF_ALLOC)

    @property
    def end(self) -> int:
        return self.addr + self.size


@dataclass(frozen=True)
class Segment:
    type: int
    offset: int
    vaddr: int
    paddr: int
    filesz: int
    memsz: int
    flags: int


@dataclass(frozen=True)
class Symbol:
    name: str
    value: int
    size: int
    type: int
    shndx: int


class Elf:
    def __init__(self, sections, segments, symbols, entry, data=b""):
        self.sections = list(sections)
        self.segments = list(segments)
        self.symbols = list(symbols)
        self.entry = entry
        self.data = data

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls.parse(f.read())

    @classmethod
    def parse(cls, data: bytes):
        if len(data) < 52 or data[:4] != b"\x7fELF":
            raise ElfError("not an ELF file")
        if data[4] != 1 or data[5] != 1:
            raise ElfError("not a 32-bit little-endian ELF")
        (
            _type,
            machine,
            _version,
            entry,
            phoff,
            shoff,
            _flags,
            _ehsize,
            phentsize,
            phnum,
            shentsize,
            shnum,
            shstrndx,
        ) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
        if machine != EM_RISCV:
            raise ElfError(f"not a RISC-V ELF (e_machine {machine})")

        raw = []
        for i in range(shnum):
            raw.append(struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize))

        def cstr(table_offset, index):
            end = data.index(b"\0", table_offset + index)
            return data[table_offset + index : end].decode()

        strtab = raw[shstrndx][4] if shnum else 0
        sections = [
            Section(cstr(strtab, name), type_, flags, addr, offset, size, max(align, 1))
            for (name, type_, flags, addr, offset, size, _link, _info, align, _entsize) in raw
        ]

        segments = []
        for i in range(phnum):
            (type_, offset, vaddr, paddr, filesz, memsz, flags, _align) = struct.unpack_from(
                "<IIIIIIII", data, phoff + i * phentsize
            )
            segments.append(Segment(type_, offset, vaddr, paddr, filesz, memsz, flags))

        symbols = []
        for _name, type_, _flags, _addr, offset, size, link, _info, _align, entsize in raw:
            if type_ != SHT_SYMTAB:
                continue
            names = raw[link][4]
            for off in range(offset, offset + size, entsize or 16):
                name, value, sym_size, info, _other, shndx = struct.unpack_from("<IIIBBH", data, off)
                symbols.append(Symbol(cstr(names, name), value, sym_size, info & 0xF, shndx))
        return cls(sections, segments, symbols, entry, data)

    def section(self, name):
        for section in self.sections:
            if section.name == name:
                return section
        return None

    def contents(self, section: Section) -> bytes:
        if section.type == SHT_NOBITS:
            return bytes(section.size)
        return self.data[section.offset : section.offset + section.size]

    def symbol(self, name):
        for symbol in self.symbols:
            if symbol.name == name:
                return symbol
        return None

    def address_of(self, name) -> int:
        symbol = self.symbol(name)
        if symbol is None:
            raise ElfError(f"symbol {name} not found")
        return symbol.value

    def functions(self):
        return [s for s in self.symbols if s.type == STT_FUNC and s.name]

    def load_address(self, section: Section) -> int:
        """Where the section's bytes are loaded from (LMA); its VMA if not file-backed."""
        if section.type == SHT_NOBITS:
            return section.addr
        for seg in self.segments:
            if seg.type != PT_LOAD:
                continue
            if seg.offset <= section.offset and section.offset + section.size <= seg.offset + seg.filesz:
                return seg.paddr + (section.offset - seg.offset)
        return section.addr

    def read_word(self, addr: int) -> int:
        """A 32-bit word at a runtime address inside a file-backed section."""
        for section in self.sections:
            if section.alloc and section.type != SHT_NOBITS and section.addr <= addr and addr + 4 <= section.end:
                off = section.offset + (addr - section.addr)
                return struct.unpack_from("<I", self.data, off)[0]
        raise ElfError(f"no file-backed section holds address {addr:#010x}")
