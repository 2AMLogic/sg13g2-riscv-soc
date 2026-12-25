"""End to end with a real RISC-V GCC: build, account, bound, simulate.

Skipped when no RISC-V GCC is on PATH. The sizes asserted here are relations,
not the recorded numbers, so the tests hold across compiler versions; the
last test compares against the latest record and applies only to the
compiler that record was made with.
"""

import json
import os
import re
import subprocess
import tempfile
import unittest

from harness import __main__ as cli
from harness import build, measure, report, rv32
from harness.elf32 import Elf
from harness.rv32 import decode

PREFIX = build.find_toolchain()
PHASES = 8

CSR_NAMES = {
    "mstatus": 0x300,
    "misa": 0x301,
    "mie": 0x304,
    "mtvec": 0x305,
    "mscratch": 0x340,
    "mepc": 0x341,
    "mcause": 0x342,
    "mtval": 0x343,
    "mip": 0x344,
}
LINE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{4}|[0-9a-f]{8})\s+(\S+)\s*(.*)$")


def number(text):
    return int(text, 0)


def reg(text):
    assert re.fullmatch(r"x\d+", text), text
    return int(text[1:])


def mem(text):
    offset, base = re.fullmatch(r"(-?\w+)\((x\d+)\)", text).groups()
    return number(offset), reg(base)


def from_objdump(pc, mnemonic, operands):
    """What GNU objdump printed (-M no-aliases,numeric), as the tuple our decoder should give."""
    a = [part.strip() for part in operands.split(",")] if operands else []
    m = mnemonic
    if m in ("lui", "auipc"):
        return (m, reg(a[0]), 0, 0, (number(a[1]) << 12) & rv32.MASK)
    if m == "c.lui":
        return ("lui", reg(a[0]), 0, 0, (number(a[1]) << 12) & rv32.MASK)
    if m == "jal":
        return ("jal", reg(a[0]), 0, 0, int(a[1], 16) - pc)
    if m in ("c.j", "c.jal"):
        return ("jal", 1 if m == "c.jal" else 0, 0, 0, int(a[0], 16) - pc)
    if m == "jalr":
        offset, base = mem(a[1])
        return ("jalr", reg(a[0]), base, 0, offset)
    if m in ("c.jr", "c.jalr"):
        return ("jalr", 1 if m == "c.jalr" else 0, reg(a[0]), 0, 0)
    if m in ("beq", "bne", "blt", "bge", "bltu", "bgeu"):
        return (m, 0, reg(a[0]), reg(a[1]), int(a[2], 16) - pc)
    if m in ("c.beqz", "c.bnez"):
        return ("beq" if m == "c.beqz" else "bne", 0, reg(a[0]), 0, int(a[1], 16) - pc)
    if m in ("lb", "lh", "lw", "lbu", "lhu", "c.lw", "c.lwsp"):
        offset, base = mem(a[1])
        return (m.replace("c.", "").replace("sp", ""), reg(a[0]), base, 0, offset)
    if m in ("sb", "sh", "sw", "c.sw", "c.swsp"):
        offset, base = mem(a[1])
        return (m.replace("c.", "").replace("sp", ""), 0, base, reg(a[0]), offset)
    if m in ("addi", "slti", "sltiu", "xori", "ori", "andi", "slli", "srli", "srai"):
        return (m, reg(a[0]), reg(a[1]), 0, number(a[2]))
    if m in ("c.addi", "c.andi", "c.slli", "c.srli", "c.srai", "c.addi16sp"):
        name = "addi" if m == "c.addi16sp" else m[2:]
        return (name, reg(a[0]), reg(a[0]), 0, number(a[1]))
    if m == "c.addi4spn":
        return ("addi", reg(a[0]), reg(a[1]), 0, number(a[2]))
    if m == "c.li":
        return ("addi", reg(a[0]), 0, 0, number(a[1]))
    if m == "c.nop":
        return ("addi", 0, 0, 0, 0)
    if m == "c.mv":
        return ("add", reg(a[0]), 0, reg(a[1]), 0)
    if m in ("c.add", "c.sub", "c.xor", "c.or", "c.and"):
        return (m[2:], reg(a[0]), reg(a[0]), reg(a[1]), 0)
    if m in (
        "add",
        "sub",
        "sll",
        "slt",
        "sltu",
        "xor",
        "srl",
        "sra",
        "or",
        "and",
        "mul",
        "mulh",
        "mulhsu",
        "mulhu",
        "div",
        "divu",
        "rem",
        "remu",
    ):
        return (m, reg(a[0]), reg(a[1]), reg(a[2]), 0)
    if m in ("csrrw", "csrrs", "csrrc"):
        return (m, reg(a[0]), reg(a[2]), 0, CSR_NAMES[a[1]])
    if m in ("csrrwi", "csrrsi", "csrrci"):
        return (m, reg(a[0]), number(a[2]), 0, CSR_NAMES[a[1]])
    if m in ("mret", "wfi", "ecall", "ebreak"):
        return (m, 0, 0, 0, 0)
    if m == "c.ebreak":
        return ("ebreak", 0, 0, 0, 0)
    raise AssertionError(f"no rule for objdump mnemonic {m!r} ({operands!r})")


