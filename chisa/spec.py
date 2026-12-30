"""Machine-readable Chisa specification for AI agents and tooling."""

from __future__ import annotations

from typing import Any

from .stdlib import BUILTIN_SIGNATURES
from .tokens import KEYWORDS, TYPE_NAMES

VERSION = "0.1.0"


def get_spec() -> dict[str, Any]:
    return {
        "language": "chisa",
        "version": VERSION,
        "extensions": [".chisa", ".csa"],
        "comment": "#",
        "blockStyle": "keyword ... end (whitespace-insensitive)",
        "keywords": sorted(KEYWORDS.keys()),
        "types": sorted(TYPE_NAMES),
        "operators": {
            "arithmetic": ["+", "-", "*", "/", "%", "**"],
            "comparison": ["==", "!=", "<", "<=", ">", ">=", "in"],
            "logic": ["and", "or", "not"],
            "assignment": ["=", "+=", "-=", "*=", "/="],
            "range": ["..", "..="],
            "pipe": "|>",
            "arrow": "=>",
            "returnType": "->",
        },
        "targets": ["interpreter", "python", "js"],
        "builtins": BUILTIN_SIGNATURES,
        "minimalGrammar": [
            'program := stmt*',
            'stmt := let_stmt | const_stmt | fn_decl | if_stmt | for_stmt | while_stmt | try_stmt | return_stmt | throw_stmt | break | continue | use_stmt | assign_stmt | expr',
            'let_stmt := ("let" | "const") IDENT (":" TYPE)? "=" expr',
            'fn_decl := "fn" IDENT "(" params ")" ("->" TYPE)? ("=>" expr | stmt* "end")',
            'if_stmt := "if" expr stmt* ("else if" expr stmt*)* ("else" stmt*)? "end"',
            'for_stmt := "for" IDENT "in" expr stmt* "end"',
            'while_stmt := "while" expr stmt* "end"',
            'try_stmt := "try" stmt* "catch" IDENT? stmt* "end"',
            'match_expr := "match" expr ("case" (expr | "_") ("=>" expr | stmt*))+ "end"',
            'pipe_expr := expr "|>" call_or_fn',
            'interp_str := "text {expr} text"',
        ],
    }
