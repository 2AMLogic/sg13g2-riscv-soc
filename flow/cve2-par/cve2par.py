"""Standalone place-and-route trial of the pinned `cve2_top`: `python3 cve2par.py <stage>`.

Stages, in order: prepare, par, sta, checks, record. `all` runs the first four. See README.md.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import netlist

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "flow", "area"))

from harness import liberty, synth  # noqa: E402

BUILD = os.path.join(REPO, "flow", "build", "cve2-par")
SYNTH = os.path.join(BUILD, "synth")
RUN = os.path.join(BUILD, "par")
PNR = os.path.join(RUN, ".klt", "place-and-route")
RECORDS = os.path.join(REPO, "verification", "records", "par")
REQUESTS = os.path.join(HERE, "requests")
PDK = "ihp-sg13g2"
LIBRARY = "sg13g2_stdcell"
TOP = "cve2_top"
CLOCK = "clk_i"
CORNERS = ("typ_1p20V_25C", "slow_1p08V_125C", "fast_1p32V_m40C")
RCX_RULES = "libs.tech/librelane/openrcx/IHP_rcx_patterns.rules"
# The `u_core` instantiation in rtl/common/soc_top.sv.
PARAMETERS = {"MHPMCounterNum": 10, "MHPMCounterWidth": 40, "RV32E": 0, "RV32M": 2, "XInterface": 0}
# Fill cells carry no logic; they are left out of the utilization area.
FILL = re.compile(r"sg13g2_(fill|decap)_")
# Fault-control geometry, in µm, inside the empty margin between die and core.
FAULTS = {
    "drc": {"layer": [10, 0], "box": [2.0, 2.0, 2.05, 4.0]},
    "erc-island": {"layer": [8, 0], "box": [2.0, 2.0, 3.0, 3.0], "label": ["VDD", [8, 25], 2.5, 2.5]},
}


def pdk_root():
    return os.path.abspath(os.environ.get("PDK_ROOT") or os.path.expanduser("~/share/pdk"))


def env():
    # The host's `openroad` is a container wrapper that mounts $PDK_ROOT and the working directory only.
    return dict(os.environ, PDK_ROOT=pdk_root(), PDK=PDK)


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def read(path):
    with open(path) as fh:
        return fh.read()


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")


def scrub(text):
    return (text.replace(REPO + "/", "").replace(REPO, ".").replace(pdk_root(), "$PDK_ROOT")
            .replace(os.path.expanduser("~"), "~"))


# `checks` runs two klt processes at once; both record their command.
COMMANDS_LOCK = threading.Lock()


def klt(args, cwd=RUN, out=None, log=None, ok=(0,)):
    """Run `klt ... --format json`, keep the response in `out`, and return it."""
    started = time.time()
    done = subprocess.run(["klt", *args, "--format", "json"], cwd=cwd, env=env(), capture_output=True, text=True)
    if log:
        with open(os.path.join(cwd, log), "w") as fh:
            fh.write(done.stderr)
    text = done.stdout if done.stdout.strip() else done.stderr
    start = 0 if text.startswith("{") else text.find("\n{") + 1
    try:
        response = json.JSONDecoder().raw_decode(text[start:])[0]
    except ValueError:
        raise SystemExit(f"klt {args[0]}: exit {done.returncode}, no JSON: {done.stderr[-3000:]}") from None
    if out:
        write_json(os.path.join(cwd, out), response)
        with COMMANDS_LOCK:
            commands = os.path.join(cwd, "commands.json")
            seen = json.loads(read(commands)) if os.path.exists(commands) else {}
            seen[out.removesuffix(".json")] = " ".join(["klt", *args, "--format", "json"])
            write_json(commands, seen)
    if done.returncode not in ok or "error" in response:
        raise SystemExit(f"klt {args[0]}: exit {done.returncode}: {json.dumps(response.get('error', response))[:3000]}")
    print(f"klt {args[0]}: exit {done.returncode}, {time.time() - started:.0f} s", flush=True)
    return response, done.returncode


# --- prepare ----------------------------------------------------------------

def check_pdk():
    pins = json.loads(read(os.path.join(REPO, "flow", "area", "pins.json")))
    for entry in pins["files"]:
        if entry["repo"] == "pdk" and sha256(os.path.join(pdk_root(), entry["path"])) != entry["sha256"]:
            raise SystemExit(f"PDK file differs from the pin: {entry['path']}")


def prepare():
    check_pdk()
    shutil.rmtree(BUILD, ignore_errors=True)
    os.makedirs(SYNTH)
    os.makedirs(RUN)
    subprocess.run([os.path.join(REPO, "scripts", "fetch-cve2.sh")], check=True)  # hash-checked against the lock
    lock = json.loads(read(os.path.join(REPO, "reuse.lock.json")))
    files = [f["upstream"] for i in lock["imports"] if i["from"] == "openhwgroup/cve2" for f in i["files"]]
    core = os.path.join(REPO, "build", "cve2", "upstream")
    verilog = os.path.join(SYNTH, "cve2_top.v")
    synth.convert(core, synth.sv2v_command(files, verilog))
    with open(os.path.join(SYNTH, "sv2v.version"), "w") as fh:
        fh.write(first_line(["sv2v", "--version"]) + "\n")
    request = synth.request([verilog], TOP, SYNTH, PARAMETERS, {}, [], [], synth.LATCH_MAP)
    request["constraints"] = {"clock_period_ns": 20.0}
    write_json(os.path.join(SYNTH, "request.json"), request)
    response, run_dir = synth.run(os.path.join(SYNTH, "request.json"), PDK, pdk_root())
    write_json(os.path.join(SYNTH, "response.json"), response)
    structural = response["structural"]
    if structural["has_critical"] or structural["open_input_pins"] or structural["undriven_nets"]:
        raise SystemExit(f"mapped netlist has open or undriven inputs: {structural}")
    shutil.copy(os.path.join(run_dir, "cve2_top_synth.v"), os.path.join(RUN, "cve2_top_synth.v"))


# --- place and route --------------------------------------------------------

def par(threads):
    shutil.rmtree(os.path.join(RUN, ".klt"), ignore_errors=True)
    shutil.copy(os.path.join(REQUESTS, "place-and-route.json"), os.path.join(RUN, "request.json"))
    response, _ = klt(["place-and-route", "request.json", "--backend", "local", "--pdk", PDK,
                       "--threads", str(threads)], out="place-and-route.json", log="par.log")
    if not (response["stage_reached"] == "route" and response["power"]["pdn"] is True):
        raise SystemExit("place-and-route did not reach a route with a power grid")


# --- extraction and STA -----------------------------------------------------

def rcx():
    """Distributed RC of the routed database with OpenRCX and the PDK's rule file."""
    script = "\n".join([
        f"read_db .klt/place-and-route/{TOP}_route.odb",
        "define_process_corner -ext_model_index 0 X",
        f"extract_parasitics -ext_model_file {os.path.join(pdk_root(), PDK, RCX_RULES)}",
        f"write_spef {TOP}.rcx.spef",
        "",
    ])
    with open(os.path.join(RUN, "rcx.tcl"), "w") as fh:
        fh.write(script)
    done = subprocess.run(["openroad", "-no_init", "-exit", "rcx.tcl"], cwd=RUN, env=env(), capture_output=True,
                          text=True)
    with open(os.path.join(RUN, "rcx.log"), "w") as fh:
        fh.write(done.stdout + done.stderr)
    if done.returncode or not os.path.exists(os.path.join(RUN, f"{TOP}.rcx.spef")):
        raise SystemExit(f"OpenRCX failed: {done.stdout[-3000:]}{done.stderr[-2000:]}")


