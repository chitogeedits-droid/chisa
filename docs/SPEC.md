# Chisa Language Specification (v0.1.0)

## Lexical Rules

- **Extensions:** `.chisa`, `.csa`
- **Comments:** `#` to end of line
- **Numbers:** integers (`42`, `1_000_000`) and floats (`3.14`, `1e-5`)
- **Strings:** `"..."`, `'...'`, triple-quoted `"""..."""`
- **Escapes:** `\n`, `\r`, `\t`, `\\`, `\"`, `\'`, `\0`, `\{`, `\}`, `\u{HEX}`
- **Interpolation:** any expression inside `{...}` inside strings (e.g., `"sum={a + b}"`)
- **Booleans & null:** `true`, `false`, `null`
- **Separators:** newlines or `;` (whitespace indentation is ignored)

## Keywords

`and`, `break`, `case`, `catch`, `const`, `continue`, `else`, `end`, `false`, `fn`, `for`, `if`, `in`, `let`, `match`, `not`, `null`, `or`, `return`, `throw`, `true`, `try`, `use`, `while`

## Optional Type Names

`any`, `num`, `int`, `float`, `str`, `bool`, `list`, `map`, `fn`, `null`

## Operator Precedence (low to high)

1. `|>` (pipe: injects left value as first argument of right call/function)
2. `or` (short-circuit)
3. `and` (short-circuit)
4. `not` (unary prefix)
5. `==`, `!=`
6. `<`, `<=`, `>`, `>=`, `in`
7. `..` (exclusive range), `..=` (inclusive range)
8. `+`, `-` (`+` converts and concatenates if either side is a string)
9. `*`, `/`, `%`
10. unary `-`, `+`
11. `**` (right-associative)
12. `f(...)`, `x[i]`, `x.prop`

## Truthiness

Falsy: `null`, `false`, `0`, `0.0`, `""`, `[]`, `{}`. Everything else is truthy.

## Grammar Summary

```ebnf
program     := stmt*
stmt        := let_stmt | fn_decl | if_stmt | for_stmt | while_stmt
             | try_stmt | return_stmt | throw_stmt | "break" | "continue"
             | use_stmt | assign_stmt | expr
let_stmt    := ("let" | "const") IDENT (":" TYPE)? "=" expr
assign_stmt := target ("=" | "+=" | "-=" | "*=" | "/=") expr
fn_decl     := "fn" IDENT "(" params ")" ("->" TYPE)? ("=>" expr | stmt* "end")
if_stmt     := "if" expr stmt* ("else" "if" expr stmt*)* ("else" stmt*)? "end"
for_stmt    := "for" IDENT "in" expr stmt* "end"
while_stmt  := "while" expr stmt* "end"
try_stmt    := "try" stmt* "catch" IDENT? stmt* "end"
match_expr  := "match" expr ("case" (expr | "_") ("=>" expr | stmt*))+ "end"
use_stmt    := "use" STRING ("as" IDENT)?
```

## Standard Library

- **I/O & runtime:** `say`, `print`, `input`, `env`, `args`, `exit`
- **Types:** `type`, `str`, `num`, `int`, `float`, `bool`
- **Collections:** `len`, `push`, `pop`, `keys`, `values`, `has`, `range`, `map`, `filter`, `reduce`, `sort`, `reverse`, `sum`, `min`, `max`
- **Strings:** `upper`, `lower`, `trim`, `split`, `join`, `replace`, `contains`, `starts_with`, `ends_with`, `slice`
- **JSON & files:** `to_json`, `from_json`, `read_file`, `write_file`, `exists`
- **Math & time:** `abs`, `floor`, `ceil`, `round`, `sqrt`, `now`, `sleep`

Run `chisa spec --json` for the exact machine-readable catalog.
