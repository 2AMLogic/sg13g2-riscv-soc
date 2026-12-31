"""Buffer the reset synchronizer's output net of the synthesis netlist, and check what that changed.

OpenROAD's `repair_design -pre_placement` runs on that one net; every other net is `dont_touch`. It runs here
and not through `klt synthesize`'s `preplacement_repair`, which cannot read the `#(...)` overrides on the SRAM
black boxes (2AMLogic/klayout-tools#11877).
"""

import json
import os
import re
import shutil
import subprocess

TOP = "soc_top"
MEMORY = "soc_sram_i"
SYNC = "u_rst_sync/"
PERIOD_NS = 20.0
BUFFER = re.compile(r"sg13g2_buf_\d+$")


class RepairError(Exception):
    pass


def strip_parameters(text, cell=MEMORY):
    """Remove the `#(...)` override from every `cell` instance; OpenSTA's Verilog reader rejects it.

    Returns the new text and the number of overrides removed. Nothing else changes.
    """
    pattern = re.compile(r"^([ \t]*" + re.escape(cell) + r")[ \t]+#\(\n(?:[ \t]*\.\w+\([^\n]*\n)*?[ \t]*\)", re.M)
    return pattern.subn(r"\1", text)


def black_box_ports(blackbox, address_width, cell=MEMORY):
    """`(name, direction, width or None)` of the black box's ports, with `AW` at `address_width`."""
    out = []
    for direction, span, name in re.findall(r"^\s*(input|output)\s+wire\s+(?:\[([^\]]+)\]\s+)?(\w+)", blackbox, re.M):
        if not span:
            width = None
        elif span == "AW-1:0":
            width = address_width
        else:
            high, low = span.split(":")
            width = int(high) - int(low) + 1
        out.append((name, direction, width))
    return out


def stub_lef(ports, cell=MEMORY):
    """A pin-only LEF for the black box, so OpenROAD keeps its connections. The outline means nothing."""
    out = ["VERSION 5.8 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;', f"MACRO {cell}", "  CLASS BLOCK ;"]
    out.append("  SIZE 100 BY 100 ;")
    for name, direction, width in ports:
        for pin in [name] if width is None else [f"{name}[{i}]" for i in range(width)]:
            out += [f"  PIN {pin}", f"    DIRECTION {direction.upper()} ;", f"  END {pin}"]
    return "\n".join(out + [f"END {cell}", "END LIBRARY", ""])


def restore_port_order(text, original, top=TOP):
    """`text` with the port list of `module top` in the order `original` has it.

    OpenROAD's `write_verilog` reorders that list, which would rewire a positional instance of the module.
    """
    header = re.compile(rf"^module {top}\s*\(([^)]*)\);", re.M)
    old, new = header.search(original), header.search(text)
    if not old or not new:
        raise RepairError(f"cannot read the port list of {top}")
    names, found = ([n.strip() for n in m.group(1).split(",")] for m in (old, new))
    if sorted(names) != sorted(found):
        raise RepairError(f"the ports of {top} changed: {names} became {found}")
    return text[: new.start(1)] + ",\n    ".join(names) + text[new.end(1) :]


def black_box_at(blackbox, parameters):
    """The black box with its parameter defaults set to `parameters`, for netlists that carry no `#(...)`."""
    for name, value in parameters.items():
        blackbox, count = re.subn(rf"(\bparameter\s+{name}\s*=\s*)[^,\n)]+", rf"\g<1>{value}", blackbox)
        if count != 1:
            raise RepairError(f"the black box has no single parameter {name}")
    return blackbox


class Netlist:
    """A flat module of Yosys's `write_json`, indexed by the bit each pin is on."""

    def __init__(self, document, top=TOP):
        module = document["modules"][top]
        self.cells = module["cells"]
        self.ports = module["ports"]
        # In declaration order, with the declared bit indices: positional and indexed connections depend on both.
        self.interface = [
            (name, p["direction"], len(p["bits"]), p.get("offset", 0), p.get("upto", 0), p.get("signed", 0))
            for name, p in self.ports.items()
        ]
        self.driver = {}
        for name, port in self.ports.items():
            if port["direction"] != "output":
                for i, bit in enumerate(port["bits"]):
                    self._drive(bit, ("port", name, i))
        for name, cell in self.cells.items():
            if set(cell["connections"]) - set(cell.get("port_directions", {})):
                raise RepairError(f"pin directions of {name} ({cell['type']}) are unknown")
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] != "input":
                    for i, bit in enumerate(bits):
                        self._drive(bit, ("cell", name, pin, i))

    def _drive(self, bit, source):
        if isinstance(bit, int):
            if bit in self.driver:
                raise RepairError(f"two drivers on one net: {self.driver[bit]} and {source}")
            self.driver[bit] = source

    def loads(self):
        """`(load, bit)` of every cell input pin bit and every top output bit."""
        for name, cell in self.cells.items():
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "input":
                    for i, bit in enumerate(bits):
                        yield ("cell", name, pin, i), bit
        for name, port in self.ports.items():
            if port["direction"] == "output":
                for i, bit in enumerate(port["bits"]):
                    yield ("port", name, i), bit

    def load_name(self, load):
        """The full pin name printed by OpenROAD. Yosys lists bits least significant first."""
        if load[0] == "cell":
            _, instance, pin, index = load
            width = len(self.cells[instance]["connections"][pin])
            name = f"{instance}/{pin}"
        else:
            _, name, index = load
            port = self.ports[name]
            width = len(port["bits"])
            if port.get("upto"):
                index = width - 1 - index
            index += port.get("offset", 0)
        return f"{name}[{index}]" if width > 1 else name

    def source(self, bit, through=frozenset()):
        """What drives `bit`, looking back through the buffers named in `through`."""
        seen = set()
        while isinstance(bit, int):
            found = self.driver.get(bit)
            if found is None:
                return ("undriven",)
            if found[0] != "cell" or found[1] not in through:
                return found
            if found[1] in seen:
                raise RepairError(f"a loop of added buffers at {found[1]}")
            seen.add(found[1])
            bit = self.cells[found[1]]["connections"]["A"][0]
        return ("constant", bit)