def sta():
    rcx()
    with open(os.path.join(RUN, "openroad.version"), "w") as fh:
        fh.write(first_line(["openroad", "-version"]) + "\n")
    shutil.copy(os.path.join(REQUESTS, "sta.json"), os.path.join(RUN, "sta.json"))
    klt(["sta", "sta.json", "--pdk", PDK], out="sta-response.json", log="sta.log")
    trace = netlist.Netlist(read(os.path.join(PNR, f"{TOP}.v"))).clock_domains(CLOCK)
    write_json(os.path.join(RUN, "clock-trace.json"), trace)
    if trace["registers"]["other"]:
        raise SystemExit(f"registers on an unexplained clock: {trace['other_sample']}")
    pulse_widths(trace)


def pulse_widths(trace):
    """Every minimum pulse-width check per corner. `klt sta` gives a slack for violators only."""
    lib = os.path.join(pdk_root(), PDK, "libs.ref", LIBRARY)
    ungated = set(trace["ungated_clock_instances"])
    out = {}
    for corner in CORNERS:
        script = "\n".join([
            f"read_lef {lib}/lef/sg13g2_tech.lef",
            f"read_lef {lib}/lef/{LIBRARY}.lef",
            f"read_def .klt/place-and-route/{TOP}.def",
            f"read_liberty {lib}/lib/{LIBRARY}_{corner}.lib",
            f"create_clock -name {CLOCK} -period 20.0 [get_ports {CLOCK}]",
            f"set_propagated_clock [get_clocks {CLOCK}]",
            f"read_spef {TOP}.rcx.spef",
            f"report_check_types -min_pulse_width -max_count 100000 -digits 4 > mpw-{corner}.rpt",
            "",
        ])
        with open(os.path.join(RUN, "mpw.tcl"), "w") as fh:
            fh.write(script)
        subprocess.run(["openroad", "-no_init", "-exit", "mpw.tcl"], cwd=RUN, env=env(), capture_output=True,
                       check=True)
        out[corner] = netlist.pulse_width(read(os.path.join(RUN, f"mpw-{corner}.rpt")), ungated)
        if not out[corner]["gated"]["checks"]:
            raise SystemExit(f"{corner}: no pulse-width check on the gated clock")
    write_json(os.path.join(RUN, "pulse-width.json"), out)


