"""Accounting of an image against each region, and the per-region verdict."""

import unittest

from harness import account, elf32
from harness.account import AccountingError, Fit
from harness.elf32 import PT_LOAD, SHF_ALLOC, SHT_PROGBITS, Elf, Section, Segment
from harness.memmap import DSRAM, ISRAM, ROM

from . import support


def fits_for(elf, stack):
    use = account.account_image(elf)
    return use, [Fit(ISRAM, use["isram"].used), Fit(DSRAM, use["dsram"].used + stack)]


class PerRegionVerdict(unittest.TestCase):
    """Exceeding either region is reported even when the total fits in 8 KiB."""

    def test_both_fit(self):
        _, fits = fits_for(support.image(code=2000, data=8, bss=500), stack=200)
        verdict = account.verdict(fits)
        self.assertTrue(verdict["fits"])
        self.assertEqual(verdict["overflowing"], [])

    def test_instruction_sram_overflow_with_total_under_8k(self):
        _, fits = fits_for(support.image(code=5000, data=8, bss=900), stack=100)
        verdict = account.verdict(fits)
        self.assertEqual(verdict["combined_required"], 5008 + 908 + 100)
        self.assertLess(verdict["combined_required"], 8192)
        self.assertTrue(verdict["combined_fits"])
        self.assertFalse(verdict["fits"])
        self.assertEqual(verdict["overflowing"], ["isram"])
        self.assertEqual(fits[0].overflow, 5008 - 4096)
        self.assertEqual(fits[0].headroom, -(5008 - 4096))
        self.assertIn("OVERFLOW by 912 bytes", fits[0].describe())
        self.assertTrue(fits[1].fits)

    def test_data_sram_overflow_with_total_under_8k(self):
        _, fits = fits_for(support.image(code=2000, data=8, bss=4200), stack=100)
        verdict = account.verdict(fits)
        self.assertLess(verdict["combined_required"], 8192)
        self.assertTrue(verdict["combined_fits"])
        self.assertFalse(verdict["fits"])
        self.assertEqual(verdict["overflowing"], ["dsram"])
        self.assertEqual(fits[1].overflow, 8 + 4200 + 100 - 4096)

    def test_stack_alone_can_overflow_the_data_sram(self):
        use, fits = fits_for(support.image(code=1000, data=0, bss=4000), stack=97)
        self.assertLessEqual(use["dsram"].used, DSRAM.size)
        self.assertEqual(account.verdict(fits)["overflowing"], ["dsram"])
        self.assertEqual(fits[1].overflow, 1)

    def test_exact_fit_is_a_fit(self):
        _, fits = fits_for(support.image(code=4096, data=0, bss=4000), stack=96)
        self.assertTrue(account.verdict(fits)["fits"])
        self.assertEqual([fit.headroom for fit in fits], [0, 0])

    def test_one_byte_over_is_an_overflow(self):
        _, fits = fits_for(support.image(code=4097, data=0, bss=16), stack=16)
        self.assertEqual(account.verdict(fits)["overflowing"], ["isram"])
        self.assertEqual(fits[0].overflow, 1)


