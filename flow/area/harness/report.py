"""Render a measurement document as the Markdown report kept with a record."""

from . import structural
from .floorplan import UM2_PER_MM2


def mm2(um2):
    return f"{um2 / UM2_PER_MM2:.3f}"


def num(value, digits=2):
    return f"{value:,.{digits}f}"


def _table(header, rows, align=""):
    rule = align if isinstance(align, str) and align else "|".join(align or ["---"] * len(header))
    lines = ["| " + " | ".join(header) + " |", "|" + rule + "|"]
    lines.extend("| " + " | ".join(str(c) for c in row) + " |" for row in rows)
    return lines


def _footprint(fp):
    core = fp["core"]
    return f"{core['width_um']:.2f} × {core['height_um']:.2f} µm, {mm2(core['area_mm2'] * UM2_PER_MM2)} mm²"


def _block_table(blocks, top_paths):
    """A block's row carries its rolled-up area and every cell below it; a glue row carries its own cells only."""
    rows = []
    for label, path, note, own in top_paths:
        node = next((b for b in blocks if b["path"] == path), None)
        if node is None:
            continue
        area = node["own_um2"] if own else node["total_um2"]
        cells = node["cells"] if own else node["total_cells"]
        rows.append((label, f"`{path}`", num(area), f"{cells:,}", note))
    for node in blocks:
        if node["black_boxes"]:
            rows.append(
                ("SRAM wrapper, black box", f"`{node['path']}`", "0", "0", "the banks are floorplan, not logic")
            )
    return rows


