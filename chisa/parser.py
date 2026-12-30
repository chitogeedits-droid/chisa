"""Recursive-descent parser for the Chisa programming language."""

from __future__ import annotations

from . import ast_nodes as A
from .errors import ChisaParseError
from .lexer import Lexer
from .tokens import KEYWORDS, Token


_ASSIGN_OPS = {
    "EQ": "=",
    "PLUS_EQ": "+=",
    "MINUS_EQ": "-=",
    "STAR_EQ": "*=",
    "SLASH_EQ": "/=",
}


class Parser:
    """Parses a Token stream into a Chisa Program AST."""

    def __init__(self, tokens: list[Token], source: str = "", file: str = "<stdin>") -> None:
        self.tokens = tokens
        self.source = source
        self.file = file
        self.pos = 0

    def _cur(self) -> Token:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else self.tokens[-1]

    def _peek(self, ahead: int = 1) -> Token:
        idx = self.pos + ahead
        return self.tokens[idx] if idx < len(self.tokens) else self.tokens[-1]

    def _advance(self) -> Token:
        tok = self._cur()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _match(self, *kinds: str) -> Token | None:
        if self._cur().kind in kinds:
            return self._advance()
        return None

    def _expect(self, kind: str, msg: str = "", hint: str = "") -> Token:
        tok = self._cur()
        if tok.kind == kind:
            return self._advance()
        raise ChisaParseError(
            msg or f"Expected {kind}, got {tok.kind} ({tok.raw or tok.value!r}).",
            code="E2001",
            file=self.file,
            line=tok.line,
            col=tok.col,
            hint=hint,
            source=self.source,
        )

    def _skip_seps(self) -> None:
        while self._cur().kind in ("NEWLINE", "SEMI"):
            self._advance()

    def _skip_newlines(self) -> None:
        while self._cur().kind == "NEWLINE":
            self._advance()

    def _err(self, tok: Token, msg: str, code: str = "E2002", hint: str = "", suggestion: str = "") -> ChisaParseError:
        return ChisaParseError(
            msg,
            code=code,
            file=self.file,
            line=tok.line,
            col=tok.col,
            hint=hint,
            suggestion=suggestion,
            source=self.source,
        )

    def parse_program(self) -> A.Program:
        stmts: list[A.Node] = []
        self._skip_seps()
        while self._cur().kind != "EOF":
            stmts.append(self._parse_stmt())
            self._skip_seps()
        return A.Program(line=1, col=1, body=stmts)

    def parse_single_expr(self) -> A.Node:
        self._skip_newlines()
        expr = self._parse_expr()
        self._skip_seps()
        if self._cur().kind != "EOF":
            tok = self._cur()
            raise self._err(tok, f"Unexpected token {tok.raw or tok.kind!r} in expression.", code="E2003")
        return expr

    def _parse_block(self, *stop_kinds: str) -> list[A.Node]:
        stmts: list[A.Node] = []
        self._skip_seps()
        while self._cur().kind != "EOF" and self._cur().kind not in stop_kinds:
            stmts.append(self._parse_stmt())
            self._skip_seps()
        return stmts

    def _parse_stmt(self) -> A.Node:
        tok = self._cur()
        if tok.kind in ("LET", "CONST"):
            return self._parse_let()
        if tok.kind == "FN" and self._peek().kind == "IDENT":
            return self._parse_fn_decl()
        if tok.kind == "RETURN":
            return self._parse_return()
        if tok.kind == "IF":
            return self._parse_if()
        if tok.kind == "FOR":
            return self._parse_for()
        if tok.kind == "WHILE":
            return self._parse_while()
        if tok.kind == "BREAK":
            self._advance()
            return A.BreakStmt(line=tok.line, col=tok.col)
        if tok.kind == "CONTINUE":
            self._advance()
            return A.ContinueStmt(line=tok.line, col=tok.col)
        if tok.kind == "TRY":
            return self._parse_try()
        if tok.kind == "THROW":
            self._advance()
            val = self._parse_expr()
            return A.ThrowStmt(line=tok.line, col=tok.col, value=val)
        if tok.kind == "USE":
            return self._parse_use()
        if tok.kind == "STRUCT":
            return self._parse_struct()
        if tok.kind == "IDENT" and tok.value in ("def", "function", "func") and self._peek().kind == "IDENT":
            raise self._err(
                tok,
                f"'{tok.value}' is not used to declare functions in Chisa.",
                code="E2010",
                hint=f"Write: fn {self._peek().value}(...) ... end",
                suggestion="fn",
            )
        if tok.kind == "IDENT" and tok.value in ("elif", "elsif"):
            raise self._err(
                tok,
                f"'{tok.value}' is not a keyword in Chisa.",
                code="E2010",
                hint="Use 'else if <condition>' instead.",
                suggestion="else if",
            )
        if tok.kind == "IDENT" and tok.value == "var" and self._peek().kind == "IDENT":
            raise self._err(
                tok,
                "'var' is not a keyword in Chisa.",
                code="E2010",
                hint=f"Use: let {self._peek().value} = ...",
                suggestion="let",
            )

        expr = self._parse_expr()
        if self._cur().kind in _ASSIGN_OPS:
            op_tok = self._advance()
            if not isinstance(expr, (A.Ident, A.IndexExpr, A.MemberExpr)):
                raise self._err(op_tok, "Cannot assign to this expression.", code="E2004")
            val = self._parse_expr()
            return A.AssignStmt(line=op_tok.line, col=op_tok.col, target=expr, value=val, op=_ASSIGN_OPS[op_tok.kind])
        return A.ExprStmt(line=expr.line, col=expr.col, expr=expr)

    def _parse_type_expr(self) -> str:
        """Parse simple, optional (T?), union (A | B), or generic (list[T], map[K, V]) types."""
        parts: list[str] = []
        while True:
            t = self._cur()
            if t.kind not in ("IDENT", "FN", "NULL"):
                raise self._err(t, f"Expected type name, got {t.raw or t.kind!r}.", code="E2005")
            self._advance()
            atom = str(t.raw or t.value)
            if self._cur().kind == "LBRACKET":
                self._advance()
                args = [self._parse_type_expr()]
                while self._match("COMMA"):
                    args.append(self._parse_type_expr())
                self._expect("RBRACKET", "Expected ']' to close generic type arguments.")
                atom = f"{atom}[{', '.join(args)}]"
            if self._match("QUESTION"):
                atom = f"{atom}?"
            parts.append(atom)
            if not self._match("BAR"):
                break
        return " | ".join(parts)

    def _parse_type_ann(self) -> str | None:
        if self._cur().kind != "COLON":
            return None
        self._advance()
        return self._parse_type_expr()

    def _parse_let(self) -> A.LetStmt:
        kw = self._advance()
        name_tok = self._expect("IDENT", f"Expected variable name after '{kw.raw}'.")
        type_ann = self._parse_type_ann()
        self._expect("EQ", f"Expected '=' in '{kw.raw}' declaration.", hint=f"Write: {kw.raw} {name_tok.value} = <value>")
        value = self._parse_expr()
        return A.LetStmt(
            line=kw.line,
            col=kw.col,
            name=str(name_tok.value),
            value=value,
            is_const=(kw.kind == "CONST"),
            type_ann=type_ann,
        )

    def _parse_params(self) -> list[A.Param]:
        self._expect("LPAREN", "Expected '(' for parameter list.")
        self._skip_newlines()
        params: list[A.Param] = []
        if self._cur().kind != "RPAREN":
            while True:
                p_tok = self._expect("IDENT", "Expected parameter name.")
                t_ann = self._parse_type_ann()
                default: A.Node | None = None
                if self._match("EQ"):
                    default = self._parse_expr()
                params.append(A.Param(line=p_tok.line, col=p_tok.col, name=str(p_tok.value), type_ann=t_ann, default=default))
                self._skip_newlines()
                if not self._match("COMMA"):
                    break
                self._skip_newlines()
                if self._cur().kind == "RPAREN":
                    break
        self._expect("RPAREN", "Expected ')' after parameter list.")
        return params

    def _parse_return_type(self) -> str | None:
        if not self._match("ARROW"):
            return None
        return self._parse_type_expr()

    def _parse_fn_decl(self) -> A.FnDecl:
        kw = self._advance()
        name_tok = self._expect("IDENT", "Expected function name after 'fn'.")
        params = self._parse_params()
        ret_type = self._parse_return_type()
        if self._match("FAT_ARROW"):
            expr = self._parse_expr()
            body: list[A.Node] = [A.ReturnStmt(line=expr.line, col=expr.col, value=expr)]
            return A.FnDecl(line=kw.line, col=kw.col, name=str(name_tok.value), params=params, return_type=ret_type, body=body)
        body = self._parse_block("END")
        self._expect("END", f"Expected 'end' to close function '{name_tok.value}'.", hint="Every block function ends with 'end'.")
        return A.FnDecl(line=kw.line, col=kw.col, name=str(name_tok.value), params=params, return_type=ret_type, body=body)

    def _parse_return(self) -> A.ReturnStmt:
        kw = self._advance()
        if self._cur().kind in ("NEWLINE", "SEMI", "END", "ELSE", "CASE", "CATCH", "EOF"):
            return A.ReturnStmt(line=kw.line, col=kw.col, value=None)
        return A.ReturnStmt(line=kw.line, col=kw.col, value=self._parse_expr())

    def _parse_if(self) -> A.IfStmt:
        kw = self._advance()
        branches: list[A.IfBranch] = []
        cond = self._parse_expr()
        body = self._parse_block("ELSE", "END")
        branches.append(A.IfBranch(line=kw.line, col=kw.col, cond=cond, body=body))
        else_body: list[A.Node] = []
        while self._cur().kind == "ELSE":
            self._advance()
            if self._cur().kind == "IF":
                eif = self._advance()
                c2 = self._parse_expr()
                b2 = self._parse_block("ELSE", "END")
                branches.append(A.IfBranch(line=eif.line, col=eif.col, cond=c2, body=b2))
            else:
                else_body = self._parse_block("END")
                break
        self._expect("END", "Expected 'end' to close 'if' statement.")
        return A.IfStmt(line=kw.line, col=kw.col, branches=branches, else_body=else_body)

    def _parse_for(self) -> A.ForStmt:
        kw = self._advance()
        var_tok = self._expect("IDENT", "Expected loop variable name after 'for'.")
        self._expect("IN", "Expected 'in' after loop variable.", hint="Write: for item in list ... end")
        iterable = self._parse_expr()
        body = self._parse_block("END")
        self._expect("END", "Expected 'end' to close 'for' loop.")
        return A.ForStmt(line=kw.line, col=kw.col, var=str(var_tok.value), iterable=iterable, body=body)

    def _parse_while(self) -> A.WhileStmt:
        kw = self._advance()
        cond = self._parse_expr()
        body = self._parse_block("END")
        self._expect("END", "Expected 'end' to close 'while' loop.")
        return A.WhileStmt(line=kw.line, col=kw.col, cond=cond, body=body)

    def _parse_try(self) -> A.TryStmt:
        kw = self._advance()
        body = self._parse_block("CATCH", "END")
        catch_name: str | None = None
        catch_body: list[A.Node] = []
        if self._match("CATCH"):
            if self._cur().kind == "IDENT":
                catch_name = str(self._advance().value)
            catch_body = self._parse_block("END")
        else:
            raise self._err(self._cur(), "Expected 'catch' block after 'try'.", code="E2006")
        self._expect("END", "Expected 'end' to close 'try ... catch'.")
        return A.TryStmt(line=kw.line, col=kw.col, body=body, catch_name=catch_name, catch_body=catch_body)

    def _parse_use(self) -> A.UseStmt:
        kw = self._advance()
        p_tok = self._expect("STRING", "Expected module path string after 'use'.", hint='Write: use "./utils.chisa"')
        alias = ""
        if self._cur().kind == "IDENT" and self._cur().value == "as":
            self._advance()
            alias = str(self._expect("IDENT", "Expected alias name after 'as'.").value)
        return A.UseStmt(line=kw.line, col=kw.col, path=str(p_tok.value), alias=alias)

    def _parse_struct(self) -> A.StructDecl:
        kw = self._advance()
        name_tok = self._expect("IDENT", "Expected struct name after 'struct'.")
        fields: list[A.StructField] = []
        methods: list[A.FnDecl] = []
        self._skip_seps()
        while self._cur().kind != "EOF" and self._cur().kind != "END":
            if self._cur().kind == "FN":
                methods.append(self._parse_fn_decl())
            else:
                f_tok = self._expect("IDENT", "Expected field name or 'fn' method inside struct.")
                t_ann = self._parse_type_ann()
                default: A.Node | None = None
                if self._match("EQ"):
                    default = self._parse_expr()
                fields.append(A.StructField(line=f_tok.line, col=f_tok.col, name=str(f_tok.value), type_ann=t_ann, default=default))
            self._skip_seps()
        self._expect("END", f"Expected 'end' to close struct '{name_tok.value}'.")
        return A.StructDecl(line=kw.line, col=kw.col, name=str(name_tok.value), fields=fields, methods=methods)

    # Expressions
    def _parse_expr(self) -> A.Node:
        return self._parse_pipe()

    def _parse_pipe(self) -> A.Node:
        expr = self._parse_or()
        while True:
            j = self.pos
            while j < len(self.tokens) and self.tokens[j].kind == "NEWLINE":
                j += 1
            if j < len(self.tokens) and self.tokens[j].kind == "PIPE":
                self.pos = j
            else:
                break
            tok = self._advance()
            self._skip_newlines()
            rhs = self._parse_or()
            if isinstance(rhs, A.CallExpr):
                expr = A.CallExpr(line=tok.line, col=tok.col, callee=rhs.callee, args=[expr, *rhs.args])
            else:
                expr = A.CallExpr(line=tok.line, col=tok.col, callee=rhs, args=[expr])
        return expr

    def _parse_or(self) -> A.Node:
        expr = self._parse_and()
        while self._cur().kind == "OR":
            tok = self._advance()
            rhs = self._parse_and()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op="or", left=expr, right=rhs)
        return expr

    def _parse_and(self) -> A.Node:
        expr = self._parse_not()
        while self._cur().kind == "AND":
            tok = self._advance()
            rhs = self._parse_not()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op="and", left=expr, right=rhs)
        return expr

    def _parse_not(self) -> A.Node:
        if self._cur().kind == "NOT":
            tok = self._advance()
            return A.UnaryExpr(line=tok.line, col=tok.col, op="not", operand=self._parse_not())
        return self._parse_equality()

    def _parse_equality(self) -> A.Node:
        expr = self._parse_compare()
        while self._cur().kind in ("EQEQ", "NEQ"):
            tok = self._advance()
            rhs = self._parse_compare()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op=str(tok.value), left=expr, right=rhs)
        return expr

    def _parse_compare(self) -> A.Node:
        expr = self._parse_range()
        while self._cur().kind in ("LT", "LTE", "GT", "GTE", "IN"):
            tok = self._advance()
            rhs = self._parse_range()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op=str(tok.value), left=expr, right=rhs)
        return expr

    def _parse_range(self) -> A.Node:
        expr = self._parse_add()
        if self._cur().kind in ("DOTDOT", "DOTDOT_EQ"):
            tok = self._advance()
            rhs = self._parse_add()
            return A.RangeExpr(line=tok.line, col=tok.col, start=expr, end=rhs, inclusive=(tok.kind == "DOTDOT_EQ"))
        return expr

    def _parse_add(self) -> A.Node:
        expr = self._parse_mul()
        while self._cur().kind in ("PLUS", "MINUS"):
            tok = self._advance()
            rhs = self._parse_mul()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op=str(tok.value), left=expr, right=rhs)
        return expr

    def _parse_mul(self) -> A.Node:
        expr = self._parse_unary()
        while self._cur().kind in ("STAR", "SLASH", "PERCENT"):
            tok = self._advance()
            rhs = self._parse_unary()
            expr = A.BinaryExpr(line=tok.line, col=tok.col, op=str(tok.value), left=expr, right=rhs)
        return expr

    def _parse_unary(self) -> A.Node:
        if self._cur().kind in ("MINUS", "PLUS"):
            tok = self._advance()
            return A.UnaryExpr(line=tok.line, col=tok.col, op=str(tok.value), operand=self._parse_unary())
        return self._parse_power()

    def _parse_power(self) -> A.Node:
        base = self._parse_postfix()
        if self._cur().kind == "STARSTAR":
            tok = self._advance()
            exp = self._parse_unary()
            return A.BinaryExpr(line=tok.line, col=tok.col, op="**", left=base, right=exp)
        return base

    def _parse_postfix(self) -> A.Node:
        expr = self._parse_primary()
        while True:
            cur = self._cur()
            if cur.kind == "LPAREN":
                self._advance()
                self._skip_newlines()
                args: list[A.Node] = []
                if self._cur().kind != "RPAREN":
                    while True:
                        args.append(self._parse_expr())
                        self._skip_newlines()
                        if not self._match("COMMA"):
                            break
                        self._skip_newlines()
                        if self._cur().kind == "RPAREN":
                            break
                self._expect("RPAREN", "Expected ')' after argument list.")
                expr = A.CallExpr(line=cur.line, col=cur.col, callee=expr, args=args)
                continue
            if cur.kind == "LBRACKET":
                self._advance()
                idx = self._parse_expr()
                self._expect("RBRACKET", "Expected ']' after index expression.")
                expr = A.IndexExpr(line=cur.line, col=cur.col, obj=expr, index=idx)
                continue
            if cur.kind == "DOT":
                self._advance()
                mem = self._cur()
                if mem.kind == "IDENT" or mem.raw in KEYWORDS:
                    self._advance()
                    expr = A.MemberExpr(line=cur.line, col=cur.col, obj=expr, name=str(mem.raw or mem.value))
                    continue
                raise self._err(mem, f"Expected property name after '.', got {mem.raw or mem.kind!r}.", code="E2007")
            break
        return expr

    def _parse_primary(self) -> A.Node:
        tok = self._cur()
        if tok.kind == "INT":
            self._advance()
            return A.Literal(line=tok.line, col=tok.col, value=tok.value, kind="int")
        if tok.kind == "FLOAT":
            self._advance()
            return A.Literal(line=tok.line, col=tok.col, value=tok.value, kind="float")
        if tok.kind == "STRING":
            self._advance()
            return A.Literal(line=tok.line, col=tok.col, value=tok.value, kind="str")
        if tok.kind == "INTERP_STRING":
            self._advance()
            parts: list[tuple[bool, Any]] = []
            for is_expr, payload, p_ln, p_cl in tok.value:
                if not is_expr:
                    parts.append((False, payload))
                else:
                    sub_toks = Lexer(payload, self.file, line_offset=p_ln - 1, col_offset=p_cl - 1).tokenize()
                    sub_node = Parser(sub_toks, self.source, self.file).parse_single_expr()
                    parts.append((True, sub_node))
            return A.InterpString(line=tok.line, col=tok.col, parts=parts)
        if tok.kind == "BOOL":
            self._advance()
            return A.Literal(line=tok.line, col=tok.col, value=tok.value, kind="bool")
        if tok.kind == "NULL":
            self._advance()
            return A.Literal(line=tok.line, col=tok.col, value=None, kind="null")
        if tok.kind == "IDENT":
            self._advance()
            return A.Ident(line=tok.line, col=tok.col, name=str(tok.value))
        if tok.kind == "LPAREN":
            self._advance()
            self._skip_newlines()
            expr = self._parse_expr()
            self._skip_newlines()
            self._expect("RPAREN", "Expected ')' to close grouped expression.")
            return expr
        if tok.kind == "LBRACKET":
            return self._parse_list()
        if tok.kind == "LBRACE":
            return self._parse_map()
        if tok.kind == "FN":
            return self._parse_fn_expr()
        if tok.kind == "MATCH":
            return self._parse_match()
        raise self._err(tok, f"Unexpected token {tok.raw or tok.kind!r}.", code="E2008")

    def _parse_list(self) -> A.ListExpr:
        tok = self._advance()
        self._skip_newlines()
        items: list[A.Node] = []
        if self._cur().kind != "RBRACKET":
            while True:
                items.append(self._parse_expr())
                self._skip_newlines()
                if not self._match("COMMA"):
                    break
                self._skip_newlines()
                if self._cur().kind == "RBRACKET":
                    break
        self._expect("RBRACKET", "Expected ']' to close list literal.")
        return A.ListExpr(line=tok.line, col=tok.col, items=items)

    def _parse_map(self) -> A.MapExpr:
        tok = self._advance()
        self._skip_newlines()
        entries: list[A.MapEntry] = []
        if self._cur().kind != "RBRACE":
            while True:
                k_tok = self._cur()
                if k_tok.kind in ("STRING", "IDENT") or k_tok.raw in KEYWORDS:
                    self._advance()
                    key = str(k_tok.value if k_tok.kind == "STRING" else (k_tok.raw or k_tok.value))
                else:
                    raise self._err(k_tok, f"Expected map key name or string, got {k_tok.raw or k_tok.kind!r}.", code="E2009")
                self._expect("COLON", f"Expected ':' after map key {key!r}.")
                val = self._parse_expr()
                entries.append(A.MapEntry(line=k_tok.line, col=k_tok.col, key=key, value=val))
                self._skip_newlines()
                if not self._match("COMMA"):
                    break
                self._skip_newlines()
                if self._cur().kind == "RBRACE":
                    break
        self._expect("RBRACE", "Expected '}' to close map literal.")
        return A.MapExpr(line=tok.line, col=tok.col, entries=entries)

    def _parse_fn_expr(self) -> A.FnExpr:
        kw = self._advance()
        params = self._parse_params()
        ret_type = self._parse_return_type()
        if self._match("FAT_ARROW"):
            expr = self._parse_expr()
            return A.FnExpr(
                line=kw.line,
                col=kw.col,
                params=params,
                return_type=ret_type,
                body=[A.ReturnStmt(line=expr.line, col=expr.col, value=expr)],
                is_arrow=True,
            )
        body = self._parse_block("END")
        self._expect("END", "Expected 'end' to close anonymous function.")
        return A.FnExpr(line=kw.line, col=kw.col, params=params, return_type=ret_type, body=body, is_arrow=False)

    def _parse_match(self) -> A.MatchExpr:
        kw = self._advance()
        subject = self._parse_expr()
        self._skip_seps()
        cases: list[A.MatchCase] = []
        while self._cur().kind == "CASE":
            c_tok = self._advance()
            pattern: A.Node | None
            if self._cur().kind == "IDENT" and self._cur().value == "_":
                self._advance()
                pattern = None
            else:
                pattern = self._parse_expr()
            if self._match("FAT_ARROW"):
                res_expr = self._parse_expr()
                cases.append(A.MatchCase(line=c_tok.line, col=c_tok.col, pattern=pattern, body=[res_expr], is_expr=True))
            else:
                c_body = self._parse_block("CASE", "END")
                cases.append(A.MatchCase(line=c_tok.line, col=c_tok.col, pattern=pattern, body=c_body, is_expr=False))
            self._skip_seps()
        self._expect("END", "Expected 'end' to close 'match' expression.")
        return A.MatchExpr(line=kw.line, col=kw.col, subject=subject, cases=cases)


def parse_source(source: str, file: str = "<stdin>") -> A.Program:
    tokens = Lexer(source, file).tokenize()
    return Parser(tokens, source, file).parse_program()
