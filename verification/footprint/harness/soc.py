"""A register-level model of the proposed SoC around the CPU model.

The memories have exactly the proposed sizes. An access that leaves a region,
by one byte or by a megabyte, ends the run with a Fault that names the
address: nothing aliases and nothing is silently provided. That is what lets
this harness see a region overflow that a larger test RAM would hide.

Peripheral behaviour follows the register tables of ``spec/soc.md`` at the
PR #9 head (see memmap.SPEC_SOURCE). It is not derived from RTL: no SoC RTL is
pinned in this repository yet.
"""

import heapq

from . import memmap
from .elf32 import PT_LOAD
from .memmap import DSRAM, ISRAM, ROM
from .rv32 import Cpu, Fault

NEVER = 1 << 62
POWER_UP_FILL = 0xA5  # SRAM contents are unspecified at power-up; make reliance on zero visible

TOUCH_READ = 1
TOUCH_WRITE = 2


def describe_address(addr):
    """Say where an address falls relative to the memory map."""
    for region in (ROM, ISRAM, DSRAM):
        if region.contains(addr):
            return f"{addr:#010x} is inside the {region.noun}"
    region = memmap.region_for(addr)
    if region is not None:
        past = addr - region.end
        where = "the first byte" if past == 0 else f"{past} bytes"
        return (
            f"{addr:#010x} is {where} past the end of the {region.noun} "
            f"({region.base:#010x}-{region.end - 1:#010x}, {region.size} bytes)"
        )
    return f"{addr:#010x} is unmapped"


class Uart:
    """UART page: DATA, STATUS, CTRL, DIV. One holding register each way, no FIFO."""

    def __init__(self, soc):
        self.soc = soc
        self.div = memmap.UART_DIV_RESET
        self.ctrl = 0
        self.hold = None  # TX holding register
        self.shift = None  # TX shifter
        self.rx_data = 0
        self.rx_valid = False
        self.overrun = False
        self.frame_err = False
        self.dropped_writes = 0
        self.overruns = 0

    def frame_cycles(self):
        return 10 * (self.div + 1)  # start + 8 data + stop

    def read(self, offset):
        if offset == 0x0:
            self.rx_valid = False
            return self.rx_data
        if offset == 0x4:
            return (
                int(self.hold is not None)
                | (self.rx_valid << 1)
                | (self.overrun << 2)
                | (self.frame_err << 3)
                | (int(self.shift is not None) << 4)
            )
        if offset == 0x8:
            return self.ctrl
        return self.div

    def write(self, offset, value):
        if offset == 0x0:
            if self.hold is not None:
                self.dropped_writes += 1  # a write while TX_BUSY is silently dropped
                return
            self.hold = value & 0xFF
            if self.shift is None:
                self.soc.schedule(self.soc.cpu.cycles + 1, self._load_shifter)
        elif offset == 0x4:
            if value & 0x4:
                self.overrun = False
            if value & 0x8:
                self.frame_err = False
        elif offset == 0x8:
            self.ctrl = value & 0x3
        else:
            self.div = value & 0xFFFF

    def _load_shifter(self, when):
        if self.shift is None and self.hold is not None:
            self.shift, self.hold = self.hold, None
            self.soc.schedule(when + self.frame_cycles(), self._shift_done)

    def _shift_done(self, when):
        byte, self.shift = self.shift, None
        self.soc.host.receive(byte, when)
        self._load_shifter(when)

    def deliver(self, byte):
        """A byte from the host has been fully received."""
        if self.rx_valid:
            self.overrun = True
            self.overruns += 1
        else:
            self.rx_data = byte
            self.rx_valid = True

    def irq(self):
        return bool((self.ctrl & 1 and self.hold is None) or (self.ctrl & 2 and self.rx_valid))

    def idle(self):
        return self.hold is None and self.shift is None


class Gpio:
    """GPIO page: OUT, DIR, IN, IRQ_EN, IRQ_PEND (16 bits, as proposed)."""

    def __init__(self, soc, external=0x5A00):
        self.soc = soc
        self.out = 0
        self.dir = 0
        self.irq_en = 0
        self.irq_pend = 0
        self.external = external  # what the outside drives onto input pins
        self.bit0_toggles = []  # cycle of each change of OUT bit 0

    def pins(self):
        return ((self.out & self.dir) | (self.external & ~self.dir)) & 0xFFFF

    def read(self, offset):
        return (self.out, self.dir, self.pins(), self.irq_en, self.irq_pend)[offset >> 2]

    def write(self, offset, value):
        value &= 0xFFFF
        before = self.pins()
        if offset == 0x0:
            if (value ^ self.out) & 1:
                self.bit0_toggles.append(self.soc.cpu.cycles)
            self.out = value
        elif offset == 0x4:
            self.dir = value
        elif offset == 0xC:
            self.irq_en = value
        elif offset == 0x10:
            self.irq_pend &= ~value
        self.irq_pend |= self.pins() & ~before  # rising edges are sticky

    def irq(self):
        return bool(self.irq_pend & self.irq_en)


