"""A gate-level netlist reader: the instances in every module, areas rolled up the hierarchy, black boxes."""

import re
from dataclasses import dataclass, field

# A simple identifier, or an escaped one: yosys folds generate scopes into names like
# `\gen_cntrs[0].gen_imp.mcounters_variable_i` and writes parameterised modules as `\$paramod...\name`.
IDENT = r"(?:\\[^\s(),;#]+|[A-Za-z_][\w$]*)"
DECLARATION = re.compile(
    r"^\s*(input|output|inout|wire|reg|tri|tri0|tri1|supply0|supply1|assign|parameter|localparam|integer|genvar|real)\b",
    re.S,
)
INSTANCE = re.compile(r"^\s*(" + IDENT + r")(\s*#\s*\(.*?\))?\s+(" + IDENT + r")\s*\(", re.S)
BASE = re.compile(r"^\\?\$paramod(\$[0-9a-f]+)?\\([^\\]+)")


def _name(token):
    """A module or instance type as yosys names it once a leading escape on `$paramod` is dropped."""
    return token[1:] if token.startswith("\\$") else token


def base_name(module):
    """The module a parameterised copy (`$paramod...\\name`) was derived from."""
    m = BASE.match(module)
    return m.group(2) if m else module


@dataclass(frozen=True)
class Cell:
    type: str
    name: str


@dataclass(frozen=True)
class Module:
    name: str
    cells: tuple[Cell, ...]

    @property
    def base(self) -> str:
        return base_name(self.name)


@dataclass(frozen=True)
class Node:
    path: str
    module: str
    instance: str | None
    own_um2: float
    counts: dict[str, int]
    children: dict[str, "Node"] = field(default_factory=dict)
    blackboxes: dict[str, int] = field(default_factory=dict)

    @property
    def base(self) -> str:
        return base_name(self.module)

    @property
    def total_um2(self) -> float:
        return self.own_um2 + sum(child.total_um2 for child in self.children.values())

    @property
    def is_blackbox(self) -> bool:
        return bool(self.blackboxes) and not self.children and not self.counts

    @property
    def instance_count(self) -> int:
        return (
            sum(self.counts.values())
            + sum(self.blackboxes.values())
            + sum(c.instance_count for c in self.children.values())
        )

    def child(self, path):
        """The node at `path`. An instance name may itself hold dots (yosys folds a generate scope into
        it, as `g_isram_1rw.u_isram`), so the longest matching instance name wins at each step."""
        node, rest = self, path
        while rest:
            for name in sorted(node.children, key=len, reverse=True):
                if rest == name or rest.startswith(name + "."):
                    node, rest = node.children[name], rest[len(name) :].lstrip(".")
                    break
            else:
                raise KeyError(path)
        return node

    def walk(self):
        yield self
        for child in self.children.values():
            yield from child.walk()

    def count(self, cell_type) -> int:
        return self.counts.get(cell_type, 0) + sum(child.count(cell_type) for child in self.children.values())

    def unknown_types(self):
        """Cell types that are neither library cells nor modules defined in the netlist, path by path."""
        found = sorted(self.blackboxes)
        for child in self.children.values():
            found.extend(found_type for found_type in child.unknown_types() if found_type not in found)
        return found

    def blackbox_count(self, cell_type) -> int:
        return self.blackboxes.get(cell_type, 0) + sum(
            child.blackbox_count(cell_type) for child in self.children.values()
        )


def parse(text):
    """Every module in a netlist with the cells it instantiates, by module name."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    modules = {}
    for m in re.finditer(r"^module\s+(\S+?)\s*[\(#;]", text, re.M):
        name = _name(m.group(1))
        end = text.index(";", m.end())
        stop = re.search(r"^endmodule", text[end:], re.M).start() + end
        cells = []
        for statement in text[end:stop].split(";"):
            if DECLARATION.match(statement):
                continue
            found = INSTANCE.match(statement)
            if found:
                instance = found.group(3)
                cells.append(Cell(_name(found.group(1)), instance[1:] if instance.startswith("\\") else instance))
        modules[name] = Module(name, tuple(cells))
    if not modules:
        raise ValueError("no module in this netlist")
    return modules


def area_tree(modules, cell_areas, top):
    """The instance tree under `top`, with each node's own cell area rolled up from the Liberty areas.

    A cell whose type is neither a library cell nor a module of the netlist is a black box: it is counted,
    contributes no area, and is named by `unknown_types`.
    """
    if top not in modules:
        raise ValueError(f"top module {top} is not in the netlist")

    def build(path, name, instance):
        own, counts, children = 0.0, {}, {}
        for cell in modules[name].cells:
            if cell.type in cell_areas:
                own += cell_areas[cell.type]
                counts[cell.type] = counts.get(cell.type, 0) + 1
            elif cell.type in modules:
                child_path = f"{path}.{cell.name}" if path else cell.name
                children[cell.name] = build(child_path, cell.type, cell.name)
            else:
                child_path = f"{path}.{cell.name}" if path else cell.name
                children[cell.name] = Node(child_path, cell.type, cell.name, 0.0, {}, {}, {cell.type: 1})
        return Node(path, name, instance, own, counts, children, {})

    return build("", top, None)
