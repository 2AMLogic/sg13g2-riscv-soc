#!/usr/bin/env bash
# This repo's simulation tool pins, and the check that the tools match them.
#
#   scripts/setup-env.sh --check    exit 1 if a tool is missing or off its pin
#
# It never installs anything. .github/workflows/sim.yml reads the pins from
# this file. Only the simulation tools are pinned here: no PDK, synthesis or
# place-and-route step runs in this repo's simulation.
set -euo pipefail

# ---- pins -----------------------------------------------------------------
PIN_IVERILOG="13.0"
PIN_IVERILOG_COMMIT="dfeee909ed9f20b4870dd93423156c0170c0e1ff"  # steveicarus/iverilog v13_0; CI builds it
PIN_SV2V="v0.0.13"           # the origin's pin: scripts/convert-cve2.sh
PIN_SV2V_SHA256="552799a1d76cd177b9b4cc63a3e77823a3d2a6eb4ec006569288abeff28e1ff8"  # release asset sv2v-Linux.zip
PIN_COCOTB="2.0.1"
# ---------------------------------------------------------------------------

[[ "${1:-}" == "--check" && $# -eq 1 ]] || { echo "usage: $0 --check" >&2; exit 2; }

FAILED=0
ok()   { printf 'ok    %-10s %s\n' "$1" "$2"; }
fail() { printf 'FAIL  %-10s %s\n' "$1" "$2" >&2; FAILED=1; }

# need NAME: present at any version.
need() {
    if command -v "$1" >/dev/null 2>&1; then ok "$1" "$(command -v "$1")"
    else fail "$1" "not on PATH"; fi
}

# check_tool NAME EXPECT CMD... : expect EXPECT in line 1 of the version probe.
check_tool() {
    local name="$1" expect="$2" out; shift 2
    if ! command -v "$1" >/dev/null 2>&1; then fail "$name" "'$1' not on PATH (pinned ${expect})"; return; fi
    out="$("$@" 2>&1 | head -n 1)" || true
    if [[ "$out" == *"$expect"* ]]; then ok "$name" "$out"
    else fail "$name" "got '${out}', pinned '${expect}'"; fi
}

need make
need curl
need python3
# convert-cve2.sh runs a Verilator lint and ignores its status.
need verilator
need vvp
check_tool iverilog "version ${PIN_IVERILOG} " iverilog -V
check_tool sv2v "sv2v ${PIN_SV2V}" sv2v --version
need cocotb-config
got="$(python3 -c 'import cocotb;print(cocotb.__version__)' 2>/dev/null || true)"
if [[ "$got" == "$PIN_COCOTB" ]]; then ok cocotb "$got"
else fail cocotb "got '${got:-not installed}', pinned ${PIN_COCOTB}"; fi

if [[ "$FAILED" -ne 0 ]]; then echo "environment does not match the pins" >&2; exit 1; fi
echo "environment matches the pins"
