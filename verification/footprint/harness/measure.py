"""Build a configuration of the workload and measure it against both SRAMs."""

import os
import subprocess

from . import account, build, memmap, session, stackbound
from .elf32 import Elf
from .memmap import DSRAM, ISRAM, ROM

PHASE_STEP = 797  # cycles; prime, so phases spread over a UART character as well as a tick
PHASE_COUNT = 64  # 64 * 797 = 51,008 cycles: just over one 50,000-cycle tick
ALLOCATOR_SYMBOLS = ("malloc", "free", "calloc", "realloc", "_sbrk", "sbrk", "_malloc_r", "_sbrk_r")

STACK_METHOD = (
    "Bound: deepest call chain from the entry point plus the deepest interrupt handler, from the "
    "frame sizes and call graph GCC records (-fcallgraph-info=su), cross-checked against the "
    "stack-pointer adjustments in the linked code. Handlers do not nest. Observation: lowest "
    "stack pointer seen by the simulator over every phase of the session."
)


def default_phases(count=PHASE_COUNT):
    return [index * PHASE_STEP for index in range(count)]


def _rows(region_use):
    return [
        {
            "section": row.section,
            "role": row.role,
            "address": f"{row.start:#010x}",
            "size": row.size,
            "align": row.align,
            "padding_before": row.pad_before,
        }
        for row in region_use.rows
    ]


def _fit(fit):
    return {
        "name": fit.region.name,
        "base": f"{fit.region.base:#010x}",
        "available": fit.available,
        "required": fit.required,
        "headroom": fit.headroom,
        "fits": fit.fits,
    }


