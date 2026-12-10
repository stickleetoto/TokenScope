# Contributing

1. Create a virtual environment with Python 3.11+.
2. Install development dependencies with `python -m pip install -e ".[dev]"`.
3. Run tests with `pytest` before submitting changes.
4. Keep tokenizer-specific behavior explicit and document accuracy limitations.
5. Do not add network uploads of scanned file contents. TokenScope is local-first by design.
