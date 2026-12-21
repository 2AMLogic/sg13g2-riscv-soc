"""Command line: ``python3 -m harness {measure,record,verify}`` from verification/footprint."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import build, measure, memmap, report, session

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(HERE))
STIMULUS = os.path.join(HERE, "stimulus")
RECORDS = os.path.join(REPO, "verification", "records", "footprint")
SCHEMA = 1
SOURCE_TREE = "verification/footprint"
GITHUB_REMOTE = re.compile(r"(?:https://(?:[^@/]+@)?|git@)github\.com[/:](.+?)(?:\.git)?/?")

EXIT_CHECKS_FAILED = 1
EXIT_NO_TOOLCHAIN = 2


def _read(path):
    with open(path) as f:
        return f.read()


def _git(*args):
    done = subprocess.run(("git", "-C", REPO, *args), capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _tree_dirty():
    """Whether the measured tree differs from HEAD: True, False, or None when git cannot tell."""
    status = _git("status", "--porcelain", "--", SOURCE_TREE)
    return None if status is None else bool(status)


def _source_url():
    """The web URL of the GitHub repository ``origin`` names, or None when it is not one."""
    remote = _git("remote", "get-url", "origin")
    found = GITHUB_REMOTE.fullmatch(remote) if remote else None
    return f"https://github.com/{found.group(1)}" if found else None


def run_measurement(out_dir, prefix, phase_count, record_id="unrecorded"):
    """Measure every configuration into out_dir and return the document."""
    session_text = _read(os.path.join(STIMULUS, "session.txt"))
    expected_text = _read(os.path.join(STIMULUS, "session.expect"))
    bursts = session.parse_session(session_text)
    hashes = build.source_hashes()
    tool = build.toolchain_versions(prefix)
    tool["multilib"] = " ".join(
        subprocess.run((f"{prefix}-gcc", "-print-multi-lib"), capture_output=True, text=True, check=True).stdout.split()
    )

    results = {}
    for name, config in build.CONFIGS.items():
        phases = measure.default_phases(phase_count) if config.expect_overflow is None else [0]
        results[name] = measure.measure(
            config, os.path.join(out_dir, name), prefix, session_text, expected_text, phases
        )

    return {
        "schema": SCHEMA,
        "record": record_id,
        "source_commit": _git("rev-parse", "HEAD"),
        "source_tree_dirty": _tree_dirty(),
        "source_url": _source_url(),
        "workload": {
            "name": "uartmon",
            "digest": build.workload_digest(hashes),
            "sources": hashes,
            "session_sha256": hashlib.sha256(session_text.encode()).hexdigest(),
            "expect_sha256": hashlib.sha256(expected_text.encode()).hexdigest(),
            "session_lines": sum(len(burst) for burst in bursts),
            "session_bursts": len(bursts),
            "session_bytes": sum(len(line) + 1 for burst in bursts for line in burst),
        },
        "toolchain": tool,
        "memory_map": {
            "source": memmap.SPEC_SOURCE,
            "regions": {r.key: {"name": r.name, "base": f"{r.base:#010x}", "size": r.size} for r in memmap.REGIONS},
        },
        "harness": {"phase_step": measure.PHASE_STEP, "phase_count": phase_count},
        "results": results,
        "ok": all(result["ok"] for result in results.values()),
    }


def write_outputs(doc, out_dir):
    with open(os.path.join(out_dir, "footprint.json"), "w") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    with open(os.path.join(out_dir, "README.md"), "w") as f:
        f.write(report.render(doc))


def _require_toolchain():
    prefix = build.find_toolchain()
    if prefix is None:
        print("no RISC-V GCC on PATH (tried: " + ", ".join(build.PREFIXES) + "); set RISCV_PREFIX", file=sys.stderr)
        sys.exit(EXIT_NO_TOOLCHAIN)
    return prefix


def cmd_measure(args):
    prefix = _require_toolchain()
    os.makedirs(args.out, exist_ok=True)
    doc = run_measurement(args.out, prefix, args.phases)
    write_outputs(doc, args.out)
    print(report.summary(doc))
    print(f"report: {os.path.join(args.out, 'README.md')}")
    return 0 if doc["ok"] else EXIT_CHECKS_FAILED


def cmd_record(args):
    prefix = _require_toolchain()
    dirty = _git("status", "--porcelain", "--", SOURCE_TREE)
    if dirty and not args.allow_dirty:
        print(
            "verification/footprint has uncommitted changes; a record names the commit it measured:\n" + dirty,
            file=sys.stderr,
        )
        return EXIT_CHECKS_FAILED
    commit = _git("rev-parse", "HEAD") or "nocommit"
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    record_id = f"{stamp}-{commit[:7]}"
    target = os.path.join(args.records, record_id)

    with tempfile.TemporaryDirectory() as work:
        doc = run_measurement(work, prefix, args.phases, record_id)
        if not doc["ok"]:
            print(report.summary(doc))
            print("checks failed; no record written", file=sys.stderr)
            return EXIT_CHECKS_FAILED
        os.makedirs(target)
        write_outputs(doc, target)
        for name in doc["results"]:
            for suffix in ("map", "su", "size.txt"):
                shutil.copyfile(os.path.join(work, name, f"uartmon.{suffix}"), os.path.join(target, f"{name}.{suffix}"))
        shutil.copyfile(
            os.path.join(work, "baseline", "transcript.txt"), os.path.join(target, "baseline.transcript.txt")
        )

    provenance = {
        "schema": SCHEMA,
        "record": record_id,
        "generated_utc": stamp,
        "source_commit": commit,
        "source_tree_dirty": bool(dirty),
        "workload": doc["workload"],
        "toolchain": doc["toolchain"],
        "python": sys.version.split()[0],
        "memory_map_source": memmap.SPEC_SOURCE,
        "rerun": ["make -C verification/footprint measure", "make -C verification/footprint verify"],
        "commands": {name: result["commands"] for name, result in doc["results"].items()},
    }
    with open(os.path.join(target, "provenance.json"), "w") as f:
        json.dump(provenance, f, indent=1)
        f.write("\n")
    print(report.summary(doc))
    print(f"record: {os.path.relpath(target, REPO)}")
    return 0


def latest_record(records):
    names = sorted(
        name for name in os.listdir(records) if os.path.isfile(os.path.join(records, name, "footprint.json"))
    )
    return os.path.join(records, names[-1]) if names else None


def compare(recorded, fresh):
    """Differences between a recorded document and a fresh measurement."""
    differences = []

    def differ(what, old, new):
        if old != new:
            differences.append(f"{what}: recorded {old!r}, now {new!r}")

    differ("workload revision", recorded["workload"]["digest"], fresh["workload"]["digest"])
    differ("session", recorded["workload"]["session_sha256"], fresh["workload"]["session_sha256"])
    differ("expected transcript", recorded["workload"]["expect_sha256"], fresh["workload"]["expect_sha256"])
    differ("compiler", recorded["toolchain"]["gcc"], fresh["toolchain"]["gcc"])
    differ("linker", recorded["toolchain"]["ld"], fresh["toolchain"]["ld"])
    differ("configurations", sorted(recorded["results"]), sorted(fresh["results"]))
    for name in sorted(set(recorded["results"]) & set(fresh["results"])):
        old, new = recorded["results"][name], fresh["results"][name]
        for key in report.KEYS:
            for field in ("required", "available", "headroom", "fits", "sections"):
                differ(f"{name} {key} {field}", old["regions"][key][field], new["regions"][key][field])
        differ(f"{name} boot ROM bytes", old["boot_rom"]["used"], new["boot_rom"]["used"])
        differ(f"{name} stack bound", old["stack"]["bound"], new["stack"]["bound"])
        differ(f"{name} stack observed", old["stack"]["observed_by_phase"], new["stack"]["observed_by_phase"])
        differ(f"{name} ELF sha256", old["elf_sha256"], new["elf_sha256"])
        differ(f"{name} map sha256", old["map_sha256"], new["map_sha256"])
        differ(
            f"{name} checks",
            [(c["name"], c["ok"]) for c in old["checks"]],
            [(c["name"], c["ok"]) for c in new["checks"]],
        )
    return differences


def cmd_verify(args):
    prefix = _require_toolchain()
    record = args.record or latest_record(args.records)
    if record is None:
        print(f"no record under {args.records}", file=sys.stderr)
        return EXIT_CHECKS_FAILED
    with open(os.path.join(record, "footprint.json")) as f:
        recorded = json.load(f)
    with tempfile.TemporaryDirectory() as work:
        fresh = run_measurement(work, prefix, recorded["harness"]["phase_count"])
    # JSON turns tuples into lists; compare like with like.
    fresh = json.loads(json.dumps(fresh))
    differences = compare(recorded, fresh)
    print(f"record {os.path.basename(record)}: " + ("reproduced" if not differences else "NOT reproduced"))
    for difference in differences:
        print(f"  {difference}")
    return EXIT_CHECKS_FAILED if differences or not fresh["ok"] else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="harness", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    m = commands.add_parser("measure", help="build, account, bound and simulate; write a report")
    m.add_argument("--out", default=os.path.join(HERE, "build"))
    m.add_argument("--phases", type=int, default=measure.PHASE_COUNT)
    m.set_defaults(run=cmd_measure)

    r = commands.add_parser("record", help="measure and append a record under verification/records/footprint")
    r.add_argument("--records", default=RECORDS)
    r.add_argument("--phases", type=int, default=measure.PHASE_COUNT)
    r.add_argument("--allow-dirty", action="store_true")
    r.set_defaults(run=cmd_record)

    v = commands.add_parser("verify", help="rebuild and compare with a record (default: the latest)")
    v.add_argument("record", nargs="?")
    v.add_argument("--records", default=RECORDS)
    v.set_defaults(run=cmd_verify)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
