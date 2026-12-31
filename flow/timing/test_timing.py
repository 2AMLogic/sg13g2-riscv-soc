"""Tests of the timing study's own steps. No tools, no PDK."""

import json
import os
import re
import tempfile
import unittest
from unittest import mock

import reset_buffer
import timing

NETLIST = """module soc_top(clk_i);
  input clk_i;
  fabric u_fabric (
    .clk_i(clk_i)
  );
  core u_core (
    .clk_i(clk_i)
  );
endmodule
module core(clk_i);
  input clk_i;
  sg13g2_dllrq_1 _3_ (
    .GATE_N(clk_i)
  );
endmodule
module fabric(clk_i);
  input clk_i;
  sg13g2_tielo _1_ (
    .L_LO(_010_)
  );
  soc_sram_i #(
    .AW(32'sd2),
    .USE_PORT1(1'h0)
  ) \\g.u_isram  (
    .addr0(a[3:2]),
    .addr1({ _010_, x }),
    .clk0(clk_i),
    .clk1(clk_i),
    .csb0(c0),
    .csb1(_010_),
    .din0(d),
    .dout0(q),
    .web0(w),
    .wmask0(be)
  );
endmodule
"""

BLACKBOX = """module soc_sram_i #(
    parameter AW = 11
) (
    input  wire        clk0,
    input  wire        csb0,
    input  wire        web0,
    input  wire [3:0]  wmask0,
    input  wire [AW-1:0] addr0,
    input  wire [31:0] din0,
    output wire [31:0] dout0,
    input  wire        clk1,
    input  wire        csb1,
    input  wire [AW-1:0] addr1,
    output wire [31:0] dout1
);
endmodule
"""


def stage(pin, incr, path, fanout):
    return {"pin": pin, "incr_ns": incr, "path_ns": path, "fanout": fanout, "cap_pf": 0.01, "slew_ns": 0.1}


class Netlist(unittest.TestCase):
    def test_only_the_parameter_override_is_removed(self):
        stripped, removed = reset_buffer.strip_parameters(NETLIST)
        self.assertEqual(removed, 1)
        override = " #(\n    .AW(32'sd2),\n    .USE_PORT1(1'h0)\n  )"
        self.assertEqual(stripped, NETLIST.replace(override, ""))

    def test_memory_pins_are_counted_by_direction(self):
        (only,) = timing.memory_pins(NETLIST, BLACKBOX)
        self.assertEqual(only["instance"], "g.u_isram")
        self.assertEqual(only["clock_pins"], 2)
        self.assertEqual(only["input_bits"], 1 + 1 + 4 + 2 + 32 + 1 + 2)
        self.assertEqual(only["tied_input_bits"], 2)
        self.assertEqual(only["output_bits"], 32)
        self.assertEqual(only["unconnected_bits"], 32)

    def test_latch_is_found_by_hierarchical_name(self):
        self.assertEqual(timing.instance_paths_of(NETLIST, "sg13g2_dllrq_1"), ["u_core/_3_"])


class Attribution(unittest.TestCase):
    def test_a_miss_that_is_one_overloaded_driver_is_load(self):
        got = timing.attribute({"slack_ns": -60.0}, [stage("a/Q", 64.0, 64.0, 2000), stage("b/R", 0.0, 64.0, None)], 8)
        self.assertEqual((got["logic_depth"], got["largest_fanout"], got["attribution"]), (0, 2000, "load"))
        self.assertEqual(got["slack_without_overloaded_delay_ns"], 4.0)
        self.assertEqual(got["endpoint_requirement_ns"], 16.0)

    def test_a_miss_with_no_overloaded_stage_is_logic_depth(self):
        stages = [stage("a/Q", 1.0, 1.0, 2), stage("g/Y", 20.0, 21.0, 2), stage("b/D", 0.0, 21.0, None)]
        got = timing.attribute({"slack_ns": -1.2}, stages, 8)
        self.assertEqual((got["logic_depth"], got["attribution"]), (1, "logic depth"))

    def test_a_miss_the_load_does_not_cover_is_both(self):
        stages = [stage("a/Q", 1.0, 1.0, 20), stage("g/Y", 25.0, 26.0, 2), stage("b/D", 0.0, 26.0, None)]
        self.assertEqual(timing.attribute({"slack_ns": -6.2}, stages, 8)["attribution"], "load and logic depth")


