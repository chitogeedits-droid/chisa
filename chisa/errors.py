"""Structured diagnostics and exceptions for Chisa."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class Diagnostic:
    severity: str  # "error" | "warning"
    code: str
    message: str
    file: str = "<stdin>"
    line: int = 1
    col: int = 1
    hint: str = ""
    suggestion: str = ""

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "col": self.col,
        }
        if self.hint:
            d["hint"] = self.hint
        if self.suggestion:
            d["suggestion"] = self.suggestion
        return d

    def format_human(self, source: str = "") -> str:
        head = f"{self.severity}[{self.code}]: {self.message}\n  --> {self.file}:{self.line}:{self.col}"
        if not source or self.line <= 0:
            return f"{head}\n  hint: {self.hint}" if self.hint else head
        lines = source.splitlines()
        if self.line > len(lines):
            return f"{head}\n  hint: {self.hint}" if self.hint else head
        src_line = lines[self.line - 1]
        gutter = str(self.line)
        pad = " " * len(gutter)
        caret_pos = max(0, self.col - 1)
        out = [
            head,
            f"   {pad} |",
            f"   {gutter} | {src_line}",
            f"   {pad} | {' ' * caret_pos}^",
        ]
        if self.hint:
            out.append(f"   {pad} = hint: {self.hint}")
        return "\n".join(out)


class ChisaError(Exception):
    """Base error raised for Chisa lex, parse, check, compile, or runtime issues."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "E0001",
        file: str = "<stdin>",
        line: int = 1,
        col: int = 1,
        hint: str = "",
        suggestion: str = "",
        source: str = "",
        stack: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.diag = Diagnostic(
            severity="error",
            code=code,
            message=message,
            file=file,
            line=line,
            col=col,
            hint=hint,
            suggestion=suggestion,
        )
        self.source = source
        self.stack = list(stack or [])

    def format_human(self) -> str:
        text = self.diag.format_human(self.source)
        if self.stack:
            text += "\nstack trace:\n" + "\n".join(f"  at {frame}" for frame in self.stack)
        return text

    def to_dict(self) -> dict[str, Any]:
        d = self.diag.to_dict()
        if self.stack:
            d["stack"] = self.stack
        return d


class ChisaLexError(ChisaError):
    pass


class ChisaParseError(ChisaError):
    pass


class ChisaRuntimeError(ChisaError):
    pass


class ChisaThrownValue(Exception):
    """Internal exception carrying a value raised via `throw`."""

    def __init__(self, value: Any, line: int = 1, col: int = 1, file: str = "<stdin>") -> None:
        super().__init__(str(value))
        self.value = value
        self.line = line
        self.col = col
        self.file = file
