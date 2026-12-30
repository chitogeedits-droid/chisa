"""Gradual type parser, formatter, compatibility checker, and runtime validator for Chisa.

Supports:
- Atomic types: any, num, int, float, str, bool, list, map, tensor, fn, null
- Optional types: T? (shorthand for T | null)
- Union types: A | B | C
- Generic container types: list[T], map[K, V]
"""

from __future__ import annotations

from typing import Any

from .tokens import TYPE_NAMES

_BASE_TYPES = TYPE_NAMES


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    parts.append(text[start:].strip())
    return [p for p in parts if p]


def parse_type(ann: str) -> tuple[str, Any] | None:
    """Parse a type string into a structured tuple, or None if invalid syntax."""
    s = ann.strip()
    if not s:
        return None
    union_parts = _split_top_level(s, "|")
    if len(union_parts) > 1:
        parsed: list[tuple[str, Any]] = []
        for up in union_parts:
            sub = parse_type(up)
            if sub is None:
                return None
            if sub[0] == "union":
                parsed.extend(sub[1])
            else:
                parsed.append(sub)
        return ("union", tuple(parsed))
    if s.endswith("?"):
        inner = parse_type(s[:-1])
        if inner is None:
            return None
        if inner == ("base", "null"):
            return inner
        if inner[0] == "union":
            items = list(inner[1])
            if ("base", "null") not in items:
                items.append(("base", "null"))
            return ("union", tuple(items))
        return ("union", (inner, ("base", "null")))
    if "[" in s and s.endswith("]"):
        lb = s.index("[")
        head = s[:lb].strip()
        inside = s[lb + 1 : -1].strip()
        if head == "list":
            args = _split_top_level(inside, ",")
            if len(args) != 1:
                return None
            elem = parse_type(args[0])
            return ("list", elem) if elem is not None else None
        if head == "map":
            args = _split_top_level(inside, ",")
            if len(args) != 2:
                return None
            kt = parse_type(args[0])
            vt = parse_type(args[1])
            return ("map", (kt, vt)) if (kt is not None and vt is not None) else None
        return None
    if s in _BASE_TYPES:
        return ("base", s)
    return None


def is_valid_type(ann: str | None) -> bool:
    if ann is None:
        return True
    return parse_type(ann) is not None


def format_type(spec: tuple[str, Any]) -> str:
    kind, val = spec
    if kind == "base":
        return str(val)
    if kind == "list":
        return f"list[{format_type(val)}]"
    if kind == "map":
        return f"map[{format_type(val[0])}, {format_type(val[1])}]"
    if kind == "union":
        parts = [format_type(p) for p in val]
        if len(parts) == 2 and "null" in parts:
            other = parts[0] if parts[1] == "null" else parts[1]
            return f"{other}?"
        return " | ".join(parts)
    return "any"


def normalize_type(ann: str | None) -> str:
    if not ann:
        return "any"
    parsed = parse_type(ann)
    return format_type(parsed) if parsed is not None else "any"


def _spec_compatible(actual: tuple[str, Any], expected: tuple[str, Any]) -> bool:
    ak, av = actual
    ek, ev = expected
    if ek == "base" and ev == "any":
        return True
    if ak == "base" and av == "any":
        return True
    if ek == "union":
        if ak == "union":
            return all(_spec_compatible(sub, expected) for sub in av)
        return any(_spec_compatible(actual, opt) for opt in ev)
    if ak == "union":
        return all(_spec_compatible(sub, expected) for sub in av)
    if ek == "base":
        if ak == "base":
            if av == ev:
                return True
            if ev == "num" and av in ("int", "float"):
                return True
            if ev == "float" and av == "int":
                return True
            return False
        if ak == "list" and ev == "list":
            return True
        if ak == "map" and ev == "map":
            return True
        return False
    if ek == "list":
        if ak == "base" and av == "list":
            return True
        if ak == "list":
            return _spec_compatible(av, ev)
        return False
    if ek == "map":
        if ak == "base" and av == "map":
            return True
        if ak == "map":
            return _spec_compatible(av[0], ev[0]) and _spec_compatible(av[1], ev[1])
        return False
    return False


def types_compatible(actual: str, expected: str) -> bool:
    """Gradual static compatibility check (supports unions, optionals, generics)."""
    if expected in ("", "any") or actual in ("", "any"):
        return True
    pa = parse_type(actual)
    pe = parse_type(expected)
    if pa is None or pe is None:
        return True
    return _spec_compatible(pa, pe)


def match_runtime_value(val: Any, ann: str, chisa_type_fn: Any) -> bool:
    """Validate a concrete runtime value against a Chisa type annotation."""
    parsed = parse_type(ann)
    if parsed is None:
        return False
    kind, payload = parsed
    if kind == "base":
        if payload == "any":
            return True
        if payload == "num":
            return isinstance(val, (int, float)) and not isinstance(val, bool)
        if payload == "int":
            return isinstance(val, int) and not isinstance(val, bool)
        if payload == "float":
            return isinstance(val, float) or (isinstance(val, int) and not isinstance(val, bool))
        return chisa_type_fn(val) == payload
    if kind == "union":
        return any(match_runtime_value(val, format_type(opt), chisa_type_fn) for opt in payload)
    if kind == "list":
        if not isinstance(val, list):
            return False
        elem_s = format_type(payload)
        return all(match_runtime_value(item, elem_s, chisa_type_fn) for item in val)
    if kind == "map":
        if not isinstance(val, dict):
            return False
        k_s = format_type(payload[0])
        v_s = format_type(payload[1])
        return all(
            match_runtime_value(k, k_s, chisa_type_fn) and match_runtime_value(v, v_s, chisa_type_fn)
            for k, v in val.items()
        )
    return False