def compare_connectivity(before, after):
    """Is `after` exactly `before` plus buffers? Every difference, as text; empty when there is none.

    Every instance of `before` must be in `after` with the same type, every added instance must be a library
    buffer, and every load must have the same driver once the added buffers are looked through.
    """
    problems = []
    added = frozenset(after.cells) - frozenset(before.cells)
    problems += [f"instance removed: {n}" for n in sorted(set(before.cells) - set(after.cells))]
    for name in sorted(set(before.cells) & set(after.cells)):
        if before.cells[name]["type"] != after.cells[name]["type"]:
            problems.append(f"cell changed: {name}")
    for name in sorted(added):
        cell = after.cells[name]
        if not BUFFER.match(cell["type"]) or set(cell["connections"]) != {"A", "X"}:
            problems.append(f"added instance is not a buffer: {name} ({cell['type']})")
    if before.interface != after.interface:
        problems.append("top ports differ")
    if problems:
        return problems
    old = {load: before.source(bit) for load, bit in before.loads()}
    kept = [(load, bit) for load, bit in after.loads() if not (load[0] == "cell" and load[1] in added)]
    new = {load: after.source(bit, added) for load, bit in kept}
    for load in sorted(set(old) | set(new), key=str):
        if old.get(load) != new.get(load):
            problems.append(f"{load}: driven by {old.get(load)}, now {new.get(load)}")
    return problems


def reset_network(netlist):
    """The synchronizer's output net and its buffers: drivers with fan-outs, and full sink pin names."""
    loads = {}
    for load, bit in netlist.loads():
        loads.setdefault(bit, []).append(load)
    roots = [
        (bit, source)
        for bit, source in netlist.driver.items()
        if source[0] == "cell" and source[1].startswith(SYNC) and len(loads.get(bit, [])) > 0
    ]
    # The first synchronizer flop only feeds the second; the second drives the reset.
    roots = [(bit, s) for bit, s in roots if not all(n[0] == "cell" and n[1].startswith(SYNC) for n in loads[bit])]
    if len(roots) != 1:
        raise RepairError(f"expected one reset net out of {SYNC}, found {[s for _, s in roots]}")
    drivers, sinks, todo = [], [], [roots[0]]
    while todo:
        bit, source = todo.pop()
        found = loads.get(bit, [])
        drivers.append({"instance": source[1], "pin": source[2], "fanout": len(found)})
        for load in found:
            cell = netlist.cells.get(load[1]) if load[0] == "cell" else None
            if cell and BUFFER.match(cell["type"]):
                todo.append((cell["connections"]["X"][0], ("cell", load[1], "X", 0)))
            else:
                sinks.append(netlist.load_name(load))
    return drivers, sinks


def sta_pin(instance, pin):
    """Escape slashes inside a flat instance name for `sta::find_pin`."""
    return instance.replace("/", "\\/") + "/" + pin


def parse_violations(report):
    """The rows of `report_check_types -violators -no_line_splits` under each `max ...` heading."""
    kind, out = None, []
    for line in report.splitlines():
        heading = re.match(r"max (slew|capacitance|fanout)\s*$", line.strip())
        if heading:
            kind = "max_transition" if heading.group(1) == "slew" else f"max_{heading.group(1)}"
        elif "(VIOLATED)" in line:
            fields = line.split()
            if kind is None or len(fields) != 5:
                raise RepairError(f"cannot read electrical violation: {line}")
            out.append({"check": kind, "pin": fields[0], "limit": float(fields[1]), "value": float(fields[2])})
    return out