def render(doc):
    study = doc["study"]
    spec = doc["spec_source"]
    nominal = study["nominal"]
    eight, largest = nominal["eight"], nominal["largest"]
    estimates = study["estimates"]
    bound = study["bound_mm2"]
    core_area = estimates["eight_banks_core_mm2"]
    capacity = estimates["largest_capacity_kib"]
    parameters = study["parameters"]
    logic = doc["logic"]
    macro = doc["macro"]
    out = []
    add = out.append

    add("# Area budget for the SRAM capacity and core area ruling")
    add("")
    add(
        f"Record `{doc['record']}`. **Both figures below are estimates.** They come from the inputs named in this "
        "record, at the revisions named with them: a synthesis of the origin RTL and a floorplan model. Nothing "
        "here is placed, routed or measured, and none of it is a result against row 6 of the target table."
    )
    add("")
    add(
        f"The pins were read from PR #{spec['pull_request']} at `{spec['head'][:7]}`, which is "
        f"`Status: {spec['status']}` and not ratified. "
        "The ruling on the capacity against the area, and any change to a target row, stay with the operator."
    )
    add("")

    history = doc.get("history")
    if history:
        add("## Record history")
        add("")
        replacement = history.get("superseded_by")
        if replacement:
            add(f"**Superseded by [{replacement}](../{replacement}/README.md).**")
            add("")
        if correction := history.get("correction"):
            record = correction["record"]
            add(f"{correction['reason']} See [{record}](../{record}/README.md).")
            add("")
        supersedes = history.get("supersedes", [])
        for entry in supersedes:
            prior = entry["record"]
            add(f"- Supersedes [{prior}](../{prior}/README.md). {entry['reason']}")
        if supersedes:
            add("")

    add("## The two estimates")
    add("")
    add("Low and high show one-at-a-time sensitivity. All other parameters stay at their nominal values.")
    add("")
    out.extend(
        _table(
            ("Figure", "Low", "Nominal", "High", "Unit"),
            (
                (
                    "Minimum core area at eight banks",
                    mm2(core_area["low"] * UM2_PER_MM2),
                    mm2(core_area["nominal"] * UM2_PER_MM2),
                    mm2(core_area["high"] * UM2_PER_MM2),
                    "mm²",
                ),
                (
                    f"Largest capacity under {bound:.2f} mm²",
                    capacity["low"],
                    capacity["nominal"],
                    capacity["high"],
                    "KiB, in banks of 1 KiB",
                ),
            ),
            "---|---:|---:|---:|---",
        )
    )
    add("")
    add(
        f"- **Eight banks need at least {mm2(core_area['nominal'] * UM2_PER_MM2)} mm² of core** (estimate), "
        f"{core_area['nominal'] / bound:.2f} times the {bound:.2f} mm² row, and "
        f"{core_area['nominal'] / study['outline_eight_mm2']:.2f} times the {study['outline_eight_mm2']:.4f} mm² "
        "of the eight macro outlines alone. "
        f"Varying one parameter at a time, the figure runs from {mm2(core_area['low'] * UM2_PER_MM2)} to "
        f"{mm2(core_area['high'] * UM2_PER_MM2)} mm²."
    )
    no_banks = nominal["core_by_banks"].get("0")
    if no_banks is not None:
        add(
            f"- With no SRAM at all the core is {mm2(no_banks * UM2_PER_MM2)} mm²: at the nominal utilisation the "
            f"logic alone takes {100 * no_banks / bound:.0f} % of the {bound:.2f} mm² row."
        )
    next_banks = capacity["nominal"] + 1
    next_area = nominal["core_by_banks"].get(str(next_banks))
    add(
        f"- **Under {bound:.2f} mm² the largest capacity is {capacity['nominal']} KiB, "
        f"{capacity['nominal']} banks** (estimate). "
        + (
            f"{next_banks} bank{'s' if next_banks > 1 else ''} need{'s' if next_banks == 1 else ''} "
            f"{mm2(next_area * UM2_PER_MM2)} mm², {100 * (next_area / bound - 1):.1f} % over the bound. "
            if next_area is not None
            else ""
        )
        + f"Varying one parameter at a time, the answer runs from {capacity['low']} to {capacity['high']} banks."
    )
    add("")

    inputs = doc.get("inputs") or []
    if inputs:
        add("## Inputs")
        add("")
        add(
            "Every file was checked against its pinned sha256 before it was used. The core files are the "
            "`openhwgroup/cve2` import of the origin's `reuse.lock.json`, at the core pin."
        )
        add("")
        rows = []
        for i in inputs:
            rows.append(
                (
                    f"`{i['repo']}`",
                    f"`{i['commit'][:12]}`",
                    i["role"],
                    f"`{i['path']}`",
                    f"`{i['sha256'][:16]}`",
                    i["via"],
                )
            )
        out.extend(_table(("Repository", "Commit", "Role", "Path", "sha256", "Arrived by"), rows))
        add("")

    add("## Logic area")
    add("")
    runs = (doc.get("synthesis") or {}).get("runs") or {}
    soc = (runs.get("soc_banner") or {}).get("response") or {}
    add(
        f"- **Total: {num(logic['total_um2'])} µm² of `sg13g2_stdcell` in "
        f"{soc['instance_count'] - soc['macro_instance_count']:,} standard cells** "
        f"({soc['instance_count']:,} instances including {soc['macro_instance_count']} black boxes). "
        "Of the cell area, "
        f"{num(logic.get('sequential_um2', 0.0))} µm² are flip-flops and latches. Mapped with `klt synthesize` "
        f"(Yosys {soc.get('engine_version', '?')}) at corner `typ_1p20V_25C`, Liberty sha256 "
        f"`{(soc.get('deck_sha256') or '?')[:16]}`."
        if soc
        else f"- **Total: {num(logic['total_um2'])} µm² of `sg13g2_stdcell`.**"
    )
    add(
        "- The fabric is built with `ISRAM_1RW = 1` and `ISRAM_AW = DSRAM_AW = 10`: one single-port "
        "instruction SRAM and one data SRAM, "
        f"{logic.get('banks_per_wrapper', 4):g} banks each. Both `soc_sram_i` wrappers are black boxes: two "
        "instances, no logic counted."
    )
    add("")
    add("### Cell area per block")
    add("")
    blocks = logic.get("blocks") or []
    core_breakdown = logic.get("core_breakdown") or {}
    rows = _block_table(
        blocks,
        (
            ("CVE2 core (`cve2_top`)", "u_core", "with everything below it", False),
            ("Boot ROM", "u_fabric.u_rom", "with the `banner.hex` image", False),
            ("OBI crossbar", "u_fabric.u_xbar", "", False),
            ("UART", "u_fabric.u_uart", "", False),
            ("GPIO, 8 bit", "u_fabric.u_gpio", "the 16 bit port is not at the pin", False),
            ("Timer", "u_fabric.u_timer", "", False),
            ("Reset synchroniser", "u_rst_sync", "", False),
            ("Fabric glue", "u_fabric", "its own cells, not the blocks above", True),
            ("Top glue", "soc_top", "its own cells", True),
        ),
    )
    if rows:
        out.extend(
            _table(("Block", "Instance path", "Cell area (µm²)", "Cells", "Note"), rows, "---|---|---:|---:|---")
        )
        add("")
        add(
            "The rows add up to the total above: each block with everything below it, each glue row with "
            "its own cells only."
        )
    add("")
    if core_breakdown:
        add("Inside the CVE2 core (`cve2_core`):")
        add("")
        out.extend(
            _table(
                ("Sub-block", "Instances", "Cell area (µm²)"),
                [(f"`{b['module']}`", b["instances"], num(b["total_um2"])) for b in core_breakdown["blocks"]]
                + [("core glue", "", num(core_breakdown["own_um2"]))],
                "---|---:|---:",
            )
        )
        add("")
    images = logic.get("images") or {}
    if images:
        add("### The boot ROM depends on its image")
        add("")
        add(
            "A synthesized ROM is logic, and its cell area follows its content. The SoC was mapped once per "
            "image of the 1024-word ROM:"
        )
        add("")
        out.extend(
            _table(
                ("Image", "Source", "Words set", "Boot ROM (µm²)", "SoC total (µm²)"),
                [
                    (name, i["source"], i["words"], num(i["boot_rom_um2"]), num(i["soc_um2"]))
                    for name, i in images.items()
                ],
                "---|---|---:|---:|---:",
            )
        )
        add("")
    out.extend(_open_inputs(runs))
    if logic.get("wrapper_standin_um2"):
        add(
            f"- **SRAM wrapper, stand-in: {num(logic['wrapper_standin_um2'])} µm² per four-bank wrapper.** "
            "The origin's own wrapper in its "
            "macro build, mapped the same way: four bank selects, the output mux and the registered bank "
            "select. This port's wrapper is "
            "not written yet and will differ (byte mask, polarity); its glue is left out of the total above."
        )
        with_wrapper = study.get("with_wrapper_standin")
        if with_wrapper:
            add(
                f"- With two such wrappers added ({num(with_wrapper['logic_um2'])} µm² of logic), the "
                "eight-bank core is "
                f"{mm2(with_wrapper['eight']['core']['area_mm2'] * UM2_PER_MM2)} mm²."
            )
        add("")
    add("### What the logic figure leaves out")
    add("")
    add("- The SG13G2 SRAM wrapper (the stand-in above is an indication, not the seam).")
    add("- 16-bit GPIO and the SPI master: neither exists at the origin pin.")
    add("- A boot loader: the pinned boot image is a self-test and nothing loads the instruction SRAM yet.")
    add("- Clock tree, buffers, taps, end caps, fill and hold-fixing cells that place-and-route adds.")
    add("- The SRAM macros themselves, which are floorplan, not logic.")
    add("")
    add("So the logic figure is a lower bound.")
    add("")

    add("## Floorplan")
    add("")
    add(
        f"The macro at the pin is {macro['width_um']:.3f} × {macro['height_um']:.3f} µm, "
        f"{num(macro['area_um2'], 1)} µm², "
        "with "
        f"{len(macro.get('pins_by_edge', {}).get('W', []))} control and supply pins on its west edge and "
        f"{len(macro.get('pins_by_edge', {}).get('S', []))} data pins on its south edge, all on "
        f"{', '.join(macro.get('pin_layers') or ['Metal2'])}. Every bank is placed `R0`, so those edges face a "
        "channel. "
        f"`{'`, `'.join(macro.get('obstructions') or [])}` are obstructed over the macro; routing between banks "
        "goes through the channels."
    )
    add("")
    add(
        "A core is the smallest box that holds the bank array, its halos and channels and the logic at the "
        "stated utilisation inside a "
        "power ring of the stated width. The standard-cell region is everything inside the ring that the array "
        "does not take."
        + (
            " Capacity and utilisation use complete placement sites in the union of the free strips."
            if "placeable_sites" in eight
            else ""
        )
    )
    add("")
    add("### Core area by bank count, nominal parameters")
    add("")
    by_banks = nominal["core_by_banks"]
    rows = []
    for banks, area in by_banks.items():
        rows.append((banks, mm2(area * UM2_PER_MM2), "fits" if area <= bound else "over"))
    out.extend(_table(("Banks", "Core (mm²)", f"Against {bound:.2f} mm²"), rows, "---:|---:|---"))
    add("")

    def floorplan_block(title, fp, note):
        add(f"### {title}")
        add("")
        add(f"{note}")
        add("")
        if not fp["macros"]:
            add("No bank fits under the bound at these parameters.")
            add("")
            return
        areas = fp["areas_mm2"]
        add(
            f"- Core box: (0, 0) to ({fp['core']['width_um']:.2f}, {fp['core']['height_um']:.2f}) µm, "
            f"{_footprint(fp)}, "
            f"aspect {fp['core']['aspect']:.2f}:1. "
            f"Array of {fp['cols']} × {fp['rows']}, ring {fp['ring_um']:g} µm a side, halo {fp['halo_um']:g} µm, "
            f"channel {fp['channel_um']:g} µm, outlines {fp['gap_um']:g} µm apart."
        )
        utilisation = "" if "placeable_sites" in fp else f" at {fp['utilisation'] * 100:.1f} % utilisation"
        add(
            f"- Area: macros {mm2(areas['macros'] * UM2_PER_MM2)}, halos {mm2(areas['halos'] * UM2_PER_MM2)}, "
            f"channels {mm2(areas['channels'] * UM2_PER_MM2)}, standard-cell region "
            f"{mm2(areas['std_region'] * UM2_PER_MM2)}{utilisation}, ring {mm2(areas['ring'] * UM2_PER_MM2)}; sum "
            f"{mm2(areas['core'] * UM2_PER_MM2)} mm²."
        )
        if "placeable_sites" in fp:
            site_w, row_h = fp["site_um"]
            add(
                f"- The standard-cell region contains {fp['placeable_sites']:,} complete {site_w:g} × {row_h:g} µm "
                f"placement sites. The mapped logic uses {fp['utilisation'] * 100:.1f} % of their area."
            )
        inner = fp["inner"]
        box = fp.get("array_box")
        if box:
            add(
                f"- Standard-cell region: everything inside the ring (x {inner[0]:.2f}–{inner[2]:.2f} µm, "
                f"y {inner[1]:.2f}–{inner[3]:.2f} µm) except the array's box, x {box[0]:.2f}–{box[2]:.2f} µm, "
                f"y {box[1]:.2f}–{box[3]:.2f} µm"
                + (
                    f", less the unused slot x {fp['unused_slot'][0]:.2f}–{fp['unused_slot'][2]:.2f} µm, "
                    f"y {fp['unused_slot'][1]:.2f}–{fp['unused_slot'][3]:.2f} µm, which is placeable."
                    if fp.get("unused_slot")
                    else "."
                )
            )
        add("")
        add("| Bank | Memory | Origin x (µm) | Origin y (µm) | Orientation |")
        add("|---|---|---:|---:|---|")
        for m in fp["macros"]:
            add(
                f"| `{m['name']}` | {'instruction SRAM' if m['side'] == 'isram' else 'data SRAM'} | {m['x']:.3f} "
                f"| {m['y']:.3f} | {m['orientation']} |"
            )
        add("")
        add(
            f"Every macro and halo lies inside the core, no two overlap, and the standard-cell region holds the logic: "
            f"{sum(c['ok'] for c in fp['checks'])} of {len(fp['checks'])} checks pass."
        )
        add("")

    floorplan_block(
        "Eight banks",
        eight,
        f"The smallest core for eight banks at the nominal parameters: "
        f"**{mm2(eight['core']['area_mm2'] * UM2_PER_MM2)} mm²** (estimate).",
    )
    floorplan_block(
        f"{largest['banks']} banks under {bound:.2f} mm²",
        largest,
        f"The largest bank count whose core stays under {bound:.2f} mm² at the nominal parameters: "
        f"**{largest['banks']} KiB in {largest['banks']} banks, {mm2(largest['core']['area_mm2'] * UM2_PER_MM2)} mm²** "
        "(estimate).",
    )

    add("## Assumed parameters")
    add("")
    out.extend(
        _table(
            ("Parameter", "Low", "Nominal", "High", "Unit", "Source"),
            [
                (p["label"], _value(p, "low"), _value(p, "nominal"), _value(p, "high"), p["unit"], p["source"])
                for p in parameters
            ],
            "---|---:|---:|---:|---|---",
        )
    )
    add("")
    add(
        "The core is also held to a 2:1 aspect limit, a floorplan choice with no source: a core more elongated "
        "than that is not useful beside the IO ring. Where every arrangement of a bank count is more elongated "
        "than that, the core is widened to the limit and the surplus is wasted standard-cell area."
    )
    add("")

    add("## Sensitivity")
    add("")
    add("Each parameter moved alone across its range; everything else nominal.")
    add("")
    out.extend(
        _table(
            ("Parameter", "Value", "Eight-bank core (mm²)", f"Banks under {bound:.2f} mm²"),
            [
                (
                    f"{r['label']} ({r['level']})",
                    _row_value(r),
                    mm2(r["eight_core_mm2"] * UM2_PER_MM2),
                    r["largest_banks"],
                )
                for r in study["sensitivity"]
            ],
            "---|---:|---:|---:",
        )
    )
    add("")

    add("## Checks")
    add("")
    checks = doc.get("checks") or []
    add(f"{sum(c['ok'] for c in checks)} of {len(checks)} passed.")
    add("")
    for c in checks:
        add(f"- {'pass' if c['ok'] else '**FAIL**'}: {c['name']}" + (f" ({c['detail']})" if c.get("detail") else ""))

    add("## What this does not cover")
    add("")
    add("- **Timing.** No Fmax, no hold, no clock tree.")
    add(
        "- **A routed result.** Congestion, pin access and the clock tree can each move the core; the channels "
        "are sized by assumption, not by a router."
    )
    add(
        "- **The power hookup.** The straps cost no area in this model because they run on `TopMetal1` and "
        "`TopMetal2`, which the macro's LEF leaves free; the macro's own supply terminals are not delivered at "
        "the pin."
    )
    add("- **Anything the logic figure leaves out**, listed above.")
    add("")

    add("## Reproduce")
    add("")
    add("From a clean checkout, with `klt`, `yosys`, `sv2v` and an IHP-Open-PDK `v0.3.0` install (`PDK_ROOT`):")
    add("")
    add("```")
    add("make -C flow/area record    # fetch the pinned inputs, check their hashes, measure, append a record")
    add("make -C flow/area verify    # fetch, measure again, compare with the latest record")
    add("make -C flow/area check     # re-run the floorplan checks on the latest record; needs no tools")
    add("make -C flow/area test      # the unit tests; needs no tools")
    add("```")
    add("")
    add(
        f"Measured at commit `{doc.get('source_commit', '?')}`. Every number above is in "
        "[`area.json`](area.json); the synthesis requests, responses and scripts are in "
        "[`provenance.json`](provenance.json)."
    )
    return "\n".join(out) + "\n"


