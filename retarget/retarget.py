#!/usr/bin/env python3
"""
retarget.py — the offline half of the digital retarget flow.

  ./retarget/retarget.py check            resolve every PDK named in targets.yml
  ./retarget/retarget.py request <pdk>    write a batch-fleet flow request
  ./retarget/retarget.py score            regenerate reports/scoring.{csv,md}

This script never runs a flow. `request` writes a JSON document describing the
run; the run itself is submitted to the batch fleet by the repo's normal
submission path. Nothing here shells out, launches a tool, or backgrounds
anything — a flow hand-launched on a shared dispatch worker is the failure this
split exists to prevent.

Config files are a deliberately small YAML subset (flat `key: value` lines, a
`targets:` list of bare names, one level of `extra_vars:` nesting) so this file
needs no third-party parser.

PDK resolution (`check`, `request`):
  1. retarget/pdk/<name>.yml in this repo, else
  2. $RETARGET_OVERLAY_DIR/<name>.yml, a config supplied from outside this repo.
A name that resolves to neither is an error. This repo never imports from the
overlay location by path; it is read only if the caller points the variable at it.

Exit 0 ok, 1 on any failure, 2 on usage error.
"""
import csv
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATES = ("clean", "not-run", "no-open-deck")
FLOWS = ("librelane", "orfs")
REQUIRED_KEYS = ("flow", "std_cell_lib", "clock_unit", "period", "utilisation")
# Same leading columns as the all_free_pdks scoring input, then the evidence state.
CSV_COLUMNS = ("pdk", "node_nm", "flow", "can_tape_out", "clock_ns", "power_mw",
               "logic_um2", "pitch_um", "pitch_layer", "vdd_v", "leakage_uw",
               "drc", "lvs")
NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")


class RetargetError(Exception):
    pass


def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    for conv in (int, float):
        try:
            return conv(text)
        except ValueError:
            pass
    return text


def parse_yaml(text, where="<input>"):
    """Parse the subset described in the module docstring."""
    out, section = {}, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"\s+#.*$", "", raw).rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        body = line.strip()
        if body.startswith("- "):
            if section is None or not isinstance(out.get(section), list):
                raise RetargetError(f"{where}:{n}: list item outside a list key")
            out[section].append(_scalar(body[2:]))
        elif ":" in body:
            key, _, val = body.partition(":")
            key, val = key.strip(), val.strip()
            if indent and section is not None and isinstance(out.get(section), dict):
                out[section][key] = _scalar(val)
            elif indent:
                raise RetargetError(f"{where}:{n}: unexpected indentation")
            elif val:
                out[key] = _scalar(val)
                section = None
            else:
                # An empty value opens a list or a mapping; decided by the next line.
                out[key] = None
                section = key
                nxt = [l for l in text.splitlines()[n:] if l.strip() and not l.lstrip().startswith("#")]
                out[key] = [] if nxt and nxt[0].lstrip().startswith("- ") else {}
        else:
            raise RetargetError(f"{where}:{n}: cannot parse {body!r}")
    return out


def load_targets():
    path = os.path.join(HERE, "targets.yml")
    if not os.path.isfile(path):
        raise RetargetError(f"{path} not found")
    names = parse_yaml(open(path).read(), path).get("targets")
    if not isinstance(names, list) or not names:
        raise RetargetError("targets.yml: `targets:` must be a non-empty list of PDK names")
    for name in names:
        if not isinstance(name, str) or not NAME.match(name):
            raise RetargetError(f"targets.yml: {name!r} is not a valid PDK name")
    return names


def resolve_pdk(name):
    """Return (path, config) for `name`, or raise RetargetError."""
    candidates = [os.path.join(HERE, "pdk", name + ".yml")]
    overlay = os.environ.get("RETARGET_OVERLAY_DIR")
    if overlay:
        candidates.append(os.path.join(overlay, name + ".yml"))
    for path in candidates:
        if os.path.isfile(path):
            cfg = parse_yaml(open(path).read(), path)
            problems = validate_config(cfg)
            if problems:
                raise RetargetError(f"{path}: " + "; ".join(problems))
            return path, cfg
    where = "retarget/pdk/" + name + ".yml"
    if overlay:
        where += f" or {overlay}/{name}.yml"
    else:
        where += " (RETARGET_OVERLAY_DIR is not set)"
    raise RetargetError(f"PDK '{name}' is named in targets.yml but no config was found: {where}")


