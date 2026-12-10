"""Field paths of the sample record.

A path names a field of the inventory, for example particle_size.value or
process_steps[].temperature.value, where [] stands for every element of an array. A pointer
locates one value in one record, for example ("process_steps", 0, "temperature").
"""

import re
from functools import lru_cache

from schema.models import BLOCKS, load_inventory

POINTER_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


@lru_cache(maxsize=None)
def scientific_paths() -> tuple[str, ...]:
    """Return the 97 scientific field paths in inventory order."""
    inventory = load_inventory()
    return tuple(spec["path"] for block in BLOCKS for spec in inventory[block])


def block_counts() -> dict[str, int]:
    """Return the number of field paths in each block of the inventory."""
    inventory = load_inventory()
    return {block: len(inventory[block]) for block in BLOCKS}


def field_spec(path: str) -> dict | None:
    """Return the inventory entry of a path, or None."""
    for block in BLOCKS:
        for spec in load_inventory()[block]:
            if spec["path"] == path:
                return spec
    return None


@lru_cache(maxsize=None)
def quantity_paths() -> tuple[str, ...]:
    """Return the paths of value and unit pairs, such as particle_size."""
    paths = scientific_paths()
    return tuple(p.removesuffix(".value") for p in paths
                 if p.endswith(".value") and p.removesuffix(".value") + ".unit" in paths)


def iter_pointers(record: dict, path: str) -> list[tuple[tuple, object]]:
    """Return (pointer, value) for every value found at a path. Array segments contribute
    each element."""
    current: list[tuple[tuple, object]] = [((), record)]
    for part in path.split("."):
        key, is_array = part.removesuffix("[]"), part.endswith("[]")
        found = []
        for pointer, node in current:
            if not isinstance(node, dict) or node.get(key) is None:
                continue
            value = node[key]
            if is_array and isinstance(value, list):
                found.extend(((*pointer, key, i), item) for i, item in enumerate(value)
                             if item is not None)
            else:
                found.append(((*pointer, key), value))
        current = found
    return current


def values_at(record: dict, path: str) -> list:
    """Return every value found at a path."""
    return [value for _, value in iter_pointers(record, path)]


def is_populated(value) -> bool:
    """Return True for a reported value. None, empty text, empty containers and a value
    object without a value are not populated. Zero and false are populated."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        if "value" in value:
            return is_populated(value["value"])
        return any(is_populated(v) for v in value.values())
    if isinstance(value, list):
        return any(is_populated(v) for v in value)
    return True


def populated(record: dict, path: str) -> bool:
    """Return True when any value at the path is populated."""
    return any(is_populated(value) for value in values_at(record, path))


def pointer_path(pointer: tuple) -> str:
    """Return the field path of a pointer: ("process_steps", 0, "time") -> process_steps[].time."""
    parts: list[str] = []
    for item in pointer:
        if isinstance(item, int):
            if parts:
                parts[-1] += "[]"
        else:
            parts.append(str(item))
    return ".".join(parts)


def parse_pointer(text: str) -> tuple:
    """Read process_steps[0].temperature as ("process_steps", 0, "temperature")."""
    return tuple(int(index) if index else name for name, index in POINTER_PART.findall(text))


def get_pointer(record: dict, pointer: tuple):
    """Return the value at a pointer, or None when it does not exist."""
    node = record
    for item in pointer:
        try:
            node = node[item]
        except (KeyError, IndexError, TypeError):
            return None
    return node


def owner_pointer(record: dict, loc: tuple) -> tuple:
    """Return the record location a validation error refers to: the deepest part of loc that
    exists in the record, widened from value or unit to their value and unit pair."""
    pointer: tuple = ()
    for depth in range(len(loc), 0, -1):
        if get_pointer(record, tuple(loc[:depth])) is not None:
            pointer = tuple(loc[:depth])
            break
    if pointer and pointer[-1] in ("value", "unit"):
        pointer = pointer[:-1]
    return pointer


def pop_pointer(record: dict, pointer: tuple):
    """Remove and return the value at a pointer. A missing pointer returns None."""
    parent = get_pointer(record, pointer[:-1])
    try:
        if isinstance(parent, dict):
            return parent.pop(pointer[-1], None)
        if isinstance(parent, list):
            value, parent[pointer[-1]] = parent[pointer[-1]], None
            return value
    except (IndexError, TypeError):
        return None
    return None


def set_pointer(record: dict, pointer: tuple, value) -> bool:
    """Set the value at a pointer, creating missing objects. An array element must exist.
    Returns False when the pointer cannot be reached."""
    node = record
    for item, following in zip(pointer, pointer[1:]):
        if isinstance(item, int):
            if not isinstance(node, list) or item >= len(node):
                return False
            node = node[item]
        elif isinstance(node, dict):
            if node.get(item) is None:
                node[item] = [] if isinstance(following, int) else {}
            node = node[item]
        else:
            return False
    last = pointer[-1]
    if isinstance(last, int):
        if not isinstance(node, list) or last >= len(node):
            return False
    elif not isinstance(node, dict):
        return False
    node[last] = value
    return True


def set_path(record: dict, path: str, value) -> None:
    """Set a path without array segments, creating intermediate objects."""
    *parents, last = path.split(".")
    node = record
    for part in parents:
        node = node.setdefault(part, {})
    node[last] = value
