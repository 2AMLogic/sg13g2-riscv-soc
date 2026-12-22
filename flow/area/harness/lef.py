"""A small LEF reader: macro outline, pin geometry, obstructions, and the site and layer tables."""

import re
from dataclasses import dataclass

Num = float
Box = tuple[Num, Num, Num, Num]
EDGES = ("W", "E", "S", "N")
ON_EDGE_UM = 0.01  # a pin square is drawn on the boundary it belongs to
BLOCKS = ("MACRO", "SITE", "LAYER", "VIA", "VIARULE", "UNITS", "PROPERTYDEFINITIONS", "DENSITY", "NONDEFAULTRULE")


class LefError(Exception):
    pass


@dataclass(frozen=True)
class Obstruction:
    layer: str
    rects: tuple[Box, ...] = ()
    polygons: tuple[tuple[tuple[Num, Num], ...], ...] = ()


@dataclass(frozen=True)
class Pin:
    name: str
    direction: str
    use: str
    layers: tuple[str, ...]
    rects: tuple[Box, ...]


@dataclass(frozen=True)
class Macro:
    name: str
    klass: str
    origin: tuple[Num, Num]
    width: Num
    height: Num
    pins: tuple[Pin, ...]
    obstructions: tuple[Obstruction, ...]

    @property
    def area(self) -> Num:
        return self.width * self.height

    def pin(self, name: str) -> Pin:
        for pin in self.pins:
            if pin.name == name:
                return pin
        raise LefError(f"macro {self.name} has no pin {name}")


@dataclass(frozen=True)
class Layer:
    type: str
    direction: str
    pitch: Num
    width: Num


@dataclass(frozen=True)
class Tech:
    grid: Num | None
    sites: dict[str, tuple[Num, Num]]
    layers: dict[str, Layer]


def _tokens(text):
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|#[^\n]*|;|[^\s;"#]+', text)
    return [token for token in tokens if not token.startswith("#")]


def _top_blocks(toks):
    """Yield `(keyword, name, body tokens)` for every top-level block, and `(word, "", rest)` for a plain statement.

    A block ends at its own `END`: `END <name>` for a named block, `END <keyword>` for `UNITS` and
    `PROPERTYDEFINITIONS`. The `END`s nested in a MACRO (its pins, ports and obstructions) name other things.
    """
    i, n = 0, len(toks)
    while i < n:
        t = toks[i]
        if t in BLOCKS:
            name = toks[i + 1] if i + 1 < n else ""
            j = i + 2
            while j + 1 < n and not (toks[j] == "END" and toks[j + 1] in (name, t)):
                j += 1
            yield t, name, toks[i + 2 : j]
            i = j + 2
        elif t == "END":
            i += 2
        else:
            j = i
            while j < n and toks[j] != ";":
                j += 1
            yield t, "", toks[i + 1 : j]
            i = j + 1


def _skip_statement(toks, i):
    while i < len(toks) and toks[i] != ";":
        i += 1
    return i + 1


def _pin(toks, i, name):
    direction = use = ""
    layers, rects = [], []
    i += 1
    while i + 1 < len(toks) and not (toks[i] == "END" and toks[i + 1] == name):
        t = toks[i]
        if t == "DIRECTION":
            direction = toks[i + 1]
        elif t == "USE":
            use = toks[i + 1]
        elif t == "LAYER":
            layers.append(toks[i + 1])
        elif t == "RECT":
            rects.append(tuple(float(x) for x in toks[i + 1 : i + 5]))
        i += 1
    return Pin(name, direction, use, tuple(dict.fromkeys(layers)), tuple(rects)), i + 2


