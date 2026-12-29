"""Synthesis: the CVE2 conversion, the `klt synthesize` request, and the response fields kept in a record."""

import json
import os
import random
import re
import subprocess

PRIM = "vendor/lowrisc_ip/ip/prim/rtl"
DV = "vendor/lowrisc_ip/dv/sv/dv_utils"
HEAD = [f"{PRIM}/prim_assert.sv", "rtl/cve2_pkg.sv", f"{PRIM}/prim_ram_1p_pkg.sv"]
TAIL = ["rtl/cve2_core.sv", "rtl/cve2_top.sv"]
SPECIAL = ("rtl/cve2_pkg.sv", "rtl/cve2_core.sv", "rtl/cve2_top.sv")

# What scripts/convert-cve2.sh at the origin pin must still say for the conversion command below to
# reproduce it. A token that disappears means the origin changed how it converts the core.
CONVERT_TOKENS = (
    "-DSYNTHESIS",
    '-I "$PRIM"',
    "-I rtl",
    "-I vendor/lowrisc_ip/dv/sv/dv_utils",
    '"$PRIM/prim_assert.sv"',
    "rtl/cve2_pkg.sv",
    '"$PRIM/prim_ram_1p_pkg.sv"',
    "rtl/cve2_core.sv rtl/cve2_top.sv --top cve2_top",
    "-e cve2_pkg.sv -e cve2_core.sv -e cve2_top.sv",
    "| sort",
)

# The library's smallest negative latch. It has a reset pin the map leaves open; `structural.ACCEPTED` names it
# with the obligation on the mapping of #5 to tie it inactive. The alternative, the reset-free positive latch plus
# an inverter, is larger per latch.
LATCH_MAP = {"negative": {"cell": "sg13g2_dllrq_1", "enable": "GATE_N", "data": "D", "q": "Q"}}
PDK = {"cell_library": "sg13g2_stdcell", "corner": "typ_1p20V_25C"}

KEPT = (
    "status",
    "engine_version",
    "hdl_toplevel",
    "parameters",
    "defines",
    "instance_count",
    "area_um2",
    "sequential_area_um2",
    "cells_without_area",
    "blackbox_modules",
    "macro_instance_counts_by_type",
    "macro_instance_count",
    "memory_mapping",
    "structural",
    "warnings",
    "latch_map",
    "cell_exclusions",
    "netlist_sha256",
    "instance_counts_by_type",
)


class SynthError(Exception):
    pass


def sv2v_command(core_files, out_file):
    """The origin's `scripts/convert-cve2.sh` command over the pinned core file list, in byte order."""
    if any(f not in core_files for f in HEAD + TAIL):
        raise ValueError("the core file list is not the one the origin's conversion script expects")
    rest = sorted(f for f in core_files if f.startswith("rtl/") and f.endswith(".sv") and f not in SPECIAL)
    return [
        "sv2v",
        "-DSYNTHESIS",
        "-I",
        PRIM,
        "-I",
        "rtl",
        "-I",
        DV,
        *HEAD,
        *rest,
        *TAIL,
        "--top",
        "cve2_top",
        "-w",
        out_file,
    ]


def script_drift(script_text):
    return [token for token in CONVERT_TOKENS if token not in script_text]


def convert(core_dir, command):
    """Run `command` inside `core_dir`; returns (sha256, stderr tail)."""
    done = subprocess.run(command, cwd=core_dir, capture_output=True, text=True)
    if done.returncode:
        raise SynthError(f"sv2v failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return done.stderr.strip()[-2000:]


def request(sources, top, request_dir, parameters, defines, blackboxes, macros, latch_map):
    """A `klt.synthesize.request/1` document, every path relative to the request file."""

    def rel(path):
        return os.path.relpath(os.path.abspath(path), os.path.abspath(request_dir))

    return {
        "schema": "klt.synthesize.request/1",
        "engine": "yosys",
        "sv_frontend": "sv2v",
        "sources": [rel(s) for s in sources],
        "hdl_toplevel": top,
        "run_id": top,
        "parameters": parameters,
        "defines": defines,
        "macros": [{"cell": cell, "verilog_blackbox": rel(bb)} for cell, bb in zip(macros, blackboxes, strict=True)],
        "latch_map": latch_map,
        "pdk": PDK,
        "constraints": {"clock_period_ns": None},
    }


def run(request_path, pdk, pdk_root=None, timeout=3600):
    """`klt synthesize` on `request_path`; returns the parsed response and the run directory."""
    command = ["klt", "synthesize", request_path, "--pdk", pdk, "--format", "json"]
    if pdk_root:
        command += ["--pdk-root", pdk_root]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise SynthError("klt is not on PATH") from None
    except subprocess.TimeoutExpired:
        raise SynthError(f"klt synthesize did not finish within {timeout} s") from None
    try:
        response = json.loads(done.stdout)
    except ValueError:
        raise SynthError(f"klt synthesize exit {done.returncode}: {done.stderr.strip()[-2000:]}") from None
    if "error" in response:
        raise SynthError("klt synthesize failed: " + json.dumps(response["error"])[:2000])
    run_dir = os.path.join(os.path.dirname(os.path.abspath(request_path)), ".klt", "synthesize", response["run_id"])
    return response, run_dir


def rom_words(text):
    """Words an image sets: lines that are not blank, comments, addresses or all zero or unknown."""
    count = 0
    for line in text.splitlines():
        word = re.sub(r"//.*", "", line).strip()
        if not word or word.startswith("@"):
            continue
        if re.search(r"[1-9a-fA-F]", word):
            count += 1
    return count


def dense_image(seed, words=512, depth=1024):
    """A deterministic image of `depth` words whose first `words` are pseudo-random and the rest zero.

    Not an origin image: it shows how far the synthesized boot ROM moves with its content.
    """
    rng = random.Random(seed)
    lines = [f"{rng.getrandbits(32) or 1:08x}" for _ in range(words)]
    return "".join(line + "\n" for line in lines + ["00000000"] * (depth - words))


def _drop_parameter_block(text):
    depth, i = 1, 0
    while depth:
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
        i += 1
    return text[i:]


def port_names(text, module):
    """The port names in a module header, in order."""
    m = re.search(r"^module\s+" + re.escape(module) + r"\b(.*?);", text, re.S | re.M)
    if not m:
        raise ValueError(f"no module {module}")
    header = m.group(1)
    at = header.find("#(")
    if at >= 0:
        header = header[:at] + _drop_parameter_block(header[at + 2 :])
    ports = header[header.find("(") + 1 : header.rfind(")")]
    names = []
    for port in ports.split(","):
        identifiers = [t for t in port.split() if re.fullmatch(r"[A-Za-z_]\w*", t)]
        if identifiers:
            names.append(identifiers[-1])
    return names


def summarize(response):
    """The response fields a record keeps, with the provenance that names the tools and the deck."""
    kept = {key: response.get(key) for key in KEPT}
    provenance = response.get("provenance") or {}
    deck = provenance.get("deck") or {}
    kept["provenance"] = {k: provenance.get(k) for k in ("klt_version", "klt_git_commit", "klayout_version")}
    kept["deck_sha256"] = str(deck.get("content_hash", "")).split(":")[-1]
    pdk = provenance.get("pdk") or {}
    kept["pdk"] = {key: pdk.get(key) for key in ("name", "version", "source")}
    kept["sv_frontend"] = provenance.get("sv_frontend")
    return kept
