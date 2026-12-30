"""Lexer for the Chisa programming language."""

from __future__ import annotations

from .errors import ChisaLexError
from .tokens import KEYWORDS, Token


_SINGLE_CHAR: dict[str, str] = {
    "(": "LPAREN",
    ")": "RPAREN",
    "[": "LBRACKET",
    "]": "RBRACKET",
    "{": "LBRACE",
    "}": "RBRACE",
    ",": "COMMA",
    ":": "COLON",
    ";": "SEMI",
    "%": "PERCENT",
    "?": "QUESTION",
    "|": "BAR",
}

_TWO_CHAR: dict[str, str] = {
    "==": "EQEQ",
    "!=": "NEQ",
    "<=": "LTE",
    ">=": "GTE",
    "=>": "FAT_ARROW",
    "->": "ARROW",
    "|>": "PIPE",
    "**": "STARSTAR",
    "+=": "PLUS_EQ",
    "-=": "MINUS_EQ",
    "*=": "STAR_EQ",
    "/=": "SLASH_EQ",
    "..": "DOTDOT",
}

_ONE_CHAR_OP: dict[str, str] = {
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "=": "EQ",
    "<": "LT",
    ">": "GT",
    ".": "DOT",
}

_ESCAPES: dict[str, str] = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "\\": "\\",
    '"': '"',
    "'": "'",
    "0": "\0",
    "{": "{",
    "}": "}",
}