def _run(command, cwd, env, timeout=3600):
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def _tool(command, cwd, env):
    code, out, err = _run(command, cwd, env)
    if code:
        raise RepairError(f"{command[0]} exited {code}: {(out + err).strip()[-2000:]}")
    return out


def _write(path, text):
    with open(path, "w") as fh:
        fh.write(text)


def _read(path):
    with open(path) as fh:
        return fh.read()


def _libraries(pdk_dir, corner):
    cells = os.path.join(pdk_dir, "libs.ref", "sg13g2_stdcell")
    return (
        os.path.join(cells, "lib", f"sg13g2_stdcell_{corner}.lib"),
        os.path.join(cells, "lef", "sg13g2_tech.lef"),
        os.path.join(cells, "lef", "sg13g2_stdcell.lef"),
    )


def _openroad(run_dir, env, name, pdk_dir, corner, netlist, body):
    liberty, tech, cells = _libraries(pdk_dir, corner)
    script = [f"read_liberty {liberty}", f"read_lef {tech}", f"read_lef {cells}", "read_lef sram_stub.lef"]
    clock = f"create_clock -name clk_i -period {PERIOD_NS:g} [get_ports clk_i]"
    script += [f"read_verilog {netlist}", f"link_design {TOP}", clock]
    _write(os.path.join(run_dir, name), "\n".join(script + body) + "\n")
    return _tool(["openroad", "-no_init", "-exit", name], run_dir, env)


def _netlist_json(run_dir, env, pdk_dir, netlist):
    liberty = _libraries(pdk_dir, "typ_1p20V_25C")[0]
    out = netlist.replace(".v", ".json")
    script = f"read_liberty -lib {liberty}; read_verilog -lib blackbox.v; read_verilog {netlist}; "
    script += f"hierarchy -top {TOP}; flatten; write_json {out}"
    _tool(["yosys", "-q", "-p", script], run_dir, env)
    with open(os.path.join(run_dir, out)) as fh:
        return Netlist(json.load(fh))


def buffer(run_dir, synthesized, blackbox_path, parameters, dont_use, pdk_dir, env):
    """Write `buffered.v` in `run_dir` from the `synthesized` netlist; returns the two netlists and the facts.

    `flat.v` is the synthesis netlist flattened by Yosys, without the SRAM `#(...)` overrides.
    """
    shutil.copy(synthesized, os.path.join(run_dir, "synth.v"))
    blackbox = black_box_at(_read(blackbox_path), parameters)
    _write(os.path.join(run_dir, "blackbox.v"), blackbox)
    _write(os.path.join(run_dir, "sram_stub.lef"), stub_lef(black_box_ports(blackbox, parameters["AW"])))
    liberty = _libraries(pdk_dir, "typ_1p20V_25C")[0]
    script = [f"read_liberty -lib {liberty}", "read_verilog -lib blackbox.v", "read_verilog synth.v"]
    script += [f"hierarchy -top {TOP}", "flatten -noscopeinfo -separator /"]
    script += ["write_verilog -noattr -simple-lhs flat.v"]
    _write(os.path.join(run_dir, "flat.ys"), "\n".join(script) + "\n")
    _tool(["yosys", "-q", "flat.ys"], run_dir, env)
    text, removed = strip_parameters(_read(os.path.join(run_dir, "flat.v")))
    _write(os.path.join(run_dir, "flat.v"), text)

    before = _netlist_json(run_dir, env, pdk_dir, "flat.v")
    drivers, sinks = reset_network(before)
    if len(drivers) != 1:
        raise RepairError("the synthesis netlist already has buffers on the reset net")
    root = sta_pin(drivers[0]["instance"], drivers[0]["pin"])
    repair = [f"set_dont_use {{{cell}}}" for cell in dont_use]
    repair += [
        f"set reset [get_full_name [[sta::find_pin {{{root}}}] net]]",
        "foreach net [get_nets *] { if {[get_full_name $net] ne $reset} { set_dont_touch $net } }",
        "repair_design -pre_placement",
        "write_verilog buffered.v",
    ]
    buffered = os.path.join(run_dir, "buffered.v")
    _openroad(run_dir, env, "repair.tcl", pdk_dir, "typ_1p20V_25C", "flat.v", repair)
    first = _read(buffered)
    _openroad(run_dir, env, "repair.tcl", pdk_dir, "typ_1p20V_25C", "flat.v", repair)
    if _read(buffered) != first:
        raise RepairError("two repair runs on one input gave different netlists")
    _write(buffered, restore_port_order(first, text))
    after = _netlist_json(run_dir, env, pdk_dir, "buffered.v")
    return before, after, {"overrides_removed": removed, "root_pin": f"{drivers[0]['instance']}/{drivers[0]['pin']}"}


