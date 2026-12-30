# Self-Hosted Chisa Registry & Package Signing

Chisa ships a zero-dependency HTTP package registry server (`chisa/registry_server.py`) and cryptographic package signing (`chisa pkg keygen|sign|verify-sig`).

## Start a Local Registry Server

```bash
export CHISA_REGISTRY_TOKEN="replace-with-strong-random-secret"
chisa pkg serve --registry ./registry --host 127.0.0.1 --port 8765
```

Or run with Docker:

```bash
docker build -t chisa-registry .
docker run -p 8765:8765 -e CHISA_REGISTRY_TOKEN="secret" -v chisa_reg:/data/registry chisa-registry
```

Place behind TLS (Caddy, Nginx, Cloudflare Tunnel) for internet-facing deployments. Plain `http://` publishing/installing is rejected for non-localhost hosts.

## HTTP Endpoints

- `GET /healthz`: liveness check (`{"status":"ok","packages":N}`)
- `GET /index.json`: package index and security advisories
- `GET /packages/<name>-<version>.chpkg.tar.gz`: immutable tarball download
- `POST /api/publish`: Bearer-authenticated publish (validates manifest, refuses lifecycle scripts, checks SHA-256, rejects overwriting existing versions with HTTP `409`)
- `POST /api/advisory`: Bearer-authenticated advisory publishing

## Cryptographic Signing

Zero-dependency HMAC-SHA256 signing:

```bash
chisa pkg keygen --alg hmac-sha256
chisa pkg sign sha256-<digest> --key <hex-key> --alg hmac-sha256
chisa pkg verify-sig sha256-<digest> --sig <sig> --key <hex-key> --alg hmac-sha256
```

Asymmetric Ed25519 signing (requires `cryptography`):

```bash
chisa pkg keygen --alg ed25519
chisa pkg sign sha256-<digest> --key <private-hex> --alg ed25519
chisa pkg verify-sig sha256-<digest> --sig <base64-sig> --key <public-hex> --alg ed25519
```

Publish remotely with signing:

```bash
chisa pkg publish --registry http://127.0.0.1:8765 --auth-token "$CHISA_REGISTRY_TOKEN" --signing-key "$KEY"
```
