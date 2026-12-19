# Commands

Eight commands. All take an optional path and return the underlying
tool's exit code.

| Command | Runs |
| --- | --- |
| `lint` | `ruff check` |
| `fix` | `ruff check --fix-only`, `ruff format`, shortens long comments/strings, then a final `ruff check` explaining what is left |
| `format` | `ruff format` (writes) |
| `fmt-check` | `ruff format --check` (read-only) |
| `type` | `mypy` |
| `test` | `pytest` |
| `check` | the four above, in order, stopping at the first failure (a CLI that mounts the gate can [add steps](library.md#adding-steps-to-check) between `mypy` and `pytest`, and `--rule` / `--strict` [go to those steps](library.md#options-for-the-step-rule-and-strict)) |
| `pr-prompt` | builds the PR-description prompt — [its own page](pr-prompt.md) |

!!! tip "`tc` is the short form"
    The package installs `tempest-cli` and `tc` pointing at the same
    program. The examples use the long name; `tc check`, `tc fix` and
    `tc type -s strict` work exactly the same.

## The full gate

```bash
tempest-cli check              # the whole project
tempest-cli check src/         # a single path
tempest-cli check -s strict    # with raised typing strictness for this run
```

The order is deliberate: **lint → formatting → types → tests**. What
fails fastest and is cheapest to fix comes first, and the run stops at
the first failure — there is no point running the whole suite when the
imports are unsorted.

## Fixing what can be fixed

```bash
tempest-cli fix                # safe autofixes + formatting
tempest-cli fix --unsafe       # also ruff's risky autofixes
```

`fix` makes four passes:

1. `ruff check --fix-only` — sorts and dedupes imports, drops unused
   ones, normalizes quotes.
2. `ruff format` — indentation, line length, blank lines.
3. Shortens the long lines the formatter cannot break, when that can be
   done without changing the program: comments, strings and docstrings
   (see below). The same pass adds the `-> None` an `__init__` is
   missing (ANN204).
4. `ruff check` — the report of what is left, on the final file.

The exit code is the last pass's: anything left, `fix` exits with an
error and CI fails.

!!! warning "`--unsafe` can change behavior"
    Ruff's "unsafe" autofixes are the ones that may alter semantics.
    They are off by default. Turned them on? Read the `git diff` before
    committing.

### An E501 `ruff format` cannot fix

Sometimes `fix` ends like this, even with the right `line-length` in
`pyproject.toml`:

```python
class AloController:
    def template(self, kind: str) -> str:
        match kind:
            case "waiting":
                user_template = notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING
                return user_template
        return ""
```

```text
E501 Line too long (94 > 79)
  --> controller.py:5:80
```

It is not a wrong setting — `fix` passes no `line-length` to ruff, the
project's value already applies. It is a limit of the formatter: it
**never splits a dotted name** (`a.b.C`), and the parentheses you put
around it (`x = (\n    a.b.C\n)`) go away, because they do not make the
line fit. 🤷

#### What `fix` shortens on its own

Two of these cases have a single right answer, and `fix` applies it:

- a **comment** is wrapped at the limit; a trailing one moves above the
  code it annotates;
- a **string** is split at its spaces into concatenated parts inside
  parentheses — Python joins them back into the same value.

```python
# before
    text = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa bbbbbbbbbbbbbbbb"  # the text

# after fix
    # the text
    text = (
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa "
        "bbbbbbbbbbbbbbbb"
    )
```

```text
shortened 1 long line(s) ruff format cannot break (comments wrapped, strings split into concatenated parts, docstrings wrapped by word):
  mod.py:2 [comment+string]
```

!!! check "Only what is proven equal goes in"
    Before writing, `fix` compares the file's AST before and after.
    Comments never reach the AST and the parser folds concatenated
    strings into one constant, so a correct rewrite always passes.
    Anything else — a `\N{...}` cut in half, a comment pushed into a
    `\` continuation — changes the AST, and the line stays as it was.

Left out on purpose: tool comments (`noqa`, `type: ignore`, `fmt:`,
`pragma`…), which must stay on the line they govern; f-strings and
triple-quoted strings that are not docstrings; and a word longer than a
line (a URL, say).

#### Long docstrings

`ruff format` does not reflow docstring text, and a docstring cannot
become concatenated parts (Python only takes **one** literal as the
docstring). Its text can be broken at a space, though, and `fix` does
that — by word, with Google-style indentation:

- the first line of an entry under `Args:`, `Attributes:`, `Raises:`,
  `Returns:` or `Yields:` continues **one level (4 spaces) deeper**, and
  the `name (type):` head is never split;
- a paragraph line continues at the same indentation; a list item
  continues under the item's text;
- `` `inline code` `` is never broken in the middle.

```python
# before (line-length = 79)
    def __init__(self, repository: object):
        """
        Inicializa o serviço com o repositório de favoritos de rotas de motorista.

        Args:
            repository (DriverRouteFavoriteRepository): O repositório de favoritos de rotas de motorista
        """

# after fix
    def __init__(self, repository: object) -> None:
        """
        Inicializa o serviço com o repositório de favoritos de rotas de
        motorista.

        Args:
            repository (DriverRouteFavoriteRepository): O repositório de
                favoritos de rotas de motorista
        """
```

```text
added `-> None` to 1 `__init__` method(s) (ANN204, safe for `__init__` alone):
  service.py:2
shortened 2 long line(s) ruff format cannot break (comments wrapped, strings split into concatenated parts, docstrings wrapped by word):
  service.py:4 [docstring]
  service.py:7 [docstring]
```

Only the **docstring** — the first expression of a module, class or
function, found through the AST — is wrapped. Any other triple-quoted
string (SQL, a template) is program data and stays as it is. The proof
is the same: the AST of everything that is not a docstring must come
out identical, and each docstring must keep the same words in the same
order. Running `fix` again changes nothing.

Left out, with the reason in the report:

- **code**: a doctest (`>>>`, `...`), a fenced block (```` ``` ````), a
  literal block after `::`, an `Example:`/`Examples:` section, and an
  indented block under a paragraph or under a header that is not a prose
  section (`Usage:`), which may be an example;
- **markup**: a table row (`|`), a rule line (`---`), a Markdown heading,
  a reST directive;
- **a word longer than the line** (a URL, a long name);
- **the summary** (`"""Summary...`), when the project enables D205, D400
  or D415 — those rules want the summary on one line. With none of them,
  the summary is wrapped by word too; a one-line docstring gets its
  closing quotes on the next line.

!!! note "An `__init__` without `-> None` gets fixed too"
    Ruff marks every ANN204 fix unsafe, so without `--unsafe`
    `def __init__(self, x: int):` was left behind. For `__init__` the fix
    cannot be wrong: Python raises `TypeError` when `__init__` returns
    anything but `None`. `fix` applies **only** that one — the `-> None`
    of `__init__`, the very edit ruff proposes — and leaves the other
    ANN204 fixes (`__str__`, `__len__`…) and every other unsafe fix to
    `--unsafe`. It only happens when the project enables ANN204.

#### What is left

Dotted names, long names and expressions have no mechanical rewrite —
and splitting them by hand is undone by the next `ruff format`. For
those, `fix` explains each line right below ruff's report:

```text
1 line(s) still too long after ruff format — the line-length setting was applied; the formatter has nowhere to break these:
  controller.py:5 [dotted-name] `notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING`
    ruff format never splits a dotted name, and drops parentheses that do not make the line fit. Shorten the expression: import or alias the attribute, move the choice into a table or constant, or lower the indentation.
1 residual violation(s): 1 with no autofix (edit by hand).
```

The bracketed label says what sits where the line crosses the limit:

| Label | What it is | What resolves it |
| --- | --- | --- |
| `dotted-name` | a dotted name (`module.CONSTANT`) | an alias, a table/constant, less indentation |
| `name` | one name that is too long on its own | rename it or indent less |
| `string` | a string `fix` could not split (f-string, triple quotes, long word) | split it by hand into concatenated parts |
| `docstring` | a docstring line `fix` did not wrap; the reason comes with it (code, markup, long word, summary) | shorten the code or the word, or reword the line |
| `comment` | a comment `fix` could not wrap (pragma, long word) | wrap it by hand or move it into the docstring |
| `expression` | anything else | extract a variable or indent less |

The last line separates what has **no autofix** from what `fix --unsafe`
would resolve — without it, `Found 5 errors` does not say whether
another run is worth it.

!!! tip "Move the choice into a table"
    In the example above, the indentation comes from the `match`.
    Replacing it with a module-level dictionary removes four levels and
    the line fits in exactly 79, without an alias:

    ```python
    import notifications

    TEMPLATES: dict[str, str] = {
        "waiting": notifications.NOTIFICATION_USER_BODY_ALO_STATUS_CHANGE_WAITING,
    }


    class AloController:
        def template(self, kind: str) -> str:
            return TEMPLATES.get(kind, "")
    ```

!!! note "What about `# noqa: E501`?"
    It works, but hides the problem until the next refactor drops the
    `noqa` — which is exactly how this case showed up. Prefer changing
    the shape of the code.

## One at a time

```bash
tempest-cli lint src/
tempest-cli fmt-check
tempest-cli type mypackage
tempest-cli test tests/unit
```

`test` forwards the path to pytest as a filter; with no argument it runs
the whole suite.

## The suite in parallel (the default)

A suite whose tests are already isolated (a database per test, no global
state) pays the serial time and buys nothing for it. That is why `test`
and `check` spread the suite across cores with
[pytest-xdist](https://pytest-xdist.readthedocs.io/) **without being
asked**:

```bash
tempest-cli test                     # -n auto: one worker per core
tempest-cli test -w 4                # four workers
tempest-cli test tests/unit          # the target is still forwarded
tempest-cli check                    # the full gate, with the test step in parallel
tempest-cli test --serial            # a single process (for --lf / --ff, or a debugger)
```

Underneath it becomes `pytest -n <workers> -p no:cacheprovider [target]`.
`-p no:cacheprovider` is there because several workers writing
`.pytest_cache` at once is a race that buys nothing — and that cache is
what `--lf` / `--ff` read, so those two are a `--serial` affair.

On a FastAPI service suite of 1136 tests (an in-memory SQLite database
per test), on a 12-CPU machine: **262 s** serially, **37.6 s** with
`-n auto` — same outcome, 1136 passed.

`--workers` (`-w`) takes what `pytest -n` takes: an integer, `auto` (the
default) or `logical`. With `--serial` it is a usage error (exit 2)
instead of being silently ignored.

!!! info "`auto` counts physical cores when `psutil` is installed"
    pytest-xdist decides: with `psutil` importable, `auto` is the number of
    **physical** cores; without it, the number of logical CPUs. On a
    6-core, 12-thread machine with `psutil` in the environment, `auto`
    reported `created: 6/6 workers`. Want the 12 threads? `-w logical` or
    `-w 12`.

!!! note "Why a flag, and not `tempest-cli test serial`"
    `test` already takes a positional path. `test fast` keeps meaning "run
    pytest on the `fast/` folder" — a subcommand by that name would break
    anyone who has that folder.

### Without pytest-xdist

Before running anything, the CLI asks **the very interpreter that will
run pytest** whether it can import `xdist` — not the CLI's own
interpreter, which under `uv tool install` or pipx lives in another
environment. When it is missing, it depends on who asked for parallel:

- **Nobody (the default):** the suite runs serially, with a notice on
  stderr naming what to install. `tempest-cli test` keeps working in a
  project that never installed pytest-xdist — it is just slower.

    ```console
    $ tempest-cli test
    note: pytest-xdist is not installed in the environment pytest runs in (.venv/bin/pytest), so the suite runs serially. Install it with 'uv add --dev pytest-xdist' — or a bundle that carries it, 'uv add --dev "tempest-cli[tools]"' or 'uv add --dev "tempest-fastapi-sdk[tests]"' — to run it in parallel.
    ```

- **`--fast` by name:** parallel becomes a requirement. The message names
  what to install and the exit code is **127**, with nothing run:

    ```console
    $ tempest-cli test --fast
    error: --fast needs pytest-xdist, which is not installed in the environment pytest runs in (.venv/bin/pytest). Install it with 'uv add --dev pytest-xdist' — or a bundle that carries it, 'uv add --dev "tempest-cli[tools]"' or 'uv add --dev "tempest-fastapi-sdk[tests]"' — and retry, or pass --serial to run the suite serially.
    $ echo $?
    127
    ```

Under `check` the probe happens **before** the first step: with `--fast`
there is no point waiting for lint and mypy to finish only to learn the
tests will not run.

### A test that fails only in parallel

Parallelism exposes tests that depend on order or on an idle machine: two
tests writing the same file, the same port, a module-level global, a
fixed `sleep` waiting for something that takes longer with every core
busy. Before treating the failure as a regression, run the test **alone
and serially**:

```bash
tempest-cli test --serial "tests/test_scheduler.py::test_lease_expires"
```

- **Passes alone**: the defect is the test's isolation, not the change
  under review. Fix the test (a file under `tmp_path`, a free port, wait
  on a condition instead of `sleep`).
- **Fails alone too**: it is a real regression.

## What each returns

The exit code is the tool's own, untranslated:

```bash
tempest-cli lint; echo "exited $?"
```

There is exactly one code of its own: **127**, when the tool is in none
of the places the CLI looks — the run's environment, `PATH`, `uv run
--with` — and the message then names what was missing and how to install
it. The lookup order is in
[Installation](installation.md#where-ruff-mypy-and-pytest-come-from).
The same 127 comes out of an explicit `--fast` when pytest-xdist is not in
pytest's environment; without the flag, its absence only makes the suite
serial.

## Recap

- `check` is lint + fmt-check + type + test, in order, stopping at the
  first failure.
- `fix` is the pass that repairs; `--unsafe` only when you will review.
- Long comments and strings `fix` shortens on its own, with the AST
  proven equal. An E501 left after it has no mechanical rewrite: `fix`
  names the token and the action — change the code's shape.
- `test` and `check` run the suite in parallel by default, with
  pytest-xdist (`-n auto`, `-w N` to choose); `--serial` turns it off.
  Without pytest-xdist the default falls back to serial with a notice,
  and an explicit `--fast` becomes exit 127. A test that fails only in
  parallel is checked by running it alone, with `--serial`.
- Exit codes are the tools'; 127 means a missing tool (or the
  pytest-xdist an explicit `--fast` requires).
