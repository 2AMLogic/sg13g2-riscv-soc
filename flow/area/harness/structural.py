"""The structural report of `klt synthesize` against the findings this study accepts, by name and with evidence.

`klt synthesize` reports every open input of the netlist it wrote -- an instance input pin nothing connects, or a net a
cell or an `assign` reads and nothing drives -- and sets `has_critical` for any of them, as for a latch, a loop or a
multiply-driven net. To the study each finding is a defect until shown otherwise: a run passes only when its report has
no loop, multiply-driven net or unexpected latch, every finding is one of `ACCEPTED` below, matched on its kind, module,
net or pin and bits, and the netlist still carries the evidence. A set `has_critical` must be explained by findings in
the report. An undriven net passes only while its bits reach no cell and no module port (`dead_reads`). The open pin
passes only while it is the one the study's own latch map leaves unconnected, on the only latch of that cell in its
module.
"""

import re
from dataclasses import dataclass

from .netlist import IDENT, INSTANCE, _name, base_name, parse

PIN = "open_input_pin"
NET = "undriven_net"
COUNTED = ("comb_loops", "multi_driven", "unexpected_latches")
_OPEN_INPUT_COUNTS = ((PIN, "open_input_pins"), (NET, "undriven_nets"))
_KNOWN_FIELDS = {
    *COUNTED,
    *(key for _, key in _OPEN_INPUT_COUNTS),
    "latches",
    "expected_latches",
    "has_critical",
    "open_inputs",
    "unchecked_cells",
}


@dataclass(frozen=True)
class Finding:
    kind: str
    module: str  # the module the RTL names; a parameterised copy matches it
    name: str  # the port of a pin, the net of a net
    bits: tuple[int, ...]  # the undriven bits; empty for a pin
    reason: str


ACCEPTED = (
    Finding(
        PIN,
        "cve2_clock_gate",
        "RESET_B",
        (),
        "`always_latch` in `cve2_clock_gate` infers a negative latch with no reset; the study maps it onto "
        "`sg13g2_dllrq_1`, the library's smallest negative latch, which has one. `latch_map` ties no pin the latch "
        "lacks, so `RESET_B` is left open. It costs no area, and nothing here simulates or places the netlist. "
        "The mapping of #5 must tie `RESET_B` inactive or use a clock-gating cell.",
    ),
    Finding(
        NET,
        "cve2_cs_registers",
        "mhpmcounter_we",
        (1,),
        "Counter index 1 has no counter (0 is `mcycle`, 2 is `minstret`): the RTL never sets the bit and reads it "
        "only through `unused_mhpmcounter_we_1`, its own lint silencer.",
    ),
    Finding(
        NET,
        "cve2_cs_registers",
        "mhpmcounterh_we",
        (1,),
        "Counter index 1 has no counter (0 is `mcycle`, 2 is `minstret`): the RTL never sets the bit and reads it "
        "only through `unused_mhpmcounterh_we_1`, its own lint silencer.",
    ),
    Finding(
        NET,
        "cve2_fetch_fifo",
        "rdata_d",
        tuple(range(16)),
        "The low half of a FIFO entry assembles `rdata_unaligned`, the unaligned-instruction word, which no cell "
        "reads in this core.",
    ),
    Finding(
        NET,
        "cve2_if_stage",
        "fetch_addr_n",
        (0,),
        "The fetch address reaches the prefetch buffer word-aligned, so bit 0 is read only through "
        "`unused_fetch_addr_n0`, the RTL's own lint silencer.",
    ),
    Finding(
        NET,
        "cve2_load_store_unit",
        "rdata_b_ext",
        (8,),
        "The sign extension of a byte load. No cell reads `rdata_b_ext` in this core, and its sign bit is left "
        "without a driver.",
    ),
    Finding(
        NET,
        "cve2_load_store_unit",
        "rdata_h_ext",
        (16,),
        "The sign extension of a half-word load. No cell reads `rdata_h_ext` in this core, and its sign bit is "
        "left without a driver.",
    ),
    Finding(
        NET,
        "cve2_prefetch_buffer",
        "instr_addr",
        (0, 1),
        "The instruction address is aligned to a word before it is used; bits [1:0] are read only by "
        "`stored_addr_d`, which nothing reads.",
    ),
)


class _Unparsed(Exception):
    pass


