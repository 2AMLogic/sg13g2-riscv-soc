"""The study: parameters with their sources, the nominal floorplans, the sweep, and the checker's negative controls."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from harness import floorplan, measure
from harness.floorplan import Grid, Params
from tests.support import TINY, TINY_PARAMS

TABLE = (
    measure.Parameter("logic_um2", "logic area", "um2", 800.0, 1000.0, 1200.0, "measured"),
    measure.Parameter("utilisation", "utilisation", "%", 0.4, 0.5, 0.6, "config"),
    measure.Parameter("halo_um", "halo", "um", 0.5, 1.0, 2.0, "decision"),
    measure.Parameter("channel_um", "channel", "um", 1.0, 2.0, 4.0, "none"),
    measure.Parameter("ring_um", "ring", "um", 1.0, 3.0, 5.0, "none"),
)


def nominal(**overrides):
    return replace(Params(**TINY_PARAMS), **overrides)


class TableTest(unittest.TestCase):
    def test_nominal_parameters_from_the_table(self):
        params = measure.nominal_params(TABLE, banks=6)
        self.assertEqual(params.banks, 6)
        self.assertEqual((params.logic_um2, params.halo_um, params.ring_um), (1000.0, 1.0, 3.0))
        self.assertEqual(measure.parameter_table(300.0, 320.0)[0].key, "logic_um2")

    def test_every_parameter_has_a_source(self):
        for p in measure.parameter_table(300.0, 320.0):
            self.assertTrue(p.source)
            self.assertLessEqual(p.low, p.nominal)
            self.assertLessEqual(p.nominal, p.high)
        self.assertEqual(
            [p.key for p in measure.parameter_table(300.0, 320.0)],
            ["logic_um2", "utilisation", "halo_um", "channel_um", "ring_um"],
        )
        self.assertEqual(
            measure.parameter_table(300.0, 320.0)[1].nominal, 0.40, "retarget/pdk/sg13g2.yml gives the utilisation"
        )
        self.assertIn(
            "23 tracks of Metal3 or Metal5 at the 0.42 µm pitch",
            measure.parameter_table(300.0, 320.0, track_pitch=0.42)[3].source,
        )


class StudyTest(unittest.TestCase):
    def setUp(self):
        self.grid = Grid(TINY["site_w"], TINY["row_h"])
        self.study = measure.study(TABLE, TINY["macro_w"], TINY["macro_h"], self.grid, bound_mm2=0.0038, at_most=8)

    def test_nominal_floorplans(self):
        eight = floorplan.build(measure.nominal_params(TABLE, banks=8), TINY["macro_w"], TINY["macro_h"], self.grid)
        self.assertEqual(self.study["nominal"]["eight"]["core"]["area_mm2"], eight.core_um2 / 1e6)
        self.assertEqual(self.study["nominal"]["largest_banks"], 3)
        self.assertEqual(self.study["nominal"]["largest"]["banks"], 3)
        self.assertEqual(sorted(self.study["nominal"]["core_by_banks"]), [str(n) for n in range(0, 9)])
        self.assertGreaterEqual(self.study["nominal"]["eight"]["core"]["area_mm2"], self.study["outline_eight_mm2"])

    def test_every_recorded_floorplan_passes_its_checks(self):
        def walk(node):
            if isinstance(node, dict):
                if "checks" in node:
                    self.assertEqual([c["name"] for c in node["checks"] if not c["ok"]], [])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(self.study)

    def test_invalid_intermediate_floorplan_fails_the_study_checks(self):
        build = floorplan.build

        def damaged(params, *args):
            fp = build(params, *args)
            if params.banks == 5 and params.utilisation == 0.6:
                return replace(fp, std_cells=())
            return fp

        with patch.object(floorplan, "build", damaged):
            study = measure.study(TABLE, 10, 20, self.grid, bound_mm2=0.0038, at_most=8)
        failures = [c for c in study["floorplan_checks"] if not c["ok"]]
        self.assertEqual(len(failures), 1)
        self.assertIn("5 banks", failures[0]["detail"])
        self.assertIn("standard-cell region holds the logic", failures[0]["detail"])

    def test_sweep_moves_one_parameter_at_a_time(self):
        rows = self.study["sensitivity"]
        self.assertEqual(len(rows), 15)
        self.assertEqual(
            {(r["parameter"], r["value"]) for r in rows if r["parameter"] == "halo_um"},
            {("halo_um", 0.5), ("halo_um", 1.0), ("halo_um", 2.0)},
        )
        by = {(r["parameter"], r["value"]): r for r in rows}
        self.assertLess(by[("ring_um", 1.0)]["eight_core_mm2"], by[("ring_um", 5.0)]["eight_core_mm2"])
        self.assertGreater(by[("utilisation", 0.4)]["eight_core_mm2"], by[("utilisation", 0.6)]["eight_core_mm2"])

    def test_estimates_are_a_range_bracketing_the_nominal(self):
        eight = self.study["estimates"]["eight_banks_core_mm2"]
        areas = [r["eight_core_mm2"] for r in self.study["sensitivity"]]
        self.assertEqual(
            eight,
            {"low": min(areas), "nominal": self.study["nominal"]["eight"]["core"]["area_mm2"], "high": max(areas)},
        )
        capacity = self.study["estimates"]["largest_capacity_kib"]
        banks = [r["largest_banks"] for r in self.study["sensitivity"]]
        self.assertEqual(capacity, {"low": min(banks), "nominal": 3, "high": max(banks)})
        self.assertEqual(self.study["estimate"], True)

    def test_the_document_is_json(self):
        json.dumps(self.study)


class ControlTest(unittest.TestCase):
    def test_a_floorplan_survives_its_document(self):
        fp = floorplan.build(nominal(), TINY["macro_w"], TINY["macro_h"], Grid(1.0, 1.0))
        doc = measure.to_doc(fp)
        back = floorplan.from_doc(doc)
        self.assertEqual(back.core, fp.core)
        self.assertEqual(sorted(back.channels), sorted(fp.channels))
        self.assertEqual(back.std_cells, fp.std_cells)
        self.assertTrue(back.ok)
        moved = list(back.macros)
        moved[0] = replace(moved[0], y=moved[1].y)
        self.assertFalse(replace(back, macros=tuple(moved)).ok)

    def test_each_broken_floorplan_is_rejected_for_its_own_reason(self):
        controls = measure.controls(TINY["macro_w"], TINY["macro_h"], nominal(), Grid(1.0, 1.0))
        rejected = {c["name"]: c["rejected"] for c in controls}
        self.assertIn("no two macro outlines overlap", rejected["two overlapping macros"])
        self.assertIn("every macro, halo and channel lies inside the core", rejected["a macro outside the core"])
        self.assertIn(
            "the standard-cell region holds the logic at the stated utilisation", rejected["too little logic area"]
        )
        self.assertTrue(all(c["ok"] for c in controls))
        self.assertEqual(len(controls), 3)


if __name__ == "__main__":
    unittest.main()
