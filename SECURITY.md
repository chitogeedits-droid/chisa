# Security Policy

## Reporting Vulnerabilities

Do not disclose exploitable security issues (sandbox escapes, path traversal, package archive attacks, or arbitrary command execution) in public issues. Report them privately to the repository maintainer via GitHub Security Advisories (`Security -> Report a vulnerability`).

## Scope & Honest Sandbox Boundaries

Chisa's `--safe` / `SecurityPolicy` mode enforces capability limits inside the Chisa interpreter and standard library:

- Blocks filesystem (`read_file`, `write_file`, `exists`, `list_dir`, `make_dir`, `remove_file`, `is_file`, `is_dir`, `save_model`, `load_model`), module imports (`use`), database access (`db_*`), network (`http_get`, `http_post`, `http_request`), process execution (`run_cmd`), `env`, `input`, `exit`, `sleep`, and thread spawning (`spawn`).
- Enforces `max_steps`, `max_call_depth`, `max_collection_len`, `timeout_sec`, `allowed_paths` (with symlink/traversal rejection), `max_file_bytes`, and `max_http_bytes`.
- **Important limitation:** Chisa runs inside CPython. It is **not** an OS kernel container and cannot protect against malicious host Python functions injected via `functions={...}` or CPython/native C-extension bugs. For untrusted multi-tenant execution, run Chisa inside an OS container, microVM, or isolated subprocess with OS-level cgroups/seccomp limits.

## Package Manager Security

- Verifies SHA-256 integrity hashes against `chisa.lock`.
- Rejects tar entries with absolute paths, `..` traversal, symlinks, hardlinks, or device nodes.
- Rejects forbidden install lifecycle scripts (`preinstall`, `install`, `postinstall`, `prepare`, `build_script`).
- Refuses non-localhost plain `http://` registries (HTTPS or local directory only).
