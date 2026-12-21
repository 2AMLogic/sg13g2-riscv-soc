"""The static stack bound: what it computes and what it refuses."""

import unittest

from harness import elf32, stackbound
from harness.elf32 import Elf
from harness.stackbound import CallGraph, StackBoundError

from . import support
from .support import addi, csrrs, csrrsi, jal, lui, words

# The shape GCC 16.1 writes with -fcallgraph-info=su: globals are titled by
# name, static functions by "file:name"; the label's first line is the plain
# name. The indirect-call, built-in and dynamic-frame nodes used further down
# are copied from its output as well.
CI = r"""graph: { title: "src/app.c"
node: { title: "src/app.c:leaf" label: "leaf\nsrc/app.c:3:13\n16 bytes (static)" }
node: { title: "src/app.c:mid" label: "mid\nsrc/app.c:5:13\n48 bytes (static)" }
edge: { sourcename: "src/app.c:mid" targetname: "src/app.c:leaf" label: "src/app.c:6:5" }
node: { title: "isr_a" label: "isr_a\nsrc/app.c:9:44\n32 bytes (static)" }
node: { title: "isr_b" label: "isr_b\nsrc/app.c:12:44\n64 bytes (static)" }
edge: { sourcename: "isr_b" targetname: "src/app.c:leaf" label: "src/app.c:13:5" }
node: { title: "main" label: "main\nsrc/app.c:20:5\n96 bytes (static)" }
edge: { sourcename: "main" targetname: "src/app.c:mid" label: "src/app.c:22:5" }
edge: { sourcename: "main" targetname: "src/app.c:leaf" label: "src/app.c:23:5" }
}
"""
ASM = {"_start": (0, ("main",)), "trap": (0, ())}


def graph(extra=""):
    return CallGraph.from_ci([CI + extra], asm=ASM)


class Bound(unittest.TestCase):
    def test_depth_follows_the_deepest_chain(self):
        g = graph()
        self.assertEqual(g.depth("leaf"), (16, ["leaf"]))
        self.assertEqual(g.depth("main"), (160, ["main", "mid", "leaf"]))
        self.assertEqual(g.depth("_start"), (160, ["_start", "main", "mid", "leaf"]))

    def test_bound_adds_the_deepest_handler_once(self):
        result = stackbound.bound(graph(), "_start", ["trap", "isr_a", "isr_b", "isr_a"])
        self.assertEqual(result["handlers"], {"isr_a": 32, "isr_b": 80, "trap": 0})
        self.assertEqual(result["thread"]["bytes"], 160)
        self.assertEqual(result["interrupt"], {"bytes": 80, "path": ["isr_b", "leaf"]})
        self.assertEqual(result["bytes"], 240)

    def test_reachable(self):
        self.assertEqual(graph().reachable("isr_b"), {"isr_b", "leaf"})


class Refusals(unittest.TestCase):
    def test_recursion(self):
        g = graph('edge: { sourcename: "src/app.c:leaf" targetname: "src/app.c:mid" }\n')
        with self.assertRaisesRegex(StackBoundError, "recursion: main -> (mid -> leaf -> mid|leaf -> mid -> leaf)"):
            g.depth("main")

    def test_call_through_a_pointer(self):
        g = graph(
            'node: { title: "__indirect_call" label: "Indirect Call Placeholder" shape : ellipse }\n'
            'edge: { sourcename: "main" targetname: "__indirect_call" }\n'
        )
        with self.assertRaisesRegex(StackBoundError, "cannot bound a call through a pointer in main"):
            g.depth("main")

    def test_callee_with_no_frame(self):
        g = graph(
            'node: { title: "__udivdi3" label: "__udivdi3\\n<built-in>" shape : ellipse }\n'
            'edge: { sourcename: "isr_a" targetname: "__udivdi3" }\n'
        )
        with self.assertRaisesRegex(StackBoundError, "cannot bound __udivdi3, called from isr_a"):
            stackbound.bound(g, "_start", ["isr_a"])

    def test_dynamic_frame(self):
        g = CallGraph.from_ci([CI.replace("48 bytes (static)", "48 bytes (dynamic)")], asm=ASM)
        with self.assertRaisesRegex(StackBoundError, "mid has a dynamic frame"):
            g.depth("main")

    def test_unknown_and_ambiguous_names(self):
        with self.assertRaisesRegex(StackBoundError, "0 functions named nope"):
            graph().depth("nope")
        g = graph('node: { title: "src/other.c:leaf" label: "leaf\\nsrc/other.c:1:1\\n8 bytes (static)" }\n')
        with self.assertRaisesRegex(StackBoundError, "2 functions named leaf"):
            g.depth("leaf")


