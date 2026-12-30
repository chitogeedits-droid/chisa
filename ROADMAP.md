# Chisa Roadmap

## Current Status: `0.8.0-beta.1` (Beta)

Chisa has graduated from Alpha to **Beta**. Core language semantics, optimizer, gradual types, ML primitives (with Adam + JS parity), self-hostable registry + starter packages (`registry_seed/`), security self-audit suite, CI-reproduced benchmarks, and packaged VS Code `.vsix` extension are implemented, tested, and published with GitHub Release assets.

## Completed Milestones
- [x] Zero-dependency lexer, parser, optimizer (`chisa/optimizer.py`), AST interp, Python 3 & ES6+ JS transpilers
- [x] In-process compiled fast path with SHA-256 cache + constant folding + safe numeric `+` specialization
- [x] `struct` declarations with default fields and `self` methods across all runtimes
- [x] Gradual typing (`T?`, `A | B`, `list[T]`, `map[K, V]`) + return-path warnings (`W4004`)
- [x] Expanded stdlib (FS, JSON, HTTP, datetime, regex, logging, SQLite, threads, opt-in `shell=False` `run_cmd`)
- [x] ML engine with NumPy / optional PyTorch `matmul` / JS Float64 parity, Adam optimizer, train/test split, one-hot, cross-entropy
- [x] Package manager, self-hosted HTTP registry server + `Dockerfile`, HMAC/Ed25519 signing, advisory sync, 3 starter packages (`registry_seed/`)
- [x] Automated security audit suite (18 sandbox probes, traversal, injection, URL scheme, resource caps, tar bomb)
- [x] End-to-end tested stdio LSP + packaged VS Code `.vsix` extension + Marketplace metadata
- [x] Comprehensive docs (`TUTORIAL.md`, `COMPILER_OPT.md`, `SECURITY_AUDIT_REPORT.md`, 20-topic index) + CI benchmark artifacts + GitHub Release assets

## Remaining Gates Before `1.0.0` Stable
- [ ] Independent third-party security audit (external reviewer)
- [ ] Real-world external adoption and production feedback from multiple users/projects
- [ ] Live publicly hosted Chisa registry instance + Marketplace `.vsix` publication
- [ ] User-defined generic `struct Box[T]` types and native `async`/`await` syntax
