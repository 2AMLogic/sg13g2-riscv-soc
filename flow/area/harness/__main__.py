"""Command line: ``python3 -m harness {fetch,measure,record,verify,check}`` from flow/area."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import replace

from . import floorplan, inputs, measure, report

HERE = measure.AREA
REPO = measure.REPO
BUILD = os.path.join(REPO, "flow", "build", "area")
INPUTS = os.path.join(BUILD, "inputs")
RECORDS = measure.RECORDS
PDK = "ihp-sg13g2"
RELEASE = "0.3.0"  # the install's identity string for release v0.3.0

EXIT_FAILED = 1
EXIT_NO_TOOLS = 2


def _git(*args):
    done = subprocess.run(("git", "-C", REPO, *args), capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _version(command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return done.stdout.splitlines()[0].strip() if done.returncode == 0 and done.stdout.strip() else None


def _require_tools(explicit_root):
    """The PDK root and the tool versions, or exit 2 naming what is missing."""
    versions = {
        "klt": _version(["klt", "--version"]),
        "yosys": _version(["yosys", "-V"]),
        "sv2v": _version(["sv2v", "--version"]),
    }
    missing = [name for name, version in versions.items() if version is None]
    if missing:
        print("missing on PATH: " + ", ".join(missing), file=sys.stderr)
        sys.exit(EXIT_NO_TOOLS)
    root, version = explicit_root, None
    if root is None:
        found = subprocess.run(
            ["klt", "pdk", "find", "--pdk", PDK, "--expect-version", RELEASE, "--format", "json"],
            capture_output=True,
            text=True,
        )
        try:
            found_doc = json.loads(found.stdout)
        except ValueError:
            found_doc = {}
        if not found_doc.get("root"):
            print(
                f"no IHP-Open-PDK install of {PDK} found (klt pdk find exit {found.returncode}); set PDK_ROOT",
                file=sys.stderr,
            )
            sys.exit(EXIT_NO_TOOLS)
        if found.returncode:
            print(
                f"the {PDK} install under {found_doc['root']} is not release v{RELEASE}: {found.stderr.strip()[-300:]}",
                file=sys.stderr,
            )
            sys.exit(EXIT_NO_TOOLS)
        root, version = found_doc["root"], found_doc.get("version")
    versions["pdk_root"], versions["pdk_version"] = root, version
    versions["python"] = sys.version.split()[0]
    return versions


def _fetch(siblings_root, pdk_root):
    shutil.rmtree(INPUTS, ignore_errors=True)
    pins = inputs.load()
    resolved = inputs.resolve(pins, INPUTS, siblings_root, pdk_root)
    records = []
    for r in resolved:
        repo = pins.repositories[r.file.repo]
        records.append(
            {
                "repo": r.file.repo,
                "url": repo.url,
                "commit": repo.commit,
                "release": repo.release,
                "role": r.role,
                "path": r.path,
                "sha256": r.sha256,
                "via": r.via,
                "verified": r.verified,
            }
        )
    return records


def _write_json(doc, path):
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=False)
        fh.write("\n")


def write_outputs(doc, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    _write_json(doc, os.path.join(out_dir, "area.json"))
    with open(os.path.join(out_dir, "README.md"), "w") as fh:
        fh.write(report.render(doc))
    synth_dir = os.path.join(out_dir, "synth")
    shutil.rmtree(synth_dir, ignore_errors=True)
    os.makedirs(synth_dir, exist_ok=True)
    for name, run in doc["synthesis"]["runs"].items():
        _write_json(run["request"], os.path.join(synth_dir, f"{name}.request.json"))
        _write_json(run["response"], os.path.join(synth_dir, f"{name}.response.json"))
        with open(os.path.join(synth_dir, f"{name}.ys"), "w") as fh:
            fh.write(run["script"])


def _measure(record_id):
    siblings = os.environ.get("AREA_SIBLINGS_ROOT") or os.path.dirname(REPO)
    records = _fetch(siblings, os.environ.get("PDK_ROOT"))
    doc = measure.run_measurement(INPUTS, BUILD, PDK, os.environ.get("PDK_ROOT"), record_id)
    doc["inputs"] = records
    doc["source_commit"] = _git("rev-parse", "HEAD")
    return doc


def summary(doc):
    estimates = doc["study"]["estimates"]
    eight = estimates["eight_banks_core_mm2"]
    largest = estimates["largest_capacity_kib"]
    lines = [
        f"logic area: {report.num(doc['logic']['total_um2'])} um2 of sg13g2_stdcell "
        f"({doc['logic']['instance_count']:,} total instances including the black boxes)",
        f"eight banks: core {eight['nominal']:.3f} mm² (estimate; {eight['low']:.3f} to {eight['high']:.3f} "
        "varying one parameter at a time)",
        f"under {doc['study']['bound_mm2']:.2f} mm²: {largest['nominal']} KiB in {largest['nominal']} banks (estimate; "
        f"{largest['low']} to {largest['high']} varying one parameter at a time)",
        f"checks: {sum(c['ok'] for c in doc['checks'])} of {len(doc['checks'])} passed",
    ]
    return "\n".join(lines)


def cmd_fetch(args):
    tools = _require_tools(args.pdk_root or os.environ.get("PDK_ROOT"))
    records = _fetch(os.environ.get("AREA_SIBLINGS_ROOT") or os.path.dirname(REPO), tools["pdk_root"])
    print(f"fetched {len(records)} pinned files into {os.path.relpath(INPUTS, REPO)}; every sha256 matched")
    return 0


def cmd_measure(args):
    tools = _require_tools(args.pdk_root)
    os.environ["PDK_ROOT"] = tools["pdk_root"]
    doc = _measure("unrecorded")
    doc["tools"] = tools
    write_outputs(doc, args.out)
    print(summary(doc))
    print(f"report: {os.path.join(args.out, 'README.md')}")
    return 0 if doc["ok"] else EXIT_FAILED


def _provenance(doc, commit, dirty, stamp):
    runs = doc["synthesis"]["runs"]
    return {
        "schema": measure.SCHEMA,
        "record": doc["record"],
        "generated_utc": stamp,
        "source_commit": commit,
        "source_tree_dirty": dirty,
        "estimate": True,
        "spec_source": doc["spec_source"],
        "inputs": doc["inputs"],
        "tools": doc["tools"],
        "synthesis": {
            "conversion": doc["synthesis"]["conversion"],
            "runs": {
                name: {
                    "klt": f"klt synthesize synth_{name}.request.json --pdk {PDK} --pdk-root <PDK_ROOT> --format json",
                    "request": f"synth/{name}.request.json",
                    "response": f"synth/{name}.response.json",
                    "script": f"synth/{name}.ys",
                    "netlist_sha256": run["response"]["netlist_sha256"],
                    "netlist_bytes": run["netlist_bytes"],
                }
                for name, run in runs.items()
            },
        },
        "rerun": ["make -C flow/area record", "make -C flow/area verify", "make -C flow/area check"],
    }


def cmd_record(args):
    tools = _require_tools(args.pdk_root)
    os.environ["PDK_ROOT"] = tools["pdk_root"]
    dirty = _git("status", "--porcelain", "--", "flow/area")
    if dirty and not args.allow_dirty:
        print("flow/area has uncommitted changes; a record names the commit it measured:\n" + dirty, file=sys.stderr)
        return EXIT_FAILED
    commit = _git("rev-parse", "HEAD") or "nocommit"
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    record_id = f"{stamp}-{commit[:7]}"
    target = os.path.join(args.records, record_id)
    os.makedirs(BUILD, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        records = _fetch(os.environ.get("AREA_SIBLINGS_ROOT") or os.path.dirname(REPO), tools["pdk_root"])
        doc = measure.run_measurement(INPUTS, work, PDK, tools["pdk_root"], record_id)
        doc["inputs"], doc["tools"], doc["source_commit"] = records, tools, commit
        if not doc["ok"]:
            print(summary(doc))
            for c in doc["checks"]:
                if not c["ok"]:
                    print(f"  FAIL {c['name']}: {c['detail']}", file=sys.stderr)
            print("checks failed; no record written", file=sys.stderr)
            return EXIT_FAILED
        os.makedirs(target)
        write_outputs(doc, target)
    _write_json(_provenance(doc, commit, bool(dirty), stamp), os.path.join(target, "provenance.json"))
    print(summary(doc))
    print(f"record: {os.path.relpath(target, REPO)}")
    return 0


def latest_record(records):
    names = sorted(name for name in os.listdir(records) if os.path.isfile(os.path.join(records, name, "area.json")))
    return os.path.join(records, names[-1]) if names else None


def cmd_verify(args):
    tools = _require_tools(args.pdk_root)
    os.environ["PDK_ROOT"] = tools["pdk_root"]
    record = args.record or latest_record(args.records)
    if record is None:
        print(f"no record under {args.records}", file=sys.stderr)
        return EXIT_FAILED
    with open(os.path.join(record, "area.json")) as fh:
        recorded = json.load(fh)
    os.makedirs(BUILD, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD):
        fresh = _measure(recorded["record"])
    differences = measure.compare(recorded, json.loads(json.dumps(fresh)))
    print(f"record {os.path.basename(record)}: " + ("reproduced" if not differences else "NOT reproduced"))
    for difference in differences:
        print(f"  {difference}")
    if not fresh["ok"]:
        print(summary(fresh))
    return EXIT_FAILED if differences or not fresh["ok"] else 0


def cmd_check(args):
    """Re-run the floorplan checks on a record's committed floorplans, and confirm they still reject overlaps."""
    record = args.record or latest_record(args.records)
    if record is None:
        print(f"no record under {args.records}", file=sys.stderr)
        return EXIT_FAILED
    with open(os.path.join(record, "area.json")) as fh:
        recorded = json.load(fh)
    study = recorded["study"]
    grid = floorplan.Grid(*recorded["tech"]["site_um"])
    plans = [
        ("eight banks", study["nominal"]["eight"]),
        (f"{study['nominal']['largest_banks']} banks under the bound", study["nominal"]["largest"]),
    ]
    if study.get("with_wrapper_standin"):
        plans.append(("eight banks with the wrapper stand-in", study["with_wrapper_standin"]["eight"]))
    bad = 0
    for name, doc in plans:
        fp = floorplan.from_doc(doc, grid)
        failed = [c.name for c in floorplan.check(fp) if not c.ok]
        print(f"{name}: " + ("every check passes" if not failed else "FAILED " + ", ".join(failed)))
        bad += bool(failed)
    fp = floorplan.from_doc(study["nominal"]["eight"], grid)
    if len(fp.macros) >= 2:
        moved = list(fp.macros)
        moved[0] = replace(moved[0], x=moved[1].x, y=moved[1].y)
        rejected = [c.name for c in floorplan.check(replace(fp, macros=tuple(moved))) if not c.ok]
        print(
            "eight banks, bank0 moved onto bank1: "
            + ("rejected: " + "; ".join(rejected) if rejected else "NOT rejected")
        )
        bad += not rejected
    print(f"record {os.path.basename(record)}: " + ("ok" if not bad else "FAILED"))
    return EXIT_FAILED if bad else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="harness", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name):
        return commands.add_parser(name)

    f = command("fetch")
    f.add_argument("--pdk-root")
    f.set_defaults(run=cmd_fetch)

    m = command("measure")
    m.add_argument("--out", default=os.path.join(BUILD, "report"))
    m.add_argument("--pdk-root")
    m.set_defaults(run=cmd_measure)

    r = command("record")
    r.add_argument("--records", default=RECORDS)
    r.add_argument("--pdk-root")
    r.add_argument("--allow-dirty", action="store_true")
    r.set_defaults(run=cmd_record)

    v = command("verify")
    v.add_argument("record", nargs="?")
    v.add_argument("--records", default=RECORDS)
    v.add_argument("--pdk-root")
    v.set_defaults(run=cmd_verify)

    c = command("check")
    c.add_argument("record", nargs="?")
    c.add_argument("--records", default=RECORDS)
    c.set_defaults(run=cmd_check)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
