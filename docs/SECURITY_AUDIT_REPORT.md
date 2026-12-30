# Chisa Security Self-Audit Report (`0.8.0-beta.1`)

> **Disclaimer:** This is an automated **internal** security audit (`tests/test_security_audit.py`), not an independent third-party audit. External review is still required before deploying Chisa for hostile multi-tenant workloads.

## Verified Security Controls

| # | Attack Vector | Expected Defense | Automated Test | Result |
|---|---|---|---|---|
| 1 | Filesystem/import/net/process/DB/thread calls under `--safe` | Blocked with `E3011` | `test_01_sandbox_blocks_all_host_capabilities` (18 probes) | PASS |
| 2 | Path traversal (`../`), outside absolute path, null byte in path | Blocked with `E3012` | `test_02_path_traversal_and_null_byte_blocked` | PASS |
| 3 | Shell metacharacter injection in `run_cmd` | Treated strictly as literal argv (`shell=False`) | `test_03_shell_metacharacters_are_never_interpreted` | PASS |
| 4 | Passing raw string command to `run_cmd` | Rejected with `E3014` | `test_04_run_cmd_rejects_string_shell_invocation` | PASS |
| 5 | Non-HTTP URL schemes (`file://`, `ftp://`, `javascript:`) | Rejected with `E3013` | `test_05_non_http_url_schemes_blocked` | PASS |
| 6 | Infinite loops, stack overflow, huge ranges/lists | Halted by `E3099`, `E3096`, `E3097`, `E3098` | `test_06_resource_exhaustion_guards` | PASS |
| 7 | Package tar traversal (`../`), symlinks, decompression bomb (>50 MiB) | Rejected before extraction | `test_07_tar_traversal_symlink_and_bomb_rejected` | PASS |
| 8 | Plain `http://` non-localhost registry pull/publish | Refused | `test_08_insecure_remote_http_registry_refused` | PASS |

## Reproduce

```bash
python -m unittest discover -s tests -p "test_security_audit.py" -v
```