def validate_config(cfg):
    problems = [f"missing key `{k}`" for k in REQUIRED_KEYS if k not in cfg]
    if cfg.get("flow") not in FLOWS:
        problems.append(f"`flow` must be one of {'|'.join(FLOWS)}, got {cfg.get('flow')!r}")
    if cfg.get("clock_unit") not in ("ns", "ps"):
        problems.append(f"`clock_unit` must be ns|ps, got {cfg.get('clock_unit')!r}")
    for k in ("period", "utilisation"):
        if k in cfg and not isinstance(cfg[k], (int, float)):
            problems.append(f"`{k}` must be a number")
    return problems


def cmd_check(_args):
    bad = 0
    for name in load_targets():
        try:
            path, cfg = resolve_pdk(name)
            print(f"ok    {name}: {os.path.relpath(path, ROOT) if path.startswith(ROOT) else path} ({cfg['flow']})")
        except RetargetError as e:
            print(f"FAIL  {name}: {e}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


def cmd_request(args):
    if len(args) != 1:
        print("usage: retarget.py request <pdk>", file=sys.stderr)
        return 2
    name = args[0]
    if name not in load_targets():
        raise RetargetError(f"'{name}' is not in targets.yml")
    path, cfg = resolve_pdk(name)
    request = {
        "schema": "retarget.flow.request/1",
        "backend": "batch",
        "pdk": name,
        "flow": cfg["flow"],
        "std_cell_lib": cfg["std_cell_lib"],
        "clock": {"period": cfg["period"], "unit": cfg["clock_unit"]},
        "utilisation_pct": cfg["utilisation"],
        "extra_vars": cfg.get("extra_vars") or {},
        "config_sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
        "pins": "retarget/pdk.lock.json",
        "report": f"reports/{name}/report.json",
    }
    out_dir = os.path.join(ROOT, "flow", "retarget")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{name}.request.json")
    with open(out, "w") as fh:
        json.dump(request, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"wrote {os.path.relpath(out, ROOT)} — submit it to the batch fleet; do not run the flow here")
    return 0


def load_reports():
    rows = []
    base = os.path.join(ROOT, "reports")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, name, "report.json")
        if not os.path.isfile(p):
            continue
        try:
            rep = json.load(open(p))
        except ValueError as e:
            raise RetargetError(f"{p}: not valid JSON: {e}")
        for k in ("drc", "lvs"):
            if rep.get(k) not in STATES:
                raise RetargetError(f"{p}: `{k}` must be one of {'|'.join(STATES)}, got {rep.get(k)!r}")
        rows.append(rep)
    return rows


def _cell(v):
    return "" if v is None else str(v)


def cmd_score(_args):
    rows = load_reports()
    with open(os.path.join(ROOT, "reports", "scoring.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow([_cell(r.get(c)) for c in CSV_COLUMNS])
    lines = [
        "<!-- generated by retarget/retarget.py score; do not hand-edit -->",
        "",
        "# Cross-node results",
        "",
        "DRC/LVS state is part of the result: `no-open-deck` means no open signoff",
        "deck exists for that PDK, so its row is not the same rigour as a `clean` row.",
        "",
        "| PDK | Flow | Clock (ns) | Power (mW) | Logic area (um2) | DRC | LVS |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append("| " + " | ".join(_cell(r.get(c)) or "-" for c in
                     ("pdk", "flow", "clock_ns", "power_mw", "logic_um2", "drc", "lvs")) + " |")
    with open(os.path.join(ROOT, "reports", "scoring.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"scored {len(rows)} report(s)")
    return 0


def main(argv):
    cmds = {"check": cmd_check, "request": cmd_request, "score": cmd_score}
    if not argv or argv[0] not in cmds:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        return cmds[argv[0]](argv[1:])
    except RetargetError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
