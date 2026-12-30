# Chisa Installation & Getting Started

## 1. Installation

Requires Python 3.10+. Zero mandatory third-party packages.

```bash
git clone https://github.com/chitogeedits-droid/chisa.git
cd chisa
pip install -e .
chisa --version
```

Optional accelerators:

```bash
pip install -e ".[ml]"   # NumPy acceleration for tensor/ML ops
pip install -e ".[gpu]"  # NumPy + optional PyTorch CUDA/CPU matmul
```

Install Node.js 18+ if you want to run JavaScript output locally or execute JS parity tests.

## 2. Getting Started

Create `hello.chisa`:

```chisa
let name: str = "builder"
fn greet(who: str) -> str => "Hello, {who}!"
say(greet(name))
```

Run, check, format, and transpile:

```bash
chisa run hello.chisa
chisa lint hello.chisa
chisa fmt -w hello.chisa
chisa build hello.chisa --target python -o hello.py
chisa build hello.chisa --target js -o hello.js
```

Start the interactive REPL:

```bash
chisa
```

REPL commands: `:help`, `:clear`, `:ast <code>`, `:check <code>`, `:py <code>`, `:js <code>`, `exit`.

Run untrusted or AI-generated scripts with the sandbox policy:

```bash
chisa run --safe hello.chisa
chisa eval --timeout 2 'say(2 + 2)'
```

Start the Language Server for editor integration:

```bash
chisa lsp
```

See [examples/](../examples/) for runnable scripts (`hello.chisa`, `pipeline.chisa`, `fizzbuzz.chisa`, `structs_and_match.chisa`, `train_ai.chisa`, `embed_python.py`).
