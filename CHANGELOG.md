# Changelog

All notable changes to **tempest-cli** are listed below.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.8.0] — 2026-12-19

### Added

- **`fix` wraps long docstring lines by word.** `ruff format` never
  reflows docstring text, so a long `Args:` entry or paragraph survived
  every `fix`. Now each long line of a docstring (found through the AST —
  never another triple-quoted string) is broken at a space with Google
  indentation: an entry's continuation goes one level (4 spaces) deeper,
  a paragraph keeps its indentation, a list item continues under its
  text, and the `name (type):` head and inline code are never split. The
  edit is kept only when every non-docstring node is identical and each
  docstring keeps its words in order; a second run changes nothing. Code
  (doctest, fenced or `::` block, `Example:` section, indented block),
  markup (table, rule, heading), a word longer than the line, and — when
  the project enables D205, D400 or D415 — the summary are left alone.
- **`fix` adds the `-> None` an `__init__` is missing (ANN204) without
  `--unsafe`.** Ruff marks every ANN204 fix unsafe; for `__init__` it
  cannot be wrong, since Python rejects any other return value. Only that
  edit is applied, from ruff's own report; the other ANN204 fixes and
  every other unsafe fix stay behind `--unsafe`.

### Changed

- **A docstring line `fix` cannot wrap is reported as `[docstring]` with
  the reason** (code, markup, long word, summary), instead of `[string]`
  with the advice to split it into concatenated parts — which a
  docstring cannot be.

## [0.7.0] — 2026-10-24

### Added

- **`check --rule <CODE>` and `check --strict` / `--no-strict`, for the host's
  steps.** They mean nothing to ruff, mypy or pytest; `check` parses them
  into a `StepOptions(rules, strict)` and hands it to every extra step that
  declares the new `CheckStep.run_with_options(target, options)`. A step
  without it keeps getting `run(target)`. When no step reads options, a
  typed `--rule` / `--strict` exits `2` before anything runs, instead of
  passing the gate while ignoring the flag. `run_full_check` takes
  `step_options=`; `StepOptions` is exported from `tempest_cli`.

## [0.6.0] — 2026-10-20

### Changed

- **`test` and `check` run the suite in parallel by default.** The
  pytest-xdist run that needed `--fast` (`-n auto -p no:cacheprovider`) is
  now what a bare `tempest-cli test` does; `--serial` opts out (for
  `--lf` / `--ff`, or a debugger), and `--workers` tunes the default
  without a flag. Measured on a FastAPI service suite of 1136 tests on a
  12-CPU machine: 262 s serially, 37.6 s in parallel, same outcome.
