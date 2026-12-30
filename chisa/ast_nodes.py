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


@dataclass(slots=True)
class Node:
    line: int = 1
    col: int = 1


@dataclass(slots=True)
class Program(Node):
    body: list[Node] = field(default_factory=list)


# Statements
@dataclass(slots=True)
class LetStmt(Node):
    name: str = ""
    value: Node | None = None
    is_const: bool = False
    type_ann: str | None = None


@dataclass(slots=True)
class AssignStmt(Node):
    target: Node | None = None
    value: Node | None = None
    op: str = "="  # "=" | "+=" | "-=" | "*=" | "/="


@dataclass(slots=True)
class ExprStmt(Node):
    expr: Node | None = None


@dataclass(slots=True)
class Param(Node):
    name: str = ""
    type_ann: str | None = None
    default: Node | None = None


@dataclass(slots=True)
class FnDecl(Node):
    name: str = ""
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class ReturnStmt(Node):
    value: Node | None = None


@dataclass(slots=True)
class IfBranch(Node):
    cond: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class IfStmt(Node):
    branches: list[IfBranch] = field(default_factory=list)
    else_body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class ForStmt(Node):
    var: str = ""
    iterable: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class WhileStmt(Node):
    cond: Node | None = None
    body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class BreakStmt(Node):
    pass


@dataclass(slots=True)
class ContinueStmt(Node):
    pass


@dataclass(slots=True)
class TryStmt(Node):
    body: list[Node] = field(default_factory=list)
    catch_name: str | None = None
    catch_body: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class ThrowStmt(Node):
    value: Node | None = None


@dataclass(slots=True)
class UseStmt(Node):
    path: str = ""
    alias: str = ""


@dataclass(slots=True)
class StructField(Node):
    name: str = ""
    type_ann: str | None = None
    default: Node | None = None


@dataclass(slots=True)
class StructDecl(Node):
    name: str = ""
    fields: list[StructField] = field(default_factory=list)
    methods: list[FnDecl] = field(default_factory=list)


# Expressions
@dataclass(slots=True)
class Literal(Node):
    value: Any = None
    kind: str = "null"  # "int" | "float" | "str" | "bool" | "null"


@dataclass(slots=True)
class InterpString(Node):
    # Each part is either (False, str) or (True, Node).
    parts: list[tuple[bool, Any]] = field(default_factory=list)


@dataclass(slots=True)
class Ident(Node):
    name: str = ""


@dataclass(slots=True)
class ListExpr(Node):
    items: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class MapEntry(Node):
    key: str = ""
    value: Node | None = None


@dataclass(slots=True)
class MapExpr(Node):
    entries: list[MapEntry] = field(default_factory=list)


@dataclass(slots=True)
class UnaryExpr(Node):
    op: str = ""
    operand: Node | None = None


@dataclass(slots=True)
class BinaryExpr(Node):
    op: str = ""
    left: Node | None = None
    right: Node | None = None


@dataclass(slots=True)
class RangeExpr(Node):
    start: Node | None = None
    end: Node | None = None
    inclusive: bool = False


@dataclass(slots=True)
class CallExpr(Node):
    callee: Node | None = None
    args: list[Node] = field(default_factory=list)


@dataclass(slots=True)
class IndexExpr(Node):
    obj: Node | None = None
    index: Node | None = None


@dataclass(slots=True)
class MemberExpr(Node):
    obj: Node | None = None
    name: str = ""


@dataclass(slots=True)
class FnExpr(Node):
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: list[Node] = field(default_factory=list)
    is_arrow: bool = False


@dataclass(slots=True)
class MatchCase(Node):
    pattern: Node | None = None  # None represents wildcard `_`
    body: list[Node] = field(default_factory=list)
    is_expr: bool = False


@dataclass(slots=True)
class MatchExpr(Node):
    subject: Node | None = None
    cases: list[MatchCase] = field(default_factory=list)
