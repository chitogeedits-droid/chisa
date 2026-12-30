"""Machine-readable Chisa specification for AI agents and tooling."""

from __future__ import annotations

from typing import Any

from .stdlib import BUILTIN_ARITY, BUILTIN_SIGNATURES, SANDBOX_BLOCKED
from .tokens import KEYWORDS, TYPE_NAMES

VERSION = "0.5.0"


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
        "targets": ["fast", "interpreter", "python", "js"],
        "builtins": BUILTIN_SIGNATURES,
        "builtinArity": {
            k: {"min": v[0], "max": v[1]} for k, v in BUILTIN_ARITY.items()
        },
        "commonMistakes": {
            "&&": "and",
            "||": "or",
            "!": "not",
            "===": "==",
            "!==": "!=",
            "//": "#",
            "elif": "else if",
            "elsif": "else if",
            "def": "fn",
            "function": "fn",
            "func": "fn",
            "var": "let",
            "None": "null",
            "undefined": "null",
            "True": "true",
            "False": "false",
        },
        "safety": {
            "sandboxBlocked": sorted(SANDBOX_BLOCKED),
            "limits": ["max_steps", "max_call_depth", "max_collection_len", "sandbox"],
            "cliSafeFlag": "chisa run --safe file.chisa",
        },
        "memoryModel": {
            "nativeCompiledFastPath": True,
            "nativeNumpyMlAcceleration": True,
            "optionalTorchGpuBackend": True,
            "standaloneUseBundling": True,
            "builtInLspServer": True,
            "slottedTokensAndAst": True,
            "slottedFloatTensors": True,
            "lazyScopeConsts": True,
            "loopScopeReuseWhenNoClosure": True,
            "zeroAllocationRangeLoops": True,
        },
        "diagnosticCodes": {
            "E1007": "Cross-language syntax mistake (with exact replacement suggestion)",
            "E2010": "Cross-language keyword mistake (with exact replacement suggestion)",
            "E3002": "Undefined variable (with typo suggestion)",
            "E3003": "Reassignment to const",
            "E3004": "Type annotation mismatch",
            "E3006": "Division or modulo by zero",
            "E3011": "Host I/O or network blocked in sandbox mode",
            "E3097": "Call stack depth limit exceeded",
            "E3098": "Collection length limit exceeded",
            "E3099": "Execution step limit exceeded",
            "E4002": "Assignment to undefined variable",
            "E4003": "Constant reassignment (static)",
            "E4004": "Duplicate function parameter",
            "E4005": "return outside function",
            "E4006": "break/continue outside loop",
            "E4007": "Wrong argument count (arity check)",
            "E4008": "Static type mismatch against annotation",
            "W4001": "Unknown type annotation",
            "W4002": "Potentially undefined identifier (with typo suggestion)",
            "W4003": "Unreachable code after return/break/continue/throw",
            "W4004": "Typed function may exit without returning a value",
        },
        "minimalGrammar": [
            "program := stmt*",
            "stmt := let_stmt | const_stmt | fn_decl | if_stmt | for_stmt | while_stmt | try_stmt | return_stmt | throw_stmt | break | continue | use_stmt | assign_stmt | expr",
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
