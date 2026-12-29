"""The structural report against the accepted findings: dead reads, the named acceptance, and what still fails."""

import copy
import json
import unittest
from pathlib import Path

from harness import liberty, measure, structural
from harness.structural import NET, PIN
from tests.support import LIBERTY

CS = "$paramod$eaa9894ddb8308fab98cda78b50cc933c72255b5\\cve2_cs_registers"
FIFO = "$paramod\\cve2_fetch_fifo\\NUM_REQS=32'00000000000000000000000000000010"
LATCH = {"cell": "sg13g2_dllrq_1", "enable": "GATE_N", "data": "D", "q": "Q"}
DECLARED = liberty.latches(LIBERTY)["sg13g2_dllrq_1"]

# The netlist shapes behind the eight findings, as `write_verilog` writes them.
FINDINGS_NETLIST = """module cve2_clock_gate(clk_i, en_i, scan_cg_en_i, clk_o);
  input clk_i;
  wire clk_i;
  input en_i;
  wire en_i;
  input scan_cg_en_i;
  wire scan_cg_en_i;
  output clk_o;
  wire clk_o;
  wire clk_en;
  sg13g2_and2_1 _2_ (
    .A(clk_i),
    .B(clk_en),
    .X(clk_o)
  );
  sg13g2_dllrq_1 _3_ (
    .D(en_i),
    .GATE_N(clk_i),
    .Q(clk_en)
  );
endmodule

module \\$CS(clk_i, mhpmcounter_we_o);
  input clk_i;
  wire clk_i;
  output mhpmcounter_we_o;
  wire mhpmcounter_we_o;
  wire [12:0] mhpmcounter_we;
  wire [12:0] mhpmcounterh_we;
  wire unused_mhpmcounter_we_1;
  wire unused_mhpmcounterh_we_1;
  sg13g2_or2_1 _1_ (
    .A(mhpmcounter_we[3]),
    .B(mhpmcounterh_we[3]),
    .X(mhpmcounter_we_o)
  );
  assign unused_mhpmcounterh_we_1 = mhpmcounterh_we[1];
  assign unused_mhpmcounter_we_1 = mhpmcounter_we[1];
endmodule

module \\$FIFO(in_rdata_i, out_rdata_o);
  input [31:0] in_rdata_i;
  wire [31:0] in_rdata_i;
  output [31:0] out_rdata_o;
  wire [31:0] out_rdata_o;
  wire [95:0] rdata_d;
  wire [31:0] rdata_unaligned;
  assign rdata_unaligned[31:16] = rdata_d[15:0];
  assign rdata_d[95:64] = in_rdata_i;
  assign out_rdata_o = rdata_d[95:64];
endmodule

module cve2_if_stage(branch_target_ex_i, addr_o);
  input [31:0] branch_target_ex_i;
  wire [31:0] branch_target_ex_i;
  output [31:0] addr_o;
  wire [31:0] addr_o;
  wire [31:0] fetch_addr_n;
  wire unused_fetch_addr_n0;
  assign addr_o = { fetch_addr_n[31:1], 1'b0 };
  assign fetch_addr_n = branch_target_ex_i;
  assign unused_fetch_addr_n0 = fetch_addr_n[0];
endmodule

module cve2_load_store_unit(data_rdata_i, lsu_rdata_o);
  input [31:0] data_rdata_i;
  wire [31:0] data_rdata_i;
  output [31:0] lsu_rdata_o;
  wire [31:0] lsu_rdata_o;
  wire [31:0] rdata_h_ext;
  wire [31:0] rdata_b_ext;
  wire [31:0] rdata_w_ext;
  assign rdata_b_ext[31:9] = { 23{rdata_b_ext[8]} };
  assign rdata_h_ext[31:17] = { 15{rdata_h_ext[16]} };
  assign rdata_b_ext[7:0] = data_rdata_i[7:0];
  assign rdata_h_ext[15:0] = data_rdata_i[15:0];
  assign lsu_rdata_o = rdata_w_ext;
endmodule

module cve2_prefetch_buffer(instr_addr_o);
  output [31:0] instr_addr_o;
  wire [31:0] instr_addr_o;
  wire [31:0] instr_addr;
  wire [31:0] stored_addr_d;
  assign instr_addr[31:2] = instr_addr_o[31:2];
  assign stored_addr_d = { instr_addr_o[31:2], instr_addr[1:0] };
endmodule
""".replace("$CS", CS).replace("$FIFO", FIFO)

