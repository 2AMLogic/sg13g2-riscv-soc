"""Per-region accounting of a linked image.

Sizes come from the ELF section and program headers, never from the length of
a padded memory image: a ``$readmemh`` file padded to the depth of a memory
has the same length whatever it holds.

Each allocated section is charged to the region where it lives at run time.
A section whose initial values load from somewhere else (``.data``) is also
charged, as a load image, to the region that holds those bytes. A region's
requirement is its extent, from the region base to the last byte used, so
alignment padding and gaps count.

The verdict is per region. A combined total that fits in the sum of the
regions says nothing about either one.
"""

from dataclasses import dataclass, field

from . import elf32
from .memmap import REGIONS, Region, region_for


class AccountingError(Exception):
    pass


@dataclass
class Row:
    section: str
    role: str  # "runtime" or "load image"
    start: int
    size: int
    align: int
    pad_before: int = 0

    @property
    def end(self) -> int:
        return self.start + self.size


@dataclass
class RegionUse:
    region: Region
    rows: list = field(default_factory=list)

    @property
    def section_bytes(self) -> int:
        return sum(row.size for row in self.rows)

    @property
    def padding(self) -> int:
        return sum(row.pad_before for row in self.rows)

    @property
    def used(self) -> int:
        """Extent from the region base to the last byte used."""
        return self.rows[-1].end - self.region.base if self.rows else 0


@dataclass(frozen=True)
class Fit:
    region: Region
    required: int

    @property
    def available(self) -> int:
        return self.region.size

    @property
    def headroom(self) -> int:
        """Bytes left; negative when the region overflows."""
        return self.available - self.required

    @property
    def fits(self) -> bool:
        return self.required <= self.available

    @property
    def overflow(self) -> int:
        return max(0, -self.headroom)

    def describe(self) -> str:
        if self.fits:
            return f"fits, {self.headroom} bytes of headroom"
        return f"OVERFLOW by {self.overflow} bytes"


def account_image(elf: elf32.Elf, regions=REGIONS) -> dict:
    """Charge every allocated section of the image to a region."""
    use = {region.key: RegionUse(region) for region in regions}

    def charge(section, role, start):
        region = region_for(start, regions)
        if region is None:
            raise AccountingError(
                f"section {section.name} ({role}) at {start:#010x} lies in no region of the memory map"
            )
        use[region.key].rows.append(Row(section.name, role, start, section.size, section.align))

    for section in elf.sections:
        if not section.alloc or section.size == 0:
            continue
        charge(section, "runtime", section.addr)
        load = elf.load_address(section)
        if load != section.addr:
            charge(section, "load image", load)

    for region_use in use.values():
        region_use.rows.sort(key=lambda row: row.start)
        cursor = region_use.region.base
        for row in region_use.rows:
            if row.start < cursor:
                raise AccountingError(
                    f"section {row.section} ({row.role}) at {row.start:#010x} overlaps the previous one"
                )
            row.pad_before = row.start - cursor
            cursor = row.end

    _check_against_segments(elf, use, regions)
    return use


def _check_against_segments(elf, use, regions):
    """The loadable segments must describe the same extents as the sections."""
    extent = {}

    def note(start, length):
        if length == 0:
            return
        region = region_for(start, regions)
        if region is None:
            raise AccountingError(f"loadable segment at {start:#010x} lies in no region of the memory map")
        extent[region.key] = max(extent.get(region.key, 0), start + length - region.base)

    for seg in elf.segments:
        if seg.type == elf32.PT_LOAD:
            note(seg.paddr, seg.filesz)
            note(seg.vaddr, seg.memsz)
    for key, region_use in use.items():
        if extent.get(key, 0) != region_use.used:
            raise AccountingError(
                f"{region_use.region.name}: sections end at {region_use.used} bytes but the loadable "
                f"segments end at {extent.get(key, 0)} bytes"
            )


def verdict(fits) -> dict:
    """Overall fit: every region must fit on its own."""
    fits = list(fits)
    required = sum(fit.required for fit in fits)
    available = sum(fit.available for fit in fits)
    return {
        "fits": all(fit.fits for fit in fits),
        "overflowing": [fit.region.key for fit in fits if not fit.fits],
        "combined_required": required,
        "combined_available": available,
        "combined_fits": required <= available,
    }
