"""compare.py's pass/fail verdict, replayed over the committed records. No tools or PDK."""
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import compare
import run

RECORDS = run.HERE / "results/klt-0.10.14"


def record(rel):
    return json.loads((RECORDS / rel).read_text())


class Verdict(unittest.TestCase):
    def replay(self, short=None, site_case=None, rejected=None, split=None):
        """Run compare.main() on the records, with at most one injected fault."""
        recorded = record("summary.json")
        with tempfile.TemporaryDirectory() as tmp:
            build, results = Path(tmp) / "build", Path(tmp) / "results"

            def fetch_macro():
                (build / "inputs").mkdir(parents=True)

            def synthesize():
                (results / "power_smoke_synth.v").write_text("")

            def par(request, commit, work_name):
                if work_name == rejected:
                    return {"error": {"message": "[ERROR PDN-0006] replayed rejection"}}
                gds = build / work_name / ".klt/place-and-route/power_smoke.gds"
                gds.parent.mkdir(parents=True)
                gds.write_bytes(b"")
                return record(f"{work_name}/place-and-route.json")

            def erc(case, gds, request, commit):
                reports = {label: record(f"{case}/{label}.json") for label in ("erc", "erc-probe")}
                if short and short[0] == case:
                    reports[short[1]]["erc_findings"].append(
                        {"rule": "erc.supply_short", "net": "VDD", "other_net": "VSS", "layer": "metal2"})
                if split == case:
                    # The pin sits on a labelled rail cut off from the feed: klt still finds it
                    # from a VDD label, so only the island count and this finding show the break.
                    next(n for n in reports["erc-probe"]["nets"] if n["name"] == "VDD")["matched_islands"] = 2
                    reports["erc-probe"]["erc_findings"].append(
                        {"rule": "erc.unconnected_net", "net": "VDD", "other_net": None, "layer": None})
                return reports

            def klt(args, commit=None):
                if args == ["--version"]:
                    return subprocess.CompletedProcess(args, 0, compare.NEW["version"], "")
                case = Path(args[1]).parents[2].name
                data = record(f"{case}/drc.json")
                sites = data.pop("connection_sites")
                data.update(dbu_um=0.001, violations=[])
                if case == site_case:
                    _, y1, x2, _ = (round(v * 1000) for v in sites["VDD"]["bounds_um"])
                    x1 = x2 - 100  # right of the VSS window, which overlaps VDD's
                    data.update(status="violations", violations=[
                        {"rule": "metal2.width.1", "bbox": {"left": x1, "bottom": y1, "right": x1 + 50, "top": y1 + 50}}])
                return subprocess.CompletedProcess(args, 0, json.dumps(data, indent=2), "")

            pins = {net: {"metal2": row["pin_box_um"]}
                    for net, row in recorded["grid_to_pin"][compare.STUB].items()}
            fakes = {"BUILD": build, "RESULTS": results, "check_tools": mock.Mock(), "klayout_script": mock.Mock(),
                     "fetch_macro": fetch_macro, "run_synthesis": synthesize, "run_par": par, "run_erc": erc,
                     "klt": klt, "targets": lambda request: pins}
            with mock.patch.multiple(run, **fakes), mock.patch.object(compare, "pin_gaps", return_value={}), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                status = compare.main()
            return status, json.loads((results / "summary.json").read_text())

    def test_recorded_run_passes(self):
        status, summary = self.replay()
        self.assertEqual((status, summary["failures"]), (0, []))
        self.assertEqual(summary["drc"], record("summary.json")["drc"])

    def test_supply_short_in_either_read_fails(self):
        for label in ("erc", "erc-probe"):
            with self.subTest(label):
                status, summary = self.replay(short=(compare.STUB, label))
                self.assertEqual(status, 1)
                self.assertEqual(len(summary["failures"]), 1)
                self.assertIn(f"{label} reports VDD shorted to VSS", summary["failures"][0])

    def test_split_supply_in_the_probe_is_not_reach(self):
        status, summary = self.replay(split=compare.STUB)
        self.assertEqual(status, 1)
        self.assertEqual({net: row["a_lef_pin"] for net, row in summary["grid_reaches"][compare.STUB].items()},
                         {"VDD": False, "VSS": True})
        self.assertIn(f"{compare.STUB}: erc-probe resolves VDD to 2 labelled islands, expected 1",
                      summary["failures"])

    def test_split_supply_fails_a_case_expected_not_to_reach(self):
        status, summary = self.replay(split=compare.NO_STUB)
        self.assertEqual(status, 1)
        self.assertEqual(len(summary["failures"]), 1)
        self.assertIn("2 labelled islands", summary["failures"][0])

    def test_drc_finding_at_a_stub_site_fails(self):
        status, summary = self.replay(site_case=compare.STUB)
        self.assertEqual(status, 1)
        self.assertEqual(len(summary["failures"]), 1)
        self.assertIn("VDD connection site: {'metal2.width.1': 1}", summary["failures"][0])

    def test_drc_finding_on_the_no_stub_twin_is_informational(self):
        status, summary = self.replay(site_case=compare.NO_STUB)
        self.assertEqual((status, summary["failures"]), (0, []))

    def test_rejected_candidate_still_writes_the_summary(self):
        status, summary = self.replay(rejected=compare.STUB)
        self.assertEqual(status, 1)
        self.assertEqual(summary["drc"][compare.STUB]["status"], "not_run")
        self.assertIn("PDN-0006", summary["drc"][compare.STUB]["reason"])
        self.assertIn("connection_sites", summary["drc"][compare.NO_STUB])
        self.assertIn(compare.NO_STUB, summary["grid_reaches"])


if __name__ == "__main__":
    unittest.main()
