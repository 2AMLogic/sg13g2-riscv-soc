"""Run the workload on the SoC model against a scripted UART session.

The session file holds the commands the host sends, one per line. A blank
line ends a burst: the lines of a burst are sent back to back (type-ahead),
and the next burst waits for the prompts of the previous one. ``#`` starts a
comment line.

The expectation file is the transcript the workload must produce, line for
line. A line starting with ``~`` is a regular expression that must match the
whole line; it is used only where the output depends on interrupt timing.
"""

import itertools
import re
from dataclasses import dataclass, field

from . import memmap
from .memmap import DSRAM
from .rv32 import Fault
from .soc import TOUCH_WRITE, Soc

TICK_CYCLES = 50_000  # firmware: 1 ms at 50 MHz
DEFAULT_GAP = 2 * 10 * (memmap.UART_DIV_RESET + 1)  # host think time: two character times
MAX_INSTRUCTIONS = 5_000_000
EDGE_TOLERANCE = 400  # cycles of interrupt latency allowed on a heartbeat edge


def parse_session(text):
    """Bursts of command lines, as bytes."""
    bursts, current = [], []
    for raw in text.splitlines():
        if raw.startswith("#"):
            continue
        if raw.strip() == "":
            if current:
                bursts.append(current)
                current = []
            continue
        current.append(raw.encode("latin-1"))
    if current:
        bursts.append(current)
    return bursts


def check_transcript(transcript, expected_text):
    """Problems found comparing a transcript with an expectation file's text."""
    problems = []
    got = transcript.split("\n")
    if got and got[-1] == "":
        got.pop()
    want = expected_text.split("\n")
    if want and want[-1] == "":
        want.pop()
    for index in range(max(len(got), len(want))):
        g = got[index] if index < len(got) else None
        w = want[index] if index < len(want) else None
        if g is None or w is None:
            problems.append(f"line {index + 1}: expected {w!r}, got {g!r}")
        elif w.startswith("~"):
            if not re.fullmatch(w[1:], g):
                problems.append(f"line {index + 1}: {g!r} does not match /{w[1:]}/")
        elif g != w:
            problems.append(f"line {index + 1}: expected {w!r}, got {g!r}")
    return problems


@dataclass
class RunResult:
    phase: int
    status: str  # "completed" or "fault"
    fault: dict = None
    instructions: int = 0
    cycles: int = 0
    transcript: str = ""
    problems: list = field(default_factory=list)
    stack_peak: int = None  # stack top minus the lowest stack pointer seen
    stack_touch_peak: int = None  # stack top minus the lowest stack byte written
    static_bytes_touched: int = 0
    stray_bytes_touched: int = 0  # touched bytes that are neither static data nor stack
    max_irq_depth: int = 0
    irq_taken: dict = field(default_factory=dict)
    isram_data_reads: int = 0
    isram_data_writes: int = 0
    ticks_reported: int = None

    @property
    def ok(self):
        return self.status == "completed" and not self.problems

    def as_dict(self):
        return {
            "phase": self.phase,
            "status": self.status,
            "fault": self.fault,
            "problems": self.problems,
            "instructions": self.instructions,
            "cycles": self.cycles,
            "stack_peak": self.stack_peak,
            "stack_touch_peak": self.stack_touch_peak,
            "static_bytes_touched": self.static_bytes_touched,
            "stray_bytes_touched": self.stray_bytes_touched,
            "max_irq_depth": self.max_irq_depth,
            "irq_taken": {str(cause): count for cause, count in sorted(self.irq_taken.items())},
            "isram_data_reads": self.isram_data_reads,
            "isram_data_writes": self.isram_data_writes,
            "ticks_reported": self.ticks_reported,
        }