class Lexer:
    """Converts Chisa source code into a flat list of Tokens."""

    def __init__(self, source: str, file: str = "<stdin>", *, line_offset: int = 0, col_offset: int = 0) -> None:
        self.source = source.replace("\r\n", "\n").replace("\r", "\n")
        self.file = file
        self.pos = 0
        self.length = len(self.source)
        self.line = 1 + line_offset
        self.col = 1 + col_offset
        self.tokens: list[Token] = []

    def _peek(self, ahead: int = 0) -> str:
        idx = self.pos + ahead
        return self.source[idx] if 0 <= idx < self.length else ""

    def _advance(self) -> str:
        ch = self.source[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def _err(self, message: str, line: int, col: int, code: str = "E1001", hint: str = "", suggestion: str = "") -> ChisaLexError:
        return ChisaLexError(
            message,
            code=code,
            file=self.file,
            line=line,
            col=col,
            hint=hint,
            suggestion=suggestion,
            source=self.source,
        )

    def tokenize(self) -> list[Token]:
        while self.pos < self.length:
            ch = self._peek()
            if ch in (" ", "\t"):
                self._advance()
                continue
            if ch == "\n":
                ln, cl = self.line, self.col
                self._advance()
                # Collapse consecutive newlines so blank lines never clutter parsing.
                if self.tokens and self.tokens[-1].kind != "NEWLINE":
                    self.tokens.append(Token("NEWLINE", "\n", ln, cl, cl + 1, "\n"))
                continue
            if ch == "#":
                while self.pos < self.length and self._peek() != "\n":
                    self._advance()
                continue
            if ch in ('"', "'"):
                self.tokens.append(self._read_string())
                continue
            if ch.isdigit():
                self.tokens.append(self._read_number())
                continue
            if ch.isalpha() or ch == "_":
                self.tokens.append(self._read_ident())
                continue

            ln, cl = self.line, self.col
            three = self.source[self.pos : self.pos + 3]
            if three == "===":
                raise self._err("Operator '===' is not used in Chisa.", ln, cl, code="E1007", hint="Use '==' instead of '==='.", suggestion="==")
            if three == "!==":
                raise self._err("Operator '!==' is not used in Chisa.", ln, cl, code="E1007", hint="Use '!=' instead of '!=='.", suggestion="!=")
            if three == "..=":
                self._advance()
                self._advance()
                self._advance()
                self.tokens.append(Token("DOTDOT_EQ", "..=", ln, cl, cl + 3, "..="))
                continue

            two = self.source[self.pos : self.pos + 2]
            if two == "&&":
                raise self._err("Operator '&&' is not used in Chisa.", ln, cl, code="E1007", hint="Use 'and' instead of '&&'.", suggestion="and")
            if two == "||":
                raise self._err("Operator '||' is not used in Chisa.", ln, cl, code="E1007", hint="Use 'or' instead of '||'.", suggestion="or")
            if two == "//":
                raise self._err("Comments starting with '//' are not used in Chisa.", ln, cl, code="E1007", hint="Use '#' for single-line comments.", suggestion="#")
            if two in _TWO_CHAR:
                self._advance()
                self._advance()
                self.tokens.append(Token(_TWO_CHAR[two], two, ln, cl, cl + 2, two))
                continue

            if ch == "!":
                raise self._err("Unary '!' is not used in Chisa.", ln, cl, code="E1007", hint="Use 'not' instead of '!'.", suggestion="not")

            if ch in _SINGLE_CHAR:
                self._advance()
                self.tokens.append(Token(_SINGLE_CHAR[ch], ch, ln, cl, cl + 1, ch))
                continue

            if ch in _ONE_CHAR_OP:
                self._advance()
                self.tokens.append(Token(_ONE_CHAR_OP[ch], ch, ln, cl, cl + 1, ch))
                continue

            raise self._err(f"Unexpected character {ch!r}.", ln, cl, code="E1002")

        self.tokens.append(Token("EOF", None, self.line, self.col, self.col))
        return self.tokens

    def _read_number(self) -> Token:
        ln, cl = self.line, self.col
        start = self.pos
        is_float = False
        while self._peek().isdigit() or self._peek() == "_":
            self._advance()
        # Only consume '.' as decimal point when followed by a digit (so `0..5` stays a range).
        if self._peek() == "." and self._peek(1).isdigit():
            is_float = True
            self._advance()
            while self._peek().isdigit() or self._peek() == "_":
                self._advance()
        if self._peek() in ("e", "E"):
            nxt = self._peek(1)
            nxt2 = self._peek(2)
            if nxt.isdigit() or (nxt in ("+", "-") and nxt2.isdigit()):
                is_float = True
                self._advance()
                if self._peek() in ("+", "-"):
                    self._advance()
                while self._peek().isdigit() or self._peek() == "_":
                    self._advance()
        raw = self.source[start : self.pos]
        clean = raw.replace("_", "")
        val = float(clean) if is_float else int(clean)
        return Token("FLOAT" if is_float else "INT", val, ln, cl, self.col, raw)

    def _read_ident(self) -> Token:
        ln, cl = self.line, self.col
        start = self.pos
        while self._peek().isalnum() or self._peek() == "_":
            self._advance()
        raw = self.source[start : self.pos]
        if raw in KEYWORDS:
            kind = KEYWORDS[raw]
            if kind == "TRUE":
                return Token("BOOL", True, ln, cl, self.col, raw)
            if kind == "FALSE":
                return Token("BOOL", False, ln, cl, self.col, raw)
            if kind == "NULL":
                return Token("NULL", None, ln, cl, self.col, raw)
            return Token(kind, raw, ln, cl, self.col, raw)
        return Token("IDENT", raw, ln, cl, self.col, raw)

    def _read_interp_expr(self, start_line: int, start_col: int) -> tuple[str, int, int]:
        """Read balanced expression source inside `{...}` within an interpolated string."""
        expr_line, expr_col = self.line, self.col
        depth = 1
        buf: list[str] = []
        while self.pos < self.length and depth > 0:
            ch = self._peek()
            if ch in ('"', "'"):
                q = ch
                buf.append(self._advance())
                while self.pos < self.length:
                    sc = self._advance()
                    buf.append(sc)
                    if sc == "\\" and self.pos < self.length:
                        buf.append(self._advance())
                    elif sc == q:
                        break
                continue
            if ch == "{":
                depth += 1
                buf.append(self._advance())
                continue
            if ch == "}":
                depth -= 1
                if depth == 0:
                    self._advance()
                    return "".join(buf), expr_line, expr_col
                buf.append(self._advance())
                continue
            buf.append(self._advance())
        raise self._err(
            "Unterminated string interpolation '{'.",
            start_line,
            start_col,
            code="E1004",
            hint="Close the expression with '}' or escape a literal brace as '\\{'.",
        )

    def _read_string(self) -> Token:
        ln, cl = self.line, self.col
        quote = self._advance()
        triple = False
        if self._peek() == quote and self._peek(1) == quote:
            triple = True
            self._advance()
            self._advance()

        parts: list[tuple[bool, Any, int, int]] = []
        buf: list[str] = []
        has_interp = False
        raw_start = self.pos - (3 if triple else 1)

        def flush_text() -> None:
            if buf:
                parts.append((False, "".join(buf), ln, cl))
                buf.clear()

        while self.pos < self.length:
            ch = self._peek()
            if triple:
                if ch == quote and self._peek(1) == quote and self._peek(2) == quote:
                    self._advance()
                    self._advance()
                    self._advance()
                    flush_text()
                    raw = self.source[raw_start : self.pos]
                    if has_interp:
                        return Token("INTERP_STRING", parts, ln, cl, self.col, raw)
                    text = "".join(p[1] for p in parts)
                    return Token("STRING", text, ln, cl, self.col, raw)
            else:
                if ch == quote:
                    self._advance()
                    flush_text()
                    raw = self.source[raw_start : self.pos]
                    if has_interp:
                        return Token("INTERP_STRING", parts, ln, cl, self.col, raw)
                    text = "".join(p[1] for p in parts)
                    return Token("STRING", text, ln, cl, self.col, raw)
                if ch == "\n":
                    raise self._err(
                        "Unterminated string literal.",
                        ln,
                        cl,
                        code="E1003",
                        hint='Close the string before the newline or use triple quotes """...""".',
                    )

            if ch == "\\":
                self._advance()
                if self.pos >= self.length:
                    break
                esc = self._advance()
                if esc == "u" and self._peek() == "{":
                    self._advance()
                    hex_chars: list[str] = []
                    while self.pos < self.length and self._peek() != "}":
                        hex_chars.append(self._advance())
                    if self._peek() != "}":
                        raise self._err("Unterminated unicode escape.", ln, cl, code="E1005")
                    self._advance()
                    try:
                        buf.append(chr(int("".join(hex_chars), 16)))
                    except ValueError as exc:
                        raise self._err(f"Invalid unicode escape: {''.join(hex_chars)!r}.", ln, cl, code="E1005") from exc
                elif esc in _ESCAPES:
                    buf.append(_ESCAPES[esc])
                else:
                    buf.append("\\" + esc)
                continue

            if ch == "{":
                has_interp = True
                flush_text()
                b_ln, b_cl = self.line, self.col
                self._advance()
                expr_src, e_ln, e_cl = self._read_interp_expr(b_ln, b_cl)
                if not expr_src.strip():
                    raise self._err("Empty interpolation '{}' in string.", b_ln, b_cl, code="E1006")
                parts.append((True, expr_src, e_ln, e_cl))
                continue

            buf.append(self._advance())

        raise self._err("Unterminated string literal.", ln, cl, code="E1003")
