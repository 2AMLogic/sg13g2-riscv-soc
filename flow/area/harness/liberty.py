"""A small Liberty reader: the area of every cell and the cells declared as latches."""

import re
from dataclasses import dataclass


class LibertyError(Exception):
    pass


@dataclass(frozen=True)
class Latch:
    enable: str
    data_in: str | None
    pins: tuple[str, ...]

    @property
    def polarity(self) -> str:
        return "negative" if self.enable.startswith("!") else "positive"


def _cells(text):
    """Yield (cell name, body) for every top-level `cell` group."""
    for m in re.finditer(r'\bcell\s*\(\s*"?([\w.$-]+)"?\s*\)\s*\{', text):
        depth, j = 1, m.end()
        while depth and j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        yield m.group(1), text[m.end() : j - 1]


def _groups(body, keyword):
    """Yield the bodies of the `keyword (...) { ... }` groups that sit directly in a cell body."""
    depth, start = 0, None
    for i, ch in enumerate(body):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                head = body[:start].rstrip()
                if re.search(r"(^|\n)\s*" + keyword + r"\s*\([^()]*\)\s*$", head):
                    yield body[start + 1 : i]
                start = None


def _attr(block, name):
    m = re.search(r"\n\s*" + name + r"\s*:\s*(?:\"([^\"]*)\"|([^;\s]+))\s*;", block)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def cell_areas(text):
    """`area` of every cell, in the library's square units (µm² for sg13g2_stdcell)."""
    areas = {}
    for name, body in _cells(text):
        value = _attr("\n" + body, "area")
        if value is None:
            raise LibertyError(f"cell {name} has no area")
        areas[name] = float(value)
    if not areas:
        raise LibertyError("no cell in this Liberty")
    return areas


def latches(text):
    """Every cell with a `latch` group: its enable expression, its data pin and its pin names."""
    out = {}
    for name, body in _cells(text):
        for block in _groups(body, "latch"):
            pins = tuple(re.findall(r"\bpin\s*\(\s*\"?([\w.$-]+)\"?\s*\)", body))
            out[name] = Latch(_attr("\n" + block, "enable"), _attr("\n" + block, "data_in"), pins)
    return out