# --- layout checks and their fault controls ---------------------------------

def lvs(name, layout_spice, reference):
    request = {
        "layout": {"netlist": layout_spice, "top": TOP},
        "reference": {"netlist": reference, "top": TOP, "form": "gate-level-verilog", "library": LIBRARY,
                      "pdk": PDK},
    }
    write_json(os.path.join(RUN, f"{name}.request.json"), request)
    response, _ = klt(["lvs", f"{name}.request.json"], out=f"{name}.json", ok=(0, 3, 4))
    return response


def inject(name, gds):
    """Copy run-directory file `gds` with the fault of `FAULTS[name]`, using klt's own Python for its `klayout`."""
    with open(shutil.which("klt"), "rb") as fh:
        shebang = fh.readline()
    if not shebang.startswith(b"#!"):
        raise SystemExit("`klt` is not a Python script; cannot find the interpreter that has `klayout`")
    python = shebang[2:].decode().strip()
    out = os.path.join(RUN, f"{name}.gds")
    subprocess.run([python, "-I", os.path.join(HERE, "inject.py"), os.path.join(RUN, gds), out, TOP,
                    json.dumps(FAULTS[name])], check=True)
    return f"{name}.gds"


def drc(name, gds, rules=None):
    args = ["drc", gds, "--deck", "sg13g2", "--top", TOP]
    if rules:
        args += ["--rules", rules]
    response, _ = klt(args, out=f"{name}.json", log=f"{name}.log", ok=(0, 3, 4))
    return response


def check_deck_coverage(response, listing):
    """Raise unless `response` is a whole-deck run: every rule of `klt drc --list-rules` completed.

    A rule the engine evaluated and found inapplicable (an input layer absent) counts as completed; klt lists
    it apart, with its reason. A rule left out by selection does not.
    """
    inventory = {r["id"] for r in listing["rules"]}
    coverage = response["coverage"]
    completed = set(coverage["checked"]) | set(coverage["rules_skipped"])
    if response.get("rule_selection") or completed != inventory:
        raise SystemExit(f"DRC did not cover the deck; missing {sorted(inventory - completed)}, "
                         f"not in the inventory {sorted(completed - inventory)}")


