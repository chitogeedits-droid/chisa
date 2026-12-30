"""AST dataclasses and JSON serialization for Chisa."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any


def node_to_dict(obj: Any) -> Any:
    if is_dataclass(obj):
        out: dict[str, Any] = {"type": obj.__class__.__name__}
        for f in fields(obj):
            val = getattr(obj, f.name)
            if val is None and f.name in ("type_ann", "return_type", "default", "catch_name"):
                continue
            out[f.name] = node_to_dict(val)
        return out
    if isinstance(obj, list):
        return [node_to_dict(x) for x in obj]
    if isinstance(obj, tuple):
        return [node_to_dict(x) for x in obj]
    return obj


@dataclass
class Node:
    line: int = 1
    col: int = 1


@dataclass
class Program(Node):
    body: list[Node] = field(default_factory=list)


# Statements
@dataclass
class LetStmt(Node):
    name: str = ""
    value: Node | None = None
    is_const: bool = False
    type_ann: str | None = None


@dataclass
class AssignStmt(Node):
    target: Node | None = None
    value: Node | None = None
    op: str = "="  # "=" | "+=" | "-=" | "*=" | "/="


@dataclass
class ExprStmt(Node):
    expr: Node | None = None


@dataclass
class Param(Node):
    name: str = ""
    type_ann: str | None = None
    default: Node | None = None


@dataclass
class FnDecl(Node):
    name: str = ""
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: list[Node] = field(default_factory=list)


@dataclass
class ReturnStmt(Node):
    value: Node | None = None


@dataclass
class IfBranch(Node):
    cond: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass
class IfStmt(Node):
    branches: list[IfBranch] = field(default_factory=list)
    else_body: list[Node] = field(default_factory=list)


@dataclass
class ForStmt(Node):
    var: str = ""
    iterable: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass
class WhileStmt(Node):
    cond: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass
class BreakStmt(Node):
    pass


@dataclass
class ContinueStmt(Node):
    pass


@dataclass
class TryStmt(Node):
    body: list[Node] = field(default_factory=list)
    catch_name: str | None = None
    catch_body: list[Node] = field(default_factory=list)


@dataclass
class ThrowStmt(Node):
    value: Node | None = None


@dataclass
class UseStmt(Node):
    path: str = ""
    alias: str = ""


# Expressions
@dataclass
class Literal(Node):
    value: Any = None
    kind: str = "null"  # "int" | "float" | "str" | "bool" | "null"


@dataclass
class InterpString(Node):
    # Each part is either (False, str) or (True, Node).
    parts: list[tuple[bool, Any]] = field(default_factory=list)


@dataclass
class Ident(Node):
    name: str = ""


@dataclass
class ListExpr(Node):
    items: list[Node] = field(default_factory=list)


@dataclass
class MapEntry(Node):
    key: str = ""
    value: Node | None = None


@dataclass
class MapExpr(Node):
    entries: list[MapEntry] = field(default_factory=list)


@dataclass
class UnaryExpr(Node):
    op: str = ""
    operand: Node | None = None


@dataclass
class BinaryExpr(Node):
    op: str = ""
    left: Node | None = None
    right: Node | None = None


@dataclass
class RangeExpr(Node):
    start: Node | None = None
    end: Node | None = None
    inclusive: bool = False


@dataclass
class CallExpr(Node):
    callee: Node | None = None
    args: list[Node] = field(default_factory=list)


@dataclass
class IndexExpr(Node):
    obj: Node | None = None
    index: Node | None = None


@dataclass
class MemberExpr(Node):
    obj: Node | None = None
    name: str = ""


@dataclass
class FnExpr(Node):
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: list[Node] = field(default_factory=list)
    is_arrow: bool = False


@dataclass
class MatchCase(Node):
    pattern: Node | None = None  # None represents wildcard `_`
    body: list[Node] = field(default_factory=list)
    is_expr: bool = False


@dataclass
class MatchExpr(Node):
    subject: Node | None = None
    cases: list[MatchCase] = field(default_factory=list)
