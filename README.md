# cerberus

A Python project.

## Requirements

- Python 3.15 or newer
- [uv](https://docs.astral.sh/uv/)

## Installation

```bash
git clone <repository-url>
cd cerberus
uv sync
```

## Usage

```bash
uv run cerberus
```

## Development

Install development dependencies:

```bash
uv sync --group dev
```

Run tests:

```bash
uv run pytest
```

Run linting:

```bash
uv run ruff check .
uv run ruff format --check .
```

Run type checking:

```bash
uv run pyright
```

Format code:

```bash
uv run ruff check --fix .
uv run ruff format .
```

## License

This project is licensed under the MIT License.
