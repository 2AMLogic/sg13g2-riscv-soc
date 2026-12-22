"""The LEF reader: macro outline, pin geometry, obstructions, and the site and layer table."""

import unittest

from harness import lef
from tests.support import MACRO_LEF, TECH_LEF


class MacroTest(unittest.TestCase):
    def setUp(self):
        self.macro = lef.parse_macros(MACRO_LEF)["macro"]

    def test_outline_class_and_origin(self):
        self.assertEqual(self.macro.name, "macro")
        self.assertEqual((self.macro.width, self.macro.height), (417.88, 616.395))
        self.assertEqual(self.macro.area, 417.88 * 616.395)
        self.assertEqual(self.macro.klass, "BLOCK")
        self.assertEqual(self.macro.origin, (0.0, 0.0))

    def test_pin_geometry_and_attributes(self):
        pin = self.macro.pin("A[0]")
        self.assertEqual((pin.direction, pin.use), ("INPUT", "SIGNAL"))
        self.assertEqual(pin.layers, ("Metal2",))
        self.assertEqual(pin.rects, ((0.0, 8.71, 0.5, 9.21),))
        self.assertEqual(self.macro.pin("VDD").use, "POWER")
        self.assertEqual(self.macro.pin("Q[3]").direction, "OUTPUT")
        self.assertEqual(len(self.macro.pins), 4)

    def test_edges_a_pin_sits_on(self):
        self.assertEqual(lef.edges(self.macro, self.macro.pin("A[0]")), ("W",))
        self.assertEqual(lef.edges(self.macro, self.macro.pin("Q[3]")), ("S",))
        self.assertEqual(lef.edges(self.macro, self.macro.pin("FAR")), ())

    def test_pins_by_edge(self):
        self.assertEqual(
            lef.pins_by_edge(self.macro),
            {"W": ["A[0]", "VDD"], "S": ["Q[3]"]},
        )

    def test_obstructions(self):
        layers = {o.layer: o for o in self.macro.obstructions}
        self.assertEqual(sorted(layers), ["Metal1", "TopMetal1"])
        self.assertEqual(layers["Metal1"].rects, ((0.045, 0.92, 414.43, 616.395),))
        self.assertEqual(layers["TopMetal1"].polygons, (((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),))


class TechTest(unittest.TestCase):
    def test_sites_and_routing_layers(self):
        tech = lef.parse_tech(TECH_LEF)
        self.assertEqual(tech.grid, 0.005)
        self.assertEqual(tech.sites, {"CoreSite": (0.48, 3.78)})
        self.assertEqual(
            tech.layers["TopMetal2"],
            lef.Layer("ROUTING", "HORIZONTAL", 4.0, 2.0),
        )
        self.assertEqual(tech.layers["Metal1"].pitch, 0.42)
        self.assertNotIn("Via1", tech.layers)
        self.assertEqual(lef.parse_sites(TECH_LEF), {"CoreSite": (0.48, 3.78)})
        self.assertEqual(lef.parse_sites(MACRO_LEF), {})

    def test_width_comes_from_the_layer_declaration(self):
        rules = {
            "minimum cut": "MINIMUMCUT 2 WIDTH 1.4 ;",
            "spacing table": """SPACINGTABLE PARALLELRUNLENGTH 0.0 50.0
                                  WIDTH 0.0 2.0 2.0
                                  WIDTH 5.0 2.0 5.0 ;""",
            "quoted property": 'PROPERTY example "rule ; WIDTH 7 ;" ;',
        }
        for name, rule in rules.items():
            with self.subTest(rule=name):
                tech = lef.parse_tech(f"""LAYER M
                    TYPE ROUTING ; DIRECTION HORIZONTAL ; PITCH 0.42 ;
                    {rule}
                    WIDTH 0.20 ;
                    {rule}
                END M""")
                self.assertEqual(tech.layers["M"], lef.Layer("ROUTING", "HORIZONTAL", 0.42, 0.20))

    def test_sites_of_a_cell_lef_next_to_its_macros(self):
        cells = "SITE CoreSite\n  CLASS CORE ;\n  SIZE 0.48 BY 3.78 ;\nEND CoreSite\n" + MACRO_LEF
        self.assertEqual(lef.parse_sites(cells), {"CoreSite": (0.48, 3.78)})
        self.assertEqual(list(lef.parse_macros(cells)), ["macro"])


if __name__ == "__main__":
    unittest.main()
