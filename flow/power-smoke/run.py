#!/usr/bin/env python3
"""Power-grid flow test: can a P&R power grid reach one SRAM macro's supplies?

Runs synthesis, each place-and-route variant under requests/, and two `klt erc`
reads of every routed layout, then writes the evidence to results/. It is a
flow test: no area, timing or signoff figure comes out of it.

Needs openroad and yosys on PATH, uv (klt is fetched at the pinned commit), and
IHP-Open-PDK under $PDK_ROOT (default ~/share/pdk). Run: python3 run.py
Exits non-zero if any variant's outcome differs from EXPECTED below.
"""
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = HERE / "build"
RESULTS = HERE / "results"
PINS = json.loads((HERE / "pins.json").read_text())
PDK_ROOT = Path(os.environ.get("PDK_ROOT", Path.home() / "share/pdk")).resolve()
PDK = PINS["pdk"]["variant"]
TOP = "power_smoke"

# variant -> expected place-and-route outcome: None = routes, else a string the
# error message must contain.
EXPECTED = {
    "preset-halo": "needs a request.power strap *above*",
    "preset-r0": None,
    "preset-r90": None,
    "m5-halo-r0": "PDN-0006",
    "m2-halo0-r90": "PDN-0006",
    "m2-abut-r90": None,
    "m2-pinlayer-r90": None,
    "nopower-r90": None,
}
CONTROL = "control-bridged"  # m2-pinlayer-r90 with the gap drawn in by hand
CONTROL_OF = "m2-pinlayer-r90"
# For each routed layout: does the core grid reach (a) the LEF Metal2 pin and
# (b) the macro's internal Metal5 trunk, per supply.
EXPECTED_REACH = {
    name: {net: {"a_lef_pin": name == CONTROL, "b_m5_trunk": False} for net in ("VDD", "VSS")}
    for name in [v for v, e in EXPECTED.items() if e is None] + [CONTROL]
}
# Metal5 trunk x-extent in the LEF frame (um): the VDD/VSS labels on 67/25.
TRUNK_Y_PROBE = (300.0, 310.0)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def klt_command(commit):
    return ["uvx", "--from", f"git+https://github.com/2AMLogic/klayout-tools@{commit}",
            "--with", f"klayout=={PINS['klt']['klayout']}"]


def klt(args, commit=None):
    commit = commit or PINS["klt"]["commit"]
    env = dict(os.environ, PDK_ROOT=str(PDK_ROOT))
    return subprocess.run(klt_command(commit) + ["klt", *args], check=False, cwd=REPO, env=env,
                          capture_output=True, text=True, timeout=1800)


def response(proc):
    """The JSON envelope; klt may print GDS-reader warnings ahead of it."""
    for text in (proc.stdout, proc.stderr):
        start = text.find("{\n")
        if start >= 0:
            return json.JSONDecoder().raw_decode(text[start:])[0]
    raise SystemExit(f"no JSON from klt (exit {proc.returncode}):\n{proc.stderr[-3000:]}")


def scrub(text):
    return (text.replace(str(REPO) + "/", "").replace(str(REPO), ".")
            .replace(str(PDK_ROOT), "$PDK_ROOT").replace(str(Path.home()), "~"))


def save(rel, data):
    path = RESULTS / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(scrub(json.dumps(data, indent=2)) + "\n")


def check_tools():
    for commit, want in ((PINS["klt"]["commit"], PINS["klt"]["version"]),
                         (PINS["klt_crash_check"]["commit"], PINS["klt_crash_check"]["version"])):
        got = klt(["--version"], commit).stdout.strip()
        if got != want:
            raise SystemExit(f"klt {commit[:8]}: wanted {want!r}, got {got!r}")
    for cmd, want in ((["openroad", "-version"], PINS["openroad"]), (["yosys", "-V"], PINS["yosys_prefix"])):
        got = subprocess.run(cmd, check=False, capture_output=True, text=True, env=dict(os.environ, PDK_ROOT=str(PDK_ROOT))).stdout
        if want not in got:
            raise SystemExit(f"{cmd[0]}: wanted {want!r}, got {got.strip()!r}")
    for rel, want in PINS["pdk"]["files"].items():
        if sha256(PDK_ROOT / PDK / rel) != want:
            raise SystemExit(f"PDK file differs from the pin: {rel}")


