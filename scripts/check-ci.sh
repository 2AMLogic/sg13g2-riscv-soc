#!/usr/bin/env bash
# Every check CI runs, in one place: .github/workflows/check.yml and the npm
# scripts call this file, so a local run and a CI run use the same commands.
# Each step runs even after an earlier one has failed; the exit status is 1 if
# any step failed.
#
# Needs python3, make and ruff (see scripts/lint.sh). A RISC-V GCC is optional:
# without one the footprint end-to-end tests are skipped, and the skip summary
# says so.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

failed=()

step() {
    local name=$1
    shift
    printf '\n==> %s\n' "$name"
    if ! "$@"; then
        printf 'FAILED: %s\n' "$name"
        failed+=("$name")
    fi
}

# unittest prints only a count of skipped tests unless it is verbose, so run it
# verbose and restate how many were skipped and why.
footprint_tests() {
    local log status
    log=$(mktemp) || return 1
    make -C verification/footprint test UNITTEST_FLAGS=-v 2>&1 | tee "$log"
    status=${PIPESTATUS[0]}
    echo
    if grep -q '^Ran [0-9]' "$log"; then
        echo "footprint tests skipped: $(grep -c ' \.\.\. skipped ' "$log")"
        sed -n 's/.* \.\.\. skipped \(.*\)$/\1/p' "$log" | sort | uniq -c
    else
        echo "footprint tests skipped: unknown, the tests did not run"
    fi
    rm -f "$log"
    return "$status"
}

step "reuse check" python3 scripts/reuse-check.py .
step "area tests" make -C flow/area test
step "area record check" make -C flow/area check
step "timing tests" make -C flow/timing test
step "timing record check" make -C flow/timing check
step "footprint tests" footprint_tests
step "power-smoke tests" python3 -m unittest discover -s flow/power-smoke
step "standalone P&R trial tests" python3 -m unittest discover -s flow/cve2-par
step "lint" bash scripts/lint.sh

echo
if [ "${#failed[@]}" -ne 0 ]; then
    echo "check-ci: ${#failed[@]} step(s) failed:"
    printf '  %s\n' "${failed[@]}"
    exit 1
fi
echo "check-ci: all steps passed"
