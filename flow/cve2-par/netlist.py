"""Read the routed gate-level netlist: trace every register's clock and make the LVS fault control.

Pure functions over text; no tools needed.
"""

import re
from collections import Counter

# Output pin of every driver kind the netlist can hold on a clock path, and the cells that only repeat a clock.
OUTPUT_PINS = ("X", "Y", "Q", "Q_N", "L_HI", "L_LO", "Z")
REPEATERS = re.compile(r"sg13g2_(buf|inv|dlygate\w*)_\d+$")
# Clock pin of each sequential cell of `sg13g2_stdcell`.
CLOCK_PINS = (
    (re.compile(r"sg13g2_(s?df\w+)_\d+$"), "CLK"),
    (re.compile(r"sg13g2_dllrq_\d+$"), "GATE_N"),
    (re.compile(r"sg13g2_dlhr?q?_\d+$"), "GATE"),
)
GATE_CELL = re.compile(r"sg13g2_and2_\d+$")
LATCH_CELL = re.compile(r"sg13g2_dllrq_\d+$")

_INSTANCE = re.compile(r"^\s*(sg13g2_\w+)\s+(\\\S+|\w+)\s*\((.*?)\);", re.M | re.S)
_PIN = re.compile(r"\.(\w+)\s*\(\s*(.*?)\s*\)", re.S)


def instances(text):
    """{instance name: (cell, {pin: net})} of a flat standard-cell netlist. Net text is kept as written."""
    out = {}
    for cell, name, body in _INSTANCE.findall(text):
        out[name] = (cell, {pin: net.strip() for pin, net in _PIN.findall(body)})
    return out


def drivers(cells):
    """{net: (instance, cell, pin)} over the output pins."""
    out = {}
    for name, (cell, pins) in cells.items():
        for pin, net in pins.items():
            if pin in OUTPUT_PINS and net:
                if net in out:
                    raise ValueError(f"net {net} has two drivers")
                out[net] = (name, cell, pin)
    return out


def aliases(text):
    """{left: right} of the `assign a = b;` statements."""
    return {a.strip(): b.strip() for a, b in re.findall(r"^\s*assign\s+(.*?)\s*=\s*(.*?);", text, re.M)}


class Netlist:
    def __init__(self, text):
        self.cells = instances(text)
        self.driver = drivers(self.cells)
        self.alias = aliases(text)

    def source(self, net):
        """Walk back from `net` through repeaters. Returns (net or driving instance, repeater count, inversions)."""
        hops, inversions, seen = 0, 0, set()
        while True:
            if net in seen:
                raise ValueError(f"loop at net {net}")
            seen.add(net)
            if net in self.alias:
                net = self.alias[net]
                continue
            if net not in self.driver:
                return ("net", net), hops, inversions
            name, cell, _ = self.driver[net]
            if not REPEATERS.match(cell):
                return ("instance", name), hops, inversions
            inversions += "_inv_" in cell
            hops += 1
            net = self.cells[name][1]["A"]

    def clock_gate(self, clock):
        """The latch and AND of the clock gate, with every input checked. Raises when the shape is different."""
        latches = [n for n, (c, _) in self.cells.items() if LATCH_CELL.match(c)]
        if len(latches) != 1:
            raise ValueError(f"expected one clock-gate latch, found {len(latches)}")
        latch = latches[0]
        pins = self.cells[latch][1]
        reset, _, reset_inv = self.source(pins.get("RESET_B", ""))
        if reset[0] != "instance" or "_tiehi" not in self.cells[reset[1]][0] or reset_inv % 2:
            raise ValueError("RESET_B of the clock-gate latch is not tied high")
        enable_clock, _, _ = self.source(pins.get("GATE_N", ""))
        if enable_clock != ("net", clock):
            raise ValueError(f"the latch gate pin does not come from {clock}")
        data, _, _ = self.source(pins.get("D", ""))
        if data[0] != "instance":
            raise ValueError("the latch data pin is not driven by logic")
        ands = []
        for name, (cell, and_pins) in self.cells.items():
            if not GATE_CELL.match(cell):
                continue
            ins = [self.source(and_pins[p]) for p in ("A", "B")]
            from_latch = [i for i in ins if i[0] == ("instance", latch)]
            from_clock = [i for i in ins if i[0] == ("net", clock)]
            if from_latch and from_clock:
                if from_latch[0][2] % 2 or from_clock[0][2] % 2:
                    raise ValueError("an input of the clock gate is inverted")
                ands.append(name)
        if len(ands) != 1:
            raise ValueError(f"expected one clock-gate AND, found {len(ands)}")
        return {"latch": latch, "latch_cell": self.cells[latch][0], "and": ands[0], "and_cell": self.cells[ands[0]][0],
                "reset_b": "tied high", "data_driver": self.cells[data[1]][0]}

    def clock_domains(self, clock):
        """Where each sequential cell's clock comes from: `gated`, `free` or `other`."""
        gate = self.clock_gate(clock)
        counts, depth, other, free = Counter(), {}, [], [gate["latch"].lstrip("\\")]
        for name, (cell, pins) in self.cells.items():
            pin = next((p for pattern, p in CLOCK_PINS if pattern.match(cell)), None)
            if pin is None or name == gate["latch"]:
                continue
            src, hops, inversions = self.source(pins.get(pin, ""))
            if src == ("instance", gate["and"]) and not inversions % 2:
                domain = "gated"
            elif src == ("net", clock) and not inversions % 2:
                domain = "free"
                free.append(name.lstrip("\\"))
            else:
                domain = "other"
                other.append(name)
            counts[domain] += 1
            low, high = depth.get(domain, (hops, hops))
            depth[domain] = (min(low, hops), max(high, hops))
        return {
            "gate": gate,
            "registers": {d: counts[d] for d in ("gated", "free", "other")},
            "buffers_after_source_min_max": {d: list(v) for d, v in sorted(depth.items())},
            "other_sample": sorted(other)[:10],
            # Every clock pin outside the gated domain, the gate's own latch included.
            "ungated_clock_instances": sorted(free),
        }