def fetch_macro():
    """macro.lef and macro.gds at the pinned commit, hash-checked."""
    macro = PINS["macro"]
    inputs = BUILD / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    sibling = REPO.parent / macro["repository"].split("/")[1]
    for parent in REPO.parents:  # also works from a worktree under the checkout
        if (parent / macro["repository"].split("/")[1] / ".git").exists():
            sibling = parent / macro["repository"].split("/")[1]
            break
    for kind in ("lef", "gds"):
        spec = macro[kind]
        got = subprocess.run(["git", "-C", str(sibling), "show", f"{macro['commit']}:{spec['path']}"],
                             capture_output=True, check=False)
        data = got.stdout
        if got.returncode:
            url = f"https://raw.githubusercontent.com/{macro['repository']}/{macro['commit']}/{spec['path']}"
            data = urllib.request.urlopen(url, timeout=120).read()
        if hashlib.sha256(data).hexdigest() != spec["sha256"]:
            raise SystemExit(f"macro {kind} differs from the pin")
        (inputs / f"macro.{kind}").write_bytes(data)


def klayout_script(mode, *args):
    """Re-run this file under the pinned environment's Python, which has klayout."""
    subprocess.run(klt_command(PINS["klt"]["commit"]) + ["python", "-I", str(Path(__file__)), mode, *map(str, args)],
                   check=True, cwd=REPO)


# --- klayout helpers (run under klayout_script) ----------------------------

def _write(layout, path):
    from klayout import db
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(path), options)


def translate(src, dst, dx, dy):
    """Move the macro GDS into its LEF's frame. No shape changes relative to another."""
    from klayout import db
    layout = db.Layout()
    layout.read(src)
    layout.cell("macro").transform(db.DTrans(float(dx), float(dy)))
    _write(layout, dst)


def strip_macro_labels(src, dst):
    """Drop the macro's own VDD/VSS texts, so only the grid's and rails' labels remain."""
    from klayout import db
    layout = db.Layout()
    layout.read(src)
    for cell in layout.each_cell():
        if cell.name == TOP or cell.name.startswith("sg13g2_"):
            continue
        for index in layout.layer_indexes():
            for shape in [s for s in cell.shapes(index).each() if s.is_text() and s.text.string in ("VDD", "VSS")]:
                cell.shapes(index).erase(shape)
    _write(layout, dst)


def bridge(src, dst, boxes_json):
    """Positive control: draw Metal2 across the gap the router-less grid leaves."""
    from klayout import db
    layout = db.Layout()
    layout.read(src)
    metal2 = layout.layer(10, 0)
    for box in json.loads(boxes_json):
        layout.cell(TOP).shapes(metal2).insert(db.DBox(*box))
    _write(layout, dst)


# --- geometry ---------------------------------------------------------------

def lef_supply_pins():
    text = (BUILD / "inputs/macro.lef").read_text()
    width, height = map(float, re.search(r"SIZE (\S+) BY (\S+)", text).groups())
    pins = {}
    for net in ("VDD", "VSS"):
        block = re.search(rf"PIN {net}\n(.*?)END {net}\n", text, re.DOTALL).group(1)
        rects = re.findall(r"LAYER (\S+) ;\s+RECT (\S+) (\S+) (\S+) (\S+)", block)
        assert len(rects) == 1 and rects[0][0] == "Metal2", rects
        pins[net] = [float(v) for v in rects[0][1:]]
    return pins, width, height


def place(box, macro, height):
    """A macro-frame box in top coordinates, for the two orientations used here."""
    x1, y1, x2, y2 = box
    if macro["orientation"] == "R90":
        x1, y1, x2, y2 = height - y2, x1, height - y1, x2
    else:
        assert macro["orientation"] == "R0", macro["orientation"]
    return [round(v, 4) for v in (x1 + macro["x_um"], y1 + macro["y_um"], x2 + macro["x_um"], y2 + macro["y_um"])]


def targets(request):
    pins, _, height = lef_supply_pins()
    macro = request["macros"][0]
    # Trunk x spans from the LEF's OBS strip: two 0.8 um trunks, 0.6 um apart.
    trunks = {"VDD": (417.08, 417.88), "VSS": (415.68, 416.48)}
    out = {}
    for net in ("VDD", "VSS"):
        x1, x2 = trunks[net]
        out[net] = {"metal2": place(pins[net], macro, height),
                    "metal5": place([x1, TRUNK_Y_PROBE[0], x2, TRUNK_Y_PROBE[1]], macro, height)}
    return out


# --- runs -------------------------------------------------------------------

