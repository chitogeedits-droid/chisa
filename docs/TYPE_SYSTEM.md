# Chisa Gradual Type System

Implemented in `chisa/types.py` and enforced both statically (`chisa/checker.py`) and at runtime (`chisa/interpreter.py`).

## Supported Types

- **Atomic:** `any`, `num`, `int`, `float`, `str`, `bool`, `list`, `map`, `tensor`, `fn`, `null`
- **Optional:** `T?` (normalized as `T | null`)
- **Union:** `A | B | C`
- **Generic containers:** `list[T]`, `map[K, V]` (nested forms such as `map[str, list[num]]` are supported)

## Example

```chisa
let maybe_name: str? = null
let user_id: int | str = "u-101"
let scores: list[num] = [1, 2.5, 3]
let lookup: map[str, int] = { a: 1, b: 2 }

fn format_id(id: int | str) -> str?
  return "{id}"
end
```

## Subtype & Gradual Rules

- `any` is compatible with every type in both directions (preserving dynamic Chisa programs).
- `int` is compatible with `num` and `float`.
- `list[int]` is compatible with `list[num]` and `list`.
- Literal lists (`let xs: list[int] = [1, "bad"]`) and maps (`let m: map[str, int] = { a: "bad" }`) are checked element-by-element statically (`E4008`) and at runtime (`E3004`).

## Diagnostics

| Code | Severity | Meaning |
|---|---|---|
| `E4008` | error | Static type mismatch on binding, element, argument, or return value |
| `W4001` | warning | Invalid or unknown type annotation (with typo suggestion) |
| `W4004` | warning | Function with non-`any`/`null` return type may exit without returning |
| `E3004` | error | Runtime type mismatch (automatically enforced whenever any contract appears anywhere in the AST) |