def equivalence(run_dir, pdk_dir, env, macros):
    """`klt equiv` of `flat.v` against `buffered.v`, as the tool reports it: the whole design, then with the
    memory instances cut out.

    The whole design must get a verdict. After an inconclusive verdict the SRAM cut can be refused.
    Each response is kept in `run_dir` as `equiv_response_<n>.json`.
    """
    liberty = _libraries(pdk_dir, "typ_1p20V_25C")[0]
    side = {"top": TOP, "liberty": liberty, "blackbox_verilog": ["blackbox.v"]}
    request = {
        "schema": "klt.equiv.request/1",
        "engine": "yosys-sequential",
        "timeout_s": 600,
        "gold": dict(side, sources=["flat.v"]),
        "gate": dict(side, sources=["buffered.v"]),
    }
    out = []
    attempts = (("whole design", {}), ("memory instances cut", {"opaque_cut": sorted(macros)}))
    for number, (name, extra) in enumerate(attempts):
        _write(os.path.join(run_dir, "equiv.json"), json.dumps(dict(request, **extra), indent=1))
        try:
            _, stdout, stderr = _run(["klt", "equiv", "equiv.json", "--format", "json"], run_dir, env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RepairError(f"klt equiv, {name}: {exc}") from exc
        try:
            # `klt` writes an error document to stderr, a verdict to stdout.
            response = json.loads(stdout.strip() or stderr[stderr.find("{") :])
        except ValueError:
            raise RepairError(f"klt equiv gave no response: {stderr.strip()[-2000:]}") from None
        kept = os.path.join(run_dir, f"equiv_response_{number}.json")
        _write(kept, json.dumps(response, indent=1))
        error = response.get("error")
        status = response.get("status")
        if error is not None:
            message = error["message"]
            # The pinned klt identifies a refused cut by the request field and the instance it rejected.
            refused = any(message.startswith(f"request.opaque_cut '{macro}':") for macro in macros)
            if not extra or out[0]["status"] != "inconclusive" or not refused or status is not None:
                raise RepairError(f"klt equiv, {name}: {message}; see {kept}")
            status = "error"
            messages = [message]
        elif status not in ("equivalent", "inconclusive"):
            detail = json.dumps(response.get("diagnostics", []))[:2000]
            raise RepairError(f"klt equiv, {name}: {status}; see {kept}: {detail}")
        else:
            messages = sorted({d["message"] for d in response.get("diagnostics", [])})
        out.append({"attempt": name, "engine": "yosys-sequential", "status": status, "messages": messages})
    return out


def corner_electrical(run_dir, env, pdk_dir, corner, drivers, sinks):
    """Largest fan-out, slew and load on the reset network at `corner`, and its slew and capacitance violations."""
    lookups = [sta_pin(d["instance"], d["pin"]) for d in drivers]
    body = ["report_check_types -max_slew -max_capacitance -violators -no_line_splits"]
    body.append("foreach name {" + " ".join(f"{{{p}}}" for p in lookups) + "} {")
    body.append("  set pin [sta::find_pin $name]")
    body.append('  puts "PIN $name [get_property $pin slew_max]"')
    body.append("  report_net -digits 6 [get_full_name [$pin net]]")
    body.append("}")
    out = _openroad(run_dir, env, f"electrical_{corner}.tcl", pdk_dir, corner, "buffered.v", body)
    found = re.findall(r"^PIN (\S+) (\S+)$.*?^\s*Pin capacitance: (?:[\d.]+-)?([\d.]+)", out, re.M | re.S)
    if [name for name, _, _ in found] != lookups:
        raise RepairError(f"{corner}: not every reset driver was reported")
    # report_check_types prints flat names with literal slashes. Match the entire pin, including bus indices.
    network = set(sinks)
    network.update(f"{d['instance']}/{d['pin']}" for d in drivers)
    network.update(f"{d['instance']}/A" for d in drivers[1:])
    violations = parse_violations(out.split("\nPIN ")[0])
    on_reset = [v for v in violations if v["pin"] in network]
    return {
        "corner": corner,
        "max_fanout": max(d["fanout"] for d in drivers),
        "max_slew_ns": round(max(float(slew) for _, slew, _ in found), 5),
        "max_capacitance_pf": round(max(float(cap) for _, _, cap in found), 5),
        "violations": on_reset,
    }
