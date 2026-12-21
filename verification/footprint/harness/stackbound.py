"""A static upper bound on stack use, from the compiler's own records.

GCC writes one ``.ci`` file per translation unit (``-fcallgraph-info=su``):
every function it emitted, the size of its stack frame, and every call it
makes, after inlining. On RISC-V nothing else uses the stack: a call pushes
nothing, and CVE2 saves trap state in CSRs, not on the stack.

The bound is the deepest call chain from the entry point plus the deepest
chain from any interrupt handler. That holds because handlers do not nest:
``mstatus.MIE`` is cleared on entry and no handler sets it, which
``check_no_nesting`` verifies in the linked code.

The analysis refuses what it cannot bound: a frame of dynamic size, a call
through a pointer, recursion, or a callee it has no frame for.
"""

import re
import struct
from dataclasses import dataclass, field

from . import elf32
from .rv32 import CSR_MSTATUS, IllegalInstruction, decode

_NODE = re.compile(r'^node: \{ title: "([^"]*)" label: "([^"]*)"')
_EDGE = re.compile(r'^edge: \{ sourcename: "([^"]*)" targetname: "([^"]*)"')
_FRAME = re.compile(r"(\d+) bytes \(([^)]*)\)")

INDIRECT_CALL = "__indirect_call"  # the node GCC draws for a call through a pointer

# Functions written in assembly: frame bytes and callees, declared by hand.
ASM_FUNCTIONS = {
    "_start": (0, ("main",)),
    "trap_fatal": (0, ()),
}


class StackBoundError(Exception):
    pass


@dataclass
class Function:
    name: str
    frame: int = None  # None: the compiler recorded no frame (an external or indirect callee)
    qualifier: str = ""
    callees: set = field(default_factory=set)


class CallGraph:
    def __init__(self):
        self.functions = {}  # keyed by the compiler's node title; a plain name for globals

    @classmethod
    def from_ci(cls, texts, asm=None):
        graph = cls()
        for text in texts:
            for line in text.splitlines():
                node = _NODE.match(line)
                if node:
                    title, label = node.groups()
                    parts = label.split("\\n")
                    function = graph.functions.setdefault(title, Function(parts[0]))
                    frame = _FRAME.search(parts[-1])
                    if frame:
                        function.frame = int(frame.group(1))
                        function.qualifier = frame.group(2)
                    continue
                edge = _EDGE.match(line)
                if edge:
                    source, target = edge.groups()
                    graph.functions.setdefault(source, Function(source)).callees.add(target)
                    graph.functions.setdefault(target, Function(target))
        for name, (frame, callees) in (ASM_FUNCTIONS if asm is None else asm).items():
            graph.functions[name] = Function(name, frame, "static", {graph.title_of(c) for c in callees})
        return graph

    def title_of(self, name):
        titles = [title for title, function in self.functions.items() if function.name == name]
        if len(titles) != 1:
            raise StackBoundError(f"{len(titles)} functions named {name} in the call graph")
        return titles[0]

    def depth(self, name):
        """Worst-case stack bytes from entering ``name``, and the call chain that reaches it."""
        return self._depth(self.title_of(name), [])

    def _depth(self, title, stack):
        function = self.functions[title]
        if title in stack:
            chain = " -> ".join(self.functions[t].name for t in stack + [title])
            raise StackBoundError(f"recursion: {chain}")
        if function.frame is None:
            caller = self.functions[stack[-1]].name if stack else "the root"
            if title == INDIRECT_CALL:
                raise StackBoundError(f"cannot bound a call through a pointer in {caller}")
            raise StackBoundError(f"cannot bound {function.name}, called from {caller}: no frame recorded")
        if function.qualifier != "static":
            raise StackBoundError(f"{function.name} has a {function.qualifier} frame; only static frames are bounded")
        deepest, path = 0, []
        for callee in sorted(function.callees):
            depth, callee_path = self._depth(callee, stack + [title])
            if depth > deepest:
                deepest, path = depth, callee_path
        return function.frame + deepest, [function.name] + path

    def reachable(self, name):
        seen, todo = set(), [self.title_of(name)]
        while todo:
            title = todo.pop()
            if title not in seen:
                seen.add(title)
                todo.extend(self.functions[title].callees)
        return {self.functions[title].name for title in seen}


