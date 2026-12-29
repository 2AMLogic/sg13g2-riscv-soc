"""Negative control: the banner test with one expected byte perturbed must fail.

Passes only if the simulation ran and failed on the transcript comparison, so a
compile error or a missing input cannot stand in for the rejection.

Run through `make -C verification soc-negative-strict`.
"""
import os
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

VERIFICATION = Path(__file__).resolve().parents[1]
BUILD = VERIFICATION / "sim_build"
RESULTS = BUILD / "soc-negative.xml"
LOG = BUILD / "soc-negative.log"


def mismatch_seen(results):
    """True if `results` holds one test, failed on the transcript comparison."""
    cases = ET.parse(results).findall(".//testcase")
    if len(cases) != 1:
        return False
    failure = cases[0].find("failure")
    return (failure is not None
            and failure.get("error_type") == "AssertionError"
            and failure.get("error_msg", "").startswith("transcript "))


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    RESULTS.unlink(missing_ok=True)
    with LOG.open("w") as log:
        status = subprocess.run(
            [os.environ.get("SOC_NEGATIVE_MAKE", "make"), "soc-banner",
             f"COCOTB_RESULTS_FILE={RESULTS}"],
            cwd=VERIFICATION, env={**os.environ, "SOC_PERTURB": "1"},
            stdout=log, stderr=subprocess.STDOUT, timeout=600,
        ).returncode
    if status != 0 and RESULTS.is_file() and mismatch_seen(RESULTS):
        print("soc-negative: perturbed transcript rejected, as required")
        return 0
    print(LOG.read_text(errors="replace"), file=sys.stderr)
    reason = ("the perturbed transcript was accepted" if status == 0
              else "the run failed, but not on the transcript comparison")
    print(f"soc-negative: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