@unittest.skipUnless(PREFIX, "no RISC-V GCC on PATH")
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.doc = json.loads(json.dumps(cli.run_measurement(cls.work.name, PREFIX, PHASES)))
        cls.results = cls.doc["results"]

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def failed_checks(self, name):
        return [check for check in self.results[name]["checks"] if not check["ok"]]

    def test_every_consistency_check_passes(self):
        for name in self.results:
            with self.subTest(config=name):
                self.assertEqual(self.failed_checks(name), [])

    def test_baseline_runs_at_every_phase_and_stays_within_the_bound(self):
        base = self.results["baseline"]
        self.assertEqual(base["simulation"]["passed"], PHASES)
        self.assertEqual(base["simulation"]["failed"], 0)
        self.assertLessEqual(base["stack"]["observed"], base["stack"]["bound"]["bytes"])
        self.assertGreater(base["stack"]["observed"], 0)
        self.assertEqual(base["simulation"]["max_irq_depth"], 1)
        self.assertEqual(base["fixed_address"]["stray_bytes_touched"], 0)
        self.assertEqual(base["simulation"]["isram_data_writes"], 0)

    def test_baseline_requirement_is_sections_plus_stack(self):
        regions = self.results["baseline"]["regions"]
        isram, dsram = regions["isram"], regions["dsram"]
        self.assertEqual(isram["required"], isram["section_bytes"] + isram["padding"])
        self.assertEqual(dsram["required"], dsram["static"] + dsram["stack_bound"])
        self.assertEqual(dsram["static"], dsram["section_bytes"] + dsram["padding"])
        self.assertEqual([row["section"] for row in isram["sections"]], [".vectors", ".text", ".rodata", ".data"])
        self.assertEqual(isram["sections"][0]["size"], 128)
        self.assertEqual(isram["sections"][-1]["role"], "load image")
        self.assertEqual(isram["sections"][-1]["size"], dsram["sections"][0]["size"])
        for region in (isram, dsram):
            self.assertEqual(region["headroom"], region["available"] - region["required"])

    def test_boot_rom_is_accounted_apart_from_both_srams(self):
        rom = self.results["baseline"]["boot_rom"]
        self.assertEqual(rom["used"], 9)
        self.assertEqual(rom["available"], 4096)

    def test_instruction_sram_overflow_is_reported_though_the_total_fits(self):
        result = self.results["O0"]
        self.assertEqual(result["verdict"]["overflowing"], ["isram"])
        self.assertFalse(result["verdict"]["fits"])
        self.assertTrue(result["verdict"]["combined_fits"])
        self.assertLess(result["regions"]["isram"]["headroom"], 0)
        self.assertTrue(result["regions"]["dsram"]["fits"])
        self.assertFalse(result["strict_link"]["ok"])
        self.assertEqual(result["simulation"]["first"]["fault"]["kind"], "image")

    def test_data_sram_overflow_is_reported_though_the_total_fits(self):
        result = self.results["log512"]
        self.assertEqual(result["verdict"]["overflowing"], ["dsram"])
        self.assertTrue(result["verdict"]["combined_fits"])
        self.assertTrue(result["regions"]["isram"]["fits"])
        self.assertLess(result["regions"]["dsram"]["headroom"], 0)
        fault = result["simulation"]["first"]["fault"]
        self.assertEqual((fault["kind"], fault["address"]), ("store-access", "0x20001000"))

    def test_an_over_budget_measurement_is_a_result_not_an_error(self):
        # A measured configuration carries no expectation about fitting. When it
        # overflows, the measurement still completes and says by how much.
        config = build.Config("deep-log", "-Os", ("LOG_DEPTH=1024u",), "a measured configuration that overflows")
        with (
            tempfile.TemporaryDirectory() as work,
            open(os.path.join(cli.STIMULUS, "session.txt")) as s,
            open(os.path.join(cli.STIMULUS, "session.expect")) as e,
        ):
            result = measure.measure(config, work, PREFIX, s.read(), e.read(), [0])
        self.assertTrue(result["ok"], [c for c in result["checks"] if not c["ok"]])
        self.assertFalse(result["verdict"]["fits"])
        self.assertEqual(result["verdict"]["overflowing"], ["dsram"])
        dsram = result["regions"]["dsram"]
        self.assertEqual(dsram["headroom"], 4096 - dsram["static"] - dsram["stack_bound"])
        self.assertLess(dsram["headroom"], -4096)
        self.assertEqual(result["simulation"]["passed"], 0)

    def test_report_states_each_overflow(self):
        text = report.render(self.doc)
        self.assertIn("**overflow**: Instruction SRAM", text)
        self.assertIn("**overflow**: Data SRAM", text)
        summary = report.summary(self.doc)
        self.assertRegex(summary, r"O0 +Instruction SRAM \d+/4096 \(OVERFLOW by \d+\)")
        self.assertRegex(summary, r"log512 .*Data SRAM \d+/4096 \(OVERFLOW by \d+\)")

    def test_report_of_a_fresh_measurement_restates_no_workload_constant(self):
        text = report.render(self.doc)
        base = self.results["baseline"]
        static = base["regions"]["dsram"]["static"]
        self.assertEqual(base["simulation"]["static_bytes_touched"], static)
        self.assertIn(f"{static:,} of the {static:,} bytes of static data", text)
        for restated in ("64 and 128 bytes", "32-entry", "Ten commands", "from 32 to 512"):
            self.assertNotIn(restated, text)

    def test_decoder_agrees_with_objdump_on_every_instruction(self):
        compared = set()
        for name in ("baseline", "O0"):
            elf = os.path.join(self.work.name, name, "uartmon.elf")
            listing = subprocess.run(
                [f"{PREFIX}-objdump", "-d", "-M", "no-aliases,numeric", elf], capture_output=True, text=True, check=True
            ).stdout
            for line in listing.splitlines():
                match = LINE.match(line)
                if not match:
                    continue
                pc, raw, mnemonic, operands = match.groups()
                operands = re.sub(r"\s*(#.*|<[^>]*>)", "", operands).strip()
                word = int(raw, 16)
                with self.subTest(config=name, pc=pc, text=f"{mnemonic} {operands}"):
                    expected = from_objdump(int(pc, 16), mnemonic, operands)
                    self.assertEqual(decode(word & 0xFFFF, word >> 16)[:5], expected)
                    self.assertEqual(decode(word & 0xFFFF, word >> 16)[5], len(raw) // 2)
                compared.add(mnemonic)
        # Enough variety that the comparison means something.
        self.assertGreater(len(compared), 40, sorted(compared))
        for expected in ("mret", "wfi", "divu", "remu", "c.addi16sp", "c.swsp", "c.lwsp", "c.beqz", "csrrw"):
            self.assertIn(expected, compared)

    def test_build_is_reproducible_elsewhere(self):
        with tempfile.TemporaryDirectory() as other:
            again = build.build(build.CONFIGS["baseline"], os.path.join(other, "deeper", "baseline"), PREFIX)
            self.assertEqual(build.sha256_file(again.elf), self.results["baseline"]["elf_sha256"])
            self.assertEqual(build.sha256_file(again.map), self.results["baseline"]["map_sha256"])
            with open(again.map) as f:
                self.assertNotIn(other, f.read())

    def test_image_starts_with_the_vector_table_and_the_fixed_entry(self):
        elf = Elf.load(os.path.join(self.work.name, "baseline", "uartmon.elf"))
        self.assertEqual(elf.address_of("_vectors"), 0x1000_0000)
        self.assertEqual(elf.entry, 0x1000_0080)
        self.assertEqual(elf.address_of("__stack_top"), 0x2000_1000)

    def test_latest_record_is_reproduced(self):
        record = cli.latest_record(cli.RECORDS) if os.path.isdir(cli.RECORDS) else None
        if record is None:
            self.skipTest("no footprint record yet")
        with open(os.path.join(record, "footprint.json")) as f:
            recorded = json.load(f)
        if recorded["toolchain"]["gcc"] != self.doc["toolchain"]["gcc"]:
            self.skipTest("the record was made with another compiler")
        fresh = self.doc
        if recorded["harness"]["phase_count"] != PHASES:
            with tempfile.TemporaryDirectory() as work:
                fresh = json.loads(json.dumps(cli.run_measurement(work, PREFIX, recorded["harness"]["phase_count"])))
        self.assertEqual(cli.compare(recorded, fresh), [])


if __name__ == "__main__":
    unittest.main()
