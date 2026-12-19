"""Wrap the long lines of a docstring at its spaces, when it is safe to.

``ruff format`` never reflows docstring text, so a long ``Args:`` entry
or paragraph line survives every ``fix``. Unlike a plain string literal,
a docstring cannot be split into concatenated parts — the parser only
takes a single literal as the docstring — but its text can be broken at
a space: Google-style tools, ``help()`` and ``inspect.cleandoc`` read
the words, not the line breaks.

Only **docstrings** are touched — the first statement of a module,
class or function, found through the AST — and never another
triple-quoted string, whose value is program data (a SQL query, a
template). A line is wrapped by word with the indentation the Google
style expects: a paragraph line keeps its indentation, the first line of
an entry under ``Args:``/``Attributes:``/``Raises:``/``Returns:``/
``Yields:`` continues one level (four spaces) deeper, and a bullet item
continues under its text.

Lines whose break would change what they mean are left alone and the
reason is reported: code (a doctest, a fenced block, a literal block
after ``::``, an ``Example:`` section, an indented block under a
paragraph), a table row, rule line or heading, a word longer than the
line, and — when the project's pydocstyle rules want it on one line —
the summary.

Every wrap is proven before it is kept: the file must parse, every node
that is not a docstring must be identical, and each docstring must keep
the same words in the same order.

Internal to the ``fix`` command; not part of the public surface.
"""

from __future__ import annotations

import ast
import io
import re
import textwrap
import tokenize
from collections.abc import Sequence
from dataclasses import dataclass

ENTRY_SECTIONS: frozenset[str] = frozenset(
    {
        "Args",
        "Arguments",
        "Attributes",
        "Exceptions",
        "Keyword Args",
        "Keyword Arguments",
        "Other Parameters",
        "Parameters",
        "Raises",
        "Return",
        "Returns",
        "Warns",
        "Yield",
        "Yields",
    }
)
"""Google sections whose items continue one level deeper than their first line."""

CODE_SECTIONS: frozenset[str] = frozenset({"Example", "Examples"})
"""Google sections whose content is code, never wrapped."""

PROSE_SECTIONS: frozenset[str] = frozenset(
    {
        "Attention",
        "Caution",
        "Danger",
        "Hint",
        "Important",
        "Methods",
        "Note",
        "Notes",
        "References",
        "See Also",
        "Tip",
        "Todo",
        "Warning",
        "Warnings",
    }
)
"""Google sections whose indented content is prose, wrapped like a paragraph.

A header outside these sets (``Usage:``, ``Exemplo:``) may introduce
code, so the block under it is left alone.
"""

CONTINUATION_INDENT = 4
"""Extra indentation of an entry's continuation lines, as Google style writes it."""

SECTION_HEADER = re.compile(r"^(?P<name>[A-Z][A-Za-z]*(?: [A-Z]?[a-z]+)*):\s*$")
"""A Google section header such as ``Args:`` or ``Keyword Args:``."""

FENCE = re.compile(r"^(```|~~~)")
"""The opening or closing line of a Markdown fenced code block."""

DOCTEST = re.compile(r"^(>>>|\.\.\.)(\s|$)")
"""A doctest prompt or continuation line."""

MARKUP = re.compile(r"^(\||\+[-=+]|[-=~^*#+_]{3,}\s*$|#{1,6}\s|\.\. |<)")
"""A table row, rule line, Markdown heading, reST directive or HTML tag."""

ADMONITION = re.compile(r"^(!!!|\?\?\?\+?)\s")
"""A MkDocs admonition header, whose indented body is prose."""

BULLET = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
"""The marker of a list item, with the spaces after it."""

ENTRY_HEAD = re.compile(r"^(?P<head>[^:]*?\S):(?=\s|$)")
"""The ``name (type):`` head of a Google entry, kept on one line."""

INLINE_CODE = re.compile(r"`[^`\n]*`")
"""An inline code span, kept on one line."""

PROTECTED_SPACE = "\x00"
"""Stand-in for a space that must not become a line break while wrapping."""

PYDOCSTYLE_ONE_LINE_SUMMARY: frozenset[str] = frozenset({"D205", "D400", "D415"})
"""pydocstyle codes a summary broken over two lines would violate."""

REASON_CODE_BLOCK = (
    "it is code (a doctest, a fenced block, or a literal block after `::`)"
)
REASON_EXAMPLE = "it sits in an `Example:` section, whose lines are code"
REASON_INDENTED = "it is an indented block under a paragraph, possibly an example"
REASON_MARKUP = "it is a table row, a rule line or a heading, which a break would ruin"
REASON_LONG_WORD = "a single word (a URL, a long name) is longer than the line"
REASON_SUMMARY = (
    "it is the summary, and the project's docstring rules (D205, D400 or "
    "D415) want the summary on one line"
)
REASON_CHANGED = "a break would change the text (an escape sequence at a space)"


@dataclass(frozen=True)
class Docstring:
    """Where a docstring literal sits in its file.

    Attributes:
        start (int): 1-based row of the opening quotes.
        end (int): 1-based row of the closing quotes.
    """

    start: int
    end: int


