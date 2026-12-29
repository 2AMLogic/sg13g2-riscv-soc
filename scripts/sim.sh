#!/usr/bin/env bash
# The whole SoC simulation from a clean checkout: check the tools, fetch and
# hash-check CVE2, convert it, and run every bench with behavioural SRAM.
#
#   scripts/sim.sh
#
# Needs network access for CVE2 and the tools scripts/setup-env.sh checks; a
# missing one fails the run. A .venv/ with cocotb in it is used if present.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [[ -x .venv/bin/cocotb-config ]]; then
    export PATH="$PWD/.venv/bin:$PATH"
fi
# Settings from the caller's shell that would narrow or redirect the run.
unset SOC_GATE SOC_PERTURB COCOTB_TEST_FILTER COCOTB_TESTCASE TESTCASE
unset COMPILE_ARGS CVE2_LOCK CVE2_OUT CVE2_BUILD CVE2_BASE_URL SV2V

scripts/setup-env.sh --check
scripts/fetch-cve2.sh
scripts/convert-cve2.sh
# cocotb does not rebuild when only the parameters change.
rm -rf verification/sim_build
make -C verification sim
echo "sim: all benches passed"
