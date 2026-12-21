"""The gate-level netlist reader: instances per module, areas rolled up the hierarchy, black boxes."""

import unittest

from harness import liberty, netlist
from tests.support import LIBERTY, NETLIST


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.modules = netlist.parse(NETLIST)

    def test_module_names_and_base_names(self):
        self.assertEqual(
            sorted(m.name for m in self.modules.values()),
            [
                "$paramod$0cf35f836c805cd8a66825f2e6c87ea0b457a689\\sub",
                "$paramod$8518f471a2788739793c031051d6204ba3212c43\\cve2_core",
                "$paramod$8518f471a2788739793c031051d6204ba3212c43\\leaf",
                "$paramod$f6f02fd34e9f29858b48f8801716484228d8e50a\\cve2_counter",
                "top",
            ],
        )
        core = self.modules["$paramod$8518f471a2788739793c031051d6204ba3212c43\\cve2_core"]
        self.assertEqual(core.base, "cve2_core")
        self.assertEqual(self.modules["top"].base, "top")

    def test_instances_with_types_and_names(self):
        # A parameterised module is written with a leading backslash where it is instantiated; an instance
        # yosys renamed after its generate scope keeps the dot in its name.
        self.assertEqual(
            [(c.type, c.name) for c in self.modules["top"].cells],
            [
                ("sg13g2_inv_1", "_1_"),
                ("$paramod$0cf35f836c805cd8a66825f2e6c87ea0b457a689\\sub", "u_sub"),
                ("soc_sram_i", "g_isram_1rw.u_ram"),
            ],
        )
        self.assertEqual(len(self.modules["$paramod$8518f471a2788739793c031051d6204ba3212c43\\leaf"].cells), 1)
        # yosys folds a generate loop into an escaped instance name, brackets and all; the escape is
        # not part of the name
        self.assertEqual(
            [(c.type, c.name) for c in self.modules["$paramod$0cf35f836c805cd8a66825f2e6c87ea0b457a689\\sub"].cells][
                -1
            ],
            (
                "$paramod$f6f02fd34e9f29858b48f8801716484228d8e50a\\cve2_counter",
                "gen_cntrs[0].gen_imp.mcounters_variable_i",
            ),
        )


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.areas = liberty.cell_areas(LIBERTY)
        self.tree = netlist.area_tree(netlist.parse(NETLIST), self.areas, "top")

    def test_own_and_rolled_up_area(self):
        # top: one inverter; sub: one mux + leaf's inverter.
        self.assertAlmostEqual(self.tree.own_um2, 5.4432)
        sub = self.tree.child("u_sub")
        self.assertAlmostEqual(sub.own_um2, 9.072)
        self.assertAlmostEqual(sub.total_um2, 9.072 + 5.4432)
        self.assertAlmostEqual(self.tree.total_um2, 5.4432 + 9.072 + 5.4432)

    def test_paths_and_counts(self):
        self.assertEqual(
            [n.path for n in self.tree.walk()],
            ["", "u_sub", "u_sub.u_leaf", "u_sub.gen_cntrs[0].gen_imp.mcounters_variable_i", "g_isram_1rw.u_ram"],
        )
        self.assertEqual(self.tree.child("u_sub.gen_cntrs[0].gen_imp.mcounters_variable_i").base, "cve2_counter")
        self.assertEqual(self.tree.child("g_isram_1rw.u_ram").path, "g_isram_1rw.u_ram")
        self.assertEqual(self.tree.child("u_sub.u_leaf").base, "leaf")
        self.assertEqual(self.tree.count("sg13g2_inv_1"), 2)
        self.assertEqual(
            self.tree.instance_count, 4
        )  # leaf cells: 2 inverters, 1 mux, 1 black box; module instances are not cells

    def test_black_boxes_and_unknown_types(self):
        self.assertEqual(self.tree.blackboxes, {})
        self.assertEqual(self.tree.child("g_isram_1rw.u_ram").blackboxes, {"soc_sram_i": 1})
        self.assertEqual(self.tree.blackbox_count("soc_sram_i"), 1)
        self.assertEqual(self.tree.blackbox_count("sg13g2_inv_1"), 0)
        self.assertEqual(self.tree.unknown_types(), ["soc_sram_i"])
        self.assertEqual(self.tree.child("g_isram_1rw.u_ram").is_blackbox, True)
        self.assertEqual(self.tree.child("g_isram_1rw.u_ram").total_um2, 0.0)


if __name__ == "__main__":
    unittest.main()
