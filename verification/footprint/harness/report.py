"""Render a measurement document as the Markdown report kept with a record."""

import re

from . import memmap

KEYS = (memmap.ISRAM.key, memmap.DSRAM.key)


def _n(value):
    return f"{value:,}"


def _ms(cycles):
    return f"{cycles * 1000 / memmap.CLOCK_HZ:.1f}"


def _outcome(region):
    if region["fits"]:
        return "fits"
    return f"**OVERFLOW by {_n(-region['headroom'])}**"


def _percent(part, whole):
    return f"{100 * part / whole:.1f} %"


def _section_table(rows, extra=()):
    lines = ["| Section | Role | Address | Bytes | Alignment | Padding before |", "|---|---|---|---:|---:|---:|"]
    for row in rows:
        lines.append(
            f"| `{row['section']}` | {row['role']} | `{row['address']}` | {_n(row['size'])} "
            f"| {row['align']} | {row['padding_before']} |"
        )
    lines.extend(extra)
    return lines


def _summary_table(result):
    lines = ["| Memory | Required (bytes) | Available | Headroom | Used | Result |", "|---|---:|---:|---:|---:|---|"]
    for key in KEYS:
        region = result["regions"][key]
        headroom = _n(region["headroom"]) if region["fits"] else f"−{_n(-region['headroom'])}"
        lines.append(
            f"| {region['name']} (`{region['base']}`) | {_n(region['required'])} | "
            f"{_n(region['available'])} | {headroom} | "
            f"{_percent(region['required'], region['available'])} | {_outcome(region)} |"
        )
    return lines


FIRMWARE = "verification/footprint/firmware"
STIMULUS = "verification/footprint/stimulus"


def _source(doc, path):
    """A measured source file by repository path, linked at the recorded commit when that identifies it."""
    url, commit = doc.get("source_url"), doc.get("source_commit")
    if doc.get("source_tree_dirty") is False and url and commit:
        return f"[`{path}`]({url}/blob/{commit}/{path})"
    return f"`{path}`"


def _sources(doc):
    """Where the measured firmware is, said as firmly as the document knows.

    Only a clean tree lets the commit identify the sources. With uncommitted
    changes the per-file hashes do; a document that does not say gets no claim.
    """
    firmware, commit = f"`{FIRMWARE}/`", doc["source_commit"]
    if doc.get("source_tree_dirty") is False:
        if doc.get("source_url"):
            firmware = f"[{firmware}]({doc['source_url']}/tree/{commit}/{FIRMWARE}/)"
        return f"The sources measured are {firmware} at commit `{commit[:12]}`, which holds them as measured."
    if doc.get("source_tree_dirty"):
        return (
            f"The sources measured are {firmware} as the working tree held them: commit `{commit[:12]}` with "
            f"uncommitted changes under `verification/footprint`, so that commit does not identify them. "
            f"The per-file hashes in [`footprint.json`](footprint.json) do."
        )
    return f"The sources measured are {firmware}, workload revision `{doc['workload']['digest'][:12]}`."


def _measured_at(doc):
    commit = doc["source_commit"]
    if doc.get("source_tree_dirty"):
        return (
            f"Measured at commit `{commit}` with uncommitted changes under `verification/footprint`, so the "
            f"commit alone does not identify what was measured."
        )
    return f"Measured at commit `{commit}`."


def _static_touched(sim, dsram):
    """The most static bytes any one run read or wrote, out of the static extent the accounting measured."""
    touched, static = sim["static_bytes_touched"], dsram["static"]
    share = f" ({_percent(touched, static)})" if static else ""
    return f"{_n(touched)} of the {_n(static)} bytes of static data{share}"


def _stack_top(dsram):
    """The address the stack grows down from: the recorded data SRAM base plus its available bytes."""
    return f"{int(dsram['base'], 16) + dsram['available']:#010x}"


