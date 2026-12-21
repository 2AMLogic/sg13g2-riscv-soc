"""The floorplan model: construction, the mechanical checks, and the search for the largest bank count."""

import json
import unittest
from dataclasses import replace
from pathlib import Path

from harness import floorplan
from harness.floorplan import Grid, Params, Rect
from tests.support import TINY, TINY_PARAMS

GRID = Grid(TINY["site_w"], TINY["row_h"])


def tiny(**overrides):
    params = replace(Params(**TINY_PARAMS), **overrides)
    return floorplan.build(params, TINY["macro_w"], TINY["macro_h"], GRID)


def results(fp):
    return {c.name: c.ok for c in floorplan.check(fp)}


class RectTest(unittest.TestCase):
    def test_intersection_needs_positive_area(self):
        a = Rect(0, 0, 10, 10)
        self.assertTrue(a.intersects(Rect(5, 5, 15, 15)))
        self.assertFalse(a.intersects(Rect(10, 0, 20, 10)), "sharing an edge is not an overlap")

    def test_contains_and_area(self):
        a = Rect(0, 0, 10, 10)
        self.assertTrue(a.contains(Rect(1, 1, 10, 10)))
        self.assertFalse(a.contains(Rect(1, 1, 11, 10)))
        self.assertEqual(a.area, 100.0)
        self.assertEqual(a.expanded(1.0), Rect(-1, -1, 11, 11))


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.fp = tiny()

    def test_arrangement_and_core(self):
        # Two columns of two: a single tall column is outside the 2:1 aspect limit, one row of four ties on
        # area and loses the tie-break on the squareness of the macro block.
        self.assertEqual((self.fp.cols, self.fp.rows), (2, 2))
        self.assertEqual(self.fp.core, Rect(0, 0, 60, 68))
        self.assertEqual(self.fp.core_um2, 4080.0)
        self.assertEqual(self.fp.inner, Rect(3, 3, 57, 65))
        self.assertEqual(self.fp.keepout, Rect(3, 17, 31, 65))

    def test_every_macro_has_an_origin_and_an_orientation(self):
        self.assertEqual(
            [(m.name, m.x, m.y, m.orientation) for m in self.fp.macros],
            [
                ("bank0", 6.0, 20.0, "R0"),
                ("bank1", 6.0, 44.0, "R0"),
                ("bank2", 20.0, 20.0, "R0"),
                ("bank3", 20.0, 44.0, "R0"),
            ],
        )
        self.assertEqual(self.fp.macro_rect("bank1"), Rect(6, 44, 16, 64))

    def test_gaps_between_outlines(self):
        # gap = halo + channel + halo
        self.assertEqual(self.fp.gap, 4.0)
        self.assertEqual(self.fp.macros[1].y - self.fp.macro_rect("bank0").y1, 4.0)

    def test_halos_and_channels(self):
        self.assertEqual(self.fp.halo_rect("bank0"), Rect(5, 19, 17, 41))
        self.assertEqual(
            sorted(self.fp.channels),
            sorted(
                [
                    Rect(3, 17, 5, 41),
                    Rect(5, 17, 17, 19),
                    Rect(3, 41, 5, 65),
                    Rect(5, 41, 17, 43),
                    Rect(17, 17, 19, 41),
                    Rect(19, 17, 31, 19),
                    Rect(17, 41, 19, 65),
                    Rect(19, 41, 31, 43),
                ]
            ),
        )

    def test_standard_cell_region_and_utilisation(self):
        self.assertEqual(self.fp.std_cells, (Rect(31, 3, 57, 65), Rect(3, 3, 31, 17)))
        self.assertEqual(self.fp.std_area, 2004.0)
        self.assertAlmostEqual(self.fp.utilisation, 1000.0 / 2004.0)

    def test_the_budget_adds_up_to_the_core(self):
        self.assertAlmostEqual(self.fp.ring_area + self.fp.keepout_area + self.fp.std_area, self.fp.core_um2)
        self.assertAlmostEqual(self.fp.macro_area, 4 * 10 * 20)
        self.assertAlmostEqual(self.fp.halo_area + self.fp.channel_area + self.fp.macro_area, self.fp.keepout_area)
        self.assertAlmostEqual(self.fp.ring_area, 60 * 68 - 54 * 62)

    def test_banks_split_between_the_two_memories(self):
        self.assertEqual(self.fp.sides, {"isram": ["bank0", "bank1"], "dsram": ["bank2", "bank3"]})
        self.assertEqual(len(tiny(banks=5).sides["isram"]), 3)
        self.assertEqual(len(tiny(banks=5).sides["dsram"]), 2)

    def test_core_snaps_up_to_the_site_and_row_grid(self):
        fp = floorplan.build(Params(**TINY_PARAMS), TINY["macro_w"], TINY["macro_h"], Grid(0.48, 3.78))
        self.assertEqual((self.fp.keepout.width, self.fp.keepout.height), (fp.keepout.width, fp.keepout.height))
        self.assertAlmostEqual(fp.inner.width, 110 * 0.48)
        self.assertAlmostEqual(fp.inner.height, 17 * 3.78)
        self.assertEqual(fp.placeable_sites, 110 * 17 - 59 * 13)
        self.assertGreaterEqual(fp.placeable_sites * fp.grid.site_area * 0.5, 1000.0)

    def test_area_matches_an_exhaustive_grid_search(self):
        # Enumerate both dimensions independently of the builder. A legal 201 x 200 inner
        # box bounds this toy problem; a longer side over 400 cannot win at aspect <= 2.
        grid = Grid(3, 5)
        for banks in (0, 1, 3, 4):
            with self.subTest(banks=banks):
                params = replace(Params(**TINY_PARAMS), banks=banks)
                cols, rows = (2, 2) if banks >= 3 else (1, 1)
                tile_w, tile_h = 14, 24
                min_w, min_h = (cols * tile_w, rows * tile_h) if banks else (0, 0)
                # In sites the full block is 5 x 5 (one bank) or 10 x 10 (four).
                # For three banks its top-right notch frees 5 columns in 4 full rows.
                blocked_sites = {0: 0, 1: 25, 3: 80, 4: 100}[banks]
                expected = min(
                    (iw + 6) * (ih + 6)
                    for iw in range(3, 401, 3)
                    for ih in range(5, 401, 5)
                    if iw >= min_w
                    and ih >= min_h
                    and ((iw // 3) * (ih // 5) - blocked_sites) * 15 >= 2000
                    and max(iw + 6, ih + 6) <= 2 * min(iw + 6, ih + 6)
                )
                fp = floorplan.arrange(params, 10, 20, grid, cols, rows)
                self.assertEqual(fp.core.area, expected)
                self.assertTrue(fp.ok)

    def test_no_banks_leaves_the_whole_core_to_logic(self):
        fp = tiny(banks=0)
        self.assertEqual(fp.macros, ())
        self.assertEqual(fp.std_cells, (Rect(3, 3, 43, 53),))
        self.assertEqual(fp.core_um2, 2576.0)
        self.assertTrue(all(results(fp).values()))

    def test_an_unused_grid_slot_stays_placeable(self):
        params = replace(Params(**TINY_PARAMS), banks=5)
        fp = floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=2, rows=3)
        # Five banks in a 2 x 3 grid: the top slot of the east column is free for standard cells.
        self.assertEqual(fp.empty, Rect(17, 59, 31, 83))
        self.assertIn(Rect(17, 59, 31, 83), fp.std_cells)
        self.assertAlmostEqual(fp.keepout_area + fp.std_area, fp.inner.area)
        self.assertTrue(all(results(fp).values()), results(fp))
        self.assertAlmostEqual(fp.keepout_area, 6 * (10 + 4) * (20 + 4) - (10 + 4) * (20 + 4))

    def test_wasted_area_when_only_an_elongated_block_fits(self):
        # Three banks in one column with little logic: the core must be tall enough for the block and wide
        # enough for the aspect limit, so it holds more standard-cell area than the logic needs.
        params = replace(Params(**TINY_PARAMS), banks=3, logic_um2=100.0)
        fp = floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=1, rows=3)
        self.assertEqual(fp.core, Rect(0, 0, 39, 78))
        self.assertLess(fp.utilisation, 0.5)
        self.assertGreaterEqual(fp.std_area * 0.5, 100.0)
        self.assertTrue(fp.ok, results(fp))

    def test_a_tall_column_gets_a_wider_core_and_loses_to_a_square_grid(self):
        params = Params(**TINY_PARAMS)
        column = floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=1, rows=4)
        self.assertEqual(column.core, Rect(0, 0, 51, 102))
        self.assertLess(column.utilisation, 0.5)
        self.assertTrue(column.ok)
        self.assertEqual((self.fp.cols, self.fp.rows), (2, 2))

    def test_a_grid_that_cannot_hold_the_banks_is_refused(self):
        params = Params(**TINY_PARAMS)
        for cols, rows in ((0, 4), (2, 1), (3, 1), (4, 3)):
            with self.assertRaises(ValueError):
                floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=cols, rows=rows)


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.fp = tiny()

    def test_a_built_floorplan_passes_every_check(self):
        outcome = results(self.fp)
        self.assertEqual(len(outcome), 12)
        self.assertEqual([n for n, ok in outcome.items() if not ok], [])
        self.assertTrue(self.fp.ok)

    def test_two_overlapping_macros_fail(self):
        moved = (replace(self.fp.macros[0], y=self.fp.macros[1].y), *self.fp.macros[1:])
        outcome = results(replace(self.fp, macros=moved))
        self.assertFalse(outcome["no two macro outlines overlap"])
        self.assertFalse(outcome["no two halos overlap"])

    def test_bank_entering_its_west_channel_fails(self):
        moved = (replace(self.fp.macros[0], x=self.fp.macros[0].x - 1.5), *self.fp.macros[1:])
        self.assertFalse(results(replace(self.fp, macros=moved))["routing channels are clear of macro halos"])

    def test_shared_channel_edges_at_record_precision(self):
        channel = Rect(2630, 0, 2637.28, 10)
        self.assertFalse(channel.intersects(Rect(2637.2799999999997, 0, 2640, 10)))
        self.assertTrue(channel.intersects(Rect(2637.2799, 0, 2640, 10)))
        self.assertTrue(channel.contains(Rect(2632, 0, 2637.2800000000002, 10)))

    def test_a_macro_outside_the_core_fails(self):
        moved = (replace(self.fp.macros[0], x=200.0), *self.fp.macros[1:])
        outcome = results(replace(self.fp, macros=moved))
        self.assertFalse(outcome["every macro, halo and channel lies inside the core"])

    def test_previous_eight_bank_record_has_too_few_complete_sites(self):
        records = Path(__file__).resolve().parents[3] / "verification/records/area"
        doc = json.loads((records / "20261221T221603Z-ed6673c/area.json").read_text())
        fp = floorplan.from_doc(doc["study"]["nominal"]["eight"], Grid(*doc["tech"]["site_um"]))
        self.assertEqual(fp.placeable_sites, 128 * 3702 + 337 * 53)
        self.assertFalse(results(fp)["the standard-cell region holds the logic at the stated utilisation"])

    def test_splitting_the_free_region_through_sites_preserves_capacity(self):
        fp = tiny(banks=0)
        a = fp.inner
        std = (Rect(a.x0, a.y0, 8.5, 11.5), Rect(a.x0, 11.5, 8.5, a.y1), Rect(8.5, a.y0, a.x1, a.y1))
        self.assertEqual(replace(fp, std_cells=std).placeable_sites, 40 * 50)
        self.assertEqual(replace(fp, std_cells=std[:2]).placeable_sites, 5 * 50)

    def test_translating_inner_and_cell_region_outside_core_fails(self):
        fp = tiny(banks=0)
        for dx, dy in ((1000, 0), (0, 1000), (-1000, 0), (0, -1000)):
            with self.subTest(dx=dx, dy=dy):
                a = fp.inner
                shifted = Rect(a.x0 + dx, a.y0 + dy, a.x1 + dx, a.y1 + dy)
                outcome = results(replace(fp, inner=shifted, std_cells=(shifted,)))
                self.assertFalse(outcome["the inner box is inset by the power ring on all four sides"])

    def test_too_little_logic_area_fails(self):
        outcome = results(replace(self.fp, params=replace(self.fp.params, logic_um2=5000.0)))
        self.assertFalse(outcome["the standard-cell region holds the logic at the stated utilisation"])

    def test_wrong_bank_count_fails(self):
        outcome = results(replace(self.fp, params=replace(self.fp.params, banks=5)))
        self.assertFalse(outcome["the floorplan holds the requested number of banks"])

    def test_aspect_limit_fails_when_exceeded(self):
        params = replace(Params(**TINY_PARAMS), banks=3)
        fp = floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=1, rows=3)
        self.assertEqual(fp.core, Rect(0, 0, 48, 78))
        self.assertTrue(results(fp)["the core is within the aspect limit"])
        self.assertFalse(
            results(replace(fp, params=replace(params, max_aspect=1.5)))["the core is within the aspect limit"]
        )

    def test_a_shrunk_core_fails_the_budget(self):
        outcome = results(replace(self.fp, core=Rect(0, 0, 59, 68)))
        self.assertFalse(outcome["the area budget adds up to the core"])

    def test_outline_sum_is_reported_and_the_core_is_never_below_it(self):
        self.assertEqual(self.fp.outline_area, 800.0)
        self.assertTrue(results(self.fp)["the core is not below the sum of the macro outlines"])