def run_synthesis():
    work = BUILD / "synth"
    work.mkdir(parents=True)
    shutil.copy(HERE / "requests/synthesize.json", work / "request.json")
    data = response(klt(["synthesize", str(work / "request.json"), "--pdk", PDK, "--format", "json"]))
    if data.get("status") != "ok":
        raise SystemExit(f"synthesis failed: {data}")
    netlist = next(work.glob(".klt/synthesize/*/power_smoke_synth.v"))
    RESULTS.mkdir(exist_ok=True)
    shutil.copy(netlist, RESULTS / "power_smoke_synth.v")
    save("synthesize.json", data)


def run_par(name, commit=None, work_name=None):
    work = BUILD / (work_name or (name if commit is None else f"{name}-crash-check"))
    work.mkdir(parents=True)
    shutil.copy(HERE / f"requests/{name}.json", work / "request.json")
    proc = klt(["place-and-route", str(work / "request.json"), "--pdk", PDK, "--format", "json"], commit)
    data = response(proc)
    data.pop("engine_logs", None)  # per-run ids and scratch log paths
    message = (data.get("error") or {}).get("message")
    if message:  # keep the engine's verdict line, not its invocation dump
        data["error"]["message"] = message.split(" -- openroad")[0]
    return data


def run_erc(name, gds, request, commit=None):
    """Two reads: as built, and a probe with the macro's own supply labels removed."""
    spec = json.loads((HERE / "erc/supply.json").read_text())
    probe_gds = BUILD / name / "probe.gds"
    klayout_script("--strip", gds, probe_gds)
    probe = {k: v for k, v in spec.items() if k != "ties"}
    boxes = targets(request)
    for net in probe["nets"]:
        net["expected_conductor_boxes"] = {role: [box] for role, box in boxes[net["name"]].items()}
    probe_spec = BUILD / name / "erc-probe.spec.json"
    probe_spec.write_text(json.dumps(probe, indent=2) + "\n")
    save(f"{name}/erc-probe.spec.json", probe)

    reports = {}
    for label, layout, spec_path in (("erc", gds, HERE / "erc/supply.json"), ("erc-probe", probe_gds, probe_spec)):
        data = response(klt(["erc", str(layout), str(spec_path), "--top", TOP,
                             "--findings-only", "--compact", "--format", "json"], commit))
        if "erc_findings" not in data:
            raise SystemExit(f"{name}: erc failed: {data}")
        reports[label] = data
        # The per-tap findings repeat one fact; keep a few and the count.
        kept, ties = [], 0
        for finding in data["erc_findings"]:
            if finding["rule"] == "erc.missing_tie":
                ties += 1
                if ties > 5:
                    continue
            kept.append(finding)
        save(f"{name}/{label}.json", dict(data, erc_findings=kept, missing_tie_total=ties))
    return reports


def reach(reports):
    """Reach per supply. It counts only if the probe has one labelled island for that net."""
    # klt tests a probe box against every island of the name, so on a split net a cut-off
    # labelled rail that holds the pin would read as reached.
    probe_islands = {n["name"]: n["matched_islands"] for n in reports["erc-probe"]["nets"]}
    findings = reports["erc-probe"]["erc_findings"]
    layer_of = {"a_lef_pin": "metal2", "b_m5_trunk": "metal5"}
    result = {}
    for net in ("VDD", "VSS"):
        mine = [f for f in findings if f["net"] == net]
        if any(f["rule"] == "erc.missing_conductor" for f in mine):
            raise SystemExit(f"{net}: a probe box holds no conductor; the target is wrong: {mine}")
        result[net] = {key: probe_islands[net] == 1
                       and not any(f["rule"] == "erc.unreachable_conductor" and f["layer"] == layer for f in mine)
                       for key, layer in layer_of.items()}
    islands = {n["name"]: n["matched_islands"] for n in reports["erc"]["nets"]}
    for net, row in result.items():
        row["as_built_islands"] = islands[net]
    return result


def grid_path(def_path, request):
    """The supply stripe nearest each LEF pin, and the vias on it, read from the DEF."""
    text = def_path.read_text()
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text).group(1))
    special = text[text.index("\nSPECIALNETS"):text.index("\nEND SPECIALNETS")]
    out = {}
    for net, box in targets(request).items():
        pin = box["metal2"]
        body = re.search(rf"\n\s*- {net} (.*?);(?:\n|$)", special, re.DOTALL).group(1)
        x = round((pin[0] + pin[2]) / 2 * units)
        stripes = re.findall(rf"Metal2 (\d+) \+ SHAPE STRIPE \( {x} (\d+) \) \( {x} (\d+) \)", body)
        below = [s for s in stripes if int(s[2]) <= round(pin[1] * units)]
        if not below:
            continue
        width, low, high = map(int, max(below, key=lambda s: int(s[2])))
        vias = {}
        for via_y, via in re.findall(rf"\( {x} (\d+) \) (via\S+)", body):
            if low <= int(via_y) <= high:
                vias[via] = vias.get(via, 0) + 1
        out[net] = {"stripe_layer": "Metal2", "stripe_width_um": width / units,
                    "stripe_end_y_um": high / units, "pin_near_edge_y_um": pin[1],
                    "gap_um": round(pin[1] - high / units, 4), "vias_on_stripe": vias}
    return out


