"""Explicit security policy and path/network/process boundary guards for Chisa."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time

from .errors import ChisaRuntimeError


@dataclass(slots=True)
class SecurityPolicy:
    """Runtime capability policy.

    Note: Chisa's sandbox enforces policy inside the Chisa interpreter and stdlib.
    It is NOT an OS kernel container against malicious host Python functions or
    CPython C-extension exploits. Always run untrusted code in a separate OS
    container/VM when strong isolation is required.
    """

    sandbox: bool = False
    max_steps: int = 0
    max_call_depth: int = 256
    max_collection_len: int = 0
    timeout_sec: float = 0.0
    allowed_paths: tuple[Path, ...] | None = None
    allow_net: bool = True
    allow_process: bool = False
    max_http_bytes: int = 5 * 1024 * 1024  # 5 MiB default cap
    max_file_bytes: int = 16 * 1024 * 1024  # 16 MiB default cap

    @classmethod
    def for_sandbox(
        cls,
        *,
        max_steps: int = 100_000,
        max_call_depth: int = 128,
        max_collection_len: int = 50_000,
        timeout_sec: float = 5.0,
    ) -> SecurityPolicy:
        return cls(
            sandbox=True,
            max_steps=max_steps,
            max_call_depth=max_call_depth,
            max_collection_len=max_collection_len,
            timeout_sec=timeout_sec,
            allowed_paths=(),
            allow_net=False,
            allow_process=False,
        )

    def needs_interpreter(self) -> bool:
        return (
            self.sandbox
            or self.max_steps > 0
            or self.max_collection_len > 0
            or self.max_call_depth != 256
            or self.timeout_sec > 0
            or self.allowed_paths is not None
            or not self.allow_net
            or self.allow_process
        )


def resolve_checked_path(raw_path: str, policy: SecurityPolicy, *, base_dir: Path | None = None, file: str = "<stdin>") -> Path:
    """Resolve a path and reject path traversal / symlinks escaping allowed_paths."""
    if "\x00" in raw_path:
        raise ChisaRuntimeError("Invalid null byte in file path.", code="E3012", file=file)
    p = Path(raw_path)
    if not p.is_absolute() and base_dir is not None:
        p = base_dir / p
    resolved = p.resolve(strict=False)

    if policy.sandbox:
        raise ChisaRuntimeError(
            f"Filesystem access to '{raw_path}' is disabled in sandbox mode.",
            code="E3011",
            file=file,
            hint="Run without --safe / sandbox=True or configure explicit allowed_paths.",
        )

    if policy.allowed_paths is not None:
        if len(policy.allowed_paths) == 0:
            raise ChisaRuntimeError(
                f"Filesystem access to '{raw_path}' is denied (no allowed_paths configured).",
                code="E3012",
                file=file,
            )
        roots = [r.resolve(strict=False) for r in policy.allowed_paths]
        allowed = False
        for root in roots:
            try:
                resolved.relative_to(root)
                allowed = True
                break
            except ValueError:
                continue
        if not allowed:
            raise ChisaRuntimeError(
                f"Path '{raw_path}' escapes allowed_paths.",
                code="E3012",
                file=file,
                hint="Keep file access inside the configured allowed_paths roots.",
            )
    return resolved


def validate_http_url(url: str, policy: SecurityPolicy, *, file: str = "<stdin>") -> str:
    if policy.sandbox or not policy.allow_net:
        raise ChisaRuntimeError(
            "Network access is disabled by security policy.",
            code="E3011",
            file=file,
            hint="Enable allow_net=True (and disable sandbox) to perform HTTP requests.",
        )
    u = str(url).strip()
    if not (u.startswith("http://") or u.startswith("https://")):
        raise ChisaRuntimeError(
            f"Unsupported URL scheme in '{u}'. Only http:// and https:// are permitted.",
            code="E3013",
            file=file,
        )
    return u


def deadline_from_policy(policy: SecurityPolicy) -> float:
    return (time.monotonic() + policy.timeout_sec) if policy.timeout_sec > 0 else 0.0
