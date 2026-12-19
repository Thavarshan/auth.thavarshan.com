# Code Style and Standards

This project enforces strict formatting, linting, type-checking, docstring,
and plain-language standards.

Run `make check` to run all verification checks locally before creating a pull
request.

---

## 1. Line Length (80 Columns)

- Maximum line length is **80 characters** across all Python files, markdown
  docs, and configuration files.
- Enforced by:
  - Ruff `line-length = 80` and lint rule `E501`.
  - `.editorconfig` with `max_line_length = 80`.
  - Ruff formatting with `quote-style = "double"` and 4-space indentation.

---

## 2. Strict Multiline Docblocks and Comments

- **Every** module, class, function, method, nested function, and private method
  must have a docstring.
- Enforced by `interrogate` with `fail-under = 100%` and:
  - `ignore-nested-functions = false`
  - `ignore-nested-classes = false`
  - `ignore-private = false`
  - `ignore-semiprivate = false`
  - `ignore-init-method = false`
  - `ignore-init-module = false`
- Docstrings adhere to Google docstring conventions and Ruff `D` rules.

---

## 3. Generous Spacing and Visual Rhythm

- Separate logical sections and steps with clean vertical blank lines.
- Keep related assignments or calculations visually unified, while separating
  validation, preparation, execution, and return blocks.
- Maintain clear vertical rhythm so functions can be scanned and understood at a
  glance.

---

## 4. Simple, Elegant Code Structure

- Structure Python code so that control flow reads top-to-bottom like natural
  English sentences.
- Avoid deep nesting; prefer early returns, guard clauses, and focused helper
  functions.
- Use expressive domain identifiers rather than abbreviated or generic names.

---

## 5. ASD-STE100 Plain Language Standards

All docstrings, inline comments, and technical documentation adhere to the
principles of **ASD-STE100 (Simplified Technical English)** for clarity and
accessibility:

- **Short, direct sentences**: Limit sentences to 20 words for instructions and
  25 words for descriptions.
- **Active voice and present tense**: Write "The service hashes the password"
  rather than "Passwords are hashed by the service".
- **One thought per sentence**: Break compound and run-on sentences into
  distinct statements.
- **Specific terminology**: Avoid vague qualifiers and weak words (such as
  "obviously", "basically", "roughly", "very").
- **Clear instructions**: Use imperative verbs for steps ("Validate the email",
  "Return the token").

---

## 6. Syntax Correctness Checks

- Bytecode compilation check runs across the codebase to ensure syntax validity
  before tests run:
  ```bash
  python -m compileall -q src tests
  ```
- Catches syntax errors, invalid escape sequences, and compilation issues.

---

## 7. Strict Type Checking

- Pyright runs in **strict mode** (`typeCheckingMode = "strict"`) across both
  `src` and `tests`.
- No loose type suppressions (`reportUnknownArgumentType`,
  `reportUnknownMemberType`, etc.) are permitted in tests.
- Every function parameter, return type, and class attribute carries explicit
  type annotations.