INV = "sg13g2_inv_1 _1_ (\n    .A(%s),\n    .Y(y)\n  );"


def finding(kind, module, name, bits=(), **extra):
    return {"kind": kind, "module": module, "port" if kind == PIN else "net": name, "bits": list(bits), **extra}


THE_EIGHT = [
    finding(PIN, "cve2_clock_gate", "RESET_B", cell="sg13g2_dllrq_1", instance="_3_", line=9),
    finding(NET, CS, "mhpmcounter_we", [1], line=1),
    finding(NET, CS, "mhpmcounterh_we", [1], line=1),
    finding(NET, FIFO, "rdata_d", range(16), line=1),
    finding(NET, "cve2_if_stage", "fetch_addr_n", [0], line=1),
    finding(NET, "cve2_load_store_unit", "rdata_b_ext", [8], line=1),
    finding(NET, "cve2_load_store_unit", "rdata_h_ext", [16], line=1),
    finding(NET, "cve2_prefetch_buffer", "instr_addr", [0, 1], line=1),
]


def report(findings=THE_EIGHT, **overrides):
    block = {
        "latches": 0,
        "expected_latches": 0,
        "unexpected_latches": 0,
        "comb_loops": 0,
        "multi_driven": 0,
        "open_input_pins": sum(f["kind"] == PIN for f in findings),
        "undriven_nets": sum(f["kind"] == NET for f in findings),
        "unchecked_cells": ["soc_sram_i"],
        "open_inputs": copy.deepcopy(findings),
        "has_critical": bool(findings),
    }
    block.update(overrides)
    return block


def judge(block, text=FINDINGS_NETLIST, **overrides):
    args = {
        "latch": LATCH,
        "declared": DECLARED,
        "unchecked": ["soc_sram_i"],
        "accepted": structural.ACCEPTED,
        **overrides,
    }
    return structural.verdict(block, text, **args)


def dead(body, net, bits):
    return structural.dead_reads(f"module m{body}\nendmodule\n", "m", net, bits)