class LinkedCode(unittest.TestCase):
    """Checks that read the linked image."""

    BASE = 0x1000_0000

    def image(self, body, vectors=None):
        # 0x00: vector table (2 slots); then one function per entry of body.
        symbols, text = [], b""
        table = vectors or []
        offset = 4 * len(table)
        for name, code in body:
            symbols.append((name, self.BASE + offset, len(code), elf32.STT_FUNC))
            text += code
            offset += len(code)
        by_name = {name: value for name, value, _, _ in symbols}
        head = b"".join(words(jal(0, by_name[target] - (self.BASE + 4 * slot))) for slot, target in enumerate(table))
        symbols.append(("_vectors", self.BASE, 0, 0))
        return Elf.parse(support.elf_bytes(head + text, self.BASE, symbols))

    def test_vector_targets(self):
        elf = self.image([("trap", words(jal(0, 0))), ("isr_a", words(support.MRET))], vectors=["trap", "isr_a"])
        self.assertEqual(stackbound.vector_targets(elf, slots=2), ["trap", "isr_a"])

    def test_vector_slot_must_be_a_jump_to_a_function(self):
        elf = self.image([("trap", words(addi(5, 5, 1), jal(0, 0)))], vectors=["trap"])
        with self.assertRaisesRegex(StackBoundError, "slot 1 is not a plain jump"):
            stackbound.vector_targets(elf, slots=2)

    def test_binary_frames(self):
        elf = self.image(
            [
                ("leaf", words(addi(2, 2, -16), addi(2, 2, 16), 0x00008067)),
                ("frameless", words(addi(5, 5, 1), 0x00008067)),
                ("odd", words(lui(2, 0x20001), 0x00008067)),
            ]
        )
        self.assertEqual(stackbound.binary_frames(elf), {"leaf": 16, "frameless": 0, "odd": None})

    def test_frames_must_match_the_compiler_record(self):
        def problems(leaf_frame):
            elf = self.image(
                [
                    ("leaf", words(addi(2, 2, -leaf_frame), addi(2, 2, leaf_frame), 0x00008067)),
                    ("mid", words(addi(2, 2, -48), addi(2, 2, 48), 0x00008067)),
                    ("extra", words(0x00008067)),
                ]
            )
            return stackbound.check_frames(graph(), elf, asm={})

        self.assertEqual(problems(16), ["extra is linked but has no recorded frame"])
        self.assertIn("leaf: the compiler recorded 16 bytes; the linked code shows 32 bytes", problems(32))

    def test_handlers_must_not_set_mstatus(self):
        clean = self.image([("isr_a", words(csrrs(5, 0x300, 0), 0x30047073, support.MRET))])  # csrr, csrci
        self.assertEqual(stackbound.check_no_nesting(graph(), clean, ["isr_a"]), [])
        nesting = self.image([("isr_b", words(support.MRET)), ("leaf", words(csrrsi(0, 0x300, 8), 0x00008067))])
        found = stackbound.check_no_nesting(graph(), nesting, ["isr_b"])
        self.assertEqual(len(found), 1)
        self.assertIn("leaf writes mstatus", found[0])


if __name__ == "__main__":
    unittest.main()
