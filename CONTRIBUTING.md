# Contributing

## Set up

Python 3.11 or newer and git.

```bash
git clone https://github.com/Kings-Products/agents-atlas
cd agents-atlas
python3 -m venv .venv && . .venv/bin/activate
pip install -e . ruff==0.17.7
```

## Test and lint

```bash
python -m unittest discover -s tests
ruff check . && ruff format --check .
```

## Try it

```bash
agents-atlas inspect <repository> -o model.json
```

## Pull requests

- The title starts with `[MAJOR]`, `[MINOR]`, `[PATCH]` or `[NONE]`
- CI starts when the pull request is ready for review; `Result` is the check that must pass
- The layout of the code and its rules are in [AGENTS.md](./AGENTS.md)
