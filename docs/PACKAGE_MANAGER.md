# Chisa Package Manager (`chisa pkg`)

Zero-dependency package management implemented in `chisa/pkg.py` using `chisa.json` manifests, `chisa.lock` SHA-256 lockfiles, reproducible `.chpkg.tar.gz` archives, and a static local/HTTPS registry index protocol.

## Commands

```bash
chisa pkg init --name myapp --pkg-version 0.1.0
chisa pkg add mathlib "^1.0.0" --registry ./registry --install
chisa pkg add local_pkg "file:../local_pkg" --install
chisa pkg install --registry ./registry --frozen
chisa pkg update --registry ./registry
chisa pkg remove mathlib
chisa pkg publish --registry ./registry
chisa pkg audit --registry ./registry
chisa pkg verify --registry ./registry
```

## SemVer Constraints

Supports `*`, `==1.2.3`, `^1.2.3`, `~1.2.3`, `>=1.0.0 <2.0.0`, and `file:../relative/path`. Conflicting constraints across transitive dependencies fail immediately with a descriptive conflict error.

## Security Guarantees

1. **SHA-256 Integrity Verification:** Every installed archive is checked against the `integrity` digest in `chisa.lock` and `index.json`. Local `file:` packages hash deterministic sorted file contents.
2. **Safe Archive Extraction:** Tar extraction rejects absolute paths, `..` traversal, null bytes, symlinks, hardlinks, FIFOs, and device nodes.
3. **No Install Scripts:** `preinstall`, `install`, `postinstall`, `prepare`, and `build_script` entries in `scripts` are strictly rejected by validation and auditing.
4. **Trusted Sources & HTTPS:** If `trusted_sources` is non-empty in `chisa.json`, any other registry is refused. Plain `http://` registries are refused except for `localhost`/`127.0.0.1`.
5. **Advisory Auditing:** `chisa pkg audit` validates manifest safety, verifies installed files against `chisa.lock`, and matches versions against the registry's `advisories` list.

## Scope Limitation

Chisa ships the complete package manager client, lockfile format, reproducible packer, and static registry protocol (`index.json` + `packages/*.chpkg.tar.gz`). Hosting a public global registry server with automated CVE feed syncing and cryptographic signature attestations is tracked in [ROADMAP.md](../ROADMAP.md).
