"""The floorplan model: construction, the mechanical checks, and the search for the largest bank count."""

import unittest
from dataclasses import replace

from harness import floorplan
from harness.floorplan import Grid, Params, Rect
from tests.support import TINY, TINY_PARAMS, tiny_core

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
        self.assertEqual(self.fp.core, Rect(0, 0, 64, 64))
        self.assertEqual(self.fp.core_um2, 4096.0)
        self.assertEqual(self.fp.inner, Rect(3, 3, 61, 61))
        self.assertEqual(self.fp.keepout, Rect(3, 13, 31, 61))

    def test_every_macro_has_an_origin_and_an_orientation(self):
        self.assertEqual(
            [(m.name, m.x, m.y, m.orientation) for m in self.fp.macros],
            [
                ("bank0", 6.0, 16.0, "R0"),
                ("bank1", 6.0, 40.0, "R0"),
                ("bank2", 20.0, 16.0, "R0"),
                ("bank3", 20.0, 40.0, "R0"),
            ],
        )
        self.assertEqual(self.fp.macro_rect("bank1"), Rect(6, 40, 16, 60))

    def test_gaps_between_outlines(self):
        # gap = halo + channel + halo
        self.assertEqual(self.fp.gap, 4.0)
        self.assertEqual(self.fp.macros[1].y - self.fp.macro_rect("bank0").y1, 4.0)

    def test_halos_and_channels(self):
        self.assertEqual(self.fp.halo_rect("bank0"), Rect(5, 15, 17, 37))
        self.assertEqual(
            sorted(self.fp.channels),
            sorted(
                [
                    Rect(3, 13, 5, 37),
                    Rect(5, 13, 17, 15),
                    Rect(3, 37, 5, 61),
                    Rect(5, 37, 17, 39),
                    Rect(17, 13, 19, 37),
                    Rect(19, 13, 31, 15),
                    Rect(17, 37, 19, 61),
                    Rect(19, 37, 31, 39),
                ]
            ),
        )

    def test_standard_cell_region_and_utilisation(self):
        self.assertEqual(self.fp.std_cells, (Rect(31, 3, 61, 61), Rect(3, 3, 31, 13)))
        self.assertEqual(self.fp.std_area, 2020.0)
        self.assertAlmostEqual(self.fp.utilisation, 1000.0 / 2020.0)

    def test_the_budget_adds_up_to_the_core(self):
        self.assertAlmostEqual(self.fp.ring_area + self.fp.keepout_area + self.fp.std_area, self.fp.core_um2)
        self.assertAlmostEqual(self.fp.macro_area, 4 * 10 * 20)
        self.assertAlmostEqual(self.fp.halo_area + self.fp.channel_area + self.fp.macro_area, self.fp.keepout_area)
        self.assertAlmostEqual(self.fp.ring_area, 64 * 64 - 58 * 58)

    def test_banks_split_between_the_two_memories(self):
        self.assertEqual(self.fp.sides, {"isram": ["bank0", "bank1"], "dsram": ["bank2", "bank3"]})
        self.assertEqual(len(tiny(banks=5).sides["isram"]), 3)
        self.assertEqual(len(tiny(banks=5).sides["dsram"]), 2)

    def test_core_snaps_up_to_the_site_and_row_grid(self):
        fp = floorplan.build(Params(**TINY_PARAMS), TINY["macro_w"], TINY["macro_h"], Grid(0.48, 3.78))
        self.assertEqual((self.fp.keepout.width, self.fp.keepout.height), (fp.keepout.width, fp.keepout.height))
        self.assertAlmostEqual(fp.inner.width, 121 * 0.48)
        self.assertAlmostEqual(fp.inner.height, 16 * 3.78)
        self.assertGreaterEqual(fp.inner.area, 1000.0 / 0.5 + fp.keepout_area)

    def test_no_banks_leaves_the_whole_core_to_logic(self):
        fp = tiny(banks=0)
        self.assertEqual(fp.macros, ())
        self.assertEqual(fp.std_cells, (Rect(3, 3, 48, 48),))
        self.assertEqual(fp.core_um2, 2601.0)
        self.assertTrue(all(results(fp).values()))

    def test_an_unused_grid_slot_stays_placeable(self):
        params = replace(Params(**TINY_PARAMS), banks=5)
        fp = floorplan.arrange(params, TINY["macro_w"], TINY["macro_h"], GRID, cols=2, rows=3)
        # Five banks in a 2 x 3 grid: the top slot of the east column is free for standard cells.
        self.assertEqual(fp.empty, Rect(17, 51, 31, 75))
        self.assertIn(Rect(17, 51, 31, 75), fp.std_cells)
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
        self.assertEqual(len(outcome), 10)
        self.assertEqual([n for n, ok in outcome.items() if not ok], [])
        self.assertTrue(self.fp.ok)

    def test_two_overlapping_macros_fail(self):
        moved = (replace(self.fp.macros[0], y=self.fp.macros[1].y), *self.fp.macros[1:])
        outcome = results(replace(self.fp, macros=moved))
        self.assertFalse(outcome["no two macro outlines overlap"])
        self.assertFalse(outcome["no two halos overlap"])

    def test_a_macro_outside_the_core_fails(self):
        moved = (replace(self.fp.macros[0], x=200.0), *self.fp.macros[1:])
        outcome = results(replace(self.fp, macros=moved))
        self.assertFalse(outcome["every macro, halo and channel lies inside the core"])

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
        outcome = results(replace(self.fp, core=Rect(0, 0, 63, 64)))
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
        self.assertEqual(self.build(1).core_um2, tiny_core(1, cols=1, rows=1)[2])
        self.assertEqual(self.build(4).core_um2, tiny_core(4)[2])
        self.assertEqual(self.build(2).core_um2, tiny_core(2, cols=2, rows=1)[2])

    def test_core_area_grows_with_every_bank(self):
        areas = [self.build(n).core_um2 for n in range(0, 7)]
        self.assertEqual(areas, sorted(areas))
        self.assertEqual(len(set(areas)), len(areas))
        self.assertEqual(areas, [2601.0, 3025.0, 3364.0, 3721.0, 4096.0, 4484.0, 4836.0])

    def test_largest_bank_count_under_a_bound(self):
        three = self.build(3)
        self.assertEqual((three.cols, three.rows), (3, 1))
        found = floorplan.largest_under(3800.0, self.params, TINY["macro_w"], TINY["macro_h"], GRID)
        self.assertEqual(found.banks, 3)
        self.assertEqual(found.core_um2, 3721.0)
        self.assertEqual(floorplan.largest_under(3000.0, self.params, TINY["macro_w"], TINY["macro_h"], GRID).banks, 0)
        self.assertEqual(
            floorplan.largest_under(1e9, self.params, TINY["macro_w"], TINY["macro_h"], GRID, at_most=9).banks, 9
        )


if __name__ == "__main__":
    unittest.main()
