"""The session format, the transcript check, and the run-time checks on a tiny hand-built image."""

import os
import re
import unittest
import zlib

from harness import elf32, session
from harness.elf32 import Elf
from harness.memmap import DSRAM, ISRAM

from . import support
from .support import addi, jal, lui, sw, words

STIMULUS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stimulus")


def read(name):
    with open(os.path.join(STIMULUS, name)) as f:
        return f.read()


class SessionFormat(unittest.TestCase):
    def test_bursts_comments_and_blank_lines(self):
        bursts = session.parse_session("# comment\nver\necho a b\n\n\n# another\nquit\n")
        self.assertEqual(bursts, [[b"ver", b"echo a b"], [b"quit"]])

    def test_transcript_literal_and_pattern_lines(self):
        expected = "banner\n> ok\n~> up [0-9]+\nbye\n"
        self.assertEqual(session.check_transcript("banner\n> ok\n> up 42\nbye\n", expected), [])
        problems = session.check_transcript("banner\n> no\n> up x\n", expected)
        self.assertEqual(len(problems), 3)
        self.assertIn("line 2: expected '> ok', got '> no'", problems[0])
        self.assertIn("does not match", problems[1])
        self.assertIn("line 4: expected 'bye', got None", problems[2])

    def test_extra_output_is_a_problem(self):
        self.assertEqual(len(session.check_transcript("a\nb\n", "a\n")), 1)

    def test_a_pattern_must_match_the_whole_line(self):
        self.assertEqual(len(session.check_transcript("> up 42 extra\n", "~> up [0-9]+\n")), 1)


class ExpectationsAreIndependent(unittest.TestCase):
    """The expected transcript is checked against values computed here, not against a simulator run."""

    @classmethod
    def setUpClass(cls):
        bursts = session.parse_session(read("session.txt"))
        cls.commands = [line.decode("latin-1") for burst in bursts for line in burst]
        expected = read("session.expect").splitlines()
        count = len(cls.commands)
        cls.banner, cls.responses, cls.tail = expected[0], expected[1 : count + 1], expected[count + 1 :]

    def pairs(self):
        return list(zip(self.commands, self.responses, strict=True))

    def response_to(self, prefix):
        return [(c, r) for c, r in self.pairs() if c.startswith(prefix)]

    def test_one_response_line_per_command(self):
        self.assertEqual(len(self.responses), len(self.commands))
        self.assertEqual(self.commands[-1], "quit")
        self.assertEqual(self.tail, ["~ticks=[0-9]+", "bye"])

    def test_crc_values_are_crc32(self):
        pairs = self.response_to("crc ")
        self.assertEqual(len(pairs), 2)
        for command, response in pairs:
            self.assertEqual(response, f"> {zlib.crc32(command[4:].encode()):08x}")

    def test_sum_values(self):
        seen = 0
        for command, response in self.response_to("sum"):
            values = [int(v) for v in command.split()[1:]]
            if not values or len(values) > 8:
                self.assertEqual(response, "> err")
                continue
            total = sum(values) & 0xFFFFFFFF  # the workload sums in 32 bits
            self.assertEqual(
                response,
                f"> n={len(values)} sum={total} min={min(values)} max={max(values)} avg={total // len(values)}",
            )
            seen += 1
        self.assertEqual(seen, 2)

    def test_echo_and_version(self):
        self.assertEqual(self.banner, "uartmon 1 rv32imc")
        self.assertEqual(dict(self.response_to("ver"))["ver"], "> " + self.banner)
        for command, response in self.response_to("echo"):
            self.assertEqual(response, "> " + command[4:].lstrip(" "))

    def test_summary_counts(self):
        summary = self.responses[-1]
        fields = {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", summary)}
        self.assertEqual(fields["rx"], sum(len(c) + 1 for c in self.commands))
        self.assertEqual(fields["lines"], len(self.commands))
        self.assertEqual(fields["bad"], sum(1 for r in self.responses if r.startswith("> err")))
        self.assertEqual((fields["drop"], fields["err"]), (0, 0))

    def test_long_line_exceeds_the_line_buffer(self):
        (command,) = [c for c, r in self.pairs() if r == "> err long"]
        self.assertGreater(len(command), 63)

    def test_no_response_can_be_mistaken_for_a_prompt(self):
        for command in self.commands:
            self.assertFalse(command.startswith("echo > "))


class RunTimeChecks(unittest.TestCase):
    """session.run on hand-assembled images: the checks that guard the data SRAM accounting."""

    ENTRY = ISRAM.base + 0x80

    def run_image(self, program, static_end):
        rom = Elf.parse(support.elf_bytes(words(lui(5, 0x10000), 0x08028067), 0))  # jr 128(t0)
        text = bytes(0x80) + words(*program)
        halt = ISRAM.base + len(text) - 4
        symbols = [
            ("_halt", halt, 0, 0),
            ("__stack_top", DSRAM.end, 0, 0),
            ("__static_end", static_end, 0, 0),
            ("_start", self.ENTRY, len(text) - 0x80, elf32.STT_FUNC),
        ]
        app = Elf.parse(support.elf_bytes(text, ISRAM.base, symbols))
        return session.run(app, rom, [])

    def test_stack_peak_is_measured_from_the_top(self):
        result = self.run_image(
            [lui(2, 0x20001), addi(2, 2, -48), sw(0, 2, 44), addi(2, 2, 48), jal(0, 0)], static_end=DSRAM.base + 64
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.stack_peak, 48)
        self.assertEqual(result.stack_touch_peak, 4)
        self.assertEqual(result.stray_bytes_touched, 0)

    def test_stack_reaching_into_static_data_is_reported(self):
        result = self.run_image([lui(2, 0x20001), addi(2, 2, -128), sw(0, 2, 0), jal(0, 0)], static_end=DSRAM.end - 64)
        self.assertEqual(result.stack_peak, 128)
        self.assertTrue(any("below the end of static data" in p for p in result.problems), result.problems)
        self.assertFalse(result.ok)

    def test_access_outside_sections_and_stack_is_reported(self):
        # A raw store to 0x20000800: above static data, far below the stack pointer.
        result = self.run_image(
            [lui(2, 0x20001), addi(2, 2, -16), lui(5, 0x20001), addi(5, 5, -2048), sw(0, 5, 0), jal(0, 0)],
            static_end=DSRAM.base + 64,
        )
        self.assertEqual(result.stray_bytes_touched, 4)
        self.assertTrue(any("outside linker-managed sections and the stack" in p for p in result.problems))

    def test_fault_is_recorded_not_raised(self):
        result = self.run_image([lui(5, 0x20001), sw(0, 5, 0), jal(0, 0)], static_end=DSRAM.base)
        self.assertEqual(result.status, "fault")
        self.assertEqual(result.fault["kind"], "store-access")
        self.assertEqual(result.fault["address"], "0x20001000")
        self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
