import unittest

import cve2par
import netlist

GOOD = r"""
module t (clk_i, en, d, q, q2);
  sg13g2_tiehi th (.L_HI(one));
  sg13g2_buf_1 cb0 (.A(clk_i),
    .X(clk_root));
  sg13g2_dllrq_1 lat (.D(en_d), .GATE_N(clk_root), .Q(en_q), .RESET_B(one));
  sg13g2_and3_1 enbuf (.A(en), .B(en), .C(en), .X(en_d));
  sg13g2_and2_1 gate (.A(en_q), .B(clk_root), .X(gclk));
  sg13g2_buf_1 cb1 (.A(gclk), .X(\gclk_leaf[0] ));
  sg13g2_dfrbpq_1 r0 (.CLK(\gclk_leaf[0] ), .D(d), .RESET_B(one), .Q(q));
  sg13g2_dfrbpq_1 r1 (.CLK(clk_root), .D(d), .RESET_B(one), .Q(q2));
  sg13g2_nand2_1 n1 (.A(q), .B(d), .Y(y1));
  sg13g2_nor2_1 n2 (.A(q2), .B(d), .Y(y2));
endmodule
"""


class ClockTrace(unittest.TestCase):
    def domains(self, text):
        return netlist.Netlist(text).clock_domains("clk_i")

    def test_gated_and_free_registers_are_separated(self):
        out = self.domains(GOOD)
        self.assertEqual(out["registers"], {"gated": 1, "free": 1, "other": 0})
        self.assertEqual(out["gate"]["and"], "gate")

    def test_register_clocked_by_logic_is_reported(self):
        out = self.domains(GOOD.replace(".CLK(clk_root)", ".CLK(y1)"))
        self.assertEqual(out["registers"]["other"], 1)
        self.assertEqual(out["other_sample"], ["r1"])

    def test_inverted_clock_is_not_accepted_as_gated(self):
        text = GOOD.replace("sg13g2_buf_1 cb1 (.A(gclk), .X(", "sg13g2_inv_1 cb1 (.A(gclk), .Y(")
        self.assertEqual(self.domains(text)["registers"]["other"], 1)

    def test_open_reset_on_the_latch_fails(self):
        with self.assertRaisesRegex(ValueError, "RESET_B"):
            self.domains(GOOD.replace(".Q(en_q), .RESET_B(one)", ".Q(en_q), .RESET_B()"))

    def test_undriven_latch_data_fails(self):
        with self.assertRaisesRegex(ValueError, "data pin"):
            self.domains(GOOD.replace("sg13g2_and3_1 enbuf (.A(en), .B(en), .C(en), .X(en_d));", ""))


class Faults(unittest.TestCase):
    def test_swap_changes_exactly_two_nets(self):
        out, what = netlist.swap_signal_nets(GOOD)
        self.assertIn("n1", what)
        cells = netlist.instances(out)
        self.assertEqual((cells["n1"][1]["A"], cells["n2"][1]["A"]), ("q2", "q"))
        self.assertEqual(cells["n1"][1]["B"], "d")


class PulseWidth(unittest.TestCase):
    def test_split_by_domain(self):
        report = ("Pin  Width Width Slack\n"
                  "r1/CLK (low)    0.22    9.90    9.68 (MET)\n"
                  "a/r0/CLK (high)    0.18    0.10    -0.08 (VIOLATED)\n")
        out = netlist.pulse_width(report, {"r1"})
        self.assertEqual((out["ungated"]["checks"], out["ungated"]["violations"]), (1, 0))
        self.assertEqual((out["gated"]["violations"], out["gated"]["worst_slack_ns"]), (1, -0.08))


class Def(unittest.TestCase):
    def test_geometry(self):
        out = netlist.def_geometry(
            "UNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 30000 30000 ) ;\n"
            "ROW ROW_0 CoreSite 10000 10000 N DO 20 BY 1 STEP 480 0 ;\n"
            "ROW ROW_1 CoreSite 10000 13780 FS DO 20 BY 1 STEP 480 0 ;\n"
            "COMPONENTS 2 ;\n - a sg13g2_inv_1 + PLACED ( 0 0 ) N ;\n - b sg13g2_fill_1 ;\nEND COMPONENTS\n")
        self.assertEqual(out["die_um"], [0, 0, 30, 30])
        self.assertEqual(out["core_um"], [10, 10, 19.6, 17.56])
        self.assertEqual(out["components"], {"sg13g2_inv_1": 1, "sg13g2_fill_1": 1})


class ToolVersions(unittest.TestCase):
    def responses(self, drc="a", listing="a", sta="or1"):
        return {
            "drc": {"provenance": {"klt_version": "a"}},
            "drc-rules": {"provenance": {"klt_version": listing}},
            "drc-fault": {"provenance": {"klt_version": drc}},
            "sta-response": {"provenance": {"klt_version": "a"}, "engine": "openroad", "engine_version": sta},
            "synthesize": {"provenance": {"klt_version": "a"}, "engine": "yosys", "engine_version": "y"},
            "faults": {},
        }

    def test_one_build_is_recorded_per_artifact(self):
        out = cve2par.tool_versions(self.responses(), "s", "or1")
        self.assertEqual((out["klt"], out["openroad"], out["yosys"], out["sv2v"]), ("a", "or1", "y", "s"))
        self.assertEqual(out["klt_by_artifact"]["drc-fault"], "a")

    def test_mixed_builds_are_refused(self):
        for change in ({"drc": "b"}, {"listing": "b"}, {"listing": None}, {"sta": "or2"}):
            with self.subTest(change), self.assertRaises(SystemExit):
                cve2par.tool_versions(self.responses(**change), "s", "or1")


class DeckCoverage(unittest.TestCase):
    listing = {"rules": [{"id": "a"}, {"id": "b"}]}

    def check(self, checked, skipped=(), **extra):
        response = {"coverage": {"checked": list(checked), "rules_skipped": list(skipped)}, **extra}
        cve2par.check_deck_coverage(response, self.listing)

    def test_every_rule_completed(self):
        self.check(["a", "b"])
        self.check(["a"], skipped=["b"])  # evaluated, input layer absent

    def test_partial_runs_are_refused(self):
        for kwargs in ({"checked": ["a"]}, {"checked": ["a", "b", "c"]},
                       {"checked": ["a", "b"], "rule_selection": {"subset": True}}):
            with self.subTest(kwargs), self.assertRaises(SystemExit):
                self.check(**kwargs)


if __name__ == "__main__":
    unittest.main()
