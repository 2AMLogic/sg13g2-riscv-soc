"""The build's reading of the strict-link diagnostic. No compiler needed: it reads what the linker said."""

import unittest

from harness import build

ONE_REGION = (
    "ld: uartmon.strict.elf section `.text' will not fit in region `ISRAM'\n"
    "ld: region `ISRAM' overflowed by 388 bytes\n"
    "collect2: error: ld returned 1 exit status"
)
TWO_REGIONS = (
    "ld: uartmon.strict.elf section `.text' will not fit in region `ISRAM'\n"
    "ld: uartmon.strict.elf section `.data' will not fit in region `DSRAM'\n"
    "ld: region `ISRAM' overflowed by 72 bytes\n"
    "ld: region `DSRAM' overflowed by 32 bytes\n"
    "collect2: error: ld returned 1 exit status"
)


class StrictOverflow(unittest.TestCase):
    """``strict_overflow`` is the one reading of the linker's message, for the measurement and the report."""

    def test_an_overflowing_region_by_its_byte_count_under_its_memory_map_key(self):
        self.assertEqual(build.strict_overflow(ONE_REGION), {"isram": 388})

    def test_every_overflowing_region_is_kept(self):
        self.assertEqual(build.strict_overflow(TWO_REGIONS), {"isram": 72, "dsram": 32})

    def test_a_message_with_no_overflow_names_no_region(self):
        self.assertEqual(build.strict_overflow(""), {})
        self.assertEqual(build.strict_overflow("collect2: error: ld returned 1 exit status"), {})


if __name__ == "__main__":
    unittest.main()