def vector_targets(elf, table="_vectors", slots=32):
    """The function each vector slot jumps to."""
    base = elf.address_of(table)
    by_address = {symbol.value: symbol.name for symbol in elf.functions()}
    targets = []
    for slot in range(slots):
        address = base + 4 * slot
        word = elf.read_word(address)
        op, rd, _, _, imm, _ = decode(word & 0xFFFF, word >> 16)
        if op != "jal" or rd != 0:
            raise StackBoundError(f"vector slot {slot} is not a plain jump")
        target = address + imm
        if target not in by_address:
            raise StackBoundError(f"vector slot {slot} jumps to {target:#010x}, which is not a function")
        targets.append(by_address[target])
    return targets


def bound(graph, entry, handlers):
    """Entry-point depth plus the deepest interrupt handler."""
    thread_bytes, thread_path = graph.depth(entry)
    per_handler = {name: graph.depth(name) for name in sorted(set(handlers))}
    worst = max(per_handler, key=lambda name: per_handler[name][0])
    return {
        "bytes": thread_bytes + per_handler[worst][0],
        "thread": {"bytes": thread_bytes, "path": thread_path},
        "interrupt": {"bytes": per_handler[worst][0], "path": per_handler[worst][1]},
        "handlers": {name: depth for name, (depth, _) in per_handler.items()},
    }


def _instructions(elf, symbol):
    """Decode a function's code linearly: (address, decoded) pairs."""
    section = next((s for s in elf.sections if s.alloc and s.addr <= symbol.value < s.end), None)
    if section is None or section.type == elf32.SHT_NOBITS:
        raise StackBoundError(f"{symbol.name} is not in a code section")
    code = elf.contents(section)
    offset = symbol.value - section.addr
    end = offset + symbol.size
    while offset < end:
        lo = struct.unpack_from("<H", code, offset)[0]
        hi = struct.unpack_from("<H", code, offset + 2)[0] if lo & 3 == 3 else 0
        try:
            decoded = decode(lo, hi)
        except IllegalInstruction as exc:
            raise StackBoundError(f"{symbol.name}: undecodable instruction {exc}") from None
        yield section.addr + offset, decoded
        offset += decoded[5]


def binary_frames(elf, skip=()):
    """Largest single stack-pointer decrement in each linked function's code.

    A function that changes the stack pointer any other way than
    ``addi sp, sp, imm`` is reported with frame None.
    """
    frames = {}
    for symbol in elf.functions():
        if symbol.name in skip or symbol.size == 0:
            continue
        frame = 0
        for _, (op, rd, rs1, _, imm, _) in _instructions(elf, symbol):
            if rd != 2:
                continue
            if op == "addi" and rs1 == 2:
                if frame is not None:
                    frame = max(frame, -imm)
            else:
                frame = None
        frames[symbol.name] = frame
    return frames


def check_frames(graph, elf, asm=None):
    """Problems where the linked code disagrees with the frames the bound was built from."""
    asm = ASM_FUNCTIONS if asm is None else asm
    problems = []
    recorded = {function.name: function.frame for function in graph.functions.values()}
    for name, frame in sorted(binary_frames(elf, skip=asm).items()):
        if name not in recorded or recorded[name] is None:
            problems.append(f"{name} is linked but has no recorded frame")
        elif frame != recorded[name]:
            shown = "not a plain adjustment" if frame is None else f"{frame} bytes"
            problems.append(f"{name}: the compiler recorded {recorded[name]} bytes; the linked code shows {shown}")
    for name in asm:
        if elf.symbol(name) is None:
            problems.append(f"assembly function {name} is declared but not linked")
    return problems


def check_no_nesting(graph, elf, handlers):
    """Problems where a handler, or anything it calls, could re-enable interrupts."""
    problems = []
    by_name = {symbol.name: symbol for symbol in elf.functions()}
    reachable = set()
    for handler in set(handlers):
        reachable |= graph.reachable(handler)
    for name in sorted(reachable):
        if name not in by_name:
            continue
        for address, (op, _, rs1, _, imm, _) in _instructions(elf, by_name[name]):
            # csrrs with a zero source only reads; csrrc can only clear bits.
            sets_bits = op in ("csrrw", "csrrwi") or (op in ("csrrs", "csrrsi") and rs1 != 0)
            if sets_bits and imm == CSR_MSTATUS:
                problems.append(f"{name} writes mstatus at {address:#010x}: handlers could nest")
    return problems
