# Contributing

Thank you for contributing.

## Development setup

Install uv, clone the repository, and run:

    uv sync --group dev

## Quality checks

Before submitting a pull request, run:

    uv run ruff check .
    uv run ruff format --check .
    uv run pyright
    uv run pytest

## Pull requests

- Keep changes focused.
- Add tests for new behaviour.
- Update documentation when required.
- Explain the reason for your changes.