def _obs(toks, i):
    obstructions: list[Obstruction] = []
    layer, rects, polygons = None, [], []

    def flush():
        if layer is not None:
            obstructions.append(Obstruction(layer, tuple(rects), tuple(polygons)))

    while i < len(toks) and toks[i] != "END":
        t = toks[i]
        if t == "LAYER":
            flush()
            layer, rects, polygons = toks[i + 1], [], []
            i += 2
        elif t == "RECT":
            rects.append(tuple(float(x) for x in toks[i + 1 : i + 5]))
            i += 5
        elif t == "POLYGON":
            nums = []
            i += 1
            while toks[i] != ";":
                nums.append(float(toks[i]))
                i += 1
            polygons.append(tuple(zip(nums[0::2], nums[1::2], strict=False)))
        else:
            i += 1
    flush()
    return obstructions, i + 1


def _macro(name, toks):
    klass, origin, size = "", (0.0, 0.0), None
    pins, obstructions = [], []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "CLASS":
            klass = toks[i + 1]
            i = _skip_statement(toks, i)
        elif t == "ORIGIN":
            origin = (float(toks[i + 1]), float(toks[i + 2]))
            i = _skip_statement(toks, i)
        elif t == "SIZE":
            size = (float(toks[i + 1]), float(toks[i + 3]))
            i = _skip_statement(toks, i)
        elif t == "PIN":
            pin, i = _pin(toks, i, toks[i + 1])
            pins.append(pin)
        elif t == "OBS":
            found, i = _obs(toks, i + 1)
            obstructions.extend(found)
        else:
            i += 1
    if size is None:
        raise LefError(f"macro {name} has no SIZE")
    return Macro(name, klass, origin, size[0], size[1], tuple(pins), tuple(obstructions))


def parse_macros(text):
    """Every `MACRO` in a LEF file, by name."""
    macros = {name: _macro(name, body) for keyword, name, body in _top_blocks(_tokens(text)) if keyword == "MACRO"}
    if not macros:
        raise LefError("no MACRO in this LEF")
    return macros


def parse_sites(text):
    """`SITE` names with their `SIZE`, from any LEF."""
    sites = {}
    for keyword, name, body in _top_blocks(_tokens(text)):
        if keyword == "SITE":
            for k, t in enumerate(body):
                if t == "SIZE":
                    sites[name] = (float(body[k + 1]), float(body[k + 3]))
    return sites


def parse_tech(text):
    """The manufacturing grid, the `SITE` sizes and the routing `LAYER`s of a tech LEF."""
    grid, layers = None, {}
    for keyword, name, body in _top_blocks(_tokens(text)):
        if keyword == "" and name == "":
            continue
        if keyword == "MANUFACTURINGGRID" and body:
            grid = float(body[0])
        elif keyword == "LAYER":
            attrs = {}
            i = 0
            while i + 1 < len(body):
                # WIDTH inside MINIMUMCUT or SPACINGTABLE is a rule threshold.
                if body[i] in ("TYPE", "DIRECTION", "PITCH", "WIDTH"):
                    attrs[body[i]] = body[i + 1]
                i = _skip_statement(body, i)
            if attrs.get("TYPE") == "ROUTING" and "PITCH" in attrs and "WIDTH" in attrs:
                layers[name] = Layer(
                    "ROUTING", attrs.get("DIRECTION", ""), float(attrs["PITCH"]), float(attrs["WIDTH"])
                )
    return Tech(grid, parse_sites(text), layers)


def edges(macro, pin):
    """The boundary edges of `macro` that `pin` is drawn on, as letters in W, E, S, N order."""
    ox, oy = macro.origin
    found = set()
    for x0, y0, x1, y1 in pin.rects:
        x0, y0, x1, y1 = x0 - ox, y0 - oy, x1 - ox, y1 - oy
        if x0 <= ON_EDGE_UM:
            found.add("W")
        if x1 >= macro.width - ON_EDGE_UM:
            found.add("E")
        if y0 <= ON_EDGE_UM:
            found.add("S")
        if y1 >= macro.height - ON_EDGE_UM:
            found.add("N")
    return tuple(edge for edge in EDGES if edge in found)


def pins_by_edge(macro):
    """Pin names by boundary edge; only edges that carry pins are present."""
    out = {}
    for pin in macro.pins:
        for edge in edges(macro, pin):
            out.setdefault(edge, []).append(pin.name)
    return out
