# Chisa Roadmap

## Current Status: `0.7.0-alpha.1`

Chisa is an **alpha-stage** embeddable, AI-friendly programming language. It is suitable for scripting, automation, config/rules engines, educational ML, self-hosted internal package registries, and embedded Python workflows. It is **not** yet marked `1.0.0` production-stable.

## Completed Milestones
- [x] Zero-dependency lexer, parser, AST interpreter, Python 3 transpiler, ES6+ JS transpiler
- [x] In-process compiled fast path (`9.6x` faster than AST interp on loops, `400x` on `fib(22)`) with SHA-256 code cache
- [x] `struct` declarations with default fields and `self` methods across all runtimes
- [x] Gradual typing with optionals (`T?`), unions (`A | B`), generics (`list[T]`, `map[K, V]`), and return-path checks
- [x] Extended stdlib (FS, JSON, HTTP, datetime, regex, logging, parameterized SQLite, thread concurrency, opt-in list-argv process exec)
- [x] Package manager client (`chisa pkg`), self-hostable HTTP registry server (`chisa pkg serve` + `Dockerfile`), HMAC-SHA256 / optional Ed25519 signing, SHA-256 lockfile, safe archive extraction, and advisory audit
- [x] `SecurityPolicy` enforcing sandbox, timeouts, path traversal protection, and network/process gates
- [x] Stdio LSP (diagnostics, hover, completion, definition, documentSymbol, rename, formatting) + VS Code `.vsix` builder (`scripts/build_vsix.py`) + release workflow
- [x] Comment-preserving formatter and `--async-js` native `fetch()` JS target
- [x] 21-topic documentation suite and expanded regression/fuzz/security/property/ecosystem test suite

## Remaining Work Before `1.0.0` Stable
- [ ] Publicly hosted internet-scale registry instance + automated external CVE feed sync
- [ ] Pattern destructuring and user-defined generic `struct Box[T]` types
- [ ] Native `async`/`await` syntax inside Chisa source itself (beyond `--async-js` fetch wrapper & Python thread-pool `spawn`)
- [ ] Full autograd computation graph for arbitrary deep neural networks (currently analytic linear + 2-layer ReLU MLP + optional PyTorch `matmul`)
- [ ] Independent third-party security audit, published VS Code Marketplace listing, and external community adoption
