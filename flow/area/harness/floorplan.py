"""The floorplan model.

A bank array is a regular grid of `cols x rows` macros, all `R0`, with the macro's control pins on its
west edge and its data pins on its south edge. Every macro carries a halo on four sides and a routing
channel beyond the halo on its two pin edges, so neighbouring outlines are `2 * halo + channel` apart and
the array is boxed by halo + channel on the west and south and by halo on the east and north. The rest of
the box inside the power ring is the standard-cell region.

For a given arrangement the core is the smallest one that holds the logic at the stated utilisation
inside the aspect limit and the power ring: square when a square holds everything, otherwise stretched to
the block and, where the limit forces it, carrying wasted standard-cell area. Among arrangements the
smallest core wins; a complete grid wins a tie, then the more square macro block.
"""

import math
from dataclasses import dataclass

UM2_PER_MM2 = 1e6


@dataclass(frozen=True, order=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self):
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError(f"inverted rectangle {self}")

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return self.width * self.height

    def expanded(self, west, south=None, east=None, north=None):
        if south is None:
            south = east = north = west
        return Rect(self.x0 - west, self.y0 - south, self.x1 + east, self.y1 + north)

    def intersects(self, other):
        """True when the two share positive area; sharing an edge is not an overlap."""
        return self.x0 < other.x1 and other.x0 < self.x1 and self.y0 < other.y1 and other.y0 < self.y1

    def contains(self, other):
        return self.x0 <= other.x0 and other.x1 <= self.x1 and self.y0 <= other.y0 and other.y1 <= self.y1


@dataclass(frozen=True)
class Grid:
    """The standard-cell site and row the core is snapped up to."""

    site_w: float
    row_h: float

    @staticmethod
    def _snap(x, step):
        return math.ceil(x / step * (1 - 1e-12) - 1e-9) * step

    def snap_w(self, x):
        return self._snap(x, self.site_w)

    def snap_h(self, y):
        return self._snap(y, self.row_h)


@dataclass(frozen=True)
class Params:
    banks: int
    logic_um2: float
    utilisation: float
    halo_um: float
    channel_um: float
    ring_um: float
    max_aspect: float = 2.0


@dataclass(frozen=True)
class Macro:
    name: str
    x: float
    y: float
    orientation: str
    width: float
    height: float

    @property
    def rect(self) -> Rect:
        return Rect(self.x, self.y, self.x + self.width, self.y + self.height)


@dataclass(frozen=True)
class Floorplan:
    params: Params
    grid: Grid
    cols: int
    rows: int
    core: Rect
    inner: Rect
    macros: tuple[Macro, ...]
    channels: tuple[Rect, ...]
    keepout: Rect | None
    empty: Rect | None
    std_cells: tuple[Rect, ...]

    @property
    def banks(self) -> int:
        return len(self.macros)

    @property
    def gap(self) -> float:
        return 2 * self.params.halo_um + self.params.channel_um

    @property
    def halos(self) -> tuple[Rect, ...]:
        return tuple(m.rect.expanded(self.params.halo_um) for m in self.macros)

    def halo_rect(self, name):
        return self.macro_rect(name).expanded(self.params.halo_um)

    def macro_rect(self, name) -> Rect:
        return next(m for m in self.macros if m.name == name).rect

    @property
    def std_area(self) -> float:
        return sum(r.area for r in self.std_cells)

    @property
    def keepout_area(self) -> float:
        return self.inner.area - self.std_area

    @property
    def macro_area(self) -> float:
        return sum(m.rect.area for m in self.macros)

    @property
    def outline_area(self) -> float:
        return self.macro_area

    @property
    def halo_area(self) -> float:
        """The halo bands: each macro's halo rectangle less the macro itself."""
        return sum(r.area for r in self.halos) - self.macro_area

    @property
    def channel_area(self) -> float:
        return sum(r.area for r in self.channels)

    @property
    def ring_area(self) -> float:
        return self.core.area - self.inner.area

    @property
    def core_um2(self) -> float:
        return self.core.area

    @property
    def utilisation(self) -> float:
        return self.params.logic_um2 / self.std_area

    @property
    def aspect(self) -> float:
        return max(self.core.width, self.core.height) / min(self.core.width, self.core.height)

    @property
    def sides(self) -> dict[str, list[str]]:
        """Banks of the instruction SRAM first, then the data SRAM's: the two memories share the banks evenly."""
        names = [m.name for m in self.macros]
        split = (len(names) + 1) // 2
        return {"isram": names[:split], "dsram": names[split:]}

    @property
    def ok(self) -> bool:
        return all(c.ok for c in check(self))


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""


