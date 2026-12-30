# Chisa Roadmap

## Current Status: `0.6.0-alpha.1`

Chisa is an **alpha-stage** embeddable, AI-friendly programming language. It is suitable for scripting, automation, config/rules engines, educational ML, and embedded Python workflows. It is **not** yet marked `1.0.0` production-stable.

## Completed Milestones
- [x] Zero-dependency lexer, parser, AST interpreter, Python 3 transpiler, ES6+ JS transpiler
- [x] In-process compiled fast path (`9.9x` faster than AST interp) with SHA-256 code cache
- [x] Gradual typing with optionals (`T?`), unions (`A | B`), generics (`list[T]`, `map[K, V]`), and return-path checks
- [x] Extended stdlib (FS, JSON, HTTP, datetime, regex, logging, parameterized SQLite, thread concurrency, opt-in list-argv process exec)
- [x] Package manager client (`chisa pkg`) with SemVer, SHA-256 lockfile, safe archive extraction, and advisory audit
- [x] `SecurityPolicy` enforcing sandbox, timeouts, path traversal protection, and network/process gates
- [x] Stdio LSP (diagnostics, hover, completion, definition, documentSymbol, rename, formatting) + VS Code extension
- [x] 20-topic documentation suite and expanded regression/fuzz/security/property test suite

## Remaining Work Before `1.0.0` Stable
- [ ] Hosted public package registry service with signed package attestations (Sigstore/ed25519) and automated CVE feed sync
- [ ] Native `structs` / user-defined types with methods and pattern destructuring
- [ ] Async/await syntax and JS-native Promise/Fetch transpilation (currently Python thread-pool `spawn`/`await_task` and sync errors in JS)
- [ ] Full comment preservation in `chisa fmt` (CST/trivia parser)
- [ ] Full autograd computation graph for arbitrary deep neural networks (currently analytic linear + 2-layer ReLU MLP + optional PyTorch `matmul`)
- [ ] Independent third-party security audit and published VS Code Marketplace `.vsix` package
- [ ] Multi-platform CI verification across Linux, macOS, and Windows with external community adoption