@dataclass(frozen=True)
class DocstringWrap:
    """The outcome of wrapping one long line of a docstring.

    Attributes:
        source (str | None): The whole file with the line wrapped, or
            ``None`` when the line was left alone.
        reason (str): Why the line was left alone; empty when wrapped.
    """

    source: str | None
    reason: str


def _docstring_nodes(tree: ast.Module) -> list[ast.Constant]:
    """Collect the docstring literal of every module, class and function.

    Args:
        tree (ast.Module): A parsed file.

    Returns:
        list[ast.Constant]: The docstring constants, in walk order.
    """
    found: list[ast.Constant] = []
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        first = node.body[0] if node.body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            found.append(first.value)
    return found


def normalized_dump(source: str) -> str | None:
    """Dump the AST of ``source`` with each docstring reduced to its words.

    Two files with the same dump differ at most in how their docstrings
    break and indent their words.

    Args:
        source (str): A whole file.

    Returns:
        str | None: The dump, or ``None`` when ``source`` does not parse.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    for constant in _docstring_nodes(tree):
        constant.value = " ".join(str(constant.value).split())
    return ast.dump(tree)


def find_docstring(source: str, row: int) -> Docstring | None:
    """Find the docstring whose literal spans ``row``.

    A docstring made of implicitly concatenated literals is not one the
    wrap handles, so it is not reported.

    Args:
        source (str): A whole file.
        row (int): 1-based line number.

    Returns:
        Docstring | None: The docstring, or ``None`` when ``row`` is not
        inside one or the file does not parse.
    """
    try:
        tree = ast.parse(source)
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (SyntaxError, ValueError, tokenize.TokenError):
        return None
    for constant in _docstring_nodes(tree):
        end = constant.end_lineno or constant.lineno
        if not constant.lineno <= row <= end:
            continue
        single = any(
            token.type == tokenize.STRING
            and token.start == (constant.lineno, constant.col_offset)
            and token.end == (end, constant.end_col_offset)
            for token in tokens
        )
        return Docstring(start=constant.lineno, end=end) if single else None
    return None


def _indent_width(line: str) -> int:
    """Count the leading spaces of ``line``.

    Args:
        line (str): A physical line.

    Returns:
        int: The width of its indentation.
    """
    return len(line) - len(line.lstrip())


def _text(lines: Sequence[str], doc: Docstring, row: int) -> str:
    """Return a docstring line without indentation or opening quotes.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int): 1-based line number.

    Returns:
        str: The stripped text.
    """
    text = lines[row - 1].strip()
    if row == doc.start:
        quote = text.find('"""') if '"""' in text else text.find("'''")
        text = text[quote + 3 :].lstrip()
    return text


def _parent(lines: Sequence[str], doc: Docstring, row: int) -> int | None:
    """Find the nearest earlier docstring line indented less than ``row``.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int): 1-based line number.

    Returns:
        int | None: The parent's row, or ``None`` at the top level.
    """
    width = _indent_width(lines[row - 1])
    for previous in range(row - 1, doc.start - 1, -1):
        line = lines[previous - 1]
        if line.strip() and _indent_width(line) < width:
            return previous
    return None


def _section(lines: Sequence[str], doc: Docstring, row: int | None) -> str | None:
    """Return the Google section name a line is a header of.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int | None): 1-based line number, or ``None``.

    Returns:
        str | None: The section name, or ``None`` when the line is not a
        section header.
    """
    if row is None:
        return None
    match = SECTION_HEADER.match(_text(lines, doc, row))
    return match.group("name") if match else None


def _in_code(lines: Sequence[str], doc: Docstring, row: int) -> bool:
    """Tell whether ``row`` sits in a fenced, doctest or literal block.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int): 1-based line number.

    Returns:
        bool: True when the line is code.
    """
    fenced = False
    doctest = False
    literal_width: int | None = None
    for current in range(doc.start, row + 1):
        text = _text(lines, doc, current)
        width = _indent_width(lines[current - 1])
        if literal_width is not None and text and width <= literal_width:
            literal_width = None
        if not text:
            doctest = False
        elif DOCTEST.match(text):
            doctest = True
        is_fence = bool(FENCE.match(text))
        if current == row:
            return fenced or doctest or is_fence or literal_width is not None
        if is_fence:
            fenced = not fenced
        if literal_width is None and text.endswith("::"):
            literal_width = width
    return False


def _plan(
    lines: Sequence[str],
    doc: Docstring,
    row: int,
    *,
    wrap_summary: bool,
) -> tuple[str, bool] | str:
    """Decide how a docstring line continues, or why it must not wrap.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int): 1-based line number.
        wrap_summary (bool): Whether the summary may span two lines.

    Returns:
        tuple[str, bool] | str: The continuation indentation and whether
        the line starts a Google entry, or the reason it is left alone.
    """
    line = lines[row - 1]
    text = _text(lines, doc, row)
    indent = line[: _indent_width(line)]
    if _in_code(lines, doc, row):
        return REASON_CODE_BLOCK
    if MARKUP.match(text):
        return REASON_MARKUP
    if row == doc.start and not wrap_summary:
        return REASON_SUMMARY
    bullet = BULLET.match(text)
    paragraph = indent + " " * bullet.end() if bullet else indent
    if row == doc.start:
        return paragraph, False
    parent = _parent(lines, doc, row)
    if parent is None:
        return paragraph, False
    section = _section(lines, doc, parent)
    if section in CODE_SECTIONS:
        return REASON_EXAMPLE
    if section in ENTRY_SECTIONS and not bullet:
        return indent + " " * CONTINUATION_INDENT, True
    if section in ENTRY_SECTIONS or section in PROSE_SECTIONS:
        return paragraph, False
    if section is not None:
        return REASON_INDENTED
    parent_text = _text(lines, doc, parent)
    grandparent = _section(lines, doc, _parent(lines, doc, parent))
    if (
        BULLET.match(parent_text)
        or ADMONITION.match(parent_text)
        or grandparent in ENTRY_SECTIONS
    ):
        return paragraph, False
    return REASON_INDENTED


def _protect(text: str, entry: bool) -> str:
    """Hide the spaces a break must not land on.

    Args:
        text (str): The line's content, indentation excluded.
        entry (bool): Whether the line starts a Google entry, whose
            ``name (type):`` head stays whole.

    Returns:
        str: ``text`` with those spaces replaced by
        :data:`PROTECTED_SPACE`.
    """
    text = INLINE_CODE.sub(
        lambda match: match.group().replace(" ", PROTECTED_SPACE), text
    )
    head = ENTRY_HEAD.match(text) if entry else None
    if head is not None:
        protected = head.group("head").replace(" ", PROTECTED_SPACE)
        text = protected + text[head.end("head") :]
    return text


def _wrap_line(
    lines: Sequence[str],
    doc: Docstring,
    row: int,
    limit: int,
    *,
    wrap_summary: bool,
) -> list[str] | str:
    """Wrap one docstring line by word.

    Args:
        lines (Sequence[str]): The file's lines, without endings.
        doc (Docstring): The docstring holding the line.
        row (int): 1-based line number.
        limit (int): Maximum line length.
        wrap_summary (bool): Whether the summary may span two lines.

    Returns:
        list[str] | str: The replacement lines, without endings, or the
        reason the line is left alone.
    """
    plan = _plan(lines, doc, row, wrap_summary=wrap_summary)
    if isinstance(plan, str):
        return plan
    continuation, entry = plan
    line = lines[row - 1]
    indent = line[: _indent_width(line)]
    content = line[len(indent) :].rstrip()
    closing = ""
    if row == doc.start == doc.end:
        quote = content[-3:]
        content = content[:-3].rstrip()
        closing = indent + quote
    wrapped = textwrap.wrap(
        _protect(content, entry),
        width=limit,
        initial_indent=indent,
        subsequent_indent=continuation,
        break_long_words=False,
        break_on_hyphens=False,
        expand_tabs=False,
        replace_whitespace=False,
    )
    wrapped = [part.replace(PROTECTED_SPACE, " ") for part in wrapped]
    if len(wrapped) < 2 or any(len(part) > limit for part in wrapped):
        return REASON_LONG_WORD
    return [*wrapped, closing] if closing else wrapped


def wrap_docstring_line(
    source: str,
    row: int,
    limit: int,
    *,
    wrap_summary: bool = True,
) -> DocstringWrap | None:
    """Wrap the docstring line at ``row`` by word, when that is safe.

    Args:
        source (str): The whole file.
        row (int): 1-based number of the long line.
        limit (int): Maximum line length.
        wrap_summary (bool): Whether the summary may span two lines;
            ``False`` when the project enables a pydocstyle rule
            (:data:`PYDOCSTYLE_ONE_LINE_SUMMARY`) that wants it on one.

    Returns:
        DocstringWrap | None: The wrapped file or the reason the line is
        left alone, or ``None`` when ``row`` is not inside a docstring.
    """
    doc = find_docstring(source, row)
    if doc is None:
        return None
    newline = "\r\n" if "\r\n" in source else "\n"
    raw = source.splitlines(keepends=True)
    lines = [line.rstrip("\r\n") for line in raw]
    result = _wrap_line(lines, doc, row, limit, wrap_summary=wrap_summary)
    if isinstance(result, str):
        return DocstringWrap(source=None, reason=result)
    ending = raw[row - 1][len(lines[row - 1]) :]
    block = newline.join(result) + ending
    candidate = "".join([*raw[: row - 1], block, *raw[row:]])
    before = normalized_dump(source)
    if before is None or normalized_dump(candidate) != before:
        return DocstringWrap(source=None, reason=REASON_CHANGED)
    return DocstringWrap(source=candidate, reason="")


__all__: list[str] = [
    "PYDOCSTYLE_ONE_LINE_SUMMARY",
    "Docstring",
    "DocstringWrap",
    "find_docstring",
    "normalized_dump",
    "wrap_docstring_line",
]
