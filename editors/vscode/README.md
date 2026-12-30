# Chisa Language Support for VS Code

Provides syntax highlighting, `#` comment toggling, `... end` bracket folding, snippets, and full LSP support (diagnostics, hover, completion, go-to-definition, document outline, rename, formatting) via `chisa lsp`.

## Requirements

- Python 3.10+ with Chisa installed (`pip install -e .`).
- Set `CHISA_PYTHON` if your Python binary is not on `PATH` as `python`.

## Build `.vsix`

```bash
python scripts/build_vsix.py
code --install-extension dist/chitogeedits-droid.chisa-lang-0.7.0-alpha.1.vsix
```