_DECLARATION = re.compile(
    r"^(?P<kind>input|output|inout|wire|supply0|supply1)\s+(?:(?:wire|reg|tri0|tri1|signed)\s+)*"
    r"(?:\[\s*(?P<msb>\d+)\s*:\s*(?P<lsb>\d+)\s*\])?\s*(?P<names>.+)$",
    re.S,
)
_CONNECTION = re.compile(r"\.\s*" + IDENT + r"\s*\(\s*(.*?)\s*\)", re.S)
_TOKEN = re.compile(r"\s*(" + IDENT + r"|\d+'[sS]?[bodhBODH][0-9a-fA-FxXzZ_?]+|\d+|[{}\[,:]|~|!|\S)")
_IDENT = re.compile(IDENT)


def _tokens(text):
    out, pos = [], 0
    while m := _TOKEN.match(text, pos):
        out.append(m.group(1))
        pos = m.end()
    return out


def _indices(first, last):
    """The indices from `first` to `last` inclusive, whichever way the range runs."""
    step = -1 if first >= last else 1
    return range(first, last + step, step)


def _bits(tokens, pos, widths):
    """The bits of the expression at `tokens[pos:]`, most significant first: `None` for a constant bit and
    `(net, index)` for a wire bit. Reads what `write_verilog` writes in an `assign` or a connection: a wire, a bit or
    part select, a concatenation and a replication."""
    tok = tokens[pos]
    if tok in ("~", "!"):
        return _bits(tokens, pos + 1, widths)
    if tok == "{":
        pos += 1
        if tokens[pos].isdigit() and tokens[pos + 1] == "{":
            count = int(tokens[pos])
            part, pos = _bits(tokens, pos + 1, widths)
            if tokens[pos] != "}":
                raise _Unparsed
            return part * count, pos + 1
        bits = []
        while True:
            part, pos = _bits(tokens, pos, widths)
            bits += part
            if tokens[pos] == ",":
                pos += 1
            elif tokens[pos] == "}":
                return bits, pos + 1
            else:
                raise _Unparsed
    if tok[0].isdigit():
        if "'" not in tok:
            raise _Unparsed
        return [None] * int(tok.split("'")[0]), pos + 1
    if not _IDENT.fullmatch(tok):
        raise _Unparsed
    pos += 1
    if tokens[pos] != "[":
        return [(tok, i) for i in _indices(*widths.get(tok, (0, 0)))], pos
    sel = tokens[pos + 1 : pos + 5]
    if len(sel) == 4 and sel[1] == ":" and sel[0].isdigit() and sel[2].isdigit() and sel[3] == "]":
        return [(tok, i) for i in _indices(int(sel[0]), int(sel[2]))], pos + 5
    if len(sel) >= 2 and sel[0].isdigit() and sel[1] == "]":
        return [(tok, int(sel[0]))], pos + 3
    raise _Unparsed


def _evaluate(text, widths):
    """`_bits` over an expression's text, or `None` when the text holds more than it reads."""
    tokens = _tokens(text) + [""]
    try:
        bits, pos = _bits(tokens, 0, widths)
        return bits if pos == len(tokens) - 1 else None
    except (_Unparsed, IndexError):
        return None


def _coarse(text, widths):
    """Every declared bit of every wire an expression names, for an expression `_bits` could not read."""
    live = set()
    for tok in _tokens(text):
        if _IDENT.fullmatch(tok):
            live.update((tok, i) for i in _indices(*widths.get(tok, (0, 0))))
    return live


def _module(text, name):
    """(header, body) of the module `name` names, or `None`."""
    for m in re.finditer(r"^module\s+(\S+?)\s*[\(#;]", text, re.M):
        if _name(m.group(1)) == name:
            end = text.index(";", m.end())
            stop = re.search(r"^endmodule", text[end:], re.M).start() + end
            return text[m.end() : end], text[end:stop]
    return None


@dataclass
class Scan:
    sinks: set  # the bits the module's output and inout ports and its cell connections read
    assigns: list  # `(lhs bits, rhs bits, lhs wires, rhs wires)`; a wire set stands in for a side `_bits` cannot read
    live: set  # the sinks and whatever feeds them through the `assign`s
    widths: dict  # each declared wire's `(msb, lsb)`, in the direction declared
    unread: list  # declared names the reader cannot take, such as one behind a range it does not parse


