#!/usr/bin/env python3
"""Rerun of the power-smoke trial with klt 0.10.14 and `macros[].pg_pin_stubs` (issue #38).

Reuses run.py's inputs, pins and checks. Writes to results/klt-0.10.14/ and
leaves the 0.10.9 records alone. For each routed layout: the two `klt erc`
reads and the distance from grid wiring to each macro supply pin. For the stub
candidate and its no-stub twin: the curated `klt drc` deck.

Needs what run.py needs. Run: python3 compare.py
Exits non-zero if any case's outcome or reach verdict differs from CASES, if
either ERC read of any routed case reports VDD shorted to VSS, if the
label-stripped probe of one does not resolve each supply to one labelled island,
or if the DRC
deck reports anything at a connection site of the stub candidate.
"""
import concurrent.futures
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import run

OLD = run.PINS["klt"]
NEW = run.PINS["klt_compare"]
run.RESULTS = run.HERE / "results/klt-0.10.14"

CONTROL = "preset-r0-klt-0.10.9"
STUB = "m2-stub-r90"
NO_STUB = "m2-pinlayer-r90"  # STUB without pg_pin_stubs
# case -> (request, klt pin, expected P&R error substring or None,
#          expected "grid reaches the LEF pin" for both supplies)
CASES = {
    CONTROL: ("preset-r0", OLD, None, False),
    "preset-r0": ("preset-r0", NEW, None, False),
    "preset-halo": ("preset-halo", NEW, "PDN-0006", None),
    NO_STUB: (NO_STUB, NEW, None, False),
    STUB: (STUB, NEW, None, True),
}
DRC_CASES = (NO_STUB, STUB)
SITE_MARGIN_UM = 2.0
METALS = ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1", "TopMetal2")


def request_of(case):
    return json.loads((run.HERE / f"requests/{CASES[case][0]}.json").read_text())


# --- DEF wiring (run under the NEW pin's environment) -----------------------

def wiring(def_path, out, *lefs):
    """Rectangles of each supply net's DEF wiring and via pads, per metal, in um.

    Uses the pinned klt's own DEF reduction and KLayout reader.
    """
    from klayout_tools import place_and_route_macro_pg_contact as contact

    design = contact._Def(Path(def_path).read_text(), {"u_sram"})
    result = {}
    for net in ("VDD", "VSS"):
        layout = contact._read(design.reduced(net), list(lefs), design.dbu_um)
        layers = {}
        for layer, region in contact._metal(layout).items():
            if layer in METALS and not region.is_empty():
                boxes = [p.bbox() for p in region.decompose_trapezoids_to_region().each()]
                layers[layer] = [[v * design.dbu_um for v in (b.left, b.bottom, b.right, b.top)] for b in boxes]
        result[net] = layers
    Path(out).write_text(json.dumps(result))


def distance(a, b):
    """Plan-view edge-to-edge distance of two boxes."""
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0))


def pin_gaps(case, def_path):
    """Per supply: distance from the net's wiring to the pin, on Metal2 and on any metal."""
    out = run.BUILD / case / "wiring.json"
    pdk = run.PDK_ROOT / run.PDK / "libs.ref/sg13g2_stdcell/lef"
    subprocess.run(run.klt_command(NEW["commit"]) + [
        "python", "-I", "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); import compare; compare.wiring(*sys.argv[2:])",
        str(run.HERE), str(def_path), str(out), str(pdk / "sg13g2_tech.lef"), str(pdk / "sg13g2_stdcell.lef"),
        str(run.BUILD / "inputs/macro.lef")], check=True, cwd=run.REPO)
    wires = json.loads(out.read_text())
    result = {}
    for net, target in run.targets(request_of(case)).items():
        pin = target["metal2"]
        nearest = {layer: round(min(distance(pin, b) for b in boxes), 4) for layer, boxes in wires[net].items()}
        closest = min(nearest, key=nearest.get) if nearest else None
        result[net] = {"pin_box_um": pin, "metal2_gap_um": nearest.get("Metal2"),
                       "nearest_any_metal": {"layer": closest, "plan_view_um": nearest.get(closest)}}
    return result