- **Without pytest-xdist the default degrades instead of failing.** When
  the environment pytest runs in cannot import it, a bare `test` / `check`
  prints a one-line notice naming the install command and runs the suite
  serially (exit code is pytest's); an explicit `--fast` keeps the old
  behavior — the fix is printed and the exit code is 127, nothing runs.
  `run_pytest` / `run_full_check` take `require_xdist=` (default `True`,
  the old library behavior) to pick between the two.
- `--workers` with `--serial` is a usage error (exit 2), as `--workers`
  without `--fast` used to be.

## [0.5.1] — 2026-10-15

### Fixed

- **`fix` explains the E501 the formatter cannot resolve.** A line still
  too long after `ruff format` is one the formatter has nowhere to break
  — a dotted name (it never splits one, and drops parentheses that do not
  make the line fit), a string literal, a comment — but the bare
  `Line too long (94 > 79)` read as if `line-length` were being ignored.
  `fix` now reads ruff's JSON report of the leftovers and names each such
  line with the overflowing token, its kind and the action that does
  resolve it, then splits the residual violations into those with no
  autofix and those `fix --unsafe` would fix. The exit code is unchanged:
  CI still fails on them. Closes #3.
- **`fix` shortens the long comments and strings the formatter leaves
  alone.** After `ruff format`, each E501 that is a comment is wrapped at
  the limit (a trailing one moves above its line) and each that is a
  plain string literal is split at its spaces into implicitly
  concatenated parts inside parentheses; the touched files are formatted
  again. Every edit is kept only when the file's AST is identical before
  and after, so the program cannot change. Tool pragmas (`noqa`,
  `type: ignore`, `fmt:`, …), f-strings, triple-quoted strings and words
  longer than a line are left alone and explained instead. On by
  default: neither rewrite changes behavior.
- **`fix` reports on the formatted file.** The passes are now
  `ruff check --fix-only`, `ruff format`, then `ruff check`; before, the
  report and the exit code came from the lint pass that ran *before* the
  formatter, so a violation the formatter went on to resolve still showed
  up and still failed the command.

## [0.5.0] — 2026-10-13

### Added

- **`extra_steps`: a framework's own rules inside `check`.** The new
  `CheckStep(name, run)` (frozen dataclass, exported from `tempest_cli`)
  is a step `check` runs after `mypy` and before `pytest`: `run` receives
  the `check` target and returns an exit code. `run_full_check(...,
  extra_steps=)` and `register_commands(app, *, extra_steps=)` take a
  sequence of them — keyword-only, empty by default, so every existing
  call runs the same four steps as before. Each extra step is echoed as
  `$ <name>` on stderr, runs in list order, and the first non-zero code
  stops the gate and becomes its exit code, with or without `--fast`.
  They sit before `pytest` because they are static checks that should
  fail in a second, not after the suite. Requested in
  mauriciobenjamin700/tempest-fastapi-sdk#520, where the SDK adds its
  service-layer rules to `tempest check` without this package learning
  about any framework.

## [0.4.0] — 2026-09-27

### Added

- **`test --fast` and `check --fast`: the suite in parallel.** `--fast`
  runs pytest as `pytest -n <workers> -p no:cacheprovider [target]`, with
  pytest-xdist spreading the suite across the cores; `--workers` / `-w`
  takes what `pytest -n` takes (an integer, `auto` — the default — or
  `logical`) and is a usage error (exit 2) without `--fast`. The cache
  plugin is off because several workers writing `.pytest_cache` at once
  is a race that buys nothing. The target is forwarded and pytest's exit
  code comes straight back, as in the serial run. It is a flag rather
  than a `test fast` subcommand because `test` already takes a
  positional path: `test fast` keeps meaning the `fast/` folder.
  Requested in mauriciobenjamin700/tempest-fastapi-sdk#328.

  Measured on a machine with 6 physical cores / 12 threads. On this
  package's own suite (100 tests, warm environment, three runs each)
  `tempest-cli test` took 2.2 s and `tempest-cli test --fast` 1.6–1.7 s
  (12 workers: no `psutil` here, so `auto` counts logical CPUs) — worker
  start-up is most of the fast run at this size. On the
  tempest-fastapi-sdk suite (10 218 tests, one run each, same
  invocation), pytest reported 2127 s serial and 411 s with `--fast`
  (`auto` → 6 workers, since `psutil` is installed there), about 5.2x;
  both runs ended with the same 10 failures, all from `ruff` being a dead
  pyenv shim on that `PATH`.

  `auto` is pytest-xdist's rule, not ours: physical cores when `psutil`
  is importable, logical CPUs otherwise. `-w logical` asks for the
  threads explicitly.

- **A missing pytest-xdist is a sentence, not `unrecognized arguments:
  -n`.** Before spawning, `--fast` asks the interpreter pytest will run
  under — read from the pytest script's shebang, its sibling `python`,
  or the same `uv run --with pytest` overlay — whether it can import
  `xdist`. When it cannot, the message names `pytest-xdist`,
  `tempest-cli[tools]` and `tempest-fastapi-sdk[tests]`, and the exit code
  is 127, with no traceback. `check --fast` makes that check before its
  first step. A probe that cannot run at all is not taken as "missing":
  the run proceeds and pytest reports for itself.

- **`run_pytest(..., fast=, workers=)` and `run_full_check(..., fast=,
  workers=)`** for library callers — keyword-only, defaulting to the
  serial run, so every existing call is unchanged. `DEFAULT_FAST_WORKERS`,
  `XDIST_MODULE` and `MISSING_TOOL_EXIT_CODE` are exported from
  `tempest_cli.lint`.

### Changed

- **`[tools]` now carries `pytest-xdist>=3.8.0`** next to mypy and pytest,
  so the bundle is enough for `--fast`. Its `requires-dist`
  (`execnet>=2.1`, `pytest>=7.0.0`) has no upper bound.

## [0.3.0] — 2026-08-15

### Changed

- **`ruff` now ships with the package.** It moved from the `[tools]`
  extra into the runtime dependencies, so `uv add --dev tempest-cli` is
  enough for `lint`, `fix`, `format` and `fmt-check` to run — no second
  install, and no dependency on `uv` being around to fetch one. The cost
  is nil: ruff is a static binary wheel with no Python dependencies of
  its own, so no bound of its reaches a consumer's resolution.

  `mypy` and `pytest` stay out on purpose. A mypy bump changes which
  errors a codebase reports and pytest has to match the suite and its
  plugins — those are the project's call. `[tools]` now installs exactly
  those two.

- **The project's environment is searched before the CLI's own.** With
  ruff bundled, the CLI's environment always has one; looking there
  first would silently override a version the project pinned whenever
  `tempest-cli` is installed apart from it (`uv tool install`, pipx).
  The order is now `$VIRTUAL_ENV` → nearest `.venv` → the CLI's own
  environment → `PATH` → `uv run --with`.

## [0.2.0] — 2026-08-15

### Added

- **`tc`, the short alias.** The package now installs a second console
  script pointing at the same entry point, so `tc check` is `tempest-cli
  check`. While the installing environment is on `PATH`, `tc` shadows
  iproute2's `tc(8)`; call the traffic controller as `/usr/sbin/tc` when
  you need it.

### Fixed

- **The gate no longer runs a dead pyenv/asdf shim.** `tempest-cli fix`
  in a project whose environment has no ruff answered `pyenv: ruff:
  command not found` and exited 127 — the lookup took the first `PATH`
  hit, and on a version-manager machine that hit is a shim that exists
  for every tool any installed interpreter ever provided. The lookup now
  searches the environments that belong to the run first (the CLI's own
  interpreter directory, `$VIRTUAL_ENV`, the nearest `.venv`), accepts a
  shim only after `<tool> --version` proves it dispatches, and applies
  the same check to `uv` itself.

- **The `uv` fallback stopped leaking back to `PATH`.** It ran `uv run
  <tool>`, which falls back to `PATH` when the project environment has
  no such tool — landing on the very shim that had just been rejected.
  It is now `uv run --with <tool> <tool>`, so the tool is always present
  in the run's overlay; a version pinned by the project still wins,
  since uv resolves the overlay against the project's requirements.

- **The 127 message names the fix.** It now says what to install
  (`uv add --dev ruff`, or `"tempest-cli[tools]"` for the set) instead
  of only reporting that `PATH` and `uv` came up empty.

## [0.1.0] — 2026-08-15

First release. Extracted from
[`tempest-fastapi-sdk`](https://github.com/mauriciobenjamin700/tempest-fastapi-sdk),
where the same gate shipped as `tempest check` — reachable only by
installing a FastAPI SDK.

### Added

- **The quality gate**: `lint`, `fix`, `format`, `fmt-check`, `type`,
  `test` and `check`, over `ruff` / `mypy` / `pytest`. Each returns the
  underlying tool's exit code; `check` runs the four in order and stops
  at the first failure.

- **Typing strictness as configuration**, read from `[tool.tempest]
  typing_strictness` in `pyproject.toml` (`lenient` | `standard` |
  `strict`, defaulting to `standard`), with a `--strictness` / `-s`
  override per run. Levels only ever **add** flags on top of the
  project's own `[tool.ruff]` / `[tool.mypy]`. `ANN401` is never enabled
  at any level: `Any` is a legitimate annotation.

- **`pr-prompt`** — builds the prompt that makes an AI write a branch's
  pull-request description, carrying the repository's own PR template
  (or a bundled PT-BR / EN-US default), the rules that stop a model from
  returning the template unfilled, and the branch context read as
  `base...head`.

- **A library surface**: `run_full_check`, `run_ruff_check`,
  `run_ruff_fix`, `run_ruff_format`, `run_mypy`, `run_pytest`,
  `load_tempest_config`, `find_pyproject`, `generate_pr_prompt`.

- **`register_commands(app)`** mounts the whole gate onto an existing
  `typer.Typer`, so another CLI exposes these commands under its own
  name without copying a body. `tempest-fastapi-sdk` uses exactly this,
  which is what keeps `tempest check` and `tempest-cli check` identical.

### Notes

- The only runtime dependency is `typer`. `ruff`, `mypy` and `pytest`
  are invoked from the active environment (or through `uv run` when they
  are not on `PATH`), so the project pins the versions it wants. The
  `[tools]` extra installs all three for whoever prefers that.
- Measured against the SDK it came from: reaching these commands there
  loaded 38.7 MB of dependencies and about 0.5 s of import time per
  invocation — for four commands that touch none of it. A test in this
  package asserts that importing it pulls no web framework.