def _reads(text, name):
    """What the module `name` reads, bit by bit, or `None` when the netlist has no such module."""
    found = _module(text, name)
    if found is None:
        return None
    header, body = found
    body = re.sub(r"//[^\n]*", "", body)
    widths, statements, unread = {}, [], []
    if re.search(r"\b(input|output|inout)\b", header):
        statements.append(("ansi", header))
    for statement in body.split(";"):
        statement = statement.strip()
        if statement.startswith("assign"):
            statements.append(("assign", statement[6:]))
        elif _DECLARATION.match(statement):
            statements.append(("declaration", _DECLARATION.match(statement)))
        elif INSTANCE.match(statement):
            statements.append(("instance", statement))
    for kind, what in statements:
        if kind == "declaration":
            rng = (int(what.group("msb")), int(what.group("lsb"))) if what.group("msb") else (0, 0)
            for token in what.group("names").split(","):
                if _IDENT.fullmatch(token.strip()):
                    widths[token.strip()] = rng
                else:
                    unread.append(token.strip())
    sinks = set()
    assigns = []
    for kind, what in statements:
        if kind == "declaration":
            if what.group("kind") in ("output", "inout"):
                sinks |= _coarse(what.group("names"), widths)
        elif kind == "assign":
            lhs, rhs = what.split("=", 1)
            lhs_bits, rhs_bits = _evaluate(lhs, widths), _evaluate(rhs, widths)
            # Pair width-matched Yosys assigns bit by bit. Propagate liveness for whole wires when sizing is needed.
            if lhs_bits is not None and rhs_bits is not None and len(lhs_bits) != len(rhs_bits):
                lhs_bits = rhs_bits = None
            assigns.append((lhs_bits, rhs_bits, _coarse(lhs, widths), _coarse(rhs, widths)))
        else:
            for expression in [what] if kind == "ansi" else _CONNECTION.findall(what):
                bits = _evaluate(expression, widths)
                sinks |= {b for b in bits if b} if bits is not None else _coarse(expression, widths)
    live = set(sinks)
    changed = True
    while changed:
        changed = False
        for lhs, rhs, lhs_wires, rhs_wires in assigns:
            if lhs is not None and rhs is not None:
                for target, source in zip(lhs, rhs, strict=True):
                    if target in live and source is not None and source not in live:
                        live.add(source)
                        changed = True
            elif live & lhs_wires and not rhs_wires <= live:
                live |= rhs_wires
                changed = True
    return Scan(sinks, assigns, live, widths, unread)


def _span(base, bits, widths):
    msb, lsb = widths.get(base, (0, 0))
    bits = set(bits)
    if bits == set(_indices(msb, lsb)):
        return f"`{base}`"
    ordered = sorted(bits, reverse=msb >= lsb)
    if len(ordered) == 1:
        return f"`{base}[{ordered[0]}]`"
    contiguous = ordered == list(_indices(ordered[0], ordered[-1]))
    span = f"{ordered[0]}:{ordered[-1]}" if contiguous else ", ".join(map(str, sorted(bits)))
    return f"`{base}[{span}]`"


def _names(spans):
    return ", ".join(sorted(spans))


def dead_reads(text, module, net, bits):
    """Whether the bits `bits` of `net` in `module` reach no cell and no module port, and what reads them:
    `(True, "read only by `x`, which nothing reads")`, or `(False, ...)` naming what the bits do reach."""
    scan = _reads(text, module)
    if scan is None:
        return False, f"module {module} is not in the netlist"
    if scan.unread:
        return False, f"module {module} has a declaration the reader cannot take: `{scan.unread[0]}`"
    readers = {}
    for lhs, rhs, _, _ in scan.assigns:
        if lhs is None or rhs is None:
            continue
        for target, source in zip(lhs, rhs, strict=True):
            if source and source[0] == net and source[1] in bits and target:
                readers.setdefault(target[0], set()).add(target[1])
    if any((net, b) in scan.sinks for b in bits):
        return False, "read by a cell or a module port"
    read = _names(_span(b, i, scan.widths) for b, i in readers.items() if any((b, k) in scan.live for k in i))
    if any((net, b) in scan.live for b in bits):
        return False, f"read by {read}, which reaches a cell or a module port" if read else "read through an assign"
    if not readers:
        return False, "no reader found for a net klt reports as read"
    spans = _names(_span(b, i, scan.widths) for b, i in readers.items())
    return True, f"read only by {spans}, which nothing reads"


def untied_pins(declared, latch):
    """The latch cell pins left unconnected by the map, or an empty list for a cell absent from Liberty."""
    return sorted(set(declared.pins if declared else ()) - {latch["enable"], latch["data"], latch["q"]})