# --- DRC --------------------------------------------------------------------

def site_boxes(case, stubs):
    """Per supply: the pin, plus its stub if one was drawn, grown by SITE_MARGIN_UM."""
    boxes = {}
    for net, target in run.targets(request_of(case)).items():
        parts = [target["metal2"]] + [s["bbox_um"] for s in stubs if s["net"] == net and s["bbox_um"]]
        boxes[net] = [round(min(p[0] for p in parts) - SITE_MARGIN_UM, 4),
                      round(min(p[1] for p in parts) - SITE_MARGIN_UM, 4),
                      round(max(p[2] for p in parts) + SITE_MARGIN_UM, 4),
                      round(max(p[3] for p in parts) + SITE_MARGIN_UM, 4)]
    return boxes


def run_drc(case, gds, sites):
    proc = run.klt(["drc", str(gds), "--deck", "sg13g2", "--top", run.TOP, "--format", "json"], NEW["commit"])
    data = run.response(proc)
    if data.get("status") not in ("clean", "violations"):
        raise SystemExit(f"{case}: drc failed: {data}")
    found = {}
    for net, site in sites.items():
        hits = []
        for violation in data["violations"]:
            box = violation["bbox"]
            um = [box[k] * data["dbu_um"] for k in ("left", "bottom", "right", "top")]
            if distance(um, site) == 0:
                hits.append(violation)
        counts = {}
        for violation in hits:
            counts[violation["rule"]] = counts.get(violation["rule"], 0) + 1
        found[net] = {"bounds_um": site, "selection": "violation bbox touches or overlaps bounds_um",
                      "rule_counts": counts, "violations": hits}
    record = {k: data[k] for k in ("deck", "status", "violation_count", "rule_counts", "coverage", "provenance")}
    run.save(f"{case}/drc.json", dict(record, connection_sites=found))
    return {"deck": data["provenance"]["deck"], "layout_violation_count": data["violation_count"],
            "layout_rule_counts": data["rule_counts"],
            "connection_sites": {net: {k: row[k] for k in ("bounds_um", "rule_counts")}
                                 for net, row in found.items()}}


# --- verdict ----------------------------------------------------------------

def supply_shorts(case, reports):
    """One failure per short in either read: a shorted grid also "reaches" both pins."""
    return [f"{case}: {label} reports {f['net']} shorted to {f['other_net']} on {f['layer']} (erc.supply_short)"
            for label, data in reports.items() for f in data["erc_findings"] if f["rule"] == "erc.supply_short"]


def probe_splits(case, reports):
    """One failure per supply the probe does not resolve to one labelled island: its reach is undecidable."""
    return [f"{case}: erc-probe resolves {n['name']} to {n['matched_islands']} labelled islands, expected 1"
            for n in reports["erc-probe"]["nets"] if n["matched_islands"] != 1]


def site_findings(drc):
    """One failure per stub-candidate site with a DRC finding. The rest of the layout is not judged."""
    return [f"{STUB}: DRC findings at the {net} connection site: {row['rule_counts']}"
            for net, row in drc.get(STUB, {}).get("connection_sites", {}).items() if row["rule_counts"]]


# --- main -------------------------------------------------------------------

def check(failures, case, data):
    """Save one P&R response and compare its outcome with CASES."""
    run.save(f"{case}/place-and-route.json", data)
    expected = CASES[case][2]
    message = (data.get("error") or {}).get("message")
    ok = message is None if expected is None else expected in (message or "")
    if not ok:
        failures.append(f"{case}: expected {expected or 'a routed result'}, got {message or 'routed'}")
    return message