def arrangements(banks):
    """Every grid with room for `banks` macros whose only unused slots, if any, top the last column."""
    if banks == 0:
        return [(1, 1)]
    grids = []
    for cols in range(1, banks + 1):
        rows = -(-banks // cols)
        if cols * rows - banks < rows:
            grids.append((cols, rows))
    return grids


def arrange(params, macro_w, macro_h, grid, cols, rows):
    """The smallest core on the grid for one arrangement of banks."""
    channel, ring, limit = params.channel_um, params.ring_um, params.max_aspect
    banks = params.banks
    empties = cols * rows - banks
    if cols < 1 or rows < 1 or (banks and not 0 <= empties < rows):
        raise ValueError(f"a {cols} x {rows} grid cannot hold {banks} banks")

    place = params.logic_um2 / params.utilisation
    if banks == 0:
        iw, ih = grid.snap_w(math.sqrt(place)), grid.snap_h(math.sqrt(place))
        core, inner = Rect(0, 0, iw + 2 * ring, ih + 2 * ring), Rect(ring, ring, iw + ring, ih + ring)
        return Floorplan(params, grid, 1, 1, core, inner, (), (), None, None, (inner,))

    halo = params.halo_um
    gap = 2 * halo + channel
    kw = cols * macro_w + (cols - 1) * gap + 2 * halo + channel
    kh = rows * macro_h + (rows - 1) * gap + 2 * halo + channel
    free = empties * (macro_w + 2 * halo + channel) * (macro_h + 2 * halo + channel)
    need = place + kw * kh - free  # the least inner area with nothing wasted

    # The smallest core is square when that holds the block, the logic and the aspect limit. Otherwise it
    # is the best of: the block's own width with whatever height the logic needs (or the limit allows), the
    # block's own height likewise, or a core on the aspect limit with nothing wasted.
    w0, h0 = kw + 2 * ring, kh + 2 * ring
    reach = ring * (limit + 1) + math.sqrt(max(0.0, ring * ring * (limit + 1) ** 2 - limit * (4 * ring * ring - need)))
    slim = reach / limit
    candidates = (
        (math.sqrt(need) + 2 * ring, math.sqrt(need) + 2 * ring),
        (w0, max(h0, need / kw + 2 * ring, w0 / limit)),
        (max(w0, need / kh + 2 * ring, h0 / limit), h0),
        (slim, limit * slim),
        (limit * slim, slim),
    )
    feasible = [
        (w, h)
        for w, h in candidates
        if w0 - 1e-9 <= w and h0 - 1e-9 <= h and w <= limit * h + 1e-9 and h <= limit * w + 1e-9
    ]
    width, height = min(feasible, key=lambda wh: wh[0] * wh[1])
    iw, ih = grid.snap_w(width - 2 * ring), grid.snap_h(height - 2 * ring)
    for _ in range(4):  # snapping up may tip a core sitting on the aspect limit over it
        w, h = iw + 2 * ring, ih + 2 * ring
        if h > limit * w + 1e-9:
            iw = grid.snap_w(h / limit - 2 * ring)
        elif w > limit * h + 1e-9:
            ih = grid.snap_h(w / limit - 2 * ring)
        else:
            break

    core, inner = Rect(0, 0, iw + 2 * ring, ih + 2 * ring), Rect(ring, ring, iw + ring, ih + ring)
    keepout = Rect(ring, ring + ih - kh, ring + kw, ring + ih)
    ax, ay = ring + halo + channel, keepout.y0 + halo + channel

    macros = tuple(
        Macro(f"bank{k}", ax + (k // rows) * (macro_w + gap), ay + (k % rows) * (macro_h + gap), "R0", macro_w, macro_h)
        for k in range(banks)
    )
    channels = []
    for m in macros:
        channels.append(Rect(m.x - halo - channel, m.y - halo - channel, m.x - halo, m.y + macro_h + halo))
        channels.append(Rect(m.x - halo, m.y - halo - channel, m.x + macro_w + halo, m.y - halo))

    empty = None
    if empties:
        last_x = ax + (cols - 1) * (macro_w + gap)
        first_empty_y = ay + (banks - (cols - 1) * rows) * (macro_h + gap)
        empty = Rect(last_x - halo - channel, first_empty_y - halo - channel, keepout.x1, keepout.y1)

    std_cells = []
    if inner.x1 > keepout.x1:
        std_cells.append(Rect(keepout.x1, inner.y0, inner.x1, inner.y1))
    if keepout.y0 > inner.y0:
        std_cells.append(Rect(inner.x0, inner.y0, keepout.x1, keepout.y0))
    if empty is not None:
        std_cells.append(empty)
    return Floorplan(params, grid, cols, rows, core, inner, macros, tuple(channels), keepout, empty, tuple(std_cells))


def build(params, macro_w, macro_h, grid):
    """The floorplan with the smallest core over every arrangement of `params.banks` banks."""
    best = None
    for cols, rows in arrangements(params.banks):
        fp = arrange(params, macro_w, macro_h, grid, cols, rows)
        block = fp.keepout
        squareness = 0.0 if block is None else abs(math.log(block.width / block.height))
        this = (round(fp.core.area, 6), 1 if fp.empty is not None else 0, round(squareness, 9))
        if best is None or this < best[0]:
            best = (this, fp)
    return best[1]


def _first_overlap(rects):
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            if a.intersects(b):
                return f"{a} overlaps {b}"
    return ""


def check(fp):
    """The mechanical checks a floorplan must pass."""
    p = fp.params
    macros = [m.rect for m in fp.macros]
    halos, channels, std = list(fp.halos), list(fp.channels), list(fp.std_cells)
    occupied = macros + halos + channels
    checks = []

    def add(name, ok, detail=""):
        checks.append(Check(name, bool(ok), detail))

    add(
        "the floorplan holds the requested number of banks", len(fp.macros) == p.banks, f"{len(fp.macros)} of {p.banks}"
    )
    add("no two macro outlines overlap", not _first_overlap(macros), _first_overlap(macros))
    add("no two halos overlap", not _first_overlap(halos), _first_overlap(halos))
    add("no two channels overlap", not _first_overlap(channels), _first_overlap(channels))
    outside = [f"{r}" for r in occupied if not fp.inner.contains(r)]
    add("every macro, halo and channel lies inside the core", not outside, ", ".join(outside))
    clash = _first_overlap(std) or next((f"{r}" for r in std if any(r.intersects(o) for o in occupied)), "")
    if not clash:
        clash = next((f"{r}" for r in std if not fp.inner.contains(r)), "")
    add("the standard-cell region is clear of macros, halos and channels", not clash, clash)
    add(
        "the standard-cell region holds the logic at the stated utilisation",
        fp.std_area * p.utilisation >= p.logic_um2 - 1e-6,
        f"{fp.std_area:.1f} um2 at {p.utilisation:.2f} holds {fp.std_area * p.utilisation:.1f} of "
        f"{p.logic_um2:.1f} um2",
    )
    add("the core is not below the sum of the macro outlines", fp.core.area >= fp.outline_area - 1e-6)
    expected = Rect(0, 0, fp.inner.width + 2 * p.ring_um, fp.inner.height + 2 * p.ring_um)
    same_box = all(
        abs(a - b) <= 1e-3
        for a, b in zip(
            (fp.core.x0, fp.core.y0, fp.core.x1, fp.core.y1),
            (expected.x0, expected.y0, expected.x1, expected.y1),
            strict=True,
        )
    )
    closes = same_box and abs(fp.keepout_area - (fp.macro_area + fp.halo_area + fp.channel_area)) <= 1e-5 * max(
        1.0, fp.inner.area
    )
    add(
        "the area budget adds up to the core",
        closes,
        f"keepout {fp.keepout_area:.3f} um2, macros + halos + channels "
        f"{fp.macro_area + fp.halo_area + fp.channel_area:.3f} um2, core {fp.core}, expected {expected}",
    )
    add(
        "the core is within the aspect limit",
        fp.aspect <= p.max_aspect + 1e-9,
        f"{fp.aspect:.3f}:1 of {p.max_aspect}:1",
    )
    return checks


def largest_under(bound_um2, params_for, macro_w, macro_h, grid, at_most=32):
    """The floorplan with the most banks whose core stays under `bound_um2` (zero banks when none does)."""
    best = build(params_for(0), macro_w, macro_h, grid)
    for banks in range(best.banks + 1, at_most + 1):
        fp = build(params_for(banks), macro_w, macro_h, grid)
        if fp.core.area <= bound_um2 + 1e-6:
            best = fp
    return best


def _rect(list_form):
    if list_form is None:
        return None
    x0, y0, x1, y1 = list_form
    return Rect(x0, y0, x1, y1)


def from_doc(doc, grid=None):
    """The floorplan a `measure.to_doc` document describes, for re-running its checks without the tools.

    Coordinates were rounded to 0.0001 µm on the way out, so the rebuilt floorplan is the recorded one to
    that precision; the checks carry a tolerance for it.
    """
    p = doc["params"]
    params = Params(
        p["banks"], p["logic_um2"], p["utilisation"], p["halo_um"], p["channel_um"], p["ring_um"], p["max_aspect"]
    )
    macros = tuple(
        Macro(m["name"], m["x"], m["y"], m["orientation"], m["width_um"], m["height_um"]) for m in doc["macros"]
    )
    return Floorplan(
        params,
        grid or Grid(0.005, 0.005),
        doc["cols"],
        doc["rows"],
        _rect([0, 0, doc["core"]["width_um"], doc["core"]["height_um"]]),
        _rect(doc["inner"]),
        macros,
        tuple(_rect(r) for r in doc["channels"]),
        None,
        _rect(doc["unused_slot"]),
        tuple(_rect(r) for r in doc["std_cells"]),
    )
