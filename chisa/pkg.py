"""Zero-dependency Chisa package manager with SemVer, lockfile integrity, and safe registry protocol.

Security guarantees:
- SHA-256 hash verification of every installed archive/package against chisa.lock and registry index.
- Strict refusal to execute lifecycle/install scripts (preinstall/install/postinstall).
- Safe tar extraction rejecting absolute paths, '..' traversal, symlinks, and hardlinks.
- Explicit trusted_sources allowlist for local directory or HTTPS registries.
- Dependency conflict detection and local vulnerability/advisory auditing.

Note: Chisa ships the package manager client, lockfile format, reproducible tarball packer,
and local/HTTP static-index registry protocol. Operating a hosted global public registry
service requires separate server infrastructure.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import gzip
import hashlib
import hmac
import io
import json
from pathlib import Path
import re
import secrets
import shutil
import tarfile
from typing import Any
import urllib.request

_PKG_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")
_FORBIDDEN_SCRIPT_KEYS = ("preinstall", "install", "postinstall", "prepare", "build_script")


@dataclass(frozen=True, order=True, slots=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: str = ""

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}" + (f"-{self.prerelease}" if self.prerelease else "")


def parse_semver(text: str) -> SemVer:
    m = _SEMVER_RE.match(text.strip())
    if not m:
        raise ValueError(f"Invalid semantic version: {text!r}. Expected MAJOR.MINOR.PATCH[-pre].")
    return SemVer(int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4) or "")


def satisfies(version: SemVer, constraint: str) -> bool:
    """Evaluate SemVer constraint: '*', '==X', '^X', '~X', '>=X', '<=X', '>X', '<X', space-separated AND."""
    c = constraint.strip()
    if c in ("", "*") or c.startswith("file:"):
        return True
    for clause in c.split():
        if clause.startswith("=="):
            if version != parse_semver(clause[2:]):
                return False
        elif clause.startswith(">="):
            if version < parse_semver(clause[2:]):
                return False
        elif clause.startswith("<="):
            if version > parse_semver(clause[2:]):
                return False
        elif clause.startswith(">"):
            if not (version > parse_semver(clause[1:])):
                return False
        elif clause.startswith("<"):
            if not (version < parse_semver(clause[1:])):
                return False
        elif clause.startswith("^"):
            base = parse_semver(clause[1:])
            if version < base:
                return False
            if base.major > 0:
                upper = SemVer(base.major + 1, 0, 0)
            elif base.minor > 0:
                upper = SemVer(0, base.minor + 1, 0)
            else:
                upper = SemVer(0, 0, base.patch + 1)
            if version >= upper:
                return False
        elif clause.startswith("~"):
            base = parse_semver(clause[1:])
            if version < base or version >= SemVer(base.major, base.minor + 1, 0):
                return False
        else:
            if version != parse_semver(clause):
                return False
    return True


def validate_manifest(data: dict[str, Any]) -> list[str]:
    """Validate chisa.json metadata and reject unsafe lifecycle scripts."""
    errors: list[str] = []
    name = str(data.get("name", ""))
    if not _PKG_NAME_RE.match(name):
        errors.append(f"Invalid package name {name!r} (lowercase alphanumeric, hyphen/underscore, 2-64 chars).")
    ver = str(data.get("version", ""))
    try:
        parse_semver(ver)
    except ValueError as exc:
        errors.append(str(exc))
    entry = str(data.get("entry", "main.chisa"))
    if entry.startswith("/") or ".." in Path(entry).parts:
        errors.append(f"Invalid entry path {entry!r} (must be relative within package).")
    deps = data.get("dependencies", {})
    if not isinstance(deps, dict):
        errors.append("'dependencies' must be an object mapping name -> version constraint.")
    else:
        for dk, dv in deps.items():
            if not _PKG_NAME_RE.match(str(dk)):
                errors.append(f"Invalid dependency name {dk!r}.")
            if not isinstance(dv, str):
                errors.append(f"Constraint for dependency {dk!r} must be a string.")
    scripts = data.get("scripts", {})
    if isinstance(scripts, dict):
        for bad in _FORBIDDEN_SCRIPT_KEYS:
            if bad in scripts:
                errors.append(f"Forbidden install lifecycle script '{bad}' rejected for supply-chain safety.")
    return errors


def load_manifest(project_dir: Path) -> dict[str, Any]:
    mf = project_dir / "chisa.json"
    if not mf.is_file():
        raise FileNotFoundError(f"Missing chisa.json in {project_dir}. Run: chisa pkg init")
    data = json.loads(mf.read_text(encoding="utf-8"))
    errs = validate_manifest(data)
    if errs:
        raise ValueError("Invalid chisa.json:\n- " + "\n- ".join(errs))
    return data


def save_manifest(project_dir: Path, data: dict[str, Any]) -> Path:
    errs = validate_manifest(data)
    if errs:
        raise ValueError("Invalid chisa.json:\n- " + "\n- ".join(errs))
    mf = project_dir / "chisa.json"
    mf.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return mf


def init_project(project_dir: Path, name: str | None = None, version: str = "0.1.0") -> Path:
    project_dir.mkdir(parents=True, exist_ok=True)
    pkg_name = (name or project_dir.name).lower().replace(" ", "-")
    pkg_name = re.sub(r"[^a-z0-9_-]", "-", pkg_name)
    if not _PKG_NAME_RE.match(pkg_name):
        pkg_name = "chisa-app"
    manifest = {
        "name": pkg_name,
        "version": version,
        "description": "Chisa package",
        "license": "MIT",
        "entry": "main.chisa",
        "dependencies": {},
        "trusted_sources": [],
    }
    mf = save_manifest(project_dir, manifest)
    entry = project_dir / "main.chisa"
    if not entry.exists():
        entry.write_text('say("Hello from Chisa package!")\n', encoding="utf-8")
    return mf


def sha256_bytes(data: bytes) -> str:
    return "sha256-" + hashlib.sha256(data).hexdigest()


def hash_directory(pkg_dir: Path) -> str:
    """Compute a deterministic SHA-256 digest over all package files (excluding caches/modules)."""
    h = hashlib.sha256()
    files = sorted(
        p for p in pkg_dir.rglob("*")
        if p.is_file() and "chisa_modules" not in p.parts and ".git" not in p.parts and "__pycache__" not in p.parts
    )
    for fp in files:
        rel = fp.relative_to(pkg_dir).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(fp.read_bytes())
        h.update(b"\0")
    return "sha256-" + h.hexdigest()


def pack_package(project_dir: Path, out_dir: Path) -> tuple[Path, str]:
    """Create a reproducible .chpkg.tar.gz archive and return (archive_path, sha256_integrity)."""
    manifest = load_manifest(project_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_path = out_dir / f"{manifest['name']}-{manifest['version']}.chpkg.tar.gz"
    files = sorted(
        p for p in project_dir.rglob("*")
        if p.is_file()
        and "chisa_modules" not in p.parts
        and ".git" not in p.parts
        and "__pycache__" not in p.parts
        and not p.name.endswith(".chpkg.tar.gz")
    )
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tf:
            for fp in files:
                rel = fp.relative_to(project_dir).as_posix()
                raw = fp.read_bytes()
                info = tarfile.TarInfo(name=rel)
                info.size = len(raw)
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(raw))
    archive_bytes = buf.getvalue()
    archive_path.write_bytes(archive_bytes)
    return archive_path, sha256_bytes(archive_bytes)


_MAX_ARCHIVE_UNPACKED_BYTES = 50 * 1024 * 1024  # 50 MiB zip/tar bomb guard


def _safe_extract_tar(archive_bytes: bytes, dest_dir: Path) -> None:
    """Safely extract tar.gz rejecting traversal, absolute paths, symlinks, hardlinks, device nodes, and bombs."""
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    root = dest_dir.resolve()
    total_written = 0
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                raise ValueError(f"Unsafe archive entry type rejected: {member.name!r}")
            mp = Path(member.name)
            if mp.is_absolute() or ".." in mp.parts or "\x00" in member.name:
                raise ValueError(f"Path traversal entry rejected in archive: {member.name!r}")
            target = (root / mp).resolve()
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"Archive entry escapes target dir: {member.name!r}") from exc
            if member.size < 0 or total_written + member.size > _MAX_ARCHIVE_UNPACKED_BYTES:
                raise ValueError("Archive exceeds maximum unpacked size limit (50 MiB).")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(member)
                if src is not None:
                    chunk = src.read(_MAX_ARCHIVE_UNPACKED_BYTES - total_written + 1)
                    total_written += len(chunk)
                    if total_written > _MAX_ARCHIVE_UNPACKED_BYTES:
                        raise ValueError("Archive decompression bomb detected (exceeds 50 MiB).")
                    target.write_bytes(chunk)


def publish_to_registry(project_dir: Path, registry_dir: Path) -> dict[str, Any]:
    """Publish a validated package archive + SHA-256 metadata into a local static registry index."""
    manifest = load_manifest(project_dir)
    pkgs_dir = registry_dir / "packages"
    archive_path, digest = pack_package(project_dir, pkgs_dir)
    index_path = registry_dir / "index.json"
    index: dict[str, Any] = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else {"packages": {}, "advisories": []}
    entry = {
        "version": manifest["version"],
        "archive": f"packages/{archive_path.name}",
        "integrity": digest,
        "dependencies": manifest.get("dependencies", {}),
        "entry": manifest.get("entry", "main.chisa"),
    }
    versions = index["packages"].setdefault(manifest["name"], {})
    versions[manifest["version"]] = entry
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"name": manifest["name"], "version": manifest["version"], "archive": str(archive_path), "integrity": digest}


def _load_registry_index(registry: str) -> dict[str, Any]:
    if registry.startswith("https://") or registry.startswith("http://"):
        if registry.startswith("http://") and not (registry.startswith("http://127.0.0.1") or registry.startswith("http://localhost")):
            raise ValueError("Refusing insecure non-localhost HTTP registry. Use HTTPS.")
        with urllib.request.urlopen(registry.rstrip("/") + "/index.json", timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    idx_file = Path(registry) / "index.json"
    if not idx_file.is_file():
        raise FileNotFoundError(f"Registry index not found: {idx_file}")
    return json.loads(idx_file.read_text(encoding="utf-8"))


def _fetch_archive(registry: str, rel_archive: str) -> bytes:
    if registry.startswith("https://") or registry.startswith("http://"):
        with urllib.request.urlopen(registry.rstrip("/") + "/" + rel_archive.lstrip("/"), timeout=20) as resp:
            return resp.read(20 * 1024 * 1024)
    p = (Path(registry) / rel_archive).resolve()
    p.relative_to(Path(registry).resolve())
    return p.read_bytes()


def resolve_dependencies(
    root_deps: dict[str, str],
    project_dir: Path,
    registry: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Resolve direct and transitive dependencies with SemVer conflict detection."""
    index = _load_registry_index(registry) if registry else {"packages": {}, "advisories": []}
    chosen: dict[str, dict[str, Any]] = {}
    constraints: dict[str, list[str]] = {}

    def _visit(name: str, constraint: str) -> None:
        constraints.setdefault(name, []).append(constraint)
        if constraint.startswith("file:"):
            src = (project_dir / constraint[5:]).resolve()
            if not src.is_dir():
                raise FileNotFoundError(f"Local package path not found: {src}")
            meta = load_manifest(src)
            ver = parse_semver(meta["version"])
            if name in chosen:
                prev_v = parse_semver(chosen[name]["version"])
                if prev_v != ver:
                    raise ValueError(f"Dependency conflict for '{name}': {prev_v} vs local {ver}.")
                return
            chosen[name] = {
                "version": str(ver),
                "source": f"file:{src}",
                "integrity": hash_directory(src),
                "dependencies": meta.get("dependencies", {}),
                "entry": meta.get("entry", "main.chisa"),
            }
            for dn, dc in meta.get("dependencies", {}).items():
                _visit(dn, dc)
            return

        if not registry:
            raise ValueError(f"Cannot resolve '{name}' ({constraint}) without --registry or file: path.")
        avail = index.get("packages", {}).get(name, {})
        if not avail:
            raise ValueError(f"Package '{name}' not found in registry '{registry}'.")
        if name in chosen:
            cur_v = parse_semver(chosen[name]["version"])
            if not satisfies(cur_v, constraint):
                raise ValueError(
                    f"Dependency conflict for '{name}': selected {cur_v} does not satisfy '{constraint}' "
                    f"(constraints: {constraints[name]})."
                )
            return
        matching = sorted(
            (parse_semver(v) for v in avail if satisfies(parse_semver(v), constraint)),
            reverse=True,
        )
        if not matching:
            raise ValueError(f"No version of '{name}' satisfies '{constraint}'. Available: {sorted(avail.keys())}")
        picked = matching[0]
        rec = avail[str(picked)]
        chosen[name] = {
            "version": str(picked),
            "source": registry,
            "archive": rec["archive"],
            "integrity": rec["integrity"],
            "dependencies": rec.get("dependencies", {}),
            "entry": rec.get("entry", "main.chisa"),
        }
        for dn, dc in rec.get("dependencies", {}).items():
            _visit(dn, dc)

    for dep_name, dep_con in sorted(root_deps.items()):
        _visit(dep_name, dep_con)
    return chosen


