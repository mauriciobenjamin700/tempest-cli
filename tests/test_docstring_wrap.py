"""Tests for the docstring lines ``fix`` wraps by word.

The fixtures are the lines a generated service left behind at
``line-length = 79``: Google entries under ``Args:`` and ``Returns:``
and a paragraph, in Portuguese with accents. These tests pin that each
is wrapped with the Google continuation indentation, that the words and
every non-docstring node survive, that a second run changes nothing, and
that code, markup, a word longer than the line and a string that is not
a docstring are left exactly as they were — with the reason reported.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from tempest_cli import docstrings, residuals, rewrite

ENTRY_86 = (
    "            data (DriverRouteFavoriteCreateSchema): "
    "Os dados do favorito a ser criado."
)
"""The 86-column ``Args:`` entry of the repository's ``create``."""

ENTRY_104 = (
    "            repository (DriverRouteFavoriteRepository): "
    "O repositório de favoritos de rotas de motorista"
)
"""The 104-column ``Args:`` entry of the service's ``__init__``."""

PARAGRAPH = (
    "        Inicializa o serviço com o repositório de favoritos de rotas de motorista."
)
"""The 82-column paragraph line under a bare opening ``\"\"\"``."""

RETURNS = (
    "            list[DriverRouteFavoriteResponseSchema]: "
    "Lista de favoritos do usuário."
)
"""The 83-column ``Returns:`` entry of the service's ``list``."""

SERVICE = f'''"""Serviço de favoritos de rotas."""

QUERY = """SELECT um, dois, tres, quatro, cinco, seis, sete, oito, nove, dez, onze"""


class DriverRouteFavoriteService:
    """Serviço de favoritos de rotas de motorista."""

    def __init__(self, repository: object) -> None:
        """
{PARAGRAPH}

        Args:
{ENTRY_104}
        """
        self.repository = repository

    async def create(self, data: object) -> object:
        """Cria um favorito.

        Args:
{ENTRY_86}

        Returns:
{RETURNS}
        """
        return data
'''
"""A module holding every case of the reported run, plus a SQL string."""


def _long_rows(source: str, limit: int) -> list[tuple[int, int]]:
    """List ``(row, limit)`` for every line longer than ``limit``.

    Args:
        source (str): The file.
        limit (int): Maximum line length.

    Returns:
        list[tuple[int, int]]: The targets ``rewrite_source`` takes.
    """
    return [
        (row, limit)
        for row, line in enumerate(source.splitlines(), start=1)
        if len(line) > limit
    ]


def _docstrings(source: str) -> list[str]:
    """Collect the words of every docstring of ``source``.

    Args:
        source (str): The file.

    Returns:
        list[str]: Each docstring with its whitespace collapsed.
    """
    tree = ast.parse(source)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            text = ast.get_docstring(node, clean=False)
            if text is not None:
                found.append(" ".join(text.split()))
    return found


def _without_docstrings(source: str) -> str:
    """Dump the AST of ``source`` with every docstring statement dropped.

    Args:
        source (str): The file.

    Returns:
        str: The dump.
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if (
            isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            )
            and ast.get_docstring(node, clean=False) is not None
        ):
            node.body = node.body[1:]
    return ast.dump(tree)


def _wrap(source: str, limit: int = 79) -> str:
    """Wrap every long line of ``source`` and return the result.

    Args:
        source (str): The file.
        limit (int): Maximum line length.

    Returns:
        str: The rewritten file.
    """
    new, _ = rewrite.rewrite_source(source, _long_rows(source, limit))
    return new


def _block(source: str, first: str) -> list[str]:
    """Return the lines from the one starting with ``first`` to a blank one.

    Args:
        source (str): The file.
        first (str): The stripped start of the first line.

    Returns:
        list[str]: The block, without line endings.
    """
    lines = source.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().startswith(first))
    block: list[str] = []
    for line in lines[start:]:
        if not line.strip() or line.strip() == '"""':
            break
        block.append(line)
    return block