def run(app, rom, bursts, expected_text=None, phase=0, gap=DEFAULT_GAP, max_instructions=MAX_INSTRUCTIONS):
    """Boot from the reset vector and run until the workload halts.

    ``phase`` is added to the host's think time, which moves every command
    relative to the timer tick and so changes where interrupts land.
    """
    soc = Soc(bursts, gap + phase)
    cpu = soc.cpu
    result = RunResult(phase=phase, status="completed")
    try:
        soc.load(rom, {memmap.ROM.key})
        soc.load(app, {memmap.ISRAM.key})
        cpu.run(app.address_of("_halt"), max_instructions)
    except Fault as fault:
        result.status = "fault"
        result.fault = fault.as_dict()

    stack_top = app.address_of("__stack_top")
    static_len = app.address_of("__static_end") - DSRAM.base
    result.instructions = cpu.instret
    result.cycles = cpu.cycles
    result.transcript = soc.host.transcript.decode("latin-1")
    result.max_irq_depth = cpu.max_irq_depth
    result.irq_taken = dict(cpu.irq_taken)
    result.isram_data_reads = soc.isram_data_reads
    result.isram_data_writes = soc.isram_data_writes

    touched = soc.dsram_touched
    result.static_bytes_touched = sum(1 for i in range(min(static_len, DSRAM.size)) if touched[i])
    if cpu.sp_armed:
        result.stack_peak = stack_top - cpu.min_sp
        stack_floor = max(cpu.min_sp - DSRAM.base, 0)
        written = [i for i in range(stack_floor, DSRAM.size) if touched[i] & TOUCH_WRITE]
        result.stack_touch_peak = stack_top - (DSRAM.base + written[0]) if written else 0
        result.stray_bytes_touched = sum(1 for i in range(static_len, stack_floor) if touched[i])
        if cpu.min_sp < DSRAM.base + static_len:
            result.problems.append(
                f"stack pointer reached {cpu.min_sp:#010x}, below the end of static data "
                f"at {DSRAM.base + static_len:#010x}"
            )
    if result.status != "completed":
        return result

    if result.stray_bytes_touched:
        result.problems.append(
            f"{result.stray_bytes_touched} data SRAM bytes were accessed outside linker-managed sections and the stack"
        )
    if cpu.max_irq_depth > 1:
        result.problems.append(f"interrupts nested to depth {cpu.max_irq_depth}; the stack bound assumes 1")
    if not soc.uart.idle():
        result.problems.append("the UART was still transmitting when the workload halted")
    if soc.uart.dropped_writes:
        result.problems.append(f"{soc.uart.dropped_writes} UART writes were dropped (written while TX_BUSY)")
    if soc.uart.overruns:
        result.problems.append(f"{soc.uart.overruns} received bytes were lost to UART overrun")
    if soc.host.bursts or soc.host.all_sent_at is None:
        result.problems.append("the session did not reach its last command")
    if expected_text is not None:
        result.problems += check_transcript(result.transcript, expected_text)

    # The byte counts the workload reports must agree with what crossed the UART.
    match = re.search(r"^> rx=(\d+) tx=(\d+) ", result.transcript, re.MULTILINE)
    if match:
        if int(match.group(1)) != soc.host.bytes_sent:
            result.problems.append(
                f"workload counted {match.group(1)} received bytes; the host sent {soc.host.bytes_sent}"
            )
        # tx is read after everything up to and including the rx field has been queued.
        queued = match.start(2) - len(" tx=")
        if int(match.group(2)) != queued:
            result.problems.append(
                f"workload counted {match.group(2)} queued bytes; the transcript holds {queued} by then"
            )

    # The tick count the workload reports must agree with the timer interrupts delivered.
    match = re.search(r"^ticks=(\d+)$", result.transcript, re.MULTILINE)
    if match:
        result.ticks_reported = int(match.group(1))
        low = soc.timer_irqs_when_all_sent or 0
        high = cpu.irq_taken.get(memmap.IRQ_CAUSE_TIMER, 0)
        if not low <= result.ticks_reported <= high:
            result.problems.append(
                f"workload reported {result.ticks_reported} ticks; the harness delivered between "
                f"{low} and {high} timer interrupts by then"
            )
        elapsed_ticks = cpu.cycles // TICK_CYCLES
        if not elapsed_ticks - 1 <= high <= elapsed_ticks:
            result.problems.append(f"{high} timer interrupts in {cpu.cycles} cycles; expected about {elapsed_ticks}")
    elif expected_text is not None:
        result.problems.append("no ticks= line in the transcript")

    # Heartbeat edges come from the timer interrupt, so they are whole ticks apart.
    edges = soc.gpio.bit0_toggles
    for earlier, later in itertools.pairwise(edges):
        offset = (later - earlier + EDGE_TOLERANCE) % TICK_CYCLES
        if offset > 2 * EDGE_TOLERANCE:
            result.problems.append(f"heartbeat edges {later - earlier} cycles apart: not a whole number of ticks")
            break
    return result