def measure(config, out_dir, prefix, session_text, expected_text, phases):
    """Returns the measurement as a JSON-ready dict; ``checks`` lists every consistency check."""
    built = build.build(config, out_dir, prefix)
    app = Elf.load(built.elf)
    rom = Elf.load(built.rom_elf)
    use = account.account_image(app)
    rom_use = account.account_image(rom)
    isram_use, dsram_use = use[ISRAM.key], use[DSRAM.key]

    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    check("the stack starts at the true top of the data SRAM", app.address_of("__stack_top") == DSRAM.end)
    check(
        "static data ends where the data SRAM sections end",
        app.address_of("__static_end") - DSRAM.base == dsram_use.used,
    )
    check("the application places nothing in the boot ROM", use[ROM.key].used == 0)
    check(
        "the entry point is at the fixed address the boot ROM jumps to",
        app.entry == memmap.APP_ENTRY,
        f"entry {app.entry:#010x}",
    )
    check(
        "the boot ROM stub places nothing in either SRAM", rom_use[ISRAM.key].used == 0 and rom_use[DSRAM.key].used == 0
    )

    # Stack: static bound.
    with open(built.ci) as f:
        graph = stackbound.CallGraph.from_ci([f.read()])
    vectors = stackbound.vector_targets(app)
    stack = stackbound.bound(graph, "_start", vectors)
    frame_problems = stackbound.check_frames(graph, app)
    nesting_problems = stackbound.check_no_nesting(graph, app, vectors)
    check("the compiler's frame sizes match the linked code", not frame_problems, "; ".join(frame_problems))
    check("no interrupt handler can re-enable interrupts", not nesting_problems, "; ".join(nesting_problems))

    allocators = sorted(symbol.name for symbol in app.symbols if symbol.name in ALLOCATOR_SYMBOLS)
    check("no heap allocator is linked", not allocators, ", ".join(allocators))

    fits = {
        ISRAM.key: account.Fit(ISRAM, isram_use.used),
        DSRAM.key: account.Fit(DSRAM, dsram_use.used + stack["bytes"]),
    }
    overall = account.verdict(fits.values())

    # The linker's own opinion. It knows the sections, not the stack.
    static_over = {
        key: region_use.used - region_use.region.size
        for key, region_use in ((ISRAM.key, isram_use), (DSRAM.key, dsram_use))
        if region_use.used > region_use.region.size
    }
    check(
        "the strict 4 KiB link succeeds exactly when the sections fit",
        built.strict_link_ok == (not static_over),
        built.strict_link_message,
    )
    if not built.strict_link_ok:
        linker_over = build.strict_overflow(built.strict_link_message)
        check(
            "the linker reports the same overflow, in bytes, as the accounting",
            linker_over == static_over,
            f"linker {linker_over}, accounting {static_over}",
        )

    # Simulation.
    bursts = session.parse_session(session_text)
    runs = [session.run(app, rom, bursts, expected_text, phase=phase) for phase in phases]
    peaks = [run.stack_peak for run in runs if run.status == "completed" and run.stack_peak is not None]
    observed = max(peaks) if peaks else None
    failed = [run for run in runs if not run.ok]
    if overall["fits"]:
        detail = ""
        if failed:
            first = failed[0]
            detail = f"phase {first.phase}: " + (first.fault["message"] if first.fault else first.problems[0])
        check("the workload completes the session inside both SRAMs at every phase", not failed, detail)
    elif static_over:
        refused = runs[0].fault["message"] if runs[0].fault else "; ".join(runs[0].problems)
        check("the simulator refuses the over-budget image", len(failed) == len(runs), refused)
    if observed is not None and overall["fits"]:
        check(
            "the observed stack never exceeds the bound",
            observed <= stack["bytes"],
            f"observed {observed}, bound {stack['bytes']}",
        )
    if config.expect_overflow is not None:
        check(
            "the build overflows exactly the region it was made to overflow",
            tuple(overall["overflowing"]) == config.expect_overflow,
            f"overflowing: {overall['overflowing']}",
        )
        check(
            "the combined footprint still fits in the sum of the two SRAMs",
            overall["combined_fits"],
            f"{overall['combined_required']} of {overall['combined_available']} bytes",
        )

    size_text = subprocess.run(
        [f"{prefix}-size", "-A", "uartmon.elf"], cwd=out_dir, capture_output=True, text=True, check=True
    ).stdout
    with open(os.path.join(out_dir, "uartmon.size.txt"), "w") as f:
        f.write(size_text)
    with open(os.path.join(out_dir, "transcript.txt"), "w") as f:
        f.write(runs[0].transcript)

    dsram = _fit(fits[DSRAM.key])
    dsram.update(
        {
            "static": dsram_use.used,
            "stack_bound": stack["bytes"],
            "stack_observed": observed,
            "sections": _rows(dsram_use),
            "section_bytes": dsram_use.section_bytes,
            "padding": dsram_use.padding,
        }
    )
    isram = _fit(fits[ISRAM.key])
    isram.update({"sections": _rows(isram_use), "section_bytes": isram_use.section_bytes, "padding": isram_use.padding})
    first = runs[0]
    return {
        "config": {
            "name": config.name,
            "purpose": config.purpose,
            "optimize": config.optimize,
            "defines": list(config.defines),
            "cflags": list(config.cflags),
            "ldflags": list(build.ARCH + build.LDFLAGS),
            "expect_overflow": config.expect_overflow,
        },
        "commands": built.commands,
        "elf_sha256": build.sha256_file(built.elf),
        "map_sha256": build.sha256_file(built.map),
        "regions": {ISRAM.key: isram, DSRAM.key: dsram},
        "boot_rom": {
            "name": ROM.name,
            "base": f"{ROM.base:#010x}",
            "available": ROM.size,
            "used": rom_use[ROM.key].used,
            "sections": _rows(rom_use[ROM.key]),
        },
        "verdict": overall,
        "stack": {
            "bound": stack,
            "observed": observed,
            "method": STACK_METHOD,
            "observed_by_phase": [run.stack_peak if run.status == "completed" else None for run in runs],
        },
        "heap": {"bytes": 0, "allocator_symbols": allocators},
        "fixed_address": {"stray_bytes_touched": max(run.stray_bytes_touched for run in runs)},
        "strict_link": {"ok": built.strict_link_ok, "message": built.strict_link_message},
        "simulation": {
            "phases": list(phases),
            "passed": len(runs) - len(failed),
            "failed": len(failed),
            "first": first.as_dict(),
            "instructions": [min(r.instructions for r in runs), max(r.instructions for r in runs)],
            "cycles": [min(r.cycles for r in runs), max(r.cycles for r in runs)],
            "max_irq_depth": max(r.max_irq_depth for r in runs),
            "static_bytes_touched": max(r.static_bytes_touched for r in runs),
            "isram_data_writes": max(r.isram_data_writes for r in runs),
        },
        "checks": checks,
        "ok": all(c["ok"] for c in checks),
    }