class DeadReadsTest(unittest.TestCase):
    def test_a_lint_silencer_is_dead(self):
        ok, evidence = dead(
            """(a);
  input a;
  wire a;
  wire [12:0] w;
  wire unused_w_1;
  assign unused_w_1 = w[1];""",
            "w",
            [1],
        )
        self.assertEqual((ok, evidence), (True, "read only by `unused_w_1`, which nothing reads"))

    def test_a_part_select_feeding_an_unread_concat_is_dead(self):
        ok, evidence = dead(
            """(a);
  input [31:0] a;
  wire [31:0] a;
  wire [95:0] d;
  wire [31:0] u;
  assign u[31:16] = d[15:0];
  assign d[95:64] = a;""",
            "d",
            range(16),
        )
        self.assertEqual((ok, evidence), (True, "read only by `u[31:16]`, which nothing reads"))

    def test_a_sign_extension_chain_is_dead(self):
        ok, evidence = dead(
            """(a);
  input a;
  wire a;
  wire y;
  wire [31:0] e;
  assign e[31:9] = { 23{e[8]} };
  """ + INV % "a",
            "e",
            [8],
        )
        self.assertEqual((ok, evidence), (True, "read only by `e[31:9]`, which nothing reads"))

    def test_a_bit_read_by_a_cell_is_not_dead(self):
        ok, evidence = dead(
            """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] w;
  """ + INV % "w[2]",
            "w",
            [2],
        )
        self.assertEqual((ok, evidence), (False, "read by a cell or a module port"))

    def test_a_bit_read_through_a_chain_of_assigns_is_not_dead(self):
        ok, evidence = dead(
            """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] w;
  wire a1;
  wire a2;
  assign a1 = w[1];
  assign a2 = a1;
  """ + INV % "a2",
            "w",
            [1],
        )
        self.assertEqual((ok, evidence), (False, "read by `a1`, which reaches a cell or a module port"))

    def test_a_bit_feeding_a_module_output_is_not_dead(self):
        ok, evidence = dead(
            """(a, o);
  input a;
  wire a;
  output [3:0] o;
  wire [3:0] o;
  wire [3:0] w;
  assign o[3] = w[0];""",
            "w",
            [0],
        )
        self.assertEqual((ok, evidence), (False, "read by `o[3]`, which reaches a cell or a module port"))

    def test_only_the_bits_of_the_target_that_are_read_count(self):
        head = """(a, o);
  input [31:0] a;
  wire [31:0] a;
  output [31:0] o;
  wire [31:0] o;
  wire [31:0] w;
  wire [31:0] t;
  assign t[31:16] = w[15:0];
  assign t[15:0] = a[15:0];
  """
        self.assertFalse(dead(head + "assign o = t;", "w", range(16))[0])
        self.assertTrue(dead(head + "assign o = { 16'h0000, t[15:0] };", "w", range(16))[0])

    def test_a_concatenation_pairs_its_bits_and_skips_constants(self):
        head = """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] s;
  wire [1:0] w;
  assign s = { 2'b00, w[1:0] };
  """
        self.assertEqual(dead(head + INV % "s[3]", "w", [0, 1]), (True, "read only by `s[1:0]`, which nothing reads"))
        self.assertFalse(dead(head + INV % "s[0]", "w", [0])[0])
        self.assertTrue(dead(head + INV % "s[1]", "w", [0])[0])

    def test_a_replication_and_an_inversion_still_read_the_bit(self):
        head = """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] w;
  wire [7:0] r;
  wire n;
  assign r = { 8{w[3]} };
  assign n = ~w[0];
  """
        reaches = "which reaches a cell or a module port"
        self.assertEqual(dead(head + INV % "r[5]", "w", [3]), (False, f"read by `r`, {reaches}"))
        self.assertTrue(dead(head + INV % "r[5]", "w", [0])[0])
        self.assertEqual(dead(head + INV % "n", "w", [0]), (False, f"read by `n`, {reaches}"))

    def test_an_expression_the_reader_does_not_parse_is_taken_whole(self):
        ok, evidence = dead(
            """(a, o);
  input a;
  wire a;
  output o;
  wire o;
  wire [1:0] w;
  wire q;
  assign q = a ? w[1] : a;
  assign o = q;""",
            "w",
            [1],
        )
        self.assertEqual((ok, evidence), (False, "read through an assign"))

    def test_an_assign_with_unequal_widths_is_taken_whole(self):
        ok, evidence = dead(
            """(o);
  output o;
  wire [1:0] w;
  wire [3:0] extended;
  wire unused_w_0;
  assign extended = w;
  assign o = extended[0];
  assign unused_w_0 = w[0];""",
            "w",
            [0],
        )
        self.assertEqual((ok, evidence), (False, "read through an assign"))

    def test_an_ascending_range_keeps_its_declared_direction(self):
        head = """(a, o);
  input a;
  wire a;
  output [0:1] o;
  wire [0:1] o;
  wire [1:0] w;
  wire unused_w_0;
  assign w[1] = a;
  assign unused_w_0 = w[0];
  assign o[0] = a;
  """
        for live in ("assign o[1] = w[0];", "assign o[0:1] = { a, w[0] };", "assign o = { a, w[0] };"):
            with self.subTest(live=live):
                ok, evidence = dead(head + live, "w", [0])
                self.assertEqual((ok, evidence), (False, "read by `o[1]`, which reaches a cell or a module port"))
        ok, evidence = dead(head + "assign o[1] = a;", "w", [0])
        self.assertEqual((ok, evidence), (True, "read only by `unused_w_0`, which nothing reads"))

    def test_a_range_the_reader_does_not_parse_is_not_evidence(self):
        ok, evidence = dead(
            """(a, o);
  input a;
  wire a;
  output [-1:0] o;
  wire [1:0] w;
  wire unused_w_0;
  assign unused_w_0 = w[0];""",
            "w",
            [0],
        )
        self.assertFalse(ok)
        self.assertIn("cannot take", evidence)

    def test_an_escaped_identifier_is_one_name(self):
        head = """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] w;
  wire \\gen_cntrs[0].unused ;
  assign \\gen_cntrs[0].unused = w[2];
  """
        self.assertTrue(dead(head, "w", [2])[0])
        self.assertFalse(dead(head + INV % "\\gen_cntrs[0].unused", "w", [2])[0])

    def test_a_whole_wire_connection_reads_every_bit(self):
        ok, evidence = dead(
            """(a);
  input a;
  wire a;
  wire y;
  wire [3:0] w;
  sg13g2_mux2_1 _1_ (
    .A0(w),
    .A1(a),
    .S(a),
    .Z(y)
  );""",
            "w",
            [3],
        )
        self.assertEqual((ok, evidence), (False, "read by a cell or a module port"))

    def test_a_net_with_no_reader_it_can_name_is_not_dead(self):
        ok, evidence = dead("(a);\n  input a;\n  wire a;\n  wire [3:0] w;", "w", [2])
        self.assertEqual((ok, evidence), (False, "no reader found for a net klt reports as read"))

    def test_a_module_the_netlist_lacks(self):
        text = "module m(a);\n  input a;\nendmodule\n"
        self.assertEqual(structural.dead_reads(text, "other", "w", [0]), (False, "module other is not in the netlist"))


