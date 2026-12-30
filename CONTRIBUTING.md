# Contributing to Chisa

Thank you for contributing to Chisa!

## Setup

```bash
git clone https://github.com/chitogeedits-droid/chisa.git
cd chisa
pip install -e .
python -m unittest discover -s tests -v
```

Optional extras:

- `pip install -e ".[ml]"` enables NumPy acceleration.
- `pip install -e ".[gpu]"` enables optional PyTorch CUDA/CPU `matmul`.
- Installing Node.js enables standalone JavaScript parity tests automatically.

## Engineering Rules

1. Preserve existing Chisa syntax and backward compatibility unless a breaking change is explicitly proposed.
2. Add regression tests for every bug fix, compiler change, type rule, stdlib function, or security fix.
3. Never introduce placeholder implementations, mocked behavior, or unmeasured performance claims.
4. Keep core runtime dependencies at zero (optional ML backends must degrade cleanly to pure Python).
5. Run before opening a PR:
   - `python -m unittest discover -s tests -v`
   - `python -m chisa lint examples/pipeline.chisa`
   - `python -m chisa fmt examples/pipeline.chisa` (verify idempotent output)

## Pull Request Checklist

- Tests pass on Python 3.10+ (and Node.js if installed).
- Documentation (`docs/`, `README.md`, `skills/chisa-lang/`) matches behavior.
- Security boundaries are respected for any new host I/O, network, process, or package operation.