def corner(slack=-60.0):
    path = {"check_type": "recovery", "startpoint": "a/Q", "endpoint": "b/R", "slack_ns": slack}
    data = {"check_type": "setup", "startpoint": "c/Q", "endpoint": "d/D", "slack_ns": 5.0}
    stages = {"stages": [stage("a/Q", 64.0, 64.0, 2000), stage("b/R", 0.0, 64.0, None)]}
    return {
        "corner": "slow",
        "timing_status": "constrained",
        "worst_slack_ns": slack,
        "worst_hold_slack_ns": 0.1,
        "setup_violation_count": 1,
        "hold_violation_count": 0,
        "violating_endpoints": {
            "status": "ok",
            "setup": [dict(path)],
            "hold": [],
            "setup_truncated": False,
            "hold_truncated": False,
        },
        "worst_setup_path": dict(path, stages=stages),
        "worst_hold_path": dict(data, stages=stages),
        "worst_paths_by_group": {"setup": [path, data], "hold": []},
        "constraint_completeness": {
            k: {"count": 0} for k in ("unconstrained_endpoints", "unclocked_registers", "unconstrained_inputs")
        },
        "instance_paths": {},
        "electrical_checks": {"max_capacitance": {"net_count": 1}, "max_transition": {"net_count": 1}},
        "deck": {"content_hash": "sha256:00"},
    }


class Summary(unittest.TestCase):
    def test_failing_and_passing_groups_are_told_apart(self):
        got = {g["group"]: g for g in timing.corner_summary(corner(), 8, [])["groups"]}
        self.assertTrue(got["asynchronous"]["failing"])
        self.assertEqual(got["asynchronous"]["path"]["attribution"], "load")
        self.assertFalse(got["clk_i"]["failing"])
        self.assertNotIn("path", got["clk_i"])

    def test_an_unconstrained_run_is_refused(self):
        with self.assertRaises(timing.TimingError):
            timing.corner_summary(dict(corner(), timing_status="unconstrained"), 8, [])

    def test_violators_that_do_not_add_up_are_refused(self):
        with self.assertRaises(timing.TimingError):
            timing.corner_summary(dict(corner(), setup_violation_count=2), 8, [])

    def test_a_failing_group_without_its_stage_table_is_refused(self):
        other = dict(corner(), worst_setup_path={"startpoint": "z/Q", "endpoint": "z/D"})
        with self.assertRaises(timing.TimingError):
            timing.corner_summary(other, 8, [])


def cell(kind, **pins):
    directions = {pin: "output" if pin in ("Q", "X") else "input" for pin in pins}
    return {"type": kind, "port_directions": directions, "connections": {p: [b] for p, b in pins.items()}}


PORTS = {"clk_i": {"direction": "input", "bits": [2]}, "q": {"direction": "output", "bits": [5]}}


def design(cells, ports=PORTS):
    return reset_buffer.Netlist({"modules": {"soc_top": {"ports": ports, "cells": cells}}})


def unbuffered():
    return {
        "u_rst_sync/_0_": cell("sg13g2_dfrbpq_1", CLK=2, D="1", Q=3),
        "u_rst_sync/_1_": cell("sg13g2_dfrbpq_1", CLK=2, D=3, Q=4),
        "a": cell("sg13g2_dfrbpq_1", CLK=2, D=5, RESET_B=4, Q=5),
        "b": cell("sg13g2_dfrbpq_1", CLK=2, D=5, RESET_B=4, Q=6),
    }


def buffered():
    cells = unbuffered()
    cells["gain1"] = cell("sg13g2_buf_8", A=4, X=7)
    cells["gain2"] = cell("sg13g2_buf_2", A=7, X=8)
    cells["a"]["connections"]["RESET_B"] = [7]
    cells["b"]["connections"]["RESET_B"] = [8]
    return cells


