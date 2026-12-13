# Contributing to Envirolab

Start with the [project overview](README.md) and [repository guidelines](AGENTS.md). Keep changes small enough to test independently.

## Set up and test

Use Python 3.12 on Linux. Run the following from the repository root. The automated tests use temporary data and simulated hardware.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
ruff check portal tests
ruff format --check portal tests
python -m unittest discover -s tests -v
PYTHONPATH=. python tests/day_history.py
g++ -std=c++17 tests/gesture.cpp -o .venv/test-gesture && .venv/test-gesture
```

For dashboard or sequencing changes, also run the [virtual bench test](docs/installation.md#virtual-bench-tests). For ESPHome changes, validate and compile the affected configurations. Keep physical tests limited to unloaded outputs. Do not connect gas valves.

## Submit a change

Use a short imperative commit subject, such as `Check for duplicate IO assignments`. In your pull request, explain the problem, affected boards or screens and any changes to saved data. Link related issues. Report simulation results separately from physical checks. For interface changes, include a screenshot using fictional names and test data.

Review `git diff --cached` before committing. Keep passwords, API keys, USB serial numbers, firmware images, student identities, recordings and workspace backups off GitHub. Use the [security reporting instructions](SECURITY.md) for sensitive findings.