class Timer:
    """Machine timer page: 64-bit mtime, incrementing every clock, and mtimecmp."""

    def __init__(self, soc):
        self.soc = soc
        self.offset = 0  # mtime = cycles + offset
        self.mtimecmp = (1 << 64) - 1
        self.line = False
        self._generation = 0

    def mtime(self):
        return (self.soc.cpu.cycles + self.offset) & ((1 << 64) - 1)

    def read(self, offset):
        value = self.mtime() if offset < 0x8 else self.mtimecmp
        return (value >> 32) & 0xFFFFFFFF if offset & 0x4 else value & 0xFFFFFFFF

    def write(self, offset, value):
        shift = 32 if offset & 0x4 else 0
        mask = 0xFFFFFFFF << shift
        if offset < 0x8:
            new = (self.mtime() & ~mask) | (value << shift)
            self.offset = new - self.soc.cpu.cycles
        else:
            self.mtimecmp = (self.mtimecmp & ~mask) | (value << shift)
        self._rearm()

    def _rearm(self):
        self._generation += 1
        now = self.mtime()
        self.line = now >= self.mtimecmp
        if not self.line:
            generation = self._generation
            self.soc.schedule(self.soc.cpu.cycles + (self.mtimecmp - now), lambda when: self._match(generation))

    def _match(self, generation):
        if generation == self._generation:
            self.line = True


class Host:
    """The far end of the UART: sends command bursts and collects the transcript.

    A burst is sent after the prompts of the previous one have all arrived,
    ``gap`` cycles later; its bytes go back to back at the UART's bit rate.
    """

    PROMPT = b"\n> "

    def __init__(self, soc, bursts, gap):
        self.soc = soc
        self.bursts = list(bursts)
        self.gap = gap
        self.transcript = bytearray()
        self.awaiting = 1  # the prompt after the banner
        self.bytes_sent = 0
        self.all_sent_at = None

    def receive(self, byte, when):
        self.transcript.append(byte)
        if self.transcript.endswith(self.PROMPT):
            self.awaiting -= 1
            if self.awaiting == 0 and self.bursts:
                self._send(self.bursts.pop(0), when)

    def _send(self, lines, when):
        data = b"".join(line + b"\n" for line in lines)
        self.awaiting = len(lines)
        frame = self.soc.uart.frame_cycles()
        start = when + self.gap
        for index, byte in enumerate(data):
            self.soc.schedule(start + (index + 1) * frame, lambda t, b=byte: self._deliver(b))
        if not self.bursts:
            self.soc.schedule(start + len(data) * frame, self._mark_all_sent)

    def _deliver(self, byte):
        self.bytes_sent += 1
        self.soc.uart.deliver(byte)

    def _mark_all_sent(self, when):
        self.all_sent_at = when
        self.soc.timer_irqs_when_all_sent = self.soc.cpu.irq_taken.get(memmap.IRQ_CAUSE_TIMER, 0)