def test_reported_lines_wrap_by_word_with_google_indentation() -> None:
    new = _wrap(SERVICE)
    assert _block(new, "data (") == [
        "            data (DriverRouteFavoriteCreateSchema): "
        "Os dados do favorito a ser",
        "                criado.",
    ]
    assert _block(new, "repository (") == [
        "            repository (DriverRouteFavoriteRepository): O repositório de",
        "                favoritos de rotas de motorista",
    ]
    assert _block(new, "Inicializa") == [
        "        Inicializa o serviço com o repositório de favoritos de rotas de",
        "        motorista.",
    ]
    assert _block(new, "list[") == [
        "            list[DriverRouteFavoriteResponseSchema]: Lista de favoritos do",
        "                usuário.",
    ]


@pytest.mark.parametrize("limit", [79, 88])
def test_only_docstring_whitespace_changes(limit: int) -> None:
    new = _wrap(SERVICE, limit)
    assert _without_docstrings(new) == _without_docstrings(SERVICE)
    assert _docstrings(new) == _docstrings(SERVICE)
    long_docstring_lines = [
        line for line in new.splitlines() if len(line) > limit and "QUERY" not in line
    ]
    assert long_docstring_lines == []


@pytest.mark.parametrize("limit", [79, 88])
def test_second_run_changes_nothing(limit: int) -> None:
    once = _wrap(SERVICE, limit)
    assert _wrap(once, limit) == once
    assert rewrite.rewrite_source(once, _long_rows(once, limit))[1] == []


def test_wide_limit_leaves_short_enough_lines_alone() -> None:
    new = _wrap(SERVICE, 88)
    assert ENTRY_86 in new
    assert RETURNS in new
    assert ENTRY_104 not in new


def test_triple_quoted_string_that_is_not_a_docstring_stays() -> None:
    new = _wrap(SERVICE)
    query = next(line for line in SERVICE.splitlines() if line.startswith("QUERY"))
    assert query in new.splitlines()
    assert docstrings.wrap_docstring_line(SERVICE, 3, 79) is None


def _function(*body: str) -> str:
    """Build a function whose docstring holds ``body``.

    Args:
        *body (str): The docstring lines, indentation included.

    Returns:
        str: The module.
    """
    lines = "\n".join(body)
    return f'def f() -> None:\n    """Resumo.\n\n{lines}\n    """\n'


LONG_WORDS = "palavra " * 12
"""Prose too long for one line at 79 columns."""


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            ["    >>> f(" + "argumento, " * 7 + ")"],
            docstrings.REASON_CODE_BLOCK,
        ),
        (
            ["    >>> f(", "    ... " + LONG_WORDS],
            docstrings.REASON_CODE_BLOCK,
        ),
        (
            ["    ```python", "    " + LONG_WORDS, "    ```"],
            docstrings.REASON_CODE_BLOCK,
        ),
        (
            ["    Uso::", "", "        " + LONG_WORDS],
            docstrings.REASON_CODE_BLOCK,
        ),
        (
            ["    Example:", "        " + LONG_WORDS],
            docstrings.REASON_EXAMPLE,
        ),
        (
            ["    Uso:", "        " + LONG_WORDS],
            docstrings.REASON_INDENTED,
        ),
        (
            ["    Parágrafo.", "        " + LONG_WORDS],
            docstrings.REASON_INDENTED,
        ),
        (
            ["    | coluna | " + "valor " * 12 + "|"],
            docstrings.REASON_MARKUP,
        ),
        (
            ["    Veja https://example.com/" + "a" * 80],
            docstrings.REASON_LONG_WORD,
        ),
    ],
    ids=[
        "doctest",
        "doctest-continuation",
        "fence",
        "literal-block",
        "example-section",
        "unknown-section",
        "indented-block",
        "table",
        "long-word",
    ],
)
def test_lines_that_must_not_wrap_stay_with_a_reason(
    body: list[str],
    reason: str,
) -> None:
    source = _function(*body)
    row = next(
        row for row, line in enumerate(source.splitlines(), start=1) if len(line) > 79
    )
    result = docstrings.wrap_docstring_line(source, row, 79)
    assert result == docstrings.DocstringWrap(source=None, reason=reason)
    assert _wrap(source) == source


def test_prose_after_a_code_block_wraps_again() -> None:
    source = _function("    ```", "    x = 1", "    ```", "", "    " + LONG_WORDS)
    new = _wrap(source)
    assert new != source
    assert "    x = 1" in new