def install_packages(project_dir: Path, registry: str | None = None, *, frozen: bool = False) -> dict[str, Any]:
    """Install dependencies into chisa_modules/, verify SHA-256 digests, and write chisa.lock."""
    manifest = load_manifest(project_dir)
    trusted = manifest.get("trusted_sources", [])
    if registry and trusted and registry not in trusted:
        raise ValueError(f"Registry {registry!r} is not in trusted_sources: {trusted}")

    lock_path = project_dir / "chisa.lock"
    if frozen and lock_path.is_file():
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        resolved = lock.get("packages", {})
    else:
        resolved = resolve_dependencies(manifest.get("dependencies", {}), project_dir, registry)

    modules_dir = project_dir / "chisa_modules"
    modules_dir.mkdir(parents=True, exist_ok=True)
    for name, info in sorted(resolved.items()):
        dest = modules_dir / name
        src = str(info["source"])
        if src.startswith("file:"):
            local_dir = Path(src[5:]).resolve()
            actual_digest = hash_directory(local_dir)
            if frozen and actual_digest != info["integrity"]:
                raise ValueError(f"Integrity mismatch for local package '{name}': expected {info['integrity']}, got {actual_digest}")
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(local_dir, dest, ignore=shutil.ignore_patterns("chisa_modules", ".git", "__pycache__"))
        else:
            raw = _fetch_archive(src, info["archive"])
            actual_digest = sha256_bytes(raw)
            if actual_digest != info["integrity"]:
                raise ValueError(f"SHA-256 integrity mismatch for '{name}@{info['version']}': expected {info['integrity']}, got {actual_digest}")
            _safe_extract_tar(raw, dest)
            installed_meta = load_manifest(dest)
            if installed_meta.get("name") != name or installed_meta.get("version") != info["version"]:
                shutil.rmtree(dest)
                raise ValueError(f"Package metadata mismatch inside archive for '{name}@{info['version']}'.")

    lock_data = {"lockfileVersion": 1, "packages": resolved}
    lock_path.write_text(json.dumps(lock_data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return lock_data


def audit_project(project_dir: Path, registry: str | None = None) -> dict[str, Any]:
    """Verify lockfile hashes, reject forbidden install scripts, and check advisory list."""
    findings: list[dict[str, str]] = []
    manifest = load_manifest(project_dir)
    for bad in _FORBIDDEN_SCRIPT_KEYS:
        if isinstance(manifest.get("scripts"), dict) and bad in manifest["scripts"]:
            findings.append({"severity": "high", "package": manifest["name"], "issue": f"Forbidden lifecycle script '{bad}'"})

    lock_path = project_dir / "chisa.lock"
    if not lock_path.is_file():
        return {"ok": len(findings) == 0, "findings": findings, "checked": 0}

    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    pkgs = lock.get("packages", {})
    advisories: list[dict[str, Any]] = []
    if registry:
        advisories = _load_registry_index(registry).get("advisories", [])

    for name, info in sorted(pkgs.items()):
        dest = project_dir / "chisa_modules" / name
        if not dest.is_dir():
            findings.append({"severity": "medium", "package": name, "issue": "Locked package missing from chisa_modules/."})
            continue
        meta_path = dest / "chisa.json"
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for err in validate_manifest(meta):
                findings.append({"severity": "high", "package": name, "issue": err})
        src = str(info.get("source", ""))
        if src.startswith("file:"):
            actual = hash_directory(dest)
            if actual != info.get("integrity"):
                findings.append({"severity": "high", "package": name, "issue": f"Modified files detected ({actual} != {info.get('integrity')})."})
        ver = parse_semver(info["version"])
        for adv in advisories:
            if adv.get("package") == name and satisfies(ver, str(adv.get("range", "*"))):
                findings.append({"severity": str(adv.get("severity", "high")), "package": name, "issue": str(adv.get("title", "Known advisory"))})
    return {"ok": len(findings) == 0, "findings": findings, "checked": len(pkgs)}


def generate_hmac_key() -> str:
    """Generate a CSPRNG hex signing key for HMAC-SHA256 package attestations."""
    return secrets.token_hex(32)


def sign_integrity(integrity: str, key: str, *, alg: str = "hmac-sha256") -> dict[str, str]:
    """Create a cryptographic signature over a SHA-256 package integrity digest.

    Uses zero-dependency HMAC-SHA256 by default, or asymmetric Ed25519 when
    'alg=ed25519' and the optional 'cryptography' package is installed.
    """
    payload = integrity.encode("utf-8")
    if alg == "hmac-sha256":
        sig = hmac.new(key.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return {"alg": "hmac-sha256", "sig": sig}
    if alg == "ed25519":
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # type: ignore[import-not-found]
        except Exception as exc:
            raise ValueError("Ed25519 signing requires 'cryptography'. Use --alg hmac-sha256 or pip install cryptography.") from exc
        priv = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(key))
        sig_bytes = priv.sign(payload)
        return {"alg": "ed25519", "sig": base64.b64encode(sig_bytes).decode("ascii")}
    raise ValueError(f"Unsupported signing algorithm {alg!r}.")


def verify_signature(integrity: str, signature: dict[str, str], key_or_pubkey: str) -> bool:
    """Verify a signature object created by sign_integrity()."""
    alg = str(signature.get("alg", ""))
    sig_val = str(signature.get("sig", ""))
    payload = integrity.encode("utf-8")
    if alg == "hmac-sha256":
        expected = hmac.new(key_or_pubkey.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig_val)
    if alg == "ed25519":
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey  # type: ignore[import-not-found]
        except Exception:
            return False
        try:
            pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_or_pubkey))
            pub.verify(base64.b64decode(sig_val.encode("ascii")), payload)
            return True
        except Exception:
            return False
    return False


def publish_remote(
    project_dir: Path,
    registry_url: str,
    auth_token: str,
    *,
    signing_key: str = "",
) -> dict[str, Any]:
    """Pack and publish a validated package to a Chisa HTTP registry server."""
    if registry_url.startswith("http://") and not (
        registry_url.startswith("http://127.0.0.1") or registry_url.startswith("http://localhost")
    ):
        raise ValueError("Refusing insecure non-localhost HTTP publish. Use HTTPS.")
    manifest = load_manifest(project_dir)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        arc_path, digest = pack_package(project_dir, Path(td))
        raw = arc_path.read_bytes()
    body: dict[str, Any] = {
        "manifest": manifest,
        "archive_b64": base64.b64encode(raw).decode("ascii"),
        "integrity": digest,
    }
    if signing_key:
        body["signature"] = sign_integrity(digest, signing_key)
    req = urllib.request.Request(
        registry_url.rstrip("/") + "/api/publish",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {auth_token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