def main():
    if len(sys.argv) > 1:
        {"--translate": translate, "--strip": strip_macro_labels, "--bridge": bridge}[sys.argv[1]](*sys.argv[2:])
        return 0
    check_tools()
    shutil.rmtree(BUILD, ignore_errors=True)
    for name in (*EXPECTED, CONTROL):  # only this run's records; compare.py's stay
        shutil.rmtree(RESULTS / name, ignore_errors=True)
    fetch_macro()
    derived = BUILD / "inputs/macro_lef_frame.gds"
    klayout_script("--translate", BUILD / "inputs/macro.gds", derived, *PINS["macro"]["gds_to_lef_frame_um"])
    run_synthesis()

    failures, par, gds = [], {}, {}
    for name, expected in EXPECTED.items():
        data = run_par(name)
        save(f"{name}/place-and-route.json", data)
        message = (data.get("error") or {}).get("message")
        ok = message is None if expected is None else expected in (message or "")
        if not ok:
            failures.append(f"{name}: expected {expected or 'a routed result'}, got {message or 'routed'}")
        par[name] = {"status": "routed" if message is None else "rejected"}
        if message is not None:
            par[name]["error"] = scrub(message)
        else:
            par[name].update({"power_pdn": data["power"]["pdn"],
                              "route_drc_violations": data["route_drc_violation_count"]})
            gds[name] = next((BUILD / name).glob(".klt/place-and-route/power_smoke.gds"))
        print(name, par[name]["status"], flush=True)

    crash = run_par("preset-r0", PINS["klt_crash_check"]["commit"])
    save("preset-r0/place-and-route.klt-9ff9a576.json", crash)
    if "ORD-2008" not in (crash.get("error") or {}).get("message", ""):
        failures.append("preset-r0 on the later klt no longer fails with ORD-2008")

    paths = {name: grid_path(gds[name].with_suffix(".def"), json.loads((HERE / f"requests/{name}.json").read_text()))
             for name in ("m2-abut-r90", CONTROL_OF)}

    requests = {name: json.loads((HERE / f"requests/{name}.json").read_text()) for name in gds}
    (BUILD / CONTROL).mkdir()
    patches = [[p["metal2"][0], paths[CONTROL_OF][net]["stripe_end_y_um"], p["metal2"][2], p["metal2"][1]]
               for net, p in targets(requests[CONTROL_OF]).items()]
    gds[CONTROL] = BUILD / CONTROL / "bridged.gds"
    requests[CONTROL] = requests[CONTROL_OF]
    klayout_script("--bridge", gds[CONTROL_OF], gds[CONTROL], json.dumps(patches))

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        jobs = {name: pool.submit(run_erc, name, path, requests[name]) for name, path in gds.items()}
        measured = {name: reach(job.result()) for name, job in jobs.items()}
    for name, want in EXPECTED_REACH.items():
        got = {net: {k: v for k, v in row.items() if k != "as_built_islands"} for net, row in measured[name].items()}
        if got != want:
            failures.append(f"{name}: reach {got} != expected {want}")

    hashes = {f"inputs/{p.name}": sha256(p) for p in sorted((BUILD / "inputs").iterdir())}
    hashes["netlist"] = sha256(RESULTS / "power_smoke_synth.v")
    hashes.update({f"layout/{name}": sha256(path) for name, path in gds.items()})
    hashes.update({f"pdk/{rel}": sha for rel, sha in PINS["pdk"]["files"].items()})
    save("summary.json", {
        "label": "flow test only: no area, timing or signoff claim",
        "tools": {"klt": PINS["klt"], "openroad": PINS["openroad"], "yosys": PINS["yosys_prefix"]},
        "preset_usage": PINS["preset_usage"],
        "macro_commit": PINS["macro"]["commit"],
        "sha256": hashes,
        "place_and_route": par,
        "grid_reaches": measured,
        "closest_grid_to_pin": paths,
        "control_patch_boxes_um": patches,
        "failures": failures,
    })
    for failure in failures:
        print("FAIL", failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