def main():
    run.check_tools()
    got = run.klt(["--version"], NEW["commit"]).stdout.strip()
    if got != NEW["version"]:
        raise SystemExit(f"klt {NEW['commit'][:8]}: wanted {NEW['version']!r}, got {got!r}")
    shutil.rmtree(run.BUILD, ignore_errors=True)
    shutil.rmtree(run.RESULTS, ignore_errors=True)
    run.RESULTS.mkdir(parents=True)
    run.fetch_macro()
    run.klayout_script("--translate", run.BUILD / "inputs/macro.gds", run.BUILD / "inputs/macro_lef_frame.gds",
                       *run.PINS["macro"]["gds_to_lef_frame_um"])
    run.run_synthesis()  # with the control's klt: every case shares one netlist

    failures, par, gds, defs, stubs = [], {}, {}, {}, {}
    for case, (request, pin, _, _) in CASES.items():
        data = run.run_par(request, pin["commit"], work_name=case)
        message = check(failures, case, data)
        par[case] = {"request": f"requests/{request}.json", "klt": pin["version"],
                     "status": "routed" if message is None else "rejected"}
        if message is None:
            power = data["power"]
            par[case].update({"power_pdn": power["pdn"], "route_drc_violations": data["route_drc_violation_count"],
                              "macro_pg_pins": power.get("macro_pg_pins"), "warnings": data.get("warnings", [])})
            stubs[case] = (power.get("macro_pg_pins") or {}).get("stubs", [])
            gds[case] = next((run.BUILD / case).glob(".klt/place-and-route/power_smoke.gds"))
            defs[case] = gds[case].with_suffix(".def")
        else:
            par[case]["error"] = run.scrub(message)
        print(case, par[case]["status"], flush=True)

    gaps = {case: pin_gaps(case, path) for case, path in defs.items()}

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        erc = {case: pool.submit(run.run_erc, case, path, request_of(case), CASES[case][1]["commit"])
               for case, path in gds.items()}
        reports = {case: job.result() for case, job in erc.items()}
        measured = {case: run.reach(report) for case, report in reports.items()}
        # A rejected candidate drew no stubs; its twin's sites are then the pins alone.
        drc_jobs = {case: pool.submit(run_drc, case, gds[case], site_boxes(case, stubs.get(STUB, [])))
                    for case in DRC_CASES if case in gds}
        drc = {case: drc_jobs[case].result() if case in drc_jobs else
               {"status": "not_run", "reason": f"no routed layout: {par[case]['error']}"}
               for case in DRC_CASES}
    for case, report in reports.items():
        failures += supply_shorts(case, report) + probe_splits(case, report)
    failures += site_findings(drc)
    for case, (_, _, _, want) in CASES.items():
        if want is None:
            continue
        got = {net: measured.get(case, {}).get(net, {}).get("a_lef_pin") for net in ("VDD", "VSS")}
        if got != {"VDD": want, "VSS": want}:
            failures.append(f"{case}: reaches the LEF pin {got}, expected {want}")

    hashes = {f"inputs/{p.name}": run.sha256(p) for p in sorted((run.BUILD / "inputs").iterdir())}
    hashes["netlist"] = run.sha256(run.RESULTS / "power_smoke_synth.v")
    hashes.update({f"requests/{r}.json": run.sha256(run.HERE / f"requests/{r}.json")
                   for r in ["synthesize", *dict.fromkeys(c[0] for c in CASES.values())]})
    hashes["erc/supply.json"] = run.sha256(run.HERE / "erc/supply.json")
    hashes.update({f"layout/{case}": run.sha256(path) for case, path in gds.items()})
    hashes.update({f"pdk/{rel}": sha for rel, sha in run.PINS["pdk"]["files"].items()})
    run.save("summary.json", {
        "label": "flow test only: no area, timing or signoff claim",
        "reproduce": "python3 flow/power-smoke/compare.py",
        "tools": {"klt_control": OLD, "klt": NEW, "openroad": run.PINS["openroad"],
                  "yosys": run.PINS["yosys_prefix"]},
        "macro_commit": run.PINS["macro"]["commit"],
        "sha256": hashes,
        "place_and_route": par,
        "grid_reaches": measured,
        "grid_to_pin": gaps,
        "drc": drc,
        "failures": failures,
    })
    for failure in failures:
        print("FAIL", failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