def test_bullet_continues_under_its_text() -> None:
    new = _wrap(_function("    - " + LONG_WORDS))
    bullet = _block(new, "- palavra")
    assert len(bullet) == 2
    assert bullet[1].startswith("      palavra")


def test_bullet_inside_an_entry_section_is_not_an_entry() -> None:
    new = _wrap(_function("    Args:", "        - " + LONG_WORDS))
    assert _block(new, "- palavra")[1].startswith("          palavra")


def test_entry_type_with_spaces_stays_on_one_line() -> None:
    entry = "        mapa (dict[str, list[int]]): " + LONG_WORDS
    new = _wrap(_function("    Args:", entry))
    assert _block(new, "mapa (")[0].startswith(
        "        mapa (dict[str, list[int]]): palavra"
    )


def test_inline_code_is_not_broken() -> None:
    line = "    Use " + "palavra " * 6 + "`algum código com espaços` no fim."
    new = _wrap(_function(line))
    assert any("`algum código com espaços`" in part for part in new.splitlines())


def test_entry_continuation_line_keeps_its_indentation() -> None:
    new = _wrap(
        _function("    Args:", "        x (int): Curto.", "            " + LONG_WORDS)
    )
    block = _block(new, "x (int)")
    assert all(line.startswith("            ") for line in block[1:])


def test_admonition_body_is_prose() -> None:
    new = _wrap(_function("    !!! note", "        " + LONG_WORDS))
    assert _block(new, "!!! note")[2].startswith("        palavra")


SUMMARY = (
    'def f() -> None:\n    """' + "Resumo longo " * 6 + 'fim.\n\n    Corpo.\n    """\n'
)
"""A function whose summary line is longer than 79 columns."""


def test_summary_wraps_when_the_rules_allow_it() -> None:
    new, done = rewrite.rewrite_source(SUMMARY, [(2, 79)], wrap_summary=True)
    assert done == [(2, ("docstring",))]
    first, second = new.splitlines()[1:3]
    assert first.startswith('    """Resumo longo')
    assert len(first) <= 79
    assert second == "    longo fim."


def test_summary_stays_when_the_rules_want_one_line() -> None:
    result = docstrings.wrap_docstring_line(SUMMARY, 2, 79, wrap_summary=False)
    assert result == docstrings.DocstringWrap(
        source=None, reason=docstrings.REASON_SUMMARY
    )


def test_one_line_docstring_moves_its_closing_quotes_down() -> None:
    source = 'def f() -> None:\n    """' + "Resumo longo " * 6 + 'fim."""\n'
    new = _wrap(source)
    assert new.splitlines()[-1] == '    """'
    assert _docstrings(new) == _docstrings(source)


@pytest.mark.filterwarnings("ignore::SyntaxWarning")
def test_escape_at_a_break_is_refused() -> None:
    source = _function("    " + "a" * 74 + "\\ fim")
    result = docstrings.wrap_docstring_line(source, 4, 79)
    assert result == docstrings.DocstringWrap(
        source=None, reason=docstrings.REASON_CHANGED
    )


def test_residual_names_the_reason_and_not_concatenation(tmp_path: Path) -> None:
    source = _function("    >>> f(" + "argumento, " * 7 + ")")
    module = tmp_path / "mod.py"
    module.write_text(source)
    report = json.dumps(
        [
            {
                "code": "E501",
                "filename": str(module),
                "location": {"row": 4, "column": 80},
            }
        ]
    )
    found = residuals.collect_residuals(report)
    assert found is not None
    (line,) = found.long_lines
    assert line.kind == "docstring"
    assert line.reason == docstrings.REASON_CODE_BLOCK
    assert line.token.startswith(">>> f(")
    text = residuals.render_residuals(found)
    assert "[docstring]" in text
    assert "ruff format does not wrap docstrings" in text
    assert docstrings.REASON_CODE_BLOCK in text
    assert "concatenated" not in text


def test_summary_residual_names_the_pydocstyle_rules(tmp_path: Path) -> None:
    module = tmp_path / "mod.py"
    module.write_text(SUMMARY)
    report = json.dumps(
        [
            {
                "code": "E501",
                "filename": str(module),
                "location": {"row": 2, "column": 80},
            }
        ]
    )
    found = residuals.collect_residuals(report, wrap_summary=False)
    assert found is not None
    assert "D205, D400 or D415" in residuals.render_residuals(found)