def erc(name, gds, ties=True):
    spec = json.loads(read(os.path.join(REQUESTS, "erc-supply.json")))
    if not ties:
        spec.pop("ties")
    spec_name = "erc-supply.json" if ties else "erc-supply-no-ties.json"
    write_json(os.path.join(RUN, spec_name), spec)
    response, _ = klt(["erc", gds, spec_name, "--top", TOP, "--findings-only", "--compact"],
                      out=f"{name}.json", ok=(0, 3, 4))
    return response


def corrupt_power(spice):
    """LVS power fault: move one standard cell's VDD pin onto a signal net. Returns (text, description)."""
    lines = spice.replace("\n+", " ").split("\n")
    orders = {m[0]: m[1].split() for m in re.findall(r"^\.SUBCKT (\S+) (.*)$", "\n".join(lines), re.M)}
    for i, line in enumerate(lines):
        tokens = line.split()
        if not tokens or not tokens[0].startswith("X") or "nand2" not in tokens[-1]:
            continue
        order = orders[tokens[-1]]
        vdd, a = order.index("VDD") + 1, order.index("A") + 1
        tokens[vdd] = tokens[a]
        lines[i] = " ".join(tokens)
        return "\n".join(lines), f"{tokens[0]} ({tokens[-1]}): VDD pin moved onto its A net"
    raise SystemExit("no nand2 instance to corrupt")


def drc_checks():
    klt(["drc", "--deck", "sg13g2", "--list-rules"], out="drc-rules.json")
    # One run over the whole deck. It takes many minutes; stderr goes to drc.log.
    check_deck_coverage(drc("drc", "routed.gds"), json.loads(read(os.path.join(RUN, "drc-rules.json"))))
    # Only the targeted rule: the control asks whether this rule fires.
    drc("drc-fault", inject("drc", "routed.gds"), rules="metal2.width.1")


def checks():
    gds = os.path.join(PNR, f"{TOP}.gds")
    verilog = os.path.join(PNR, f"{TOP}.v")
    shutil.copy(gds, os.path.join(RUN, "routed.gds"))
    shutil.copy(verilog, os.path.join(RUN, "routed.v"))
    # The DRC runs beside the other checks; its failure is raised by `result()` below.
    pool = ThreadPoolExecutor(max_workers=1)
    deck = pool.submit(drc_checks)
    klt(["extract", "routed.gds", "--deck", "sg13g2", "--abstract-cells", "sg13g2_*", "--def-net-names",
         "--pdk", PDK, "--top", TOP, "-o", "layout.spice"], out="extract.json")
    lvs("lvs", "layout.spice", "routed.v")

    swapped, signal_fault = netlist.swap_signal_nets(read(verilog))
    with open(os.path.join(RUN, "routed-swapped.v"), "w") as fh:
        fh.write(swapped)
    lvs("lvs-fault-signal", "layout.spice", "routed-swapped.v")
    broken, power_fault = corrupt_power(read(os.path.join(RUN, "layout.spice")))
    with open(os.path.join(RUN, "layout-power-fault.spice"), "w") as fh:
        fh.write(broken)
    lvs("lvs-fault-power", "layout-power-fault.spice", "routed.v")

    erc("erc", "routed.gds")
    # The control asks about supply islands only, so it skips the slow tie extraction.
    erc("erc-fault-island", inject("erc-island", "routed.gds"), ties=False)
    deck.result()
    write_json(os.path.join(RUN, "faults.json"),
               {"lvs-fault-signal": signal_fault, "lvs-fault-power": power_fault, "geometry": FAULTS})


# --- record -----------------------------------------------------------------

# The files each check read, relative to the run directory.
CHECK_INPUTS = {
    "extract": ["routed.gds"],
    "lvs": ["layout.spice", "routed.v"],
    "lvs-fault-signal": ["layout.spice", "routed-swapped.v"],
    "lvs-fault-power": ["layout-power-fault.spice", "routed.v"],
    "drc": ["routed.gds"],
    "drc-fault": ["drc.gds"],
    "erc": ["routed.gds", "erc-supply.json"],
    "erc-fault-island": ["erc-island.gds", "erc-supply-no-ties.json"],
}