class ResetBuffer(unittest.TestCase):
    def test_buffers_alone_are_no_difference(self):
        self.assertEqual(reset_buffer.compare_connectivity(design(unbuffered()), design(buffered())), [])

    def test_a_moved_pin_an_inverter_and_a_lost_cell_are_differences(self):
        moved, inverter, lost = buffered(), buffered(), buffered()
        moved["b"]["connections"]["RESET_B"] = [3]
        inverter["gain1"]["type"] = "sg13g2_inv_1"
        del lost["b"]
        for cells in (moved, inverter, lost):
            self.assertTrue(reset_buffer.compare_connectivity(design(unbuffered()), design(cells)))

    def test_port_order_and_bit_indices_are_part_of_the_interface(self):
        bus = {"direction": "input", "bits": [10, 11]}
        ports = dict(PORTS, gpio_i=bus)
        reordered = {name: ports[name] for name in ("gpio_i", "clk_i", "q")}
        for other in (reordered, dict(ports, gpio_i=dict(bus, upto=1)), dict(ports, gpio_i=dict(bus, offset=1))):
            got = reset_buffer.compare_connectivity(design(unbuffered(), ports), design(buffered(), other))
            self.assertEqual(got, ["top ports differ"])

    def test_the_port_order_of_the_top_is_restored(self):
        original = "module soc_top(a, b, c);\nendmodule\n"
        written = "module soc_top (c,\n    a,\n    b);\n input a;\nendmodule\n"
        restored = "module soc_top (a,\n    b,\n    c);\n input a;\nendmodule\n"
        self.assertEqual(reset_buffer.restore_port_order(written, original), restored)
        with self.assertRaises(reset_buffer.RepairError):
            reset_buffer.restore_port_order(written.replace("c,", "d,"), original)

    def electrical(self, cells, report):
        drivers, sinks = reset_buffer.reset_network(design(cells))
        for d in drivers:
            pin = reset_buffer.sta_pin(d["instance"], d["pin"])
            report += f"PIN {pin} 0.1\nNet n\n Pin capacitance: 0.01\n"
        with mock.patch.object(reset_buffer, "_openroad", return_value=report) as openroad:
            result = reset_buffer.corner_electrical("run", {}, "pdk", "slow", drivers, sinks)
        self.assertIn(r"{u_rst_sync\/_1_/Q}", openroad.call_args.args[-1][1])
        return result["violations"]

    def test_a_violation_on_a_buffer_input_alone_is_counted(self):
        report = "max slew\n\ngain2/A 2.5 3.0 -0.5 (VIOLATED)\nother/A 2.5 3.0 -0.5 (VIOLATED)\n"
        self.assertEqual([v["pin"] for v in self.electrical(buffered(), report)], ["gain2/A"])

    def test_flattened_pins_match_report_names_and_keep_indices(self):
        cells = buffered()
        cells["u_core/regs[3]/_5_"] = cells.pop("b")
        report = (
            "max slew\n\nPin Limit Slew Slack\n---\n"
            "u_rst_sync/_1_/Q 2.51 91.49 -88.98 (VIOLATED)\n"
            "u_core/regs[3]/_5_/RESET_B 2.51 3.00 -0.49 (VIOLATED)\n"
            "u_core/regs[4]/_5_/RESET_B 2.51 3.00 -0.49 (VIOLATED)\n"
            "max capacitance\n\nPin Limit Cap Slack\n---\n"
            "u_rst_sync/_1_/Q 0.30 14.76 -14.46 (VIOLATED)\n"
        )
        self.assertEqual(
            [(v["check"], v["pin"]) for v in self.electrical(cells, report)],
            [
                ("max_transition", "u_rst_sync/_1_/Q"),
                ("max_transition", "u_core/regs[3]/_5_/RESET_B"),
                ("max_capacitance", "u_rst_sync/_1_/Q"),
            ],
        )

    def test_only_the_connected_bus_bit_is_counted(self):
        cells = buffered()
        cells["b"]["connections"]["RESET_B"] = [2, 8]
        report = "max slew\nb/RESET_B[0] 2.51 3.00 -0.49 (VIOLATED)\nb/RESET_B[1] 2.51 3.00 -0.49 (VIOLATED)\n"
        self.assertEqual([v["pin"] for v in self.electrical(cells, report)], ["b/RESET_B[1]"])

    def test_reset_sink_uses_the_declared_output_index(self):
        output = {"direction": "output", "bits": [8, 5], "offset": 4, "upto": 1}
        _, sinks = reset_buffer.reset_network(design(buffered(), dict(PORTS, flags=output)))
        self.assertIn("flags[5]", sinks)
        self.assertNotIn("flags[4]", sinks)

    def test_a_repair_that_adds_no_buffer_is_refused(self):
        with self.assertRaisesRegex(timing.TimingError, "added no buffer"):
            timing.reset_facts("run", "pdk", {}, design(unbuffered()), design(unbuffered()), "u_rst_sync/_1_/Q")

    def test_equivalence_tool_errors_stop_the_run_and_keep_the_diagnostic(self):
        inconclusive = (4, json.dumps({"status": "inconclusive"}), "")
        for message in ("$KLT_YOSYS_BINARY does not name a runnable yosys binary", "cannot read flat.v"):
            failure = {"error": {"command": "equiv", "message": message}}
            failed = (1, "", json.dumps(failure))
            for attempt, replies in enumerate(([failed, failed], [inconclusive, failed])):
                with self.subTest(message=message, attempt=attempt), tempfile.TemporaryDirectory() as run_dir:
                    with mock.patch.object(reset_buffer, "_run", side_effect=replies) as run:
                        with self.assertRaisesRegex(reset_buffer.RepairError, re.escape(message)):
                            reset_buffer.equivalence(run_dir, "pdk", {}, ["m"])
                    self.assertEqual(run.call_count, attempt + 1)
                    with open(f"{run_dir}/equiv_response_{attempt}.json") as fh:
                        self.assertEqual(json.load(fh), failure)

    def test_an_equivalence_counterexample_from_either_attempt_stops_the_run(self):
        inconclusive = (4, json.dumps({"status": "inconclusive"}), "")
        message = "request.opaque_cut 'm': on gold, a macro output reaches a flip-flop or latch control"
        refused = (1, "", json.dumps({"error": {"message": message}}))
        counterexample = (3, json.dumps({"status": "counterexample", "diagnostics": [{"message": "q"}]}), "")
        with tempfile.TemporaryDirectory() as run_dir:
            for replies in ([counterexample], [inconclusive, counterexample]):
                with mock.patch.object(reset_buffer, "_run", side_effect=replies):
                    with self.assertRaisesRegex(reset_buffer.RepairError, "counterexample"):
                        reset_buffer.equivalence(run_dir, "pdk", {}, ["m"])
                with open(f"{run_dir}/equiv_response_{len(replies) - 1}.json") as fh:
                    self.assertEqual(json.load(fh)["status"], "counterexample")
            with mock.patch.object(reset_buffer, "_run", side_effect=[inconclusive, refused]):
                got = reset_buffer.equivalence(run_dir, "pdk", {}, ["m"])
        self.assertEqual([a["status"] for a in got], ["inconclusive", "error"])

    def test_the_reset_network_is_followed_through_its_buffers(self):
        drivers, sinks = reset_buffer.reset_network(design(buffered()))
        self.assertEqual([d["instance"] for d in drivers], ["u_rst_sync/_1_", "gain1", "gain2"])
        self.assertEqual([d["fanout"] for d in drivers], [1, 2, 1])
        self.assertEqual(sorted(sinks), ["a/RESET_B", "b/RESET_B"])

    def test_violations_are_read_under_their_heading(self):
        report = "max slew\n\nPin Limit Slew Slack\n---\ngain1/X 2.5 3.0 -0.5 (VIOLATED)\n\n"
        report += "max capacitance\n\nx/Q 0.3 0.4 -0.1 (VIOLATED)\n"
        found = reset_buffer.parse_violations(report)
        self.assertEqual(
            [(v["check"], v["pin"]) for v in found], [("max_transition", "gain1/X"), ("max_capacitance", "x/Q")]
        )

    def test_the_stub_lef_has_every_pin_bit(self):
        lef = reset_buffer.stub_lef(reset_buffer.black_box_ports(BLACKBOX, 2))
        self.assertEqual(lef.count("DIRECTION"), 1 + 1 + 1 + 4 + 2 + 32 + 32 + 1 + 1 + 2 + 32)

    def test_the_memory_parameters_are_read_and_set_on_the_black_box(self):
        parameters = timing.memory_parameters(NETLIST)
        self.assertEqual(parameters, {"AW": 2, "USE_PORT1": 0})
        box = reset_buffer.black_box_at("#(\n    parameter AW = 11,\n    parameter USE_PORT1 = 1'b1\n)", parameters)
        self.assertEqual(box, "#(\n    parameter AW = 2,\n    parameter USE_PORT1 = 0\n)")


class Supersession(unittest.TestCase):
    def test_no_claim_unless_the_caller_makes_one(self):
        self.assertIsNone(timing.supersession(None, None, "records"))

    def test_names_a_committed_record_with_a_reason(self):
        with tempfile.TemporaryDirectory() as records:
            os.mkdir(os.path.join(records, "old"))
            open(os.path.join(records, "old", "timing.json"), "w").close()
            self.assertEqual(timing.supersession("old", "why", records), {"record": "old", "reason": "why"})
            for record, reason in (("old", None), (None, "why"), ("absent", "why")):
                with self.assertRaises(timing.TimingError):
                    timing.supersession(record, reason, records)


if __name__ == "__main__":
    unittest.main()