def _sole_latch(text, finding, latch, declared):
    """Whether an open pin finding is the one the latch map accounts for, and the evidence either way. The waiver is
    for the one latch a clock gate infers, so its module must hold exactly one instance of the latch cell."""
    cell = latch["cell"]
    if finding["cell"] != cell or finding["port"] not in untied_pins(declared, latch):
        return False, f"the latch map does not leave this pin open on `{cell}`"
    module = parse(text).get(finding["module"])
    if module is None:
        return False, f"module {finding['module']} is not in the netlist"
    count = sum(c.type == cell for c in module.cells)
    if count != 1:
        return False, f"its module holds {count} instances of `{cell}`, not the one latch the waiver covers"
    return True, f"the pin the latch map leaves open on `{cell}`"


def _key(finding):
    name = finding.get("port") or finding.get("net")
    return finding["kind"], base_name(finding["module"]), name, tuple(finding.get("bits") or ())


def bits_text(bits):
    """`[15:0]` for a contiguous run, `[0, 2]` otherwise, `[1]` for one bit, `""` for none."""
    bits = sorted(bits or ())
    if len(bits) > 1 and bits == list(range(bits[0], bits[-1] + 1)):
        return f"[{bits[-1]}:{bits[0]}]"
    return "[" + ", ".join(map(str, bits)) + "]" if bits else ""


def _describe(finding):
    where = f"{base_name(finding['module'])}.{finding.get('port') or finding.get('net')}"
    return f"{finding['kind']} {where}{bits_text(finding.get('bits'))}"


def verdict(structural, netlist_text, *, latch, declared, unchecked, accepted):
    """Whether a run's structural report keeps the study from passing, and what it accepted and why.

    `structural` is the response's block, `netlist_text` the netlist it hashed, `latch` and `declared` the study's
    latch map entry and the Liberty's description of its cell, `unchecked` the cell types the study declares as
    black boxes (the only ones the scan may leave unchecked) and `accepted` the findings this run may carry.
    """
    rejected = []
    for key in COUNTED:
        if key not in structural:
            rejected.append(f"{key} is missing")
            continue
        count = structural[key]
        if type(count) is not int or count < 0:
            rejected.append(f"{key} must be a nonnegative integer, got {count!r}")
        elif count:
            rejected.append(f"{key} {count}")
    findings = list(structural.get("open_inputs") or [])
    critical = structural.get("has_critical")
    if not isinstance(critical, bool):
        rejected.append("has_critical must be a boolean")
    elif critical:
        # An aggregate flag cannot tell us if a new field is critical even when known findings explain the flag.
        unknown = sorted(structural.keys() - _KNOWN_FIELDS)
        if unknown:
            rejected.append(f"has_critical with unrecognized structural fields: {', '.join(unknown)}")
        elif not findings and not rejected:
            rejected.append("has_critical is true but the report names no critical findings")
    for kind, key in _OPEN_INPUT_COUNTS:
        listed = sum(f["kind"] == kind for f in findings)
        if structural.get(key) != listed:
            rejected.append(f"{key} is {structural.get(key)} but the list names {listed}")
    if sorted(structural.get("unchecked_cells") or []) != sorted(unchecked):
        rejected.append(f"cells the scan could not check: {sorted(structural.get('unchecked_cells') or [])}")
    table = {(f.kind, f.module, f.name, f.bits): f for f in accepted}
    passed = []
    for finding in findings:
        entry = table.get(_key(finding))
        if entry is None:
            rejected.append(f"{_describe(finding)} is not accepted")
            continue
        if entry.kind == PIN:
            sound, evidence = _sole_latch(netlist_text, finding, latch, declared)
        else:
            sound, evidence = dead_reads(netlist_text, finding["module"], finding["net"], entry.bits)
        if not sound:
            rejected.append(f"{_describe(finding)} no longer carries its evidence: {evidence}")
            continue
        passed.append({**finding, "base": entry.module, "reason": entry.reason, "evidence": evidence})
    return {
        "ok": not rejected,
        "detail": "; ".join(rejected) or f"{len(passed)} finding{'s' if len(passed) != 1 else ''} accepted by name",
        "accepted": passed,
        "rejected": rejected,
    }


__all__ = ["ACCEPTED", "COUNTED", "Finding", "NET", "PIN", "bits_text", "dead_reads", "untied_pins", "verdict"]