def check_identities(responses):
    """What each check ran on, by hash. Raises if a response names an input that is not the file on disk."""
    commands = json.loads(read(os.path.join(RUN, "commands.json")))
    if sha256(os.path.join(RUN, "routed.gds")) != sha256(os.path.join(PNR, f"{TOP}.gds")) or \
            sha256(os.path.join(RUN, "routed.v")) != sha256(os.path.join(PNR, f"{TOP}.v")):
        raise SystemExit("the checked layout or netlist is not the routed one; re-run `checks`")
    out = {}
    for name, files in CHECK_INPUTS.items():
        hashes = {f: sha256(os.path.join(RUN, f)) for f in files}
        provenance = responses[name]["provenance"]
        for key in ("input", "spec"):
            reported = (provenance.get(key) or {}).get("content_hash")
            if reported and reported.removeprefix("sha256:") not in hashes.values():
                raise SystemExit(f"{name}: the response's {key} hash matches none of {files}; re-run `checks`")
        out[name] = {"command": commands[name], "sha256": hashes, "deck": provenance.get("deck")}
        if name.startswith("lvs"):
            out[name]["request"] = json.loads(read(os.path.join(RUN, f"{name}.request.json")))
    if out["drc"]["deck"] != out["drc-fault"]["deck"]:
        raise SystemExit("the DRC check and its control used different decks")
    return out

def first_line(command):
    done = subprocess.run(command, capture_output=True, text=True, env=env())
    return (done.stdout or done.stderr).strip().split("\n")[0]


def tool_versions(responses, sv2v, openroad):
    """Tool builds as the artifacts report them, not as installed at record time.

    `sv2v` and `openroad` were noted when `prepare` and `sta` ran them. Raises if one tool has two builds.
    """
    klt_builds, engines = {}, {"openroad": {"rcx-and-pulse-width": openroad}, "yosys": {}}
    for name, data in sorted(responses.items()):
        if "provenance" in data:  # a klt response; a missing build is refused below
            klt_builds[name] = (data["provenance"] or {}).get("klt_version")
        if data.get("engine") in engines:
            engines[data["engine"]][name] = data.get("engine_version")
    out = {"sv2v": sv2v}
    for tool, builds in {"klt": klt_builds, **engines}.items():
        distinct = set(builds.values())
        if len(distinct) != 1 or None in distinct:
            raise SystemExit(f"{tool} builds differ or are missing; re-run under one build: {builds}")
        out[tool] = distinct.pop()
    out["klt_by_artifact"] = klt_builds
    return out


def physical(par_response):
    geometry = netlist.def_geometry(read(os.path.join(PNR, f"{TOP}.def")))
    areas = liberty.cell_areas(read(os.path.join(
        pdk_root(), PDK, "libs.ref", LIBRARY, "lib", f"{LIBRARY}_{CORNERS[0]}.lib")))
    components = geometry.pop("components")
    logic = sum(areas[c] * n for c, n in components.items() if not FILL.match(c))
    x1, y1, x2, y2 = geometry["core_um"]
    die = geometry["die_um"]
    core_area = (x2 - x1) * (y2 - y1)
    return {
        **geometry,
        "die_size_um": [round(die[2] - die[0], 3), round(die[3] - die[1], 3)],
        "core_size_um": [round(x2 - x1, 3), round(y2 - y1, 3)],
        "die_area_um2": par_response["die_area_um2"],
        "core_area_um2": round(core_area, 3),
        "instances_without_fill": sum(n for c, n in components.items() if not FILL.match(c)),
        "fill_instances": sum(n for c, n in components.items() if FILL.match(c)),
        "cell_area_without_fill_um2": round(logic, 3),
        "utilization_pct_cell_area_over_row_area": round(100 * logic / core_area, 2),
        "klt_utilization_pct": par_response["utilization_pct"],
        "components": dict(sorted(components.items())),
    }


