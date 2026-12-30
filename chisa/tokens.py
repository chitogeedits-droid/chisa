"""Token types and keyword definitions for the Chisa programming language."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


KEYWORDS: dict[str, str] = {
    "let": "LET",
    "const": "CONST",
    "fn": "FN",
    "return": "RETURN",
    "if": "IF",
    "else": "ELSE",
    "for": "FOR",
    "in": "IN",
    "while": "WHILE",
    "break": "BREAK",
    "continue": "CONTINUE",
    "match": "MATCH",
    "case": "CASE",
    "try": "TRY",
    "catch": "CATCH",
    "throw": "THROW",
    "struct": "STRUCT",
    "use": "USE",
    "end": "END",
    "and": "AND",
    "or": "OR",
    "not": "NOT",
    "true": "TRUE",
    "false": "FALSE",
    "null": "NULL",
}

TYPE_NAMES: frozenset[str] = frozenset({
    "any",
    "num",
    "int",
    "float",
    "str",
    "bool",
    "list",
    "map",
    "tensor",
    "fn",
    "null",
})


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    value: Any
    line: int
    col: int
    end_col: int
    raw: str = ""

    def __repr__(self) -> str:
        return f"Token({self.kind}, {self.value!r}, {self.line}:{self.col})"
