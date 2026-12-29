"""Pre-route logic timing estimate of the area study's SoC netlist: `python3 timing.py {measure,record,check}`.

The netlist is the area harness's own (`flow/area`, boot-ROM image `boot`). `klt sta` times it at three
corners with an ideal clock, no wire-load model and no I/O delays. See README.md.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
AREA = os.path.join(REPO, "flow", "area")
sys.path.insert(0, AREA)

from harness import netlist  # noqa: E402

BUILD = os.path.join(REPO, "flow", "build", "timing")
RECORDS = os.path.join(REPO, "verification", "records", "timing")
AREA_RECORDS = os.path.join(REPO, "verification", "records", "area")
PDK = "ihp-sg13g2"
LIBRARY = "sg13g2_stdcell"
CORNERS = ("slow_1p08V_125C", "typ_1p20V_25C", "fast_1p32V_m40C")
TOP = "soc_top"
IMAGE = "boot"
CLOCK = "clk_i"
PERIOD_NS = 20.0
MEMORY = "soc_sram_i"
LATCH_CELL = "sg13g2_dllrq_1"
# The area harness check that klt builds reporting open inputs and undriven nets as critical fail on a
# netlist whose bytes are unchanged. Any other failed check stops this study.
TOLERATED_AREA_CHECKS = {"the structural report is clean"}
# The OpenSTA path group of each check type `klt sta` names.
GROUPS = {
    "setup": "clk_i",
    "latch_setup": "clk_i",
    "hold": "clk_i",
    "recovery": "asynchronous",
    "removal": "asynchronous",
    "clock_gating_setup": "gated clock",
    "clock_gating_hold": "gated clock",
}


class TimingError(Exception):
    pass


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def strip_parameters(text, cell=MEMORY):
    """Remove the `#(...)` override from every `cell` instance; OpenSTA's Verilog reader rejects it.

    Returns the new text and the number of overrides removed. Nothing else changes.
    """
    pattern = re.compile(r"^([ \t]*" + re.escape(cell) + r")[ \t]+#\(\n(?:[ \t]*\.\w+\([^\n]*\n)*?[ \t]*\)", re.M)
    return pattern.subn(r"\1", text)


def memory_pins(text, blackbox, cell=MEMORY):
    """Per memory instance, the connected pin bits, from the netlist as synthesized (with its overrides).

    Data and control input bits are the path endpoints this study leaves out, output bits the startpoints.
    """
    ports = re.findall(r"^\s*(input|output)\s+wire\s+(?:\[([^\]]+)\]\s+)?(\w+)", blackbox, re.M)
    out = []
    for body in re.findall(r"^module\s.*?^endmodule", text, re.M | re.S):
        ties = set(re.findall(r"sg13g2_tie(?:lo|hi)\s+\S+\s*\(\s*\.L_(?:LO|HI)\(([^()]+?)\s*\)", body))
        found = re.finditer(
            r"^[ \t]*" + cell + r"[ \t]+#\((.*?)\n[ \t]*\)[ \t]+(\\\S+|\w+)[ \t]*\((.*?)\n[ \t]*\);", body, re.M | re.S
        )
        for m in found:
            width_aw = int(re.search(r"\.AW\(\d+'s?d(\d+)\)", m.group(1)).group(1))
            connections = dict(re.findall(r"^\s*\.(\w+)\((.*)\),?$", m.group(3), re.M))
            inst = {"instance": m.group(2).lstrip("\\"), "clock_pins": 0, "input_bits": 0, "tied_input_bits": 0}
            inst.update(output_bits=0, unconnected_bits=0)
            for direction, span, name in ports:
                if not span:
                    width = 1
                elif span == "AW-1:0":
                    width = width_aw
                else:
                    high, low = span.split(":")
                    width = int(high) - int(low) + 1
                expression = connections.get(name, "").strip()
                if not expression:
                    inst["unconnected_bits"] += width
                elif name.startswith("clk"):
                    inst["clock_pins"] += width
                elif direction == "output":
                    inst["output_bits"] += width
                else:
                    inst["input_bits"] += width
                    if expression.startswith("{"):
                        inst["tied_input_bits"] += sum(n.strip() in ties for n in expression[1:-1].split(","))
                    elif expression in ties:
                        inst["tied_input_bits"] += width
            out.append(inst)
    return out


def instance_paths_of(text, cell_type, top=TOP):
    """The hierarchical instance names (`/`-separated) of every `cell_type` under `top`."""
    modules = netlist.parse(text)

    def walk(name, prefix):
        for cell in modules[name].cells:
            if cell.type == cell_type:
                yield prefix + cell.name
            elif cell.type in modules:
                yield from walk(cell.type, f"{prefix}{cell.name}/")

    return list(walk(top, ""))


def request(netlist_name, latches):
    return {
        "schema": "klt.sta.request/1",
        "verilog": netlist_name,
        "hdl_toplevel": TOP,
        "pdk": {"cell_library": LIBRARY, "corners": list(CORNERS)},
        "constraints": {
            "clock_port": CLOCK,
            "clock_period_ns": PERIOD_NS,
            "report_path_stages": True,
            "max_violating_endpoints": 20000,
            "report_instances": latches,
        },
        "macros": [{"cell": MEMORY}],
    }


def attribute(path, stages, fanout_limit, period_ns=PERIOD_NS):
    """Depth, fanout and the load-or-depth verdict of one failing path from its stage table.

    A stage whose driver exceeds the Liberty's default fanout limit is overloaded. The miss is put to load
    if the path would meet with those stages' whole delay removed, to logic depth if it has no such stage,
    and to both otherwise.
    """
    slack = path["slack_ns"]
    arrival = stages[-1]["path_ns"]
    driven = [s for s in stages if s["fanout"] is not None]
    worst = max(driven, key=lambda s: s["fanout"])
    heavy = [s for s in driven if s["fanout"] > fanout_limit]
    load_ns = sum(s["incr_ns"] for s in heavy)
    if slack >= 0:
        verdict = "meets"
    elif slack + load_ns >= 0:
        verdict = "load"
    elif not heavy:
        verdict = "logic depth"
    else:
        verdict = "load and logic depth"
    return {
        "logic_depth": len(stages) - 2,
        "largest_fanout": worst["fanout"],
        "largest_fanout_pin": worst["pin"],
        "largest_fanout_cap_pf": worst["cap_pf"],
        "largest_fanout_delay_ns": worst["incr_ns"],
        "largest_fanout_slew_ns": worst["slew_ns"],
        "arrival_ns": round(arrival, 5),
        "required_ns": round(arrival + slack, 5),
        "endpoint_requirement_ns": round(period_ns - arrival - slack, 5),
        "fanout_limit": fanout_limit,
        "overloaded_stages": len(heavy),
        "overloaded_delay_ns": round(load_ns, 5),
        "slack_without_overloaded_delay_ns": round(slack + load_ns, 5),
        "attribution": verdict,
    }


def corner_summary(corner, fanout_limit, latches):
    """One `corners[]` entry of the `klt sta` response, reduced to what the record states."""
    name = corner["corner"]
    if corner["timing_status"] != "constrained":
        raise TimingError(f"{name}: timing_status is {corner['timing_status']}")
    violators = corner["violating_endpoints"]
    if violators["status"] != "ok" or violators["setup_truncated"] or violators["hold_truncated"]:
        raise TimingError(f"{name}: the violating-endpoint list is incomplete")
    groups = []
    for side in ("setup", "hold"):
        worst = corner[f"worst_{side}_path"]
        rows = corner["worst_paths_by_group"][side]
        for group in dict.fromkeys(GROUPS.values()):
            found = [p for p in rows if GROUPS[p["check_type"]] == group]
            if not found:
                continue
            top = min(found, key=lambda p: p["slack_ns"])
            listed = sum(GROUPS[v["check_type"]] == group for v in violators[side])
            row = {
                "side": side,
                "group": group,
                "check_type": top["check_type"],
                "startpoint": top["startpoint"],
                "endpoint": top["endpoint"],
                "slack_ns": top["slack_ns"],
                "violating_endpoints": listed,
                "failing": top["slack_ns"] < 0,
            }
            if row["failing"]:
                if (worst["startpoint"], worst["endpoint"]) != (top["startpoint"], top["endpoint"]):
                    raise TimingError(f"{name}: no stage table for the failing {side} path of group {group}")
                row["path"] = attribute(top, worst["stages"]["stages"], fanout_limit)
                row["stages"] = worst["stages"]["stages"]
            groups.append(row)
        if sum(g["violating_endpoints"] for g in groups if g["side"] == side) != corner[f"{side}_violation_count"]:
            raise TimingError(f"{name}: the {side} violators do not add up to the reported count")
    completeness = corner["constraint_completeness"]
    electrical = corner["electrical_checks"]
    return {
        "corner": name,
        "worst_setup_slack_ns": corner["worst_slack_ns"],
        "worst_hold_slack_ns": corner["worst_hold_slack_ns"],
        "setup_violating_endpoints": corner["setup_violation_count"],
        "hold_violating_endpoints": corner["hold_violation_count"],
        "groups": groups,
        "unconstrained_endpoints": completeness["unconstrained_endpoints"]["count"],
        "unclocked_registers": completeness["unclocked_registers"]["count"],
        "unconstrained_inputs": completeness["unconstrained_inputs"]["count"],
        "latch_paths": {latch: corner["instance_paths"][latch] for latch in latches},
        "max_capacitance_violating_nets": electrical["max_capacitance"]["net_count"],
        "max_transition_violating_nets": electrical["max_transition"]["net_count"],
        "liberty_sha256": corner["deck"]["content_hash"].split(":")[-1],
    }


def trimmed(response):
    """The response a record keeps: host-run logs dropped, the violator lists reduced to counts per check."""
    kept = json.loads(json.dumps(response))
    for corner in kept["corners"]:
        corner.pop("engine_log", None)
        violators = corner["violating_endpoints"]
        for side in ("setup", "hold"):
            counts = {}
            for row in violators[side]:
                key = f"{row['check_type']} from {row['startpoint']}"
                counts[key] = counts.get(key, 0) + 1
            violators[side] = counts
    return kept


def render(doc):
    """The record's README, from `timing.json` alone."""
    n, x, b = doc["netlist"], doc["excluded_memory"], doc["boundary"]
    lines = [
        f"# Pre-route logic timing estimate at {PERIOD_NS:g} ns: `{doc['record']}`",
        "",
        "**This is a pre-route estimate and not signoff evidence.** Nothing is placed or routed, no net has wire",
        "parasitics, the clock is ideal and the netlist is raw synthesis output without buffering or sizing.",
        "",
        "## Netlist",
        "",
        "All three corners time one file.",
        "",
        f"- Timed netlist sha256: `{n['timed_sha256']}`",
        f"- Boot-ROM image: `{n['image']}` (`{n['image_path']}`, sha256 `{n['image_sha256']}`)",
        f"- Synthesis netlist sha256 (`flow/area`, run `soc_{n['image']}`): `{n['synthesis_sha256']}`",
        f"- Area record `{n['area_record']}` gives `{n['area_record_sha256']}` for that run: "
        + ("**the same**." if n["synthesis_sha256"] == n["area_record_sha256"] else "**they differ**."),
        f"- The timed file is the synthesis netlist with the `#(...)` parameter override removed from the "
        f"{n['overrides_removed']} `{MEMORY}` instances, which OpenSTA cannot read. No connection changes.",
    ]
    if doc["area_harness"]["failed_checks"]:
        lines.append(
            f"- The area harness exited {doc['area_harness']['exit']} with this `klt`: "
            + "; ".join(doc["area_harness"]["failed_checks"])
            + ". The netlist reports "
            + f"{doc['area_harness']['open_input_pins']} open input pin and "
            + f"{doc['area_harness']['undriven_nets']} undriven nets, which newer `klt` calls critical."
        )
    lines += [
        "",
        "## Boundary conditions",
        "",
        f"- Clock: `{CLOCK}`, {PERIOD_NS:g} ns, ideal (no latency, skew or uncertainty), also through the core's"
        " clock gate.",
        f"- Wire-load model: {b['wire_load_model']}. A net carries only the pin capacitance on it.",
        "- I/O delays: none. **Paths from input ports and to output ports are unconstrained** and have no slack.",
        "- Unconstrained endpoints: "
        + ", ".join(f"{c['unconstrained_endpoints']} at `{c['corner']}`" for c in doc["corners"])
        + f". Inputs without an arrival: {doc['corners'][0]['unconstrained_inputs']}."
        + f" Unclocked registers: {doc['corners'][0]['unclocked_registers']}.",
        "",
        "## Memory paths excluded",
        "",
        f"`{MEMORY}` is an untimed black box, so no path starts or ends at it. The counts below are **connected pin"
        " bits** read from the netlist, not paths.",
        "",
        "| Instance | Input bits (endpoints) | of which tied to a constant | Output bits (startpoints) | Clock pins |",
        "|---|---|---|---|---|",
    ]
    for i in x["instances"]:
        lines.append(
            f"| `{i['instance']}` | {i['input_bits']} | {i['tied_input_bits']} | {i['output_bits']} |"
            f" {i['clock_pins']} |"
        )
    lines += [
        f"| **total** | **{x['input_bits']}** | **{x['tied_input_bits']}** | **{x['output_bits']}** |"
        f" **{x['clock_pins']}** |",
        "",
        "The black box also drops its pins' capacitance, so cells that drive a memory pin are optimistic here.",
        "",
        "## Results",
        "",
        "| Corner | Worst setup slack (ns) | Setup violating endpoints | Worst hold slack (ns) |"
        " Hold violating endpoints |",
        "|---|---|---|---|---|",
    ]
    for c in doc["corners"]:
        lines.append(
            f"| `{c['corner']}` | {c['worst_setup_slack_ns']:.3f} | {c['setup_violating_endpoints']} |"
            f" {c['worst_hold_slack_ns']:.3f} | {c['hold_violating_endpoints']} |"
        )
    lines += [
        "",
        "## Path groups",
        "",
        "| Corner | Side | Group | Worst check | Slack (ns) | Violating endpoints | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in doc["corners"]:
        for g in c["groups"]:
            lines.append(
                f"| `{c['corner']}` | {g['side']} | {g['group']} | {g['check_type']} | {g['slack_ns']:.3f} |"
                f" {g['violating_endpoints']} | {'**fails**' if g['failing'] else 'does not fail'} |"
            )
    failing = [(c, g) for c in doc["corners"] for g in c["groups"] if g["failing"]]
    lines += ["", "## Misses and their attribution", ""]
    if not failing:
        lines.append("Nothing misses.")
    else:
        lines += [
            f"A stage is overloaded when its driver's fanout exceeds the Liberty's `default_max_fanout`"
            f" ({b['fanout_limit']:g}). A miss is put to **load** if the path would meet with the whole delay of its"
            " overloaded stages removed. Logic depth counts the cells between the launching and capturing pins.",
            "",
            "| Corner | Group, side | Top path | Logic depth | Largest fanout | Load on it (pF) |"
            " Its delay (ns) | Arrival (ns) | Endpoint requirement (ns) | Slack (ns) |"
            " Slack without overloaded delay (ns) | Attribution |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for c, g in failing:
            p = g["path"]
            lines.append(
                f"| `{c['corner']}` | {g['group']}, {g['side']} | `{g['startpoint']}` to `{g['endpoint']}` |"
                f" {p['logic_depth']} | {p['largest_fanout']} | {p['largest_fanout_cap_pf']:.3f} |"
                f" {p['largest_fanout_delay_ns']:.3f} | {p['arrival_ns']:.3f} | {p['endpoint_requirement_ns']:.3f} |"
                f" {g['slack_ns']:.3f} | {p['slack_without_overloaded_delay_ns']:.3f} | {p['attribution']} |"
            )
        lines += [
            "",
            "The Liberty tables do not reach loads and slews this large (`max_capacitance` violating nets: "
            + ", ".join(f"{c['max_capacitance_violating_nets']} at `{c['corner']}`" for c in doc["corners"])
            + "), so the failing delays and endpoint requirements are extrapolations. Read them as "
            '"this net needs a buffer tree", not as nanoseconds.',
        ]
    lines += [
        "",
        "## The latch",
        "",
        f"The netlist holds one latch (`{LATCH_CELL}`, the core's clock gate) with `RESET_B` open, so that pin has no"
        " recovery or removal check. The paths into and out of the latch are constrained:",
        "",
        "| Corner | Path | Check | Slack (ns) |",
        "|---|---|---|---|",
    ]
    for c in doc["corners"]:
        for latch, paths in c["latch_paths"].items():
            for direction in ("into", "out_of"):
                for side in ("setup", "hold"):
                    p = paths[direction][side]
                    slack = "n/a" if p["slack_ns"] is None else f"{p['slack_ns']:.3f}"
                    lines.append(
                        f"| `{c['corner']}` | {direction.replace('_', ' ')} `{latch}` | {p['check_type']} | {slack} |"
                    )
    lines += [
        "",
        "## What this does not show",
        "",
        "- Wire delay, clock-tree skew and latency, and the memory's own arcs. All are left out.",
        "- The clock gate's output drives its registers with no clock tree. The ideal clock hides that load. The",
        "  response's `clock_skew_ns` comes from a skew report that propagates through it, and is not a result.",
        "- A group that does not fail here can fail once placed and routed.",
        "",
        "## Regenerate",
        "",
        "`make -C flow/timing record` from a clean `flow/area` and `flow/timing` (see `flow/timing/README.md`).",
        "",
        "## Tools and inputs",
        "",
    ]
    lines += [f"- {name}: `{version}`" for name, version in doc["tools"].items()]
    lines.append(f"- PDK: IHP-Open-PDK `{doc['pdk']['release']}`, commit `{doc['pdk']['commit']}`")
    lines += [f"- Liberty `{c['corner']}` sha256: `{c['liberty_sha256']}`" for c in doc["corners"]]
    lines += ["", "The full figures are in `timing.json`, the request and trimmed response under `sta/`.", ""]
    return "\n".join(lines)


def _output(command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        raise TimingError(f"cannot run {command[0]}") from None
    if done.returncode or not done.stdout.strip():
        raise TimingError(f"{' '.join(command)} exited {done.returncode}")
    return done.stdout.splitlines()[0].strip()


def _pdk_root():
    if os.environ.get("PDK_ROOT"):
        return os.environ["PDK_ROOT"]
    done = subprocess.run(["klt", "pdk", "find", "--pdk", PDK, "--format", "json"], capture_output=True, text=True)
    try:
        return json.loads(done.stdout)["root"]
    except (ValueError, KeyError):
        raise TimingError(f"no {PDK} install found; set PDK_ROOT") from None


def measure(record_id):
    """Synthesize through the area harness, time the netlist and return (document, request, response)."""
    pdk_root = _pdk_root()
    # The openroad on a fleet host is a container that mounts $PWD and $PDK_ROOT only.
    env = dict(os.environ, PDK_ROOT=pdk_root)
    tools = {
        "klt": _output(["klt", "--version"]),
        "yosys": _output(["yosys", "-V"]),
        "sv2v": _output(["sv2v", "--version"]),
    }
    shutil.rmtree(BUILD, ignore_errors=True)
    area_out = os.path.join(BUILD, "area-report")
    done = subprocess.run([sys.executable, "-m", "harness", "measure", "--out", area_out], cwd=AREA, env=env)
    area_exit = done.returncode
    if area_exit not in (0, 1) or not os.path.isfile(os.path.join(area_out, "area.json")):
        raise TimingError(f"the area harness exited {done.returncode} without a report")
    with open(os.path.join(area_out, "area.json")) as fh:
        area = json.load(fh)
    failed = sorted({c["name"] for c in area["checks"] if not c["ok"]})
    unexpected = [n for n in failed if n.split(": ")[-1] not in TOLERATED_AREA_CHECKS]
    if unexpected:
        raise TimingError("area harness checks failed: " + "; ".join(unexpected))

    run = f"soc_{IMAGE}"
    synthesized = os.path.join(
        REPO, "flow", "build", "area", f"synth_{run}", ".klt", "synthesize", TOP, f"{TOP}_synth.v"
    )
    response = area["synthesis"]["runs"][run]["response"]
    if sha256_file(synthesized) != response["netlist_sha256"]:
        raise TimingError("the netlist on disk is not the one the area harness reported")
    with open(synthesized) as fh:
        text = fh.read()
    with open(os.path.join(AREA, "blackbox", f"{MEMORY}_blackbox.v")) as fh:
        instances = memory_pins(text, fh.read())
    timed_text, removed = strip_parameters(text)
    if len(instances) != 2 or removed != 2:
        raise TimingError(f"expected two {MEMORY} instances, found {len(instances)} and removed {removed} overrides")
    latches = instance_paths_of(text, LATCH_CELL)
    if len(latches) != 1:
        raise TimingError(f"expected one {LATCH_CELL}, found {latches}")

    run_dir = os.path.join(BUILD, "sta")
    os.makedirs(run_dir)
    timed = os.path.join(run_dir, f"{TOP}_timed.v")
    with open(timed, "w") as fh:
        fh.write(timed_text)
    req = request(os.path.basename(timed), latches)
    with open(os.path.join(run_dir, "request.json"), "w") as fh:
        json.dump(req, fh, indent=1)
    command = ["klt", "sta", "request.json", "--pdk", PDK, "--pdk-root", pdk_root, "--format", "json"]
    done = subprocess.run(command, cwd=run_dir, env=env, capture_output=True, text=True, timeout=3600)
    with open(os.path.join(run_dir, "response.json"), "w") as fh:
        fh.write(done.stdout)
    try:
        sta = json.loads(done.stdout)
    except ValueError:
        raise TimingError(f"klt sta exit {done.returncode}: {done.stderr.strip()[-2000:]}") from None
    if "error" in sta:
        raise TimingError("klt sta failed: " + sta["error"]["message"][:2000])
    if [c["corner"] for c in sta["corners"]] != list(CORNERS):
        raise TimingError("klt sta did not return the three corners")

    lib_dir = os.path.join(pdk_root, PDK, "libs.ref", LIBRARY, "lib")
    with open(os.path.join(lib_dir, f"{LIBRARY}_typ_1p20V_25C.lib")) as fh:
        fanout_limit = float(re.search(r"default_max_fanout\s*:\s*([\d.]+)", fh.read()).group(1))
    corners = [corner_summary(c, fanout_limit, latches) for c in sta["corners"]]
    for c in corners:
        if c["liberty_sha256"] != sha256_file(os.path.join(lib_dir, f"{LIBRARY}_{c['corner']}.lib")):
            raise TimingError(f"{c['corner']}: the Liberty hash in the response is not the installed file's")

    with open(os.path.join(AREA, "pins.json")) as fh:
        pins = json.load(fh)
    previous = sorted(n for n in os.listdir(AREA_RECORDS) if os.path.isdir(os.path.join(AREA_RECORDS, n)))[-1]
    with open(os.path.join(AREA_RECORDS, previous, "area.json")) as fh:
        previous_sha = json.load(fh)["synthesis"]["runs"][run]["response"]["netlist_sha256"]
    tools["openroad"] = sta["engine_version"]
    release = pins["repositories"]["pdk"]["release"]
    if sta["provenance"]["pdk"]["install"]["version"] != release.lstrip("v"):
        raise TimingError(f"the PDK install is not release {release}")
    doc = {
        "schema": 1,
        "record": record_id,
        "estimate": True,
        "signoff_evidence": False,
        "netlist": {
            "synthesis_sha256": response["netlist_sha256"],
            "timed_sha256": sha256_file(timed),
            "overrides_removed": removed,
            "image": IMAGE,
            "image_path": next(f["path"] for f in pins["files"] if f["role"] == f"rom-image-{IMAGE}"),
            "image_sha256": area["logic"]["images"][IMAGE]["sha256"],
            "area_record": previous,
            "area_record_sha256": previous_sha,
        },
        "area_harness": {
            "exit": area_exit,
            "failed_checks": failed,
            "open_input_pins": response["structural"].get("open_input_pins", 0),
            "undriven_nets": response["structural"].get("undriven_nets", 0),
        },
        "boundary": {
            "clock_port": CLOCK,
            "clock_period_ns": PERIOD_NS,
            "clock_mode": sta["clock_mode"],
            "wire_load_model": sta["wire_load_model"] or "none",
            "io_delays": "none",
            "fanout_limit": fanout_limit,
        },
        "excluded_memory": {
            "counted": "connected pin bits",
            "instances": instances,
            **{k: sum(i[k] for i in instances) for k in ("input_bits", "tied_input_bits", "output_bits", "clock_pins")},
        },
        "corners": corners,
        "tools": tools,
        "pdk": {"release": release, "commit": pins["repositories"]["pdk"]["commit"]},
    }
    return doc, req, trimmed(sta)


def write(out_dir, doc, req, response):
    os.makedirs(os.path.join(out_dir, "sta"), exist_ok=True)
    for name, content in (("timing.json", doc), ("sta/request.json", req), ("sta/response.json", response)):
        with open(os.path.join(out_dir, name), "w") as fh:
            json.dump(content, fh, indent=1)
            fh.write("\n")
    with open(os.path.join(out_dir, "README.md"), "w") as fh:
        fh.write(render(doc))


def _git(*args):
    return subprocess.run(("git", "-C", REPO, *args), capture_output=True, text=True, check=True).stdout.strip()


def check(records):
    """Every committed record's README is what its `timing.json` renders. Needs no tools."""
    bad = 0
    names = sorted(os.listdir(records)) if os.path.isdir(records) else []
    for name in names:
        with open(os.path.join(records, name, "timing.json")) as fh:
            doc = json.load(fh)
        with open(os.path.join(records, name, "README.md")) as fh:
            ok = fh.read() == render(doc) and doc["record"] == name
        print(f"record {name}: " + ("ok" if ok else "FAILED: README.md is not what timing.json renders"))
        bad += not ok
    if not names:
        print(f"no record under {records}")
    return 1 if bad or not names else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("measure", "record", "check"))
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(RECORDS)
    try:
        if args.command == "measure":
            out = os.path.join(BUILD, "report")
            write(out, *measure("unrecorded"))
        else:
            dirty = _git("status", "--porcelain", "--", "flow/area", "flow/timing")
            if dirty and not args.allow_dirty:
                raise TimingError("a record names the commit it measured; uncommitted changes:\n" + dirty)
            commit = _git("rev-parse", "HEAD")
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            record_id = f"{stamp}-{commit[:7]}"
            doc, req, response = measure(record_id)
            out = os.path.join(RECORDS, record_id)
            write(out, doc, req, response)
            with open(os.path.join(out, "provenance.json"), "w") as fh:
                provenance = {
                    "record": record_id,
                    "generated_utc": stamp,
                    "source_commit": commit,
                    "source_tree_dirty": bool(dirty),
                    "estimate": True,
                    "tools": doc["tools"],
                    "netlist_sha256": doc["netlist"]["timed_sha256"],
                    "rerun": ["make -C flow/timing record", "make -C flow/timing check"],
                }
                json.dump(provenance, fh, indent=1)
                fh.write("\n")
    except TimingError as e:
        print(f"timing: {e}", file=sys.stderr)
        return 1
    print(f"report: {os.path.relpath(os.path.join(out, 'README.md'), REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