def render(doc):
    base = doc["results"]["baseline"]
    isram, dsram = base["regions"]["isram"], base["regions"]["dsram"]
    rom = base["boot_rom"]
    verdict = base["verdict"]
    stack = base["stack"]
    sim = base["simulation"]
    spec = doc["memory_map"]["source"]
    workload = doc["workload"]
    tool = doc["toolchain"]
    out = []
    add = out.append

    add("# Firmware footprint on the proposed SRAM split")
    add("")
    add(
        f"Record `{doc['record']}`. Workload `{workload['name']}`, revision `{workload['digest'][:12]}`. "
        f"Memory map from PR #{spec['pull_request']} at `{spec['head'][:7]}`, which is "
        f"`Status: {spec['status']}` and not ratified."
    )
    add("")
    add("## Result")
    add("")
    out.extend(_summary_table(base))
    add("")
    add(
        f"Each memory is judged on its own. The two requirements add up to "
        f"{_n(verdict['combined_required'])} of {_n(verdict['combined_available'])} bytes; that sum is given "
        f"for reference and decides nothing. [Limit checks](#limit-checks) shows two builds of this workload "
        f"whose sum fits while one memory overflows."
    )
    add("")
    add(
        f"The boot ROM is accounted separately: the harness's reset stub is {rom['used']} bytes of "
        f"{_n(rom['available'])}, and the workload places nothing else there."
    )
    add("")
    add(
        "This result holds for the workload, build and input named below. It is evidence for the capacity "
        "decision in #10. That decision, and ratification, stay with the operator."
    )
    add("")

    add("## Workload")
    add("")
    add(
        f"`{workload['name']}` is a line-oriented UART command monitor: its UART traffic is interrupt-driven "
        "and ring-buffered, and a periodic machine-timer interrupt fills a sample log and toggles a GPIO "
        "heartbeat. Its buffer sizes, log depth and command set are in the sources named next; this report "
        "does not restate them."
    )
    add("")
    add(_sources(doc))
    add("")
    add(
        "It is new local firmware written for this measurement. It is separate from the origin's boot and "
        "SoC test images, which are padded boot-ROM images and never run from the instruction SRAM, and it "
        "is not part of the reused suite."
    )
    add("")

    add("## Build")
    add("")
    add(f"- Compiler: `{tool['gcc']}`; linker: `{tool['ld']}`.")
    add(f"- Compile flags: `{' '.join(base['config']['cflags'])}`.")
    add(
        f"- Link flags: `{' '.join(base['config']['ldflags'])}`, with "
        f"{_source(doc, f'{FIRMWARE}/link.ld')}. No C library and no libgcc are linked."
    )
    add(
        f"- ELF sha256 `{base['elf_sha256']}`; the linker map is [`baseline.map`](baseline.map). The map "
        f"comes from the measurement link, which keeps the real region origins and makes each region 1 MiB "
        f"long so that an over-size image still links and can be measured. A second, strict link uses the "
        f"real region lengths; its outcome is in [Limit checks](#limit-checks)."
    )
    add("")

    add("## Input and completion condition")
    add("")
    add(
        f"- Input: {_source(doc, f'{STIMULUS}/session.txt')}, sha256 "
        f"`{workload['session_sha256'][:16]}…`: {workload['session_lines']} command lines in "
        f"{workload['session_bursts']} bursts, {workload['session_bytes']} bytes, sent at the UART's reset "
        f"rate (115,200 baud at 50 MHz). Lines of a burst arrive back to back; the next burst waits for the "
        f"prompts of the previous one."
    )
    add(
        f"- The session is run {len(sim['phases'])} times. Each run adds {doc['harness']['phase_step']} "
        f"more cycles to the host's think time, which moves every command against the 1 kHz tick and "
        f"changes where interrupts land."
    )
    add(
        "- Completion: the program counter reaches `_halt` after `quit`, with the UART idle, the "
        f"transcript equal to {_source(doc, f'{STIMULUS}/session.expect')}, no byte "
        "dropped, and the tick count the workload prints agreeing with the timer interrupts delivered."
    )
    add(
        f"- One run is {_n(sim['instructions'][0])} to {_n(sim['instructions'][1])} instructions over "
        f"{_n(sim['cycles'][0])} to {_n(sim['cycles'][1])} clock cycles, "
        f"{_ms(sim['cycles'][0])} to {_ms(sim['cycles'][1])} ms of device time at 50 MHz. "
        f"{sim['passed']} of {len(sim['phases'])} runs passed."
    )
    add("")

    add("## Instruction SRAM")
    add("")
    out.extend(
        _section_table(
            isram["sections"],
            [
                f"| **Required** | | | **{_n(isram['required'])}** | | {isram['padding']} |",
                f"| Available | | | {_n(isram['available'])} | | |",
            ],
        )
    )
    add("")
    add(
        "- `.vectors` is the 32-slot trap table. The pinned CVE2 forces `mtvec` to a 256-byte-aligned, "
        "vectored base, so the table sits at the base of the instruction SRAM and counts against it."
    )
    add("- `.rodata` stays in the instruction SRAM; the data port can read it.")
    add(
        "- `.data` (load image) is the initial value of the workload's initialized data. Startup code "
        "copies it to the data SRAM."
    )
    add("- Sizes are taken from the ELF section and program headers. No padded memory image is involved.")
    add("")

    add("## Data SRAM")
    add("")
    out.extend(
        _section_table(
            dsram["sections"],
            [
                f"| Static data | | | {_n(dsram['static'])} | | {dsram['padding']} |",
                f"| Stack, worst case | bound | grows down from `{_stack_top(dsram)}` "
                f"| {_n(dsram['stack_bound'])} | | |",
                "| Heap | none | | 0 | | |",
                f"| **Required** | | | **{_n(dsram['required'])}** | | |",
                f"| Available | | | {_n(dsram['available'])} | | |",
            ],
        )
    )
    add("")
    add("### Stack")
    add("")
    thread, irq = stack["bound"]["thread"], stack["bound"]["interrupt"]
    add(
        f"- Bound: {_n(stack['bound']['bytes'])} bytes = {thread['bytes']} for the deepest call chain "
        f"(`{' → '.join(thread['path'])}`) + {irq['bytes']} for the deepest interrupt handler "
        f"(`{' → '.join(irq['path'])}`)."
    )
    handlers = ", ".join(f"`{name}` {depth}" for name, depth in stack["bound"]["handlers"].items())
    add(
        f"- Handler depths: {handlers}. Handlers do not nest: `mstatus.MIE` is cleared on entry and no "
        f"handler sets it, which is checked in the linked code and observed in every run "
        f"(deepest nesting seen: {sim['max_irq_depth']})."
    )
    add(
        "- Method: frame sizes and the call graph are the ones GCC records with `-fcallgraph-info=su` "
        "([`baseline.su`](baseline.su)); each frame is cross-checked against the stack-pointer adjustment "
        "in the linked code. The analysis refuses recursion, calls through pointers and frames of dynamic "
        "size; the workload has none."
    )
    peaks = sorted({peak for peak in stack["observed_by_phase"] if peak is not None})
    add(
        f"- Observed: the lowest stack pointer the simulator saw, over all {len(sim['phases'])} runs, "
        f"is {_n(stack['observed'])} bytes below the top (per-run peaks: "
        f"{', '.join(str(p) for p in peaks)}). The requirement above uses the bound."
    )
    add("")
    add("### Heap")
    add("")
    add(
        "None. The workload links no allocator, and no byte between the end of static data and the lowest "
        "stack pointer was read or written in any run."
    )
    add("")
    add("### Fixed-address buffers")
    add("")
    add(
        f"The workload uses none: every data SRAM access in every run fell inside a linker-managed section "
        f"or the stack ({base['fixed_address']['stray_bytes_touched']} bytes elsewhere). The most any one of "
        f"the {len(sim['phases'])} runs read or wrote is {_static_touched(sim, dsram)}."
    )
    add("")
    add(
        "One fixed-address block exists outside this workload. The origin's pinned boot image "
        "(`firmware/boot/boot.S` at `2AMLogic/sky130-riscv-soc` `e0a4e18`) writes a result block at "
        "`0x2000_0000`–`0x2000_001F` by raw address, including a boot counter meant to survive reset. "
        "This workload's static data starts at `0x2000_0000` and would overwrite it. A product that keeps "
        "that block alongside an application has 32 fewer bytes of data SRAM for the application."
    )
    add("")

    add("## Boot ROM")
    add("")
    out.extend(_section_table(rom["sections"]))
    add("")
    add(
        f"{rom['used']} bytes of {_n(rom['available'])}. The proposed spec has no loader yet (its open "
        f"item 8), so the harness preloads the instruction SRAM the way a loader would and "
        f"{_source(doc, f'{FIRMWARE}/rom_stub.S')} only jumps to the entry at "
        f"`0x1000_0080`. A real loader will be larger; it lives in the ROM and takes nothing from either "
        f"SRAM. The origin pads every ROM image to 1,024 words, 4,096 bytes, whatever it holds "
        f"(`firmware/build-image.sh` at `2AMLogic/sky130-riscv-soc` `e0a4e18`), so the length of an image "
        f"says nothing about how much of a memory is needed."
    )
    add("")

    add("## Limit checks")
    add("")
    add(
        "Two more builds of the same sources show that an overflow of one memory is reported when the "
        "total still fits in the two memories combined. They are checks of the method. The baseline above "
        "is the measurement."
    )
    add("")
    add("| Build | Instruction SRAM | Data SRAM | Sum | Result | Strict link | Simulator |")
    add("|---|---:|---:|---:|---|---|---|")
    for name, result in doc["results"].items():
        regions = result["regions"]
        cells = []
        for key in KEYS:
            region = regions[key]
            cells.append(
                f"{_n(region['required'])}"
                if region["fits"]
                else f"{_n(region['required'])} (**+{_n(-region['headroom'])}**)"
            )
        over = result["verdict"]["overflowing"]
        outcome = "fits" if not over else "**overflow**: " + ", ".join(regions[k]["name"] for k in over)
        strict = (
            "links"
            if result["strict_link"]["ok"]
            else "; ".join(
                f"`{region.upper()}` overflowed by {count}" for region, count in _linker_overflow(result).items()
            )
        )
        first = result["simulation"]["first"]
        simulated = (
            f"{result['simulation']['passed']} of {len(result['simulation']['phases'])} runs pass"
            if first["status"] == "completed"
            else f"refused: {first['fault']['message']}"
        )
        add(
            f"| `{name}`: {result['config']['purpose']} (`{result['config']['optimize']}"
            f"{''.join(' -D' + d for d in result['config']['defines'])}`) | {cells[0]} | {cells[1]} | "
            f"{_n(result['verdict']['combined_required'])} | {outcome} | {strict} | {simulated} |"
        )
    add("")
    add(
        "The data SRAM figure includes the stack bound, which the linker does not know about; the linker's "
        "figure for that memory is therefore smaller by the stack. Maps: "
        + ", ".join(f"[`{name}.map`]({name}.map)" for name in doc["results"])
        + "."
    )
    add("")

    add("## Consistency checks")
    add("")
    for name, result in doc["results"].items():
        passed = sum(1 for check in result["checks"] if check["ok"])
        add(f"`{name}`: {passed} of {len(result['checks'])} passed.")
        add("")
        for check in result["checks"]:
            add(f"- {'pass' if check['ok'] else '**FAIL**'}: {check['name']}")
        add("")

    add("## What this does not cover")
    add("")
    add(
        "- **A C library.** The workload is freestanding. The compiler on the measuring host ships libc "
        f"and libgcc for its default target only (`-print-multi-lib`: `{tool['multilib']}`), so a build "
        "that links `printf`, `malloc` or 64-bit division helpers was not measured."
    )
    add(
        "- **Other firmware classes.** No SPI or flash loader, no GPIO interrupts, no protocol stack, no "
        "RTOS. The workload drives GPIO bits 7 to 0; the simulator models the proposed 16-bit port."
    )
    add(
        "- **The loader.** The accounting assumes a loader fills only the instruction SRAM, so initialized "
        "data needs its load image there."
    )
    add(
        "- **RTL.** No SoC RTL is pinned in this repository yet. The simulator is an instruction-level "
        "model with register-level peripherals written from the spec tables. It is not a cycle model of "
        "CVE2: it decides only where interrupts land, and the stack requirement uses the static bound."
    )
    add("- **Other compilers, versions and flags.** Sizes are those of the build above.")
    add("")

    add("## Reproduce")
    add("")
    add("From a clean checkout, with a RISC-V GCC on `PATH` (`RISCV_PREFIX` selects it):")
    add("")
    add("```")
    add("make -C verification/footprint test      # unit and integration tests")
    add("make -C verification/footprint measure   # build, account, bound, simulate; report in build/")
    add("make -C verification/footprint verify    # rebuild and compare with the latest record")
    add("```")
    add("")
    add(
        f"{_measured_at(doc)} Source hashes, tool versions and the exact commands "
        f"are in [`provenance.json`](provenance.json); every number above is in "
        f"[`footprint.json`](footprint.json)."
    )
    add("")
    return "\n".join(out)


def _linker_overflow(result):
    """Overflow per region as the linker reported it, from the kept message."""
    found = re.findall(r"region `(\w+)' overflowed by (\d+) bytes", result["strict_link"]["message"])
    return {region.lower(): int(count) for region, count in found}


def summary(doc):
    """A few lines for the terminal."""
    lines = []
    for name, result in doc["results"].items():
        parts = []
        for key in KEYS:
            region = result["regions"][key]
            state = f"headroom {region['headroom']}" if region["fits"] else f"OVERFLOW by {-region['headroom']}"
            parts.append(f"{region['name']} {region['required']}/{region['available']} ({state})")
        checks = "checks pass" if result["ok"] else "CHECKS FAILED"
        lines.append(f"{name:9s} {'; '.join(parts)}; {checks}")
        for check in result["checks"]:
            if not check["ok"]:
                lines.append(f"  FAIL: {check['name']}: {check['detail']}")
    return "\n".join(lines)
