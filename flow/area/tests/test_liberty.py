"""The Liberty reader: cell areas and latch declarations."""

import unittest

from harness import liberty
from tests.support import LIBERTY


class AreasTest(unittest.TestCase):
    def test_area_per_cell(self):
        self.assertEqual(
            liberty.cell_areas(LIBERTY),
            {"sg13g2_inv_1": 5.4432, "sg13g2_mux2_1": 9.072, "sg13g2_dllrq_1": 29.0304, "sg13g2_dlhq_1": 30.8448},
        )

    def test_no_area_is_an_error(self):
        with self.assertRaises(liberty.LibertyError):
            liberty.cell_areas('library ("x") { cell ("a") { area : 1; } cell ("b") { pin (P) {} } }')


class LatchesTest(unittest.TestCase):
    def test_latch_cells_with_their_enable_polarity_and_pins(self):
        latches = liberty.latches(LIBERTY)
        self.assertEqual(latches["sg13g2_dllrq_1"].enable, "!GATE_N")
        self.assertEqual(latches["sg13g2_dllrq_1"].data_in, "D")
        self.assertEqual(latches["sg13g2_dllrq_1"].pins, ("Q", "D", "GATE_N", "RESET_B"))
        self.assertEqual(latches["sg13g2_dlhq_1"].enable, "GATE")
        self.assertEqual(len(latches), 2)

    def test_polarity(self):
        latches = liberty.latches(LIBERTY)
        self.assertEqual(latches["sg13g2_dllrq_1"].polarity, "negative")
        self.assertEqual(latches["sg13g2_dlhq_1"].polarity, "positive")


if __name__ == "__main__":
    unittest.main()
