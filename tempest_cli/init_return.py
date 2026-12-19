"""Add the ``-> None`` an ``__init__`` is missing, the one unsafe fix that is safe.

ruff marks every ANN204 fix unsafe, so ``fix`` without ``--unsafe``
leaves ``def __init__(self, x: int):`` behind. For ``__init__`` the fix
cannot be wrong: Python raises ``TypeError`` when ``__init__`` returns
anything but ``None``, so ``-> None`` only writes down what the language
already enforces. The other ANN204 fixes (``__str__``, ``__len__``...)
and every other unsafe fix stay behind ``--unsafe``.

The edit applied is ruff's own, read from its JSON report, and is kept
only when the file still parses to the same program once the new
``-> None`` annotations are set aside.

Internal to the ``fix`` command; not part of the public surface.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tempest_cli.residuals import display_path, parse_report

MISSING_SPECIAL_RETURN = "ANN204"
"""Ruff code of a special method without a return annotation."""

INIT = "__init__"
"""The one special method whose ANN204 fix is applied without ``--unsafe``."""

RETURN_NONE = " -> None"
"""The text ruff inserts to annotate ``__init__``."""


@dataclass(frozen=True)
class InitAnnotation:
    """An ``__init__`` that received ``-> None``.

    Attributes:
        path (str): File holding the method, as ruff reported it.
        row (int): 1-based line of the ``def``.
    """

    path: str
    row: int


def _without_init_returns(source: str) -> str | None:
    """Dump the AST of ``source`` with ``__init__`` ``-> None`` removed.

    Args:
        source (str): A whole file.

    Returns:
        str | None: The dump, or ``None`` when ``source`` does not parse.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == INIT
            and isinstance(node.returns, ast.Constant)
            and node.returns.value is None
        ):
            node.returns = None
    return ast.dump(tree)


def _offset(lines: Sequence[str], row: int, column: int) -> int:
    """Turn a 1-based ``(row, column)`` into an offset into the file.

    Args:
        lines (Sequence[str]): The file's lines, endings kept.
        row (int): 1-based line number.
        column (int): 1-based character column.

    Returns:
        int: The offset of that character in the joined file.
    """
    return sum(len(line) for line in lines[: row - 1]) + column - 1


def _init_edit(diagnostic: Mapping[str, Any], lines: Sequence[str]) -> int | None:
    """Find where ruff would insert ``-> None`` for an ``__init__``.

    Args:
        diagnostic (Mapping[str, Any]): One ANN204 entry of ruff's report.
        lines (Sequence[str]): The reported file's lines, endings kept.

    Returns:
        int | None: The insertion offset, or ``None`` when the method is
        not ``__init__`` or the fix is not the single ``-> None``
        insertion.
    """
    location = diagnostic.get("location") or {}
    row = int(location.get("row", 0))
    column = int(location.get("column", 0))
    if not 1 <= row <= len(lines) or not lines[row - 1][column - 1 :].startswith(INIT):
        return None
    fix = diagnostic.get("fix")
    edits = fix.get("edits") if isinstance(fix, Mapping) else None
    if not isinstance(edits, list) or len(edits) != 1:
        return None
    edit = edits[0]
    if not isinstance(edit, Mapping) or edit.get("content") != RETURN_NONE:
        return None
    start = edit.get("location") or {}
    end = edit.get("end_location") or {}
    if start != end:
        return None
    return _offset(lines, int(start.get("row", 0)), int(start.get("column", 0)))


def annotate_init_returns(report: str) -> list[InitAnnotation]:
    """Add ``-> None`` to every ``__init__`` a ruff JSON report flags.

    Files are read and written as UTF-8 with their line endings kept; a
    file that cannot be read, or whose edit would change anything but
    the new annotations, is left untouched.

    Args:
        report (str): ``ruff check --output-format json`` of the target.

    Returns:
        list[InitAnnotation]: The methods annotated, by file and row.
    """
    by_file: defaultdict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for diagnostic in parse_report(report) or []:
        if diagnostic.get("code") == MISSING_SPECIAL_RETURN:
            by_file[str(diagnostic.get("filename", ""))].append(diagnostic)
    done: list[InitAnnotation] = []
    for path, diagnostics in sorted(by_file.items()):
        file = Path(path)
        try:
            with file.open(encoding="utf-8", newline="") as handle:
                source = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        lines = source.splitlines(keepends=True)
        edits: list[tuple[int, int]] = []
        for diagnostic in diagnostics:
            offset = _init_edit(diagnostic, lines)
            if offset is not None:
                row = int((diagnostic.get("location") or {}).get("row", 0))
                edits.append((offset, row))
        new = source
        for offset, _ in sorted(set(edits), reverse=True):
            new = new[:offset] + RETURN_NONE + new[offset:]
        before = _without_init_returns(source)
        if not edits or before is None or _without_init_returns(new) != before:
            continue
        with file.open("w", encoding="utf-8", newline="") as handle:
            handle.write(new)
        done.extend(InitAnnotation(path=path, row=row) for _, row in sorted(edits))
    return done


def render_init_annotations(annotations: Sequence[InitAnnotation]) -> str:
    """Render the note ``fix`` prints about the ``__init__`` it annotated.

    Args:
        annotations (Sequence[InitAnnotation]): The methods annotated.

    Returns:
        str: The text, ending in a newline, or an empty string when
        nothing was annotated.
    """
    if not annotations:
        return ""
    lines = [
        f"added `-> None` to {len(annotations)} `__init__` method(s) "
        f"({MISSING_SPECIAL_RETURN}, safe for `__init__` alone):"
    ]
    lines.extend(f"  {display_path(item.path)}:{item.row}" for item in annotations)
    return "\n".join(lines) + "\n"


__all__: list[str] = [
    "InitAnnotation",
    "annotate_init_returns",
    "render_init_annotations",
]