def pulse_width(report, ungated):
    """Split an OpenSTA `report_check_types -min_pulse_width` table by clock domain."""
    out = {d: {"checks": 0, "violations": 0, "worst_slack_ns": None, "worst_pin": None} for d in ("gated", "ungated")}
    for pin, edge, slack in re.findall(r"^(\S+) \((low|high)\)\s+\S+\s+\S+\s+(\S+) \((?:MET|VIOLATED)\)", report, re.M):
        instance = pin.rsplit("/", 1)[0].replace("\\", "")
        domain = out["ungated" if instance in ungated else "gated"]
        slack = float(slack)
        domain["checks"] += 1
        domain["violations"] += slack < 0
        if domain["worst_slack_ns"] is None or slack < domain["worst_slack_ns"]:
            domain.update(worst_slack_ns=slack, worst_pin=f"{pin} ({edge})")
    return out


def swap_signal_nets(text):
    """LVS signal fault: exchange the `A` nets of the first two 2-input gates whose `A` nets differ.

    Returns (text, description).
    """
    picked = []
    for match in _INSTANCE.finditer(text):
        cell, name = match.group(1), match.group(2)
        net = dict(_PIN.findall(match.group(3))).get("A", "").strip()
        if re.match(r"sg13g2_(nand2|nor2|or2)_\d+$", cell) and net and (not picked or picked[0][2] != net):
            picked.append((name, match, net))
        if len(picked) == 2:
            break
    if len(picked) < 2:
        raise ValueError("no two gates to swap")
    (name_a, a, net_a), (name_b, b, net_b) = picked

    def rewire(match, net):
        def put(m):
            return m.group(1) + net + " " + m.group(2)

        return re.sub(r"(\.A\s*\()\s*.*?\s*(\))", put, match.group(0), count=1, flags=re.S)

    out = text[: a.start()] + rewire(a, net_b) + text[a.end() : b.start()] + rewire(b, net_a) + text[b.end() :]
    return out, f"swapped the A nets of {name_a} ({net_a}) and {name_b} ({net_b})"


def def_geometry(text):
    """Die box, row extent and component cell counts of a DEF, in µm."""
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text).group(1))
    die = [int(v) / units for v in re.search(r"DIEAREA \( (\d+) (\d+) \) \( (\d+) (\d+) \)", text).groups()]
    rows = re.findall(r"^ROW \S+ \S+ (\d+) (\d+) \S+ DO (\d+) BY 1 STEP (\d+) \d+", text, re.M)
    xs = [int(x) for x, _, _, _ in rows] + [int(x) + int(n) * int(step) for x, _, n, step in rows]
    ys = sorted({int(y) for _, y, _, _ in rows})
    height = min(b - a for a, b in zip(ys, ys[1:], strict=False))
    core = [min(xs) / units, ys[0] / units, max(xs) / units, (ys[-1] + height) / units]
    body = text[text.index("\nCOMPONENTS ") : text.index("\nEND COMPONENTS")]
    components = Counter(re.findall(r"^\s*- \S+ (sg13g2_\w+)", body, re.M))
    return {"die_um": die, "core_um": core, "components": components}
