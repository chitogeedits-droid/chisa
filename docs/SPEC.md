# Chisa Language Specification (v0.6.0-alpha.1)

## Syntax Reference

- **File extensions:** `.chisa`, `.csa`
- **Comments:** `#` to end of line
- **Statement separators:** newlines or `;` (indentation is cosmetic; every block ends with `end`)
- **Keywords:** `and`, `break`, `case`, `catch`, `const`, `continue`, `else`, `end`, `false`, `fn`, `for`, `if`, `in`, `let`, `match`, `not`, `null`, `or`, `return`, `throw`, `true`, `try`, `use`, `while`
- **Cross-language diagnostics:** `&&`/`||`/`!`/`===`/`!==`/`//` (`E1007`), `def`/`function`/`func`/`elif`/`elsif`/`var` (`E2010`), `True`/`False`/`None`/`undefined`/`nil`/`console`/`length` (`W4002`).

## Variables and Data Types

Declare mutable bindings with `let` and immutable bindings with `const`:

```chisa
let count: int = 0
const VERSION: str = "0.6.0-alpha.1"
count += 1
```

Literals: integers (`42`, `1_000_000`), floats (`3.14`, `1e-5`), strings (`"..."`, `'...'`, `"""..."""`), interpolated strings (`"sum={a + b}"`, escape braces with `\{` and `\}`), booleans (`true`, `false`), `null`, lists (`[1, 2, 3]`), and maps (`{ key: "value" }`).

Truthiness: falsy values are `null`, `false`, `0`, `0.0`, `""`, `[]`, `{}`. Everything else is truthy.

## Functions and Closures

```chisa
fn greet(who: str, prefix: str = "Hi") -> str => "{prefix}, {who}!"

fn make_adder(base: num) -> fn
  return fn(n: num) => base + n
end
```

Functions capture enclosing lexical scopes cleanly, including inside loops (`for i in 0..5`).

## Control Flow

```chisa
if score >= 90
  say("A")
else if score >= 80
  say("B")
else
  say("C")
end

for i in 0..5
  if i == 3
    continue
  end
  say(i)
end

let label = match status
  case 200 => "OK"
  case 404 => "Not Found"
  case _ => "Other ({status})"
end
```

Ranges: `a..b` (exclusive) and `a..=b` (inclusive). `for i in a..b` executes in `O(1)` memory without allocating a list.

## Collections and Pipelines

Pipe values left-to-right with `|>` (multi-line supported):

```chisa
let total = 1..=10
  |> filter(fn(x) => x % 2 == 0)
  |> map(fn(x) => x * x)
  |> sum()
```

Operator precedence (low to high): `|>`, `or`, `and`, `not`, `== !=`, `< <= > >= in`, `.. ..=`, `+ -`, `* / %`, unary `- +`, `**` (right-associative), calls/indexing/members.

## Error Handling

```chisa
try
  throw "bad input"
catch err
  say("caught:", err)
end
```

Runtime errors carry structured codes (`E3001`-`E3016`, `E3096`-`E3099`), source locations, and hints. Use `--json-errors` on the CLI for machine-readable output.

## Modules and Imports

Local relative modules and installed packages in `chisa_modules/`:

```chisa
use "./math_util" as m
say(m.triple(7))

use "mathlib" as ml    # resolves chisa_modules/mathlib via chisa.json entry
```

Bindings prefixed with `_` stay private to the module. Circular imports fail with `E3009`. Standalone `--target python` and `--target js` builds recursively bundle `use` imports automatically (including nested `use` inside `if`/`fn`/`for`/`while`/`try`). In `--safe` sandbox mode, `use` is blocked (`E3011`).

## Formal Grammar Summary

```ebnf
program     := stmt*
stmt        := let_stmt | fn_decl | if_stmt | for_stmt | while_stmt
             | try_stmt | return_stmt | throw_stmt | "break" | "continue"
             | use_stmt | assign_stmt | expr
let_stmt    := ("let" | "const") IDENT (":" type_expr)? "=" expr
type_expr   := type_atom ("|" type_atom)*
type_atom   := ("any"|"num"|"int"|"float"|"str"|"bool"|"list"|"map"|"tensor"|"fn"|"null") ("[" type_expr ("," type_expr)* "]")? "?"?
assign_stmt := target ("=" | "+=" | "-=" | "*=" | "/=") expr
fn_decl     := "fn" IDENT "(" params ")" ("->" type_expr)? ("=>" expr | stmt* "end")
if_stmt     := "if" expr stmt* ("else" "if" expr stmt*)* ("else" stmt*)? "end"
for_stmt    := "for" IDENT "in" expr stmt* "end"
while_stmt  := "while" expr stmt* "end"
try_stmt    := "try" stmt* "catch" IDENT? stmt* "end"
match_expr  := "match" expr ("case" (expr | "_") ("=>" expr | stmt*))+ "end"
use_stmt    := "use" STRING ("as" IDENT)?
```
