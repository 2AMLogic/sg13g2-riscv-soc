"""The Markdown report kept with a record."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from harness import measure, report
from harness.floorplan import Grid
from tests.support import TINY
from tests.test_measure import TABLE

CHECKS = [{"name": "the memories are black boxes", "ok": True, "detail": "2 instances"}]


def sample_doc():
    grid = Grid(TINY["site_w"], TINY["row_h"])
    study = measure.study(TABLE, TINY["macro_w"], TINY["macro_h"], grid, bound_mm2=0.0038, at_most=8)
    return {
        "schema": 1,
        "record": "20261221T000000Z-abcdef0",
        "estimate": True,
        "spec_source": {"pull_request": 9, "head": "39e93f85d59cb97b48c39233f0c9aba31ef9dc13", "status": "proposed"},
        "inputs": [],
        "tech": {"routing": {"Metal3": ["HORIZONTAL", 0.42, 0.20]}},
        "synthesis": {"runs": {}, "logic": {"total_um2": 1000.0, "blocks": []}},
        "macro": {
            "name": "macro",
            "width_um": 10.0,
            "height_um": 20.0,
            "area_um2": 200.0,
            "pins_by_edge": {"W": ["A"], "S": ["Q"]},
            "obstructions": ["Metal1"],
        },
        "logic": {"total_um2": 1000.0, "blocks": [], "images": {}, "wrapper_standin_um2": 0.0},
        "study": study,
        "checks": CHECKS,
        "ok": True,
    }


class RenderTest(unittest.TestCase):
    def test_render(self):
        text = report.render(sample_doc())
        for needle in (
            "# Area budget for the SRAM capacity and core area ruling",
            "`20261221T000000Z-abcdef0`",
            "estimate",
            "PR #9",
            "39e93f8",
            "not ratified",
            "mm²",
            "Logic area",
            "Floorplan",
            "Assumed parameters",
            "Sensitivity",
            "one-at-a-time sensitivity",
            "Source",
            "the memories are black boxes",
            "eight banks",
            "the largest capacity is 3 KiB",
            "R0",
        ):
            self.assertIn(needle, text)
        self.assertNotIn("{", text.split("## Assumed parameters")[1].split("## ")[0])

    def test_record_history_renders_from_committed_documents(self):
        root = Path(measure.RECORDS)
        first = "20261221T215316Z-6e65c11"
        previous = "20261221T221603Z-ed6673c"
        corrected = "20261221T223810Z-9e438af"
        routing = "20261222T045934Z-d245042"
        open_inputs = "20261229T030941Z-74fcbb7"
        for record, links in (
            (first, (corrected, routing)),
            (previous, (corrected, first, routing)),
            (corrected, (first, previous, routing)),
            (routing, (corrected,)),
            (open_inputs, (routing,)),
        ):
            with self.subTest(record=record):
                directory = root / record
                text = report.render(json.loads((directory / "area.json").read_text()))
                _, heading, rest = text.partition("## Record history\n")
                self.assertTrue(heading)
                history = rest.split("## The two estimates")[0]
                for target in links:
                    self.assertIn(f"[{target}](../{target}/README.md)", history)
                self.assertEqual((directory / "README.md").read_text(), text)

    def test_the_open_inputs_render_with_their_evidence(self):
        doc = sample_doc()
        doc["synthesis"]["runs"] = {
            "soc_banner": {
                "structural_verdict": {
                    "ok": True,
                    "detail": "",
                    "accepted": [
                        {
                            "kind": "open_input_pin",
                            "module": "cve2_clock_gate",
                            "port": "RESET_B",
                            "cell": "sg13g2_dllrq_1",
                            "base": "cve2_clock_gate",
                            "reason": "the latch map leaves it open (#5 must tie it)",
                            "evidence": "the pin the latch map leaves open on `sg13g2_dllrq_1`",
                        },
                        {
                            "kind": "undriven_net",
                            "module": "$paramod\\cve2_if_stage",
                            "net": "fetch_addr_n",
                            "bits": [0],
                            "base": "cve2_if_stage",
                            "reason": "word-aligned",
                            "evidence": "read only by `unused_fetch_addr_n0`, which nothing reads",
                        },
                    ],
                    "rejected": [],
                }
            }
        }
        text = report.render(doc)
        opened = text.split("### Open inputs of the mapped netlist")[1]
        section = opened.split("### What the logic figure leaves out")[0]
        for needle in (
            "`cve2_clock_gate`, `sg13g2_dllrq_1.RESET_B`",
            "the latch map leaves it open (#5 must tie it)",
            "`cve2_if_stage.fetch_addr_n[0]`",
            "read only by `unused_fetch_addr_n0`, which nothing reads",
            "| every image |",
            "The listed undriven nets are dead logic",
        ):
            self.assertIn(needle, section)
        doc["synthesis"]["runs"]["soc_banner"]["structural_verdict"]["accepted"].pop()
        self.assertNotIn("undriven nets are dead logic", report.render(doc))
        self.assertNotIn("### Open inputs", report.render(sample_doc()))

    def test_verify_detects_each_changed_headline_value(self):
        original = sample_doc()
        self.assertEqual(measure.compare(original, original), [])
        for key in ("eight_banks_core_mm2", "largest_capacity_kib"):
            for level in ("low", "nominal", "high"):
                with self.subTest(key=key, level=level):
                    edited = deepcopy(original)
                    edited["study"]["estimates"][key][level] += 1
                    self.assertTrue(measure.compare(edited, original))

    def test_verify_detects_a_changed_routing_width(self):
        original = sample_doc()
        edited = deepcopy(original)
        edited["tech"]["routing"]["Metal3"][2] = 1.4
        self.assertTrue(measure.compare(edited, original))

    def test_numbers_use_a_fixed_precision(self):
        self.assertEqual(report.mm2(1_234_567.0), "1.235")
        self.assertEqual(report.mm2(2_060_632.0), "2.061")
        self.assertEqual(report.num(1234.5678), "1,234.57")


if __name__ == "__main__":
    unittest.main()