class VerdictTest(unittest.TestCase):
    def test_the_eight_findings_pass_by_name_with_their_evidence(self):
        verdict = judge(report())
        self.assertTrue(verdict["ok"], verdict["detail"])
        self.assertEqual((verdict["detail"], len(verdict["accepted"])), ("8 findings accepted by name", 8))
        reset = verdict["accepted"][0]
        self.assertEqual(
            (reset["base"], reset["port"], reset["evidence"]),
            ("cve2_clock_gate", "RESET_B", "the pin the latch map leaves open on `sg13g2_dllrq_1`"),
        )
        self.assertIn("#5", reset["reason"])
        self.assertEqual(
            verdict["accepted"][3]["evidence"], "read only by `rdata_unaligned[31:16]`, which nothing reads"
        )

    def test_a_clean_report_passes_with_nothing_accepted(self):
        verdict = judge(report([]), accepted=())
        self.assertEqual((verdict["ok"], verdict["detail"]), (True, "0 findings accepted by name"))

    def test_a_new_or_different_finding_fails(self):
        for other in (
            finding(NET, "cve2_prefetch_buffer", "instr_addr", [2]),
            finding(NET, "cve2_prefetch_buffer", "instr_addr", [1]),
            finding(NET, "cve2_prefetch_buffer", "other_addr", [0, 1]),
            finding(NET, "cve2_if_stage", "instr_addr", [0, 1]),
            finding(PIN, "cve2_prefetch_buffer", "instr_addr", [0, 1]),
            finding(NET, "cve2_clock_gate", "RESET_B"),
            finding(PIN, "cve2_clock_gate", "D", cell="sg13g2_dllrq_1"),
            finding(PIN, "cve2_if_stage", "RESET_B", cell="sg13g2_dllrq_1"),
        ):
            with self.subTest(finding=other):
                verdict = judge(report([*THE_EIGHT, other]))
                self.assertFalse(verdict["ok"])
                self.assertTrue(any("is not accepted" in r for r in verdict["rejected"]), verdict["rejected"])
        self.assertEqual(len(judge(report(THE_EIGHT[:7]))["accepted"]), 7)

    def test_a_finding_outside_the_table_of_this_run_fails(self):
        verdict = judge(report(), accepted=())
        self.assertEqual(len(verdict["rejected"]), 8)
        self.assertFalse(verdict["ok"])

    def test_an_undriven_bit_that_becomes_live_fails(self):
        text = FINDINGS_NETLIST.replace(".A(mhpmcounter_we[3]),", ".A(mhpmcounter_we[1]),")
        verdict = judge(report(), text)
        self.assertEqual(
            verdict["rejected"],
            [
                "undriven_net cve2_cs_registers.mhpmcounter_we[1] no longer carries its evidence: "
                "read by a cell or a module port"
            ],
        )
        self.assertEqual(len(verdict["accepted"]), 7)

    def test_the_open_pin_must_be_the_latch_maps_own(self):
        other_map = {"cell": "sg13g2_dlhrq_1", "enable": "GATE", "data": "D", "q": "Q"}
        rejected = judge(report(), latch=other_map)["rejected"]
        self.assertTrue(any("cve2_clock_gate.RESET_B no longer carries its evidence" in r for r in rejected))
        no_reset = liberty.Latch(enable="!GATE_N", data_in="D", pins=("Q", "D", "GATE_N"))
        self.assertFalse(judge(report(), declared=no_reset)["ok"])

    def test_a_second_latch_with_an_open_reset_fails(self):
        second = "  sg13g2_dllrq_1 other_latch (\n    .D(en_i),\n    .GATE_N(clk_i),\n    .Q(other)\n  );\n"
        text = FINDINGS_NETLIST.replace("endmodule", second + "endmodule", 1)
        extra = finding(PIN, "cve2_clock_gate", "RESET_B", cell="sg13g2_dllrq_1", instance="other_latch")
        for findings in ([*THE_EIGHT, extra], THE_EIGHT):
            with self.subTest(findings=len(findings)):
                verdict = judge(report(findings), text)
                self.assertFalse(verdict["ok"])
                self.assertIn("2 instances", verdict["detail"])

    def test_loops_multi_driven_nets_and_unexpected_latches_fail(self):
        for key in ("comb_loops", "multi_driven", "unexpected_latches"):
            with self.subTest(key=key):
                verdict = judge(report([], **{key: 1}))
                self.assertEqual(verdict["rejected"], [f"{key} 1"])
                self.assertFalse(verdict["ok"])

    def test_missing_or_invalid_structural_counts_fail(self):
        for key in ("comb_loops", "multi_driven", "unexpected_latches"):
            with self.subTest(key=key):
                block = report()
                del block[key]
                verdict = judge(block)
                self.assertFalse(verdict["ok"])
                self.assertIn(f"{key} is missing", verdict["detail"])
                verdict = judge(report(**{key: None}))
                self.assertFalse(verdict["ok"])
                self.assertIn(key, verdict["detail"])

    def test_missing_or_invalid_critical_flag_fails(self):
        block = report()
        del block["has_critical"]
        for response in (block, report(has_critical="false")):
            with self.subTest(flag=response.get("has_critical")):
                verdict = judge(response)
                self.assertFalse(verdict["ok"])
                self.assertIn("has_critical", verdict["detail"])

    def test_unexplained_critical_flag_fails(self):
        verdict = judge(report([], has_critical=True))
        self.assertFalse(verdict["ok"])
        self.assertIn("has_critical", verdict["detail"])

    def test_unknown_structural_category_is_reported_even_with_accepted_findings(self):
        for findings in ([], THE_EIGHT):
            with self.subTest(accepted=len(findings)):
                verdict = judge(report(findings, has_critical=True, tristate_conflicts=3))
                self.assertFalse(verdict["ok"])
                self.assertIn("tristate_conflicts", verdict["detail"])

    def test_counts_that_disagree_with_the_list_fail(self):
        for block in (
            report(THE_EIGHT, open_input_pins=0),
            report(THE_EIGHT, undriven_nets=6),
            report([], undriven_nets=1),
        ):
            with self.subTest(block={k: block[k] for k in ("open_input_pins", "undriven_nets")}):
                verdict = judge(block)
                self.assertTrue(any("the list names" in r for r in verdict["rejected"]), verdict["rejected"])
                self.assertFalse(verdict["ok"])

    def test_only_the_declared_black_boxes_may_be_unchecked(self):
        self.assertTrue(judge(report())["ok"])
        verdict = judge(report(unchecked_cells=["soc_sram_i", "sg13g2_inv_1"]))
        self.assertEqual(verdict["rejected"], ["cells the scan could not check: ['sg13g2_inv_1', 'soc_sram_i']"])
        self.assertFalse(judge(report(unchecked_cells=[]))["ok"])

    def test_the_map_names_the_pins_it_leaves_open(self):
        self.assertEqual(structural.untied_pins(DECLARED, LATCH), ["RESET_B"])
        self.assertEqual(structural.untied_pins(liberty.Latch("GATE", "D", ("Q", "D", "GATE")), LATCH), ["GATE"])


class CommittedRecordTest(unittest.TestCase):
    def test_the_committed_record_carries_each_disposition(self):
        root = Path(measure.RECORDS)
        record = sorted(root.glob("*/area.json"))[-1]
        doc = json.loads(record.read_text())
        self.assertEqual(len(structural.ACCEPTED), 8)
        for name in ("soc_banner", "soc_boot", "soc_dense"):
            verdict = doc["synthesis"]["runs"][name]["structural_verdict"]
            self.assertTrue(verdict["ok"], verdict["detail"])
            self.assertEqual(len(verdict["accepted"]), 8, name)
            for passed in verdict["accepted"]:
                self.assertTrue(passed["reason"], name)
                self.assertIn("which nothing reads" if passed["kind"] == NET else "latch map", passed["evidence"], name)
        self.assertTrue(doc["synthesis"]["runs"]["wrapper"]["structural_verdict"]["ok"])


if __name__ == "__main__":
    unittest.main()
