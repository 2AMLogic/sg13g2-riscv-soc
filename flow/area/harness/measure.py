"""The study.

Logic area: the origin RTL and its CVE2 core mapped to `sg13g2_stdcell` through `klt synthesize`, the
SRAM wrappers left as black boxes, with the cell area of every block read back from the gate-level
netlist. Floorplan: a dimensioned core per bank count from `floorplan.py`, at the nominal parameters and
across each parameter's range. The two figures the capacity ruling needs are at the end.
"""

import hashlib
import importlib.util
import json
import math
import os
import shutil
from dataclasses import dataclass, replace

from . import floorplan, inputs, lef, liberty, netlist, structural, synth
from .floorplan import UM2_PER_MM2, Grid, Params

AREA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(AREA))
RECORDS = os.path.join(REPO, "verification", "records", "area")
BOUND_MM2 = 1.20  # README.md target table, "Placed-and-routed SoC core area"
EIGHT = 8  # README.md target table, "Integrated on-die SRAM capacity": 8 x 256 x 32
AT_MOST = 32  # the README stretch capacity, 32 KiB, is 32 banks
MAX_ASPECT = 2.0
BANK_WORDS = 256  # words per bank of the pinned macro
RTL = ("rst_sync", "obi_xbar", "boot_rom", "uart", "gpio", "timer", "soc_fabric", "soc_top")  # the origin's order
FABRIC = {"ISRAM_AW": 10, "DSRAM_AW": 10, "ISRAM_1RW": 1}  # PR #9 REUSE.md, "Configuration at the stamp"
WRAPPER = "soc_sram_i"
SKY130_MACRO = "sky130_sram_2kbyte_1rw1r_32x512_8"
IMAGES = ("banner", "boot", "dense")
SCHEMA = 1


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    unit: str
    low: float
    nominal: float
    high: float
    source: str


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _retarget():
    spec = importlib.util.spec_from_file_location("retarget", os.path.join(REPO, "retarget", "retarget.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_utilisation():
    """`utilisation` of retarget/pdk/sg13g2.yml, as a fraction."""
    module = _retarget()
    cfg = module.parse_yaml(open(os.path.join(REPO, "retarget", "pdk", "sg13g2.yml")).read())
    return cfg["utilisation"] / 100.0


def parameter_table(logic_low, logic_high, utilisation=None, track_pitch=None):
    """Every assumed parameter with its range and its source. `logic_low` is the nominal.

    `track_pitch` is the horizontal routing pitch of the pinned tech LEF; it turns the nominal channel into a
    number of tracks.
    """
    util = load_utilisation() if utilisation is None else utilisation
    tracks = (
        ""
        if track_pitch is None
        else f"; a 10 µm channel holds {int(10 / track_pitch)} tracks of Metal3 or Metal5 at the {track_pitch} µm pitch"
    )
    return (
        Parameter(
            "logic_um2",
            "logic area (standard cells)",
            "µm²",
            logic_low,
            logic_low,
            logic_high,
            "this study: the lower figure is the origin's synthesis image, the upper a half-full boot ROM image",
        ),
        Parameter(
            "utilisation",
            "standard-cell utilisation",
            "%",
            util,
            util,
            0.70,
            f"retarget/pdk/sg13g2.yml (`utilisation: {round(util * 100)}`) for the nominal; the upper end "
            "has no source",
        ),
        Parameter(
            "halo_um",
            "halo around each macro",
            "µm",
            2.0,
            5.0,
            10.0,
            "PR #9 decision 9 counts a 5 µm halo; the range has no source",
        ),
        Parameter(
            "channel_um",
            "routing channel between halos",
            "µm",
            5.0,
            10.0,
            20.0,
            "no source" + tracks,
        ),
        Parameter(
            "ring_um",
            "power ring, per side",
            "µm",
            5.0,
            10.0,
            20.0,
            "no source; both rings are inside it",
        ),
    )


def nominal_params(table, banks):
    return Params(banks=banks, max_aspect=MAX_ASPECT, **{p.key: p.nominal for p in table})


def _rect(r):
    return None if r is None else [round(r.x0, 4), round(r.y0, 4), round(r.x1, 4), round(r.y1, 4)]


def to_doc(fp):
    """A floorplan as JSON, with its checks."""
    sides = fp.sides
    return {
        "params": {
            "banks": fp.params.banks,
            "logic_um2": fp.params.logic_um2,
            "utilisation": fp.params.utilisation,
            "halo_um": fp.params.halo_um,
            "channel_um": fp.params.channel_um,
            "ring_um": fp.params.ring_um,
            "max_aspect": fp.params.max_aspect,
        },
        "banks": fp.banks,
        "cols": fp.cols,
        "rows": fp.rows,
        "core": {
            "width_um": round(fp.core.width, 4),
            "height_um": round(fp.core.height, 4),
            "area_mm2": fp.core.area / UM2_PER_MM2,
            "aspect": fp.aspect,
        },
        "ring_um": fp.params.ring_um,
        "inner": _rect(fp.inner),
        "halo_um": fp.params.halo_um,
        "channel_um": fp.params.channel_um,
        "gap_um": fp.gap,
        "macros": [
            {
                "name": m.name,
                "side": "isram" if m.name in sides["isram"] else "dsram",
                "x": round(m.x, 4),
                "y": round(m.y, 4),
                "orientation": m.orientation,
                "width_um": m.width,
                "height_um": m.height,
            }
            for m in fp.macros
        ],
        "array_box": _rect(fp.keepout),
        "channels": [_rect(r) for r in fp.channels],
        "unused_slot": _rect(fp.empty),
        "std_cells": [_rect(r) for r in fp.std_cells],
        "site_um": [fp.grid.site_w, fp.grid.row_h],
        "placeable_sites": fp.placeable_sites,
        "areas_mm2": {
            "macros": fp.macro_area / UM2_PER_MM2,
            "halos": fp.halo_area / UM2_PER_MM2,
            "channels": fp.channel_area / UM2_PER_MM2,
            "std_region": fp.std_area / UM2_PER_MM2,
            "ring": fp.ring_area / UM2_PER_MM2,
            "core": fp.core.area / UM2_PER_MM2,
        },
        "utilisation": fp.utilisation,
        "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in floorplan.check(fp)],
        "ok": fp.ok,
    }


def _floorplan_check(label, plans):
    failures = []
    for fp in plans:
        for result in floorplan.check(fp):
            if not result.ok:
                failures.append(f"{fp.banks} banks: {result.name} ({result.detail})")
    return {
        "name": f"{label}: every floorplan passes its geometry checks",
        "ok": not failures,
        "detail": ", ".join(failures) if failures else f"{len(plans)} floorplans",
    }


def study(table, macro_w, macro_h, grid, bound_mm2=BOUND_MM2, at_most=AT_MOST):
    """Floorplans at the nominal parameters, then with one parameter moved at a time."""
    base = nominal_params(table, banks=0)
    args = (macro_w, macro_h, grid)

    cases = {}
    checks = []

    def evaluate(params, label):
        if params not in cases:
            plans = [floorplan.build(replace(params, banks=n), *args) for n in range(at_most + 1)]
            largest = floorplan.largest_fitting(plans, bound_mm2 * UM2_PER_MM2)
            bank_areas = {str(fp.banks): fp.core.area / UM2_PER_MM2 for fp in plans}
            if EIGHT > at_most:
                plans.append(floorplan.build(replace(params, banks=EIGHT), *args))
            eight = next(fp for fp in plans if fp.params.banks == EIGHT)
            checks.append(_floorplan_check(label, plans))
            cases[params] = eight, largest, bank_areas
        return cases[params]

    nominal_eight, nominal_largest, by_banks = evaluate(base, "nominal")
    rows = []
    for p in table:
        for level, value in (("low", p.low), ("nominal", p.nominal), ("high", p.high)):
            params = replace(base, **{p.key: value})
            e, found, _ = evaluate(params, f"{p.label} ({level})")
            rows.append(
                {
                    "parameter": p.key,
                    "label": p.label,
                    "unit": p.unit,
                    "level": level,
                    "value": value,
                    "eight_core_mm2": e.core.area / UM2_PER_MM2,
                    "largest_banks": found.banks,
                    "largest_core_mm2": found.core.area / UM2_PER_MM2,
                }
            )
    areas = [r["eight_core_mm2"] for r in rows]
    banks = [r["largest_banks"] for r in rows]
    return {
        "estimate": True,
        "parameters": [p.__dict__ for p in table],
        "bound_mm2": bound_mm2,
        "outline_eight_mm2": EIGHT * macro_w * macro_h / UM2_PER_MM2,
        "nominal": {
            "eight": to_doc(nominal_eight),
            "largest": to_doc(nominal_largest),
            "largest_banks": nominal_largest.banks,
            "core_by_banks": by_banks,
        },
        "floorplan_checks": checks,
        "sensitivity_method": "one parameter at a time; all others nominal",
        "sensitivity": rows,
        "controls": controls(macro_w, macro_h, replace(base, banks=EIGHT), grid),
        "estimates": {
            "eight_banks_core_mm2": {
                "low": min(areas),
                "nominal": nominal_eight.core.area / UM2_PER_MM2,
                "high": max(areas),
            },
            "largest_capacity_kib": {"low": min(banks), "nominal": nominal_largest.banks, "high": max(banks)},
        },
    }


def controls(macro_w, macro_h, params, grid):
    """Floorplans built to be rejected, each by the check that owns its defect."""
    fp = floorplan.build(params, macro_w, macro_h, grid)
    if fp.banks < 2:
        raise ValueError("the controls need at least two banks")
    broken = [
        (
            "two overlapping macros",
            "no two macro outlines overlap",
            replace(fp, macros=(replace(fp.macros[0], x=fp.macros[1].x, y=fp.macros[1].y), *fp.macros[1:])),
        ),
        (
            "a macro outside the core",
            "every macro, halo and channel lies inside the core",
            replace(fp, macros=(replace(fp.macros[0], x=fp.core.width), *fp.macros[1:])),
        ),
        (
            "too little logic area",
            "the standard-cell region holds the logic at the stated utilisation",
            replace(fp, params=replace(fp.params, logic_um2=fp.params.logic_um2 * 10)),
        ),
    ]
    out = []
    for name, expected, mutated in broken:
        rejected = [c.name for c in floorplan.check(mutated) if not c.ok]
        out.append({"name": name, "expected": expected, "rejected": rejected, "ok": expected in rejected})
    return out


def _close(a, b, rel=1e-9):
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-6)


def run_measurement(inputs_dir, work_dir, pdk, pdk_root, record_id="unrecorded"):
    """Fetch nothing, assume `inputs_dir` was resolved from `pins.json`; measure everything and return the document."""
    os.makedirs(work_dir, exist_ok=True)
    pins = inputs.load()
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    def at(repo, path):
        return os.path.join(inputs_dir, repo, path)

    # The macro, the technology and the library.
    pinned = {f.role: f for f in pins.files}
    macro = lef.parse_macros(open(at("macro", pinned["macro-lef"].path)).read())["macro"]
    tech = lef.parse_tech(open(at("pdk", pinned["tech-lef"].path)).read())
    sites = lef.parse_sites(open(at("pdk", pinned["cell-lef"].path)).read())
    site = sites["CoreSite"] if "CoreSite" in sites else tech.sites["CoreSite"]
    grid = Grid(site[0], site[1])
    liberty_text = open(at("pdk", pinned["liberty"].path)).read()
    areas = liberty.cell_areas(liberty_text)
    latches = liberty.latches(liberty_text)
    latch = synth.LATCH_MAP["negative"]
    declared = latches.get(latch["cell"])
    check(
        "the latch map names a negative latch of the library",
        declared is not None
        and declared.polarity == "negative"
        and {latch["enable"], latch["data"], latch["q"]} <= set(declared.pins),
        f"{latch['cell']}: {declared}",
    )

    # The core: the origin's conversion command over the pinned file list.
    lock = open(at("origin", pinned["core-lock"].path)).read()
    core = pins.repositories["core"]
    core_files = [path for path, _ in inputs.core_files(lock, core.url, core.commit)]
    cve2_v = os.path.join(work_dir, "cve2_top.v")
    command = synth.sv2v_command(core_files, cve2_v)
    drift = synth.script_drift(open(at("origin", pinned["reference-convert"].path)).read())
    check("the origin's conversion script still says what the conversion command assumes", not drift, ", ".join(drift))
    synth.convert(at("core", ""), command)

    def synthesize(name, sources, top, parameters, defines, blackboxes, macros, accepted=()):
        directory = os.path.join(work_dir, "synth_" + name)
        shutil.rmtree(directory, ignore_errors=True)  # klt keeps a run's evidence and refuses a used run directory
        os.makedirs(directory, exist_ok=True)
        request_path = os.path.join(directory, "synth_request.json")
        request = synth.request(sources, top, directory, parameters, defines, blackboxes, macros, synth.LATCH_MAP)
        with open(request_path, "w") as fh:
            json.dump(request, fh, indent=2)
            fh.write("\n")
        response, run_dir = synth.run(request_path, pdk, pdk_root)
        netlist_path = os.path.join(run_dir, f"{top}_synth.v")
        with open(os.path.join(run_dir, f"synth_{top}.ys")) as fh:
            script = fh.read()
        kept = synth.summarize(response)
        kept["netlist_sha256_file"] = sha256_file(netlist_path)
        run = {
            "request": request,
            "response": kept,
            "script": script,
            "netlist_bytes": os.path.getsize(netlist_path),
            "instances": None,
        }
        netlist_text = open(netlist_path).read()
        tree = netlist.area_tree(netlist.parse(netlist_text), areas, top)
        run["structural_verdict"] = structural.verdict(
            kept["structural"], netlist_text, latch=latch, declared=declared, unchecked=macros, accepted=accepted
        )
        check(
            f"{name}: the structural report is clean",
            run["structural_verdict"]["ok"],
            run["structural_verdict"]["detail"],
        )
        check(
            f"{name}: the netlist on disk is the one the report hashed",
            kept["netlist_sha256_file"] == kept["netlist_sha256"],
        )
        check(
            f"{name}: the Liberty the run used is the pinned one",
            kept["deck_sha256"] == pinned["liberty"].sha256,
            kept["deck_sha256"],
        )
        check(
            f"{name}: the block areas add up to the reported total",
            _close(tree.total_um2, kept["area_um2"]),
            f"{tree.total_um2} of {kept['area_um2']}",
        )
        check(
            f"{name}: the instances read back are the instances reported",
            tree.instance_count == kept["instance_count"],
            f"{tree.instance_count} of {kept['instance_count']}",
        )
        check(
            f"{name}: every cell is a library cell except the declared black boxes",
            tree.unknown_types() == list(macros),
            ", ".join(tree.unknown_types()),
        )
        check(
            f"{name}: no memory survives mapping",
            all(r["final_memories"] == 0 for r in kept["memory_mapping"]["modules"]),
        )
        run["tree"] = tree
        return run, tree

    def image(name):
        if name == "dense":
            path = os.path.join(work_dir, "dense.hex")
            with open(path, "w") as fh:
                fh.write(synth.dense_image(20261221))
            return path, "synthetic"
        return at("origin", pinned[f"rom-image-{name}"].path), "origin"

    rtl = [at("origin", f"rtl/{n}.sv") for n in RTL]
    origin_request = json.load(open(at("origin", pinned["reference-request"].path)))
    origin_rtl = sorted(os.path.basename(s) for s in origin_request.get("sources", []) if "/rtl/" in s)
    check(
        "the origin's synthesis request names the sources, top and image the study synthesizes",
        origin_rtl == sorted(n + ".sv" for n in RTL + ("soc_sram_i",))
        and origin_request.get("hdl_toplevel") == "soc_top"
        and origin_request.get("sv_frontend") == "sv2v"
        and (origin_request.get("defines") or {}).get("SOC_ROM_HEX") == "firmware/soc/banner.hex",
        f"{origin_rtl}, top {origin_request.get('hdl_toplevel')}, "
        f"image {(origin_request.get('defines') or {}).get('SOC_ROM_HEX')}",
    )
    wrapper_box = os.path.join(AREA, "blackbox", "soc_sram_i_blackbox.v")
    sky130_box = os.path.join(AREA, "blackbox", "sky130_sram_macro_blackbox.v")
    check(
        "the black box has the origin wrapper's port list",
        synth.port_names(open(at("origin", pinned["wrapper-standin"].path)).read(), WRAPPER)
        == synth.port_names(open(wrapper_box).read(), WRAPPER),
    )

    runs, trees = {}, {}
    banks_per_wrapper = 2 ** (FABRIC["ISRAM_AW"] - math.log2(BANK_WORDS))
    images = {}

    # The SoC is mapped once per boot-ROM image: a synthesized ROM is logic, and the same ROM maps
    # differently alone and inside the SoC, so the figure is not composed from separate runs.
    for name in IMAGES:
        path, origin = image(name)
        key = f"soc_{name}"
        # klt runs Yosys from the repository root, so the image is named relative to it and the record
        # carries no path of the machine that measured.
        runs[key], trees[key] = synthesize(
            key,
            rtl + [cve2_v],
            "soc_top",
            FABRIC,
            {"SOC_ROM_HEX": os.path.relpath(path, REPO), "SYNTHESIS": None},
            [wrapper_box],
            [WRAPPER],
            structural.ACCEPTED,
        )
        soc, tree = runs[key], trees[key]
        wrappers = tree.blackbox_count(WRAPPER)
        boxes = [node for node in tree.walk() if node.blackboxes]
        check(
            "the memories are black boxes",
            wrappers == 2
            and len(boxes) == wrappers
            and all(not node.children and not node.counts for node in boxes)
            and soc["response"]["macro_instance_counts_by_type"] == {WRAPPER: wrappers}
            and soc["response"]["cells_without_area"] == [WRAPPER],
            f"{name}: {wrappers} wrappers ({', '.join(node.path for node in boxes)}), {banks_per_wrapper:g} banks each",
        )
        sram_rows = [
            r
            for r in soc["response"]["memory_mapping"]["modules"]
            if netlist.base_name(r["module"]).startswith(WRAPPER)
        ]
        check(
            "no memory array is inferred in an SRAM's place",
            not sram_rows and wrappers * banks_per_wrapper == EIGHT,
            f"{name}: memory rows for the wrapper: {sram_rows}",
        )
        images[name] = {
            "source": origin,
            "sha256": sha256_file(path),
            "words": synth.rom_words(open(path).read()),
            "boot_rom_um2": tree.child("u_fabric.u_rom").total_um2,
            "soc_um2": soc["response"]["area_um2"],
        }
    soc, tree = runs["soc_banner"], trees["soc_banner"]
    soc_total = soc["response"]["area_um2"]

    runs["wrapper"], trees["wrapper"] = synthesize(
        "wrapper",
        [at("origin", pinned["wrapper-standin"].path)],
        WRAPPER,
        {"AW": 11, "USE_PORT1": 0},
        {"SOC_SRAM_MACRO": None},
        [sky130_box],
        [SKY130_MACRO],
    )
    glue = trees["wrapper"].total_um2
    check(
        "the wrapper stand-in instantiates four macro black boxes and no array",
        trees["wrapper"].blackbox_count(SKY130_MACRO) == 4 and glue > 0,
        f"{glue:.1f} um2 of glue",
    )
    for run in runs.values():
        run["instances"] = run.pop("tree").instance_count

    # The study.
    table = parameter_table(
        images["banner"]["soc_um2"],
        max(i["soc_um2"] for i in images.values()),
        track_pitch=tech.layers["Metal3"].pitch if tech.layers["Metal3"].pitch == tech.layers["Metal5"].pitch else None,
    )
    results = study(table, macro.width, macro.height, grid)
    checks.extend(results["floorplan_checks"])
    for control in results["controls"]:
        check(f"the floorplan check rejects {control['name']}", control["ok"], ", ".join(control["rejected"]))
    eight_fp = floorplan.build(
        replace(nominal_params(table, banks=EIGHT), logic_um2=images["banner"]["soc_um2"] + 2 * glue),
        macro.width,
        macro.height,
        grid,
    )
    checks.append(_floorplan_check("wrapper stand-in", [eight_fp]))
    results["with_wrapper_standin"] = {"logic_um2": images["banner"]["soc_um2"] + 2 * glue, "eight": to_doc(eight_fp)}

    def blocks(tree):
        return [
            {
                "path": node.path or "soc_top",
                "instance": node.instance or "",
                "module": node.base,
                "own_um2": node.own_um2,
                "total_um2": node.total_um2,
                "cells": sum(node.counts.values()),
                "total_cells": node.instance_count,
                "black_boxes": dict(node.blackboxes),
                "children": len(node.children),
            }
            for node in tree.walk()
        ]

    return {
        "schema": SCHEMA,
        "record": record_id,
        "estimate": True,
        "spec_source": pins.spec_source,
        "macro": {
            "name": macro.name,
            "class": macro.klass,
            "width_um": macro.width,
            "height_um": macro.height,
            "area_um2": macro.area,
            "pins": len(macro.pins),
            "pins_by_edge": lef.pins_by_edge(macro),
            "pin_layers": sorted({layer for pin in macro.pins for layer in pin.layers}),
            "obstructions": [o.layer for o in macro.obstructions],
        },
        "tech": {
            "site_um": list(site),
            "grid_um": tech.grid,
            "routing": {name: [layer.direction, layer.pitch, layer.width] for name, layer in tech.layers.items()},
        },
        "synthesis": {
            "conversion": {
                "command": command[:-1] + [os.path.relpath(cve2_v, REPO)],
                "sha256": sha256_file(cve2_v),
            },
            "runs": runs,
            "cell_exclusions": soc["response"]["cell_exclusions"]["effective"],
        },
        "logic": {
            "total_um2": soc_total,
            "sequential_um2": soc["response"]["sequential_area_um2"],
            "instance_count": soc["response"]["instance_count"],
            "blocks": blocks(tree),
            "images": images,
            "banks_per_wrapper": banks_per_wrapper,
            "wrapper_standin_um2": glue,
            "core_breakdown": _core_breakdown(tree),
        },
        "study": results,
        "parameters": results["parameters"],
        "checks": checks,
        "ok": all(c["ok"] for c in checks),
    }


def _core_breakdown(tree):
    """The CVE2 core's own sub-blocks, its immediate children inside `cve2_core`, aggregated by module."""
    core = next(node for node in tree.child("u_core").children.values() if node.base == "cve2_core")
    rows = {}
    for child in core.children.values():
        row = rows.setdefault(child.base, {"module": child.base, "instances": 0, "total_um2": 0.0})
        row["instances"] += 1
        row["total_um2"] += child.total_um2
    return {
        "own_um2": core.own_um2,
        "total_um2": core.total_um2,
        "blocks": sorted(rows.values(), key=lambda r: -r["total_um2"]),
    }


def compare(recorded, fresh):
    """Differences between a recorded document and a fresh measurement."""
    differences = []

    def differ(what, old, new):
        if old != new:
            differences.append(f"{what}: recorded {old!r}, now {new!r}")

    differ(
        "macro outline",
        (recorded["macro"]["width_um"], recorded["macro"]["height_um"]),
        (fresh["macro"]["width_um"], fresh["macro"]["height_um"]),
    )
    differ("input hashes", [i["sha256"] for i in recorded["inputs"]], [i["sha256"] for i in fresh["inputs"]])
    differ("routing layers", recorded["tech"]["routing"], fresh["tech"]["routing"])
    differ("logic area", recorded["logic"]["total_um2"], fresh["logic"]["total_um2"])
    differ(
        "block areas",
        [(b["path"], b["total_um2"]) for b in recorded["logic"]["blocks"]],
        [(b["path"], b["total_um2"]) for b in fresh["logic"]["blocks"]],
    )
    differ(
        "boot ROM images",
        {k: v["soc_um2"] for k, v in recorded["logic"]["images"].items()},
        {k: v["soc_um2"] for k, v in fresh["logic"]["images"].items()},
    )
    differ("wrapper stand-in", recorded["logic"]["wrapper_standin_um2"], fresh["logic"]["wrapper_standin_um2"])
    # A record without headline estimates cannot reproduce the current estimates.
    differ("headline estimates", recorded["study"].get("estimates"), fresh["study"]["estimates"])
    differ("eight-bank core", recorded["study"]["nominal"]["eight"]["core"], fresh["study"]["nominal"]["eight"]["core"])
    differ(
        "largest bank count", recorded["study"]["nominal"]["largest_banks"], fresh["study"]["nominal"]["largest_banks"]
    )
    differ("core by banks", recorded["study"]["nominal"]["core_by_banks"], fresh["study"]["nominal"]["core_by_banks"])
    differ(
        "sensitivity",
        [
            (r["parameter"], r["value"], r["eight_core_mm2"], r["largest_banks"])
            for r in recorded["study"]["sensitivity"]
        ],
        [(r["parameter"], r["value"], r["eight_core_mm2"], r["largest_banks"]) for r in fresh["study"]["sensitivity"]],
    )
    differ(
        "checks", [(c["name"], c["ok"]) for c in recorded["checks"]], [(c["name"], c["ok"]) for c in fresh["checks"]]
    )
    return differences