def _open_inputs(runs):
    """The findings of the mapped netlist the study accepts by name, with why each is benign and what it was checked
    against, from the verdicts the three images carry."""
    verdicts = {name: run["structural_verdict"] for name, run in runs.items() if run.get("structural_verdict")}
    if not verdicts:
        return []
    findings = {}
    for image, verdict in verdicts.items():
        for passed in verdict["accepted"]:
            key = (
                passed["kind"],
                passed["base"],
                passed.get("port") or passed.get("net"),
                tuple(passed.get("bits") or ()),
            )
            findings.setdefault(key, {"images": [], "row": passed})["images"].append(image.removeprefix("soc_"))
    if not findings:
        return []
    out = [
        "### Open inputs of the mapped netlist",
        "",
        "`klt synthesize` reports every instance input pin nothing connects and every net a cell or an `assign` reads "
        "and nothing drives, and sets `has_critical` for each. The study fails on any finding it has not accepted by "
        "name, and accepts one only while the netlist still shows why it is benign. The accepted findings, each of "
        "which costs no area:",
        "",
    ]
    rows = []
    for (kind, module, name, bits), entry in sorted(findings.items()):
        span = structural.bits_text(bits)
        if kind == "open_input_pin":
            where = f"`{module}`, `{entry['row']['cell']}.{name}`"
        else:
            where = f"`{module}.{name}{span}`"
        images = entry["images"]
        shown = "every image" if len(images) == len(verdicts) else ", ".join(images)
        rows.append((kind, where, entry["row"]["reason"], entry["row"]["evidence"], shown))
    out.extend(
        _table(
            ("Finding", "Where", "Why it is benign", "Checked against", "Images"),
            rows,
            "---|---|---|---|---",
        )
    )
    out += [
        "",
        "The seven undriven nets are dead logic the synthesizer left in place. The open pin is not: the netlist is an "
        "area figure here, and nothing simulates or places it. The mapping #5 does must tie `RESET_B` inactive or "
        "use a clock-gating cell.",
        "",
    ]
    return out


def _value(p, level):
    if p["unit"] == "%":
        return f"{p[level] * 100:.0f}"
    return num(p[level], 2 if p["unit"] == "µm²" else 0)


def _row_value(r):
    if r["unit"] == "%":
        return f"{r['value'] * 100:.0f}"
    return num(r["value"], 2 if r["unit"] == "µm²" else 0)
