"""The synthesis helpers that need no tools: the conversion command, the request, image word counts, port lists."""

import unittest

from harness import synth

PRIM = "vendor/lowrisc_ip/ip/prim/rtl"
DV = "vendor/lowrisc_ip/dv/sv/dv_utils"

CORE_FILES = [
    "LICENSE",
    "rtl/cve2_alu.sv",
    "rtl/cve2_clock_gate.sv",
    "rtl/cve2_core.sv",
    "rtl/cve2_csr.sv",
    "rtl/cve2_cs_registers.sv",
    "rtl/cve2_top.sv",
    "rtl/cve2_pkg.sv",
    f"{PRIM}/prim_assert.sv",
    f"{PRIM}/prim_ram_1p_pkg.sv",
]

CONVERT_SCRIPT = """#!/usr/bin/env bash
set -euo pipefail
SV2V="${SV2V:-sv2v}"
PRIM=vendor/lowrisc_ip/ip/prim/rtl
mapfile -t REST < <(ls rtl/*.sv | grep -v -e cve2_pkg.sv -e cve2_core.sv -e cve2_top.sv | sort)
CMD=("$SV2V" -DSYNTHESIS -I "$PRIM" -I rtl -I vendor/lowrisc_ip/dv/sv/dv_utils
     "$PRIM/prim_assert.sv" rtl/cve2_pkg.sv "$PRIM/prim_ram_1p_pkg.sv"
     "${REST[@]}" rtl/cve2_core.sv rtl/cve2_top.sv --top cve2_top -w "$BUILD/cve2_top.v")
echo "+ ${CMD[*]}"
"${CMD[@]}"
"""


class Sv2vCommandTest(unittest.TestCase):
    def test_reproduces_the_origin_conversion_command(self):
        cmd = synth.sv2v_command(CORE_FILES, "/w/cve2_top.v")
        self.assertEqual(
            cmd,
            [
                "sv2v",
                "-DSYNTHESIS",
                "-I",
                PRIM,
                "-I",
                "rtl",
                "-I",
                DV,
                f"{PRIM}/prim_assert.sv",
                "rtl/cve2_pkg.sv",
                f"{PRIM}/prim_ram_1p_pkg.sv",
                "rtl/cve2_alu.sv",
                "rtl/cve2_clock_gate.sv",
                "rtl/cve2_cs_registers.sv",
                "rtl/cve2_csr.sv",
                "rtl/cve2_core.sv",
                "rtl/cve2_top.sv",
                "--top",
                "cve2_top",
                "-w",
                "/w/cve2_top.v",
            ],
        )

    def test_the_pinned_script_still_says_so(self):
        self.assertEqual(synth.script_drift(CONVERT_SCRIPT), [])
        self.assertTrue(synth.script_drift("sv2v rtl/cve2_top.sv --top cve2_top"))
        self.assertIn("-DSYNTHESIS", synth.script_drift("sv2v rtl/cve2_top.sv --top cve2_top"))

    def test_a_file_list_without_the_core_is_refused(self):
        with self.assertRaises(ValueError):
            synth.sv2v_command(["rtl/cve2_alu.sv"], "/w/cve2_top.v")


class RequestTest(unittest.TestCase):
    def test_request_shape_and_relative_paths(self):
        req = synth.request(
            sources=["/w/src/a.sv", "/w/src/cve2_top.v"],
            top="soc_top",
            request_dir="/w/req",
            parameters={"ISRAM_AW": 10},
            defines={"SOC_ROM_HEX": "/w/img/banner.hex", "SYNTHESIS": None},
            blackboxes=["/w/bb/soc_sram_i_blackbox.v"],
            macros=["soc_sram_i"],
            latch_map=synth.LATCH_MAP,
        )
        self.assertEqual(req["schema"], "klt.synthesize.request/1")
        self.assertEqual(req["engine"], "yosys")
        self.assertEqual(req["sv_frontend"], "sv2v")
        self.assertEqual(req["hdl_toplevel"], "soc_top")
        self.assertEqual(req["run_id"], "soc_top")
        self.assertEqual(req["sources"], ["../src/a.sv", "../src/cve2_top.v"])
        self.assertEqual(req["parameters"], {"ISRAM_AW": 10})
        self.assertEqual(req["macros"], [{"cell": "soc_sram_i", "verilog_blackbox": "../bb/soc_sram_i_blackbox.v"}])
        self.assertEqual(req["pdk"], {"cell_library": "sg13g2_stdcell", "corner": "typ_1p20V_25C"})
        self.assertEqual(req["constraints"], {"clock_period_ns": None})
        self.assertEqual(req["latch_map"]["negative"]["cell"], "sg13g2_dllrq_1")
        self.assertEqual(req["defines"]["SOC_ROM_HEX"], "/w/img/banner.hex")


class ImageTest(unittest.TestCase):
    def test_words_set_in_an_image(self):
        text = "0800006f\n00000000\nxxxxxxxx\n// comment only\n\n@0100\n0000000A\nzzzzzzzz\n"
        self.assertEqual(synth.rom_words(text), 2)

    def test_a_dense_image_is_deterministic(self):
        first = synth.dense_image(20261221, words=512)
        self.assertEqual(synth.rom_words(first), 512)
        self.assertEqual(len(first.splitlines()), 1024)
        self.assertEqual(first, synth.dense_image(20261221, words=512))
        self.assertNotEqual(first, synth.dense_image(7, words=512))
        self.assertTrue(all(len(word) == 8 for word in first.splitlines()))


class PortsTest(unittest.TestCase):
    def test_port_names_of_a_module_header(self):
        text = """
module soc_sram_i #(
    parameter int AW = 11,
    parameter bit USE_PORT1 = 1'b1
) (
    input  logic        clk0,
    input  logic [3:0]  wmask0 [2:0],
    output logic [31:0] dout0
);
endmodule
"""
        self.assertEqual(synth.port_names(text, "soc_sram_i"), ["clk0", "wmask0", "dout0"])
        with self.assertRaises(ValueError):
            synth.port_names(text, "other")


class SummarizeTest(unittest.TestCase):
    def test_the_fields_kept_in_the_record(self):
        response = {
            "status": "ok",
            "area_um2": 357606.144,
            "sequential_area_um2": 137756.5056,
            "instance_count": 23095,
            "cells_without_area": ["soc_sram_i"],
            "blackbox_modules": ["soc_sram_i"],
            "macro_instance_counts_by_type": {"soc_sram_i": 2},
            "macro_instance_count": 2,
            "memory_mapping": {"status": "mixed", "modules": []},
            "structural": {"latches": 0},
            "warnings": {"total": 18},
            "latch_map": {"validated": True},
            "cell_exclusions": {"effective": []},
            "provenance": {
                "klt_version": "x",
                "deck": {"content_hash": "sha256:00"},
                "pdk": {"version": "fetched:0.3.0"},
            },
            "engine_version": "0.67",
            "netlist_sha256": "ab",
            "instance_counts_by_type": {"sg13g2_inv_1": 3},
            "dropped": "not kept",
        }
        kept = synth.summarize(response)
        self.assertEqual(kept["area_um2"], 357606.144)
        self.assertEqual(kept["macro_instance_counts_by_type"], {"soc_sram_i": 2})
        self.assertEqual(kept["deck_sha256"], "00")
        self.assertNotIn("dropped", kept)


if __name__ == "__main__":
    unittest.main()