def record(record_id):
    out = os.path.join(RECORDS, record_id)
    if os.path.exists(out):
        raise SystemExit(f"{out} exists; records are append-only")
    names = ["place-and-route", "sta-response", "clock-trace", "pulse-width", "extract", "lvs", "lvs-fault-signal",
             "lvs-fault-power", "drc-rules", "drc", "drc-fault", "erc", "erc-fault-island", "faults"]
    responses = {n: json.loads(read(os.path.join(RUN, f"{n}.json"))) for n in names}
    responses["synthesize"] = json.loads(read(os.path.join(SYNTH, "response.json")))
    tools = tool_versions(responses, read(os.path.join(SYNTH, "sv2v.version")).strip(),
                          read(os.path.join(RUN, "openroad.version")).strip())
    check_deck_coverage(responses["drc"], responses["drc-rules"])
    checks_run = check_identities(responses)
    os.makedirs(out)
    for name, data in responses.items():
        with open(os.path.join(out, f"{name}.json"), "w") as fh:
            fh.write(scrub(json.dumps(trim(name, data), indent=1)) + "\n")
    inputs = {
        "netlist_synthesized": sha256(os.path.join(RUN, "cve2_top_synth.v")),
        "netlist_routed": sha256(os.path.join(PNR, f"{TOP}.v")),
        "def": sha256(os.path.join(PNR, f"{TOP}.def")),
        "gds": sha256(os.path.join(PNR, f"{TOP}.gds")),
        "spef_openrcx": sha256(os.path.join(RUN, f"{TOP}.rcx.spef")),
        "reuse_lock": sha256(os.path.join(REPO, "reuse.lock.json")),
        "openrcx_rules": sha256(os.path.join(pdk_root(), PDK, RCX_RULES)),
        **{f"request/{n}": sha256(os.path.join(REQUESTS, n)) for n in sorted(os.listdir(REQUESTS))},
        **{f"liberty/{c}": sha256(os.path.join(pdk_root(), PDK, "libs.ref", LIBRARY, "lib", f"{LIBRARY}_{c}.lib"))
           for c in CORNERS},
    }
    pins = json.loads(read(os.path.join(REPO, "flow", "area", "pins.json")))
    with open(os.path.join(out, "provenance.json"), "w") as fh:
        fh.write(scrub(json.dumps({
        "record": record_id,
        "label": "standalone core trial; not SoC physical implementation or signoff (#6, #7)",
        "core": pins["repositories"]["core"],
        "pdk": pins["repositories"]["pdk"],
        "parameters": PARAMETERS,
        "tools": tools,
        "sha256": inputs,
        "checks": checks_run,
        "physical": physical(responses["place-and-route"]),
        }, indent=2)) + "\n")
    print(out)


def trim(name, data):
    """Drop per-run scratch ids and long repetitive lists; counts stay."""
    data = dict(data)
    data.pop("engine_logs", None)
    if name == "extract":  # per-net lists, megabytes of them
        data.pop("nets", None)
        data.pop("dead_metal", None)
    if name.startswith("erc"):
        counts = {}
        for finding in data.get("erc_findings", []):
            counts[finding["rule"]] = counts.get(finding["rule"], 0) + 1
        data["erc_findings"] = data.get("erc_findings", [])[:5]
        data["erc_finding_counts"] = counts
    for key in ("violations", "mismatches", "net_correspondence", "device_correspondence", "pins"):
        if isinstance(data.get(key), list) and len(data[key]) > 20:
            data[f"{key}_total"] = len(data[key])
            data[key] = data[key][:20]
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["prepare", "par", "sta", "checks", "record", "all"])
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--record-id", help="default: <UTC time>-<short commit>")
    args = parser.parse_args(argv)
    if args.stage in ("prepare", "all"):
        prepare()
    if args.stage in ("par", "all"):
        par(args.threads)
    if args.stage in ("sta", "all"):
        sta()
    if args.stage in ("checks", "all"):
        checks()
    if args.stage == "record":
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                                text=True, check=True).stdout.strip()
        record(args.record_id or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + commit)


if __name__ == "__main__":
    main()
