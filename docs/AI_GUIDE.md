# Chisa Guide for AI Agents

Use this compact contract when generating or editing Chisa code. You can also fetch it dynamically at any time with `chisa spec --json`.

## Rules

1. Close every block (`fn`, `if`, `for`, `while`, `try`, `match`) with `end`.
2. Use `let` for mutable bindings and `const` for immutable bindings.
3. Use `and`, `or`, `not` (not `&&`, `||`, `!`).
4. Use `#` for comments (not `//`).
5. Use `"{expr}"` inside quotes for string interpolation; escape literal braces as `\{` and `\}`.
6. Use `else if` (not `elif` or `elsif`).
7. Use `fn(x) => expr` for short lambdas and `fn(x) ... end` for multi-line lambdas.
8. Print with `say(...)` (or `print(...)`).
9. Validate your output with `chisa check file.chisa --json` and inspect structure with `chisa ast file.chisa`.

## Example

```chisa
fn score_items(items: list) -> map
  let clean = items
    |> filter(fn(x) => x > 0)
    |> map(fn(x) => x * 2)
  return { count: len(clean), total: sum(clean) }
end

let out = score_items([-2, 3, 5, 0, 10])
say(to_json(out))
```