class Soc:
    def __init__(self, bursts=(), gap=0):
        self.rom = bytearray(ROM.size)
        self.isram = bytearray(ISRAM.size)
        self.dsram = bytearray([POWER_UP_FILL]) * DSRAM.size
        self.dsram_touched = bytearray(DSRAM.size)
        self.isram_data_reads = 0
        self.isram_data_writes = 0
        self.events = []
        self._sequence = 0
        self.next_event = NEVER
        self.mip = 0
        self.timer_irqs_when_all_sent = None
        self.cpu = Cpu(self, reset_pc=memmap.RESET_VECTOR, sp_window=(DSRAM.base, DSRAM.end))
        self.uart = Uart(self)
        self.gpio = Gpio(self)
        self.timer = Timer(self)
        self.host = Host(self, bursts, gap)

    # -- loading --

    def load(self, elf, allowed):
        """Load an image's file-backed segments; every byte must land in an allowed memory."""
        memories = {ROM.key: self.rom, ISRAM.key: self.isram}
        placed = []
        for seg in elf.segments:
            if seg.type != PT_LOAD or seg.filesz == 0:
                continue
            region = memmap.region_for(seg.paddr)
            if region is None or region.key not in allowed:
                raise Fault(
                    "image",
                    f"segment at {seg.paddr:#010x} does not load into {' or '.join(sorted(allowed))}",
                    addr=seg.paddr,
                )
            placed.append((region, seg))
        for region in {region for region, _ in placed}:
            needed = max(seg.paddr + seg.filesz for r, seg in placed if r is region) - region.base
            if needed > region.size:
                raise Fault(
                    "image",
                    f"the image needs {needed} bytes of the {region.noun}, which has "
                    f"{region.size}: {needed - region.size} bytes do not fit",
                    addr=region.end,
                )
        for region, seg in placed:
            start = seg.paddr - region.base
            memories[region.key][start : start + seg.filesz] = elf.data[seg.offset : seg.offset + seg.filesz]
        self.cpu.cache.clear()

    # -- events --

    def schedule(self, when, callback):
        self._sequence += 1
        heapq.heappush(self.events, (when, self._sequence, callback))
        self.next_event = self.events[0][0]

    def run_events(self):
        now = self.cpu.cycles
        while self.events and self.events[0][0] <= now:
            when, _, callback = heapq.heappop(self.events)
            callback(when)
        self.next_event = self.events[0][0] if self.events else NEVER
        self.update_irq()

    def update_irq(self):
        self.mip = (
            (self.timer.line << memmap.IRQ_CAUSE_TIMER)
            | (self.uart.irq() << memmap.IRQ_CAUSE_UART)
            | (self.gpio.irq() << memmap.IRQ_CAUSE_GPIO)
        )

    def wait_for_interrupt(self):
        cpu = self.cpu
        while not self.mip & cpu.mie:
            if not self.events:
                raise Fault("deadlock", "wfi with no interrupt source left that can wake the core")
            cpu.cycles = max(cpu.cycles, self.events[0][0])
            self.run_events()

    # -- bus: instruction side reaches the boot ROM and the instruction SRAM --

    def fetch16(self, addr):
        offset = addr - ISRAM.base
        if 0 <= offset <= ISRAM.size - 2:
            return self.isram[offset] | (self.isram[offset + 1] << 8)
        if 0 <= addr <= ROM.size - 2:
            return self.rom[addr] | (self.rom[addr + 1] << 8)
        raise Fault(
            "fetch-access",
            f"instruction fetch outside the boot ROM and instruction SRAM: {describe_address(addr)}",
            addr=addr,
        )

    # -- bus: data side --

    def read(self, addr, nbytes):
        offset = addr - DSRAM.base
        if 0 <= offset and offset + nbytes <= DSRAM.size:
            for i in range(offset, offset + nbytes):
                self.dsram_touched[i] |= TOUCH_READ
            return int.from_bytes(self.dsram[offset : offset + nbytes], "little")
        offset = addr - ISRAM.base
        if 0 <= offset and offset + nbytes <= ISRAM.size:
            self.isram_data_reads += 1
            return int.from_bytes(self.isram[offset : offset + nbytes], "little")
        if 0 <= addr and addr + nbytes <= ROM.size:
            return int.from_bytes(self.rom[addr : addr + nbytes], "little")
        if memmap.PERIPHERAL_BASE <= addr < memmap.PERIPHERAL_BASE + memmap.PERIPHERAL_SIZE:
            device, offset = self._peripheral(addr, nbytes, "load")
            value = device.read(offset)
            self.update_irq()
            return value
        raise Fault("load-access", f"load outside every region: {describe_address(addr)}", addr=addr)

    def write(self, addr, nbytes, value):
        offset = addr - DSRAM.base
        if 0 <= offset and offset + nbytes <= DSRAM.size:
            for i in range(offset, offset + nbytes):
                self.dsram_touched[i] |= TOUCH_WRITE
            self.dsram[offset : offset + nbytes] = value.to_bytes(nbytes, "little")
            return
        offset = addr - ISRAM.base
        if 0 <= offset and offset + nbytes <= ISRAM.size:
            self.isram_data_writes += 1
            self.isram[offset : offset + nbytes] = value.to_bytes(nbytes, "little")
            self.cpu.cache.clear()
            return
        if memmap.PERIPHERAL_BASE <= addr < memmap.PERIPHERAL_BASE + memmap.PERIPHERAL_SIZE:
            device, offset = self._peripheral(addr, nbytes, "store")
            device.write(offset, value)
            self.update_irq()
            return
        raise Fault("store-access", f"store outside every writable region: {describe_address(addr)}", addr=addr)

    def _peripheral(self, addr, nbytes, access):
        page = (addr >> 12) & 0xF
        offset = addr & 0xFFF
        device, last = {0: (self.uart, 0xC), 1: (self.gpio, 0x10), 2: (self.timer, 0xC)}.get(page, (None, 0))
        if device is None or offset > last:
            raise Fault(
                f"{access}-access",
                f"{access} at {addr:#010x}: unused peripheral page or offset past the last register (OBI error)",
                addr=addr,
            )
        if nbytes != 4 or addr & 3:
            raise Fault(
                "unsupported",
                f"{nbytes}-byte {access} at {addr:#010x}: the harness models "
                f"word accesses to peripheral registers only",
                addr=addr,
            )
        return device, offset