class SearchTest(unittest.TestCase):
    def params(self, banks):
        return Params(**{**TINY_PARAMS, "banks": banks})

    def build(self, banks):
        return floorplan.build(self.params(banks), TINY["macro_w"], TINY["macro_h"], GRID)

    def test_core_area_is_figured_by_hand(self):
        self.assertEqual(self.build(1).core_um2, 51 * 58)
        self.assertEqual(self.build(4).core_um2, 60 * 68)
        self.assertEqual(self.build(2).core_um2, 53 * 63)

    def test_core_area_grows_with_every_bank(self):
        areas = [self.build(n).core_um2 for n in range(0, 7)]
        self.assertEqual(areas, sorted(areas))
        self.assertEqual(len(set(areas)), len(areas))
        self.assertEqual(areas, [2576.0, 2958.0, 3339.0, 3705.0, 4080.0, 4453.0, 4818.0])

    def test_largest_bank_count_under_a_bound(self):
        three = self.build(3)
        self.assertEqual((three.cols, three.rows), (3, 1))
        found = floorplan.largest_under(3800.0, self.params, TINY["macro_w"], TINY["macro_h"], GRID)
        self.assertEqual(found.banks, 3)
        self.assertEqual(found.core_um2, 3705.0)
        self.assertEqual(floorplan.largest_under(2900.0, self.params, TINY["macro_w"], TINY["macro_h"], GRID).banks, 0)
        self.assertEqual(
            floorplan.largest_under(1e9, self.params, TINY["macro_w"], TINY["macro_h"], GRID, at_most=9).banks, 9
        )


if __name__ == "__main__":
    unittest.main()