class SectionAccounting(unittest.TestCase):
    def test_load_image_is_charged_where_it_is_stored(self):
        use = account.account_image(support.image(code=1000, data=24, bss=100))
        isram = [(row.section, row.role, row.size) for row in use["isram"].rows]
        dsram = [(row.section, row.role, row.size) for row in use["dsram"].rows]
        self.assertEqual(isram, [(".text", "runtime", 1000), (".data", "load image", 24)])
        self.assertEqual(dsram, [(".data", "runtime", 24), (".bss", "runtime", 100)])
        self.assertEqual(use["isram"].used, 1024)
        self.assertEqual(use["dsram"].used, 124)
        self.assertEqual(use["rom"].used, 0)

    def test_alignment_padding_counts_toward_the_requirement(self):
        sections = [
            Section(".text", SHT_PROGBITS, SHF_ALLOC, ISRAM.base, 0x100, 10, 2),
            Section(".rodata", SHT_PROGBITS, SHF_ALLOC, ISRAM.base + 16, 0x110, 8, 16),
        ]
        segments = [Segment(PT_LOAD, 0x100, ISRAM.base, ISRAM.base, 24, 24, 5)]
        use = account.account_image(Elf(sections, segments, [], ISRAM.base))["isram"]
        self.assertEqual(use.section_bytes, 18)
        self.assertEqual(use.padding, 6)
        self.assertEqual(use.used, 24)
        self.assertEqual([row.pad_before for row in use.rows], [0, 6])

    def test_a_gap_before_the_first_section_counts(self):
        use = account.account_image(support.image(code=100, data=8, bss=8, data_gap=32))["dsram"]
        self.assertEqual(use.rows[0].pad_before, 32)
        self.assertEqual(use.used, 48)

    def test_boot_rom_is_a_separate_region(self):
        sections = [Section(".text", SHT_PROGBITS, SHF_ALLOC, ROM.base, 0x100, 8, 4)]
        segments = [Segment(PT_LOAD, 0x100, ROM.base, ROM.base, 8, 8, 5)]
        use = account.account_image(Elf(sections, segments, [], 0))
        self.assertEqual((use["rom"].used, use["isram"].used, use["dsram"].used), (8, 0, 0))

    def test_overflowing_section_stays_attributed_to_its_region(self):
        use = account.account_image(support.image(code=70000, data=0, bss=4))
        self.assertEqual(use["isram"].used, 70000)

    def test_non_allocated_and_empty_sections_are_ignored(self):
        elf = support.image(code=100, data=0, bss=4)
        elf.sections.append(Section(".comment", SHT_PROGBITS, 0, 0, 0x2000, 50, 1))
        elf.sections.append(Section(".empty", SHT_PROGBITS, SHF_ALLOC, 0x7000_0000, 0x2000, 0, 1))
        self.assertEqual(account.account_image(elf)["isram"].used, 100)

    def test_section_outside_every_region_is_an_error(self):
        sections = [Section(".text", SHT_PROGBITS, SHF_ALLOC, 0x8000_0000, 0x100, 8, 4)]
        segments = [Segment(PT_LOAD, 0x100, 0x8000_0000, 0x8000_0000, 8, 8, 5)]
        with self.assertRaisesRegex(AccountingError, "lies in no region"):
            account.account_image(Elf(sections, segments, [], 0))

    def test_overlapping_sections_are_an_error(self):
        sections = [
            Section(".a", SHT_PROGBITS, SHF_ALLOC, ISRAM.base, 0x100, 16, 4),
            Section(".b", SHT_PROGBITS, SHF_ALLOC, ISRAM.base + 8, 0x110, 16, 4),
        ]
        with self.assertRaisesRegex(AccountingError, "overlaps"):
            account.account_image(Elf(sections, [], [], 0))

    def test_sections_and_segments_must_agree(self):
        elf = support.image(code=100, data=0, bss=4)
        elf.segments[0] = Segment(PT_LOAD, 0x1000, ISRAM.base, ISRAM.base, 164, 164, 5)
        with self.assertRaisesRegex(AccountingError, "loadable segments end at 164"):
            account.account_image(elf)


class ElfReader(unittest.TestCase):
    def test_parses_sections_segments_and_symbols(self):
        text = support.words(support.addi(1, 0, 5), support.MRET)
        elf = Elf.parse(support.elf_bytes(text, ISRAM.base, [("entry", ISRAM.base, 8, elf32.STT_FUNC)]))
        section = elf.section(".text")
        self.assertEqual((section.addr, section.size, section.align, section.alloc), (ISRAM.base, 8, 2, True))
        self.assertEqual(elf.contents(section), text)
        self.assertEqual(elf.entry, ISRAM.base)
        self.assertEqual([(s.name, s.value, s.size) for s in elf.functions()], [("entry", ISRAM.base, 8)])
        self.assertEqual(elf.address_of("entry"), ISRAM.base)
        self.assertEqual(elf.read_word(ISRAM.base + 4), support.MRET)
        self.assertEqual(elf.load_address(section), ISRAM.base)
        self.assertEqual(account.account_image(elf)["isram"].used, 8)

    def test_rejects_what_it_cannot_read(self):
        with self.assertRaises(elf32.ElfError):
            Elf.parse(b"not an elf")
        wrong_machine = bytearray(support.elf_bytes(b"\0\0\0\0", 0))
        wrong_machine[18] = 3
        with self.assertRaisesRegex(elf32.ElfError, "not a RISC-V"):
            Elf.parse(bytes(wrong_machine))
        with self.assertRaisesRegex(elf32.ElfError, "not found"):
            Elf.parse(support.elf_bytes(b"\0\0\0\0", 0)).address_of("missing")


if __name__ == "__main__":
    unittest.main()
