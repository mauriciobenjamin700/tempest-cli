"""End-to-end tests of ``fix`` on the run that asked for docstring wrapping.

A generated service at ``line-length = 79`` left five long docstring
lines and an ``__init__`` without ``-> None`` after ``tempest fix``.
These tests run the real command, against the real ruff, on those files
in a project under ``tmp_path``: the docstrings come out wrapped, the
``__init__`` annotated, nothing else in the program changes, and the
project is clean of E501 and ANN204. They also pin the two refusals —
``__init__`` is the only ANN204 applied, and the summary stays whole
when the project's pydocstyle rules want it on one line.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tempest_cli import init_return, lint
from tempest_cli.main import app

runner = CliRunner()

PYPROJECT = """[project]
name = "transport"
version = "0"

[tool.ruff]
line-length = 79

[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "C4", "UP", "N", "SIM", "RUF", "ANN"]
ignore = ["ANN401"]
"""
"""The ruff settings of the reported service."""

REPOSITORY = '''"""Repositório de favoritos."""


class DriverRouteFavoriteRepository:
    """Repositório de favoritos de rotas de motorista."""

    async def create(self, data: object) -> object:
        """Marca uma rota como favorita para um usuário.

        Args:
            data (DriverRouteFavoriteCreateSchema): Os dados do favorito a ser criado.

        Returns:
            object: O favorito criado.
        """
        return data
'''
"""``src/db/repositories/routes/driver_route_favorite.py`` of the report."""

ENTRY_104 = (
    "            repository (DriverRouteFavoriteRepository): "
    "O repositório de favoritos de rotas de motorista"
)
"""The 104-column ``Args:`` entry, too long to sit in this file as is."""

SERVICE = f'''"""Serviço de favoritos."""


class DriverRouteFavoriteService:
    """Serviço de favoritos de rotas de motorista."""

    def __init__(self, repository: object):
        """
        Inicializa o serviço com o repositório de favoritos de rotas de motorista.

        Args:
{ENTRY_104}
        """
        self.repository = repository

    async def create(self, data: object) -> object:
        """Cria um favorito.

        Args:
            data (DriverRouteFavoriteCreateSchema): Dados do favorito a ser criado.

        Returns:
            object: O favorito criado.
        """
        return data

    async def list(self) -> list[object]:
        """Lista os favoritos.

        Returns:
            list[DriverRouteFavoriteResponseSchema]: Lista de favoritos do usuário.
        """
        return []

    def __str__(self):
        """Descreve o serviço."""
        return "serviço"
'''
"""``src/services/routes/driver/driver_route_favorite.py`` of the report."""


def _program(source: str) -> str:
    """Dump ``source`` without docstrings and without return annotations.

    Args:
        source (str): A module.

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
        if isinstance(node, ast.FunctionDef) and node.name == "__init__":
            node.returns = None
    return ast.dump(tree)


def _ruff(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ruff from this interpreter's environment.

    Args:
        *args (str): ruff's arguments.

    Returns:
        subprocess.CompletedProcess[str]: The finished run.
    """
    return subprocess.run(
        [sys.executable, "-m", "ruff", *args],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Lay out the reported service in ``tmp_path`` and enter it.

    Args:
        tmp_path (Path): pytest's temporary directory.
        monkeypatch (pytest.MonkeyPatch): pytest's monkeypatch fixture.

    Returns:
        Path: The project root.
    """
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    repository = tmp_path / "src/db/repositories/routes/driver_route_favorite.py"
    service = tmp_path / "src/services/routes/driver/driver_route_favorite.py"
    for path, text in ((repository, REPOSITORY), (service, SERVICE)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_fix_wraps_the_reported_docstrings_and_annotates_init(
    project: Path,
) -> None:
    service = project / "src/services/routes/driver/driver_route_favorite.py"
    repository = project / "src/db/repositories/routes/driver_route_favorite.py"

    result = runner.invoke(app, ["fix", "src"])

    err = result.output
    assert "shortened 5 long line(s)" in err
    assert "added `-> None` to 1 `__init__` method(s)" in err
    report = json.loads(
        _ruff("check", "--output-format", "json", "--exit-zero", "src").stdout
    )
    assert [(d["code"], Path(d["filename"]).name) for d in report] == [
        ("ANN204", "driver_route_favorite.py")
    ]
    assert "__str__" in report[0]["message"]
    assert result.exit_code == 1
    new_service = service.read_text(encoding="utf-8")
    assert "def __init__(self, repository: object) -> None:" in new_service
    assert "def __str__(self):" in new_service
    assert (
        "            repository (DriverRouteFavoriteRepository): O repositório de\n"
        "                favoritos de rotas de motorista\n"
    ) in new_service
    assert _program(new_service) == _program(SERVICE)
    assert _program(repository.read_text(encoding="utf-8")) == _program(REPOSITORY)
    assert _ruff("format", "--check", "src").returncode == 0

    again = runner.invoke(app, ["fix", "src"]).output
    assert "shortened" not in again
    assert "added `-> None`" not in again
    assert service.read_text(encoding="utf-8") == new_service


def test_summary_stays_whole_under_pydocstyle(
    project: Path,
) -> None:
    (project / "pyproject.toml").write_text(
        PYPROJECT.replace('"ANN"]', '"ANN", "D205"]')
    )
    module = project / "src/summary.py"
    summary = "Resumo " * 11 + "fim."
    module.write_text(f'"""Módulo."""\n\n\ndef f() -> None:\n    """{summary}"""\n')
    assert lint._summary_may_wrap("src") is False

    err = runner.invoke(app, ["fix", "src/summary.py"]).output
    assert f'    """{summary}"""' in module.read_text()
    assert "D205, D400 or D415" in err


def test_summary_wraps_without_pydocstyle(project: Path) -> None:
    assert lint._summary_may_wrap("src") is True


def test_unreadable_settings_keep_the_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lint, "_capture", lambda *_args: None)
    assert lint._summary_may_wrap("src") is False


def test_unsafe_run_leaves_ann204_to_ruff(
    project: Path,
) -> None:
    err = runner.invoke(app, ["fix", "src", "--unsafe"]).output
    assert "added `-> None`" not in err
    service = project / "src/services/routes/driver/driver_route_favorite.py"
    assert "def __str__(self) -> str:" in service.read_text(encoding="utf-8")


def _ann204(path: Path, row: int, column: int, insert_at: int) -> dict[str, object]:
    """Build one ANN204 entry of ruff's JSON report.

    Args:
        path (Path): The reported file.
        row (int): 1-based line of the method name.
        column (int): 1-based column of the method name.
        insert_at (int): 1-based column where ``-> None`` goes.

    Returns:
        dict[str, object]: The entry.
    """
    at = {"row": row, "column": insert_at}
    return {
        "code": "ANN204",
        "filename": str(path),
        "location": {"row": row, "column": column},
        "fix": {
            "applicability": "unsafe",
            "edits": [{"content": " -> None", "location": at, "end_location": at}],
        },
    }


def test_only_init_gets_annotated(tmp_path: Path) -> None:
    module = tmp_path / "mod.py"
    source = (
        "class A:\n"
        "    def __init__(self, x: int):\n"
        "        self.x = x\n"
        "\n"
        "    def __del__(self):\n"
        "        pass\n"
    )
    module.write_text(source)
    report = json.dumps(
        [_ann204(module, 2, 9, 31), _ann204(module, 5, 9, 21), {"code": "E501"}]
    )
    done = init_return.annotate_init_returns(report)
    assert done == [init_return.InitAnnotation(path=str(module), row=2)]
    text = module.read_text()
    assert "def __init__(self, x: int) -> None:" in text
    assert "def __del__(self):" in text
    assert "mod.py:2" in init_return.render_init_annotations(done)
    assert init_return.render_init_annotations([]) == ""


def test_edit_that_changes_the_program_is_dropped(tmp_path: Path) -> None:
    module = tmp_path / "mod.py"
    source = "class A:\n    def __init__(self, x: int):\n        self.x = x\n"
    module.write_text(source)
    report = json.dumps([_ann204(module, 2, 9, 10)])
    assert init_return.annotate_init_returns(report) == []
    assert module.read_text() == source


def test_unexpected_fix_shapes_are_ignored(tmp_path: Path) -> None:
    module = tmp_path / "mod.py"
    source = "class A:\n    def __init__(self, x: int):\n        self.x = x\n"
    module.write_text(source)
    entry = _ann204(module, 2, 9, 31)
    two_edits = {**entry, "fix": {"edits": [{}, {}]}}
    other_text = {
        **entry,
        "fix": {"edits": [{"content": " -> int", "location": {}, "end_location": {}}]},
    }
    replacing = {
        **entry,
        "fix": {
            "edits": [
                {
                    "content": " -> None",
                    "location": {"row": 2, "column": 30},
                    "end_location": {"row": 2, "column": 31},
                }
            ]
        },
    }
    report = json.dumps([two_edits, other_text, replacing])
    assert init_return.annotate_init_returns(report) == []
    gone = json.dumps([_ann204(tmp_path / "gone.py", 2, 9, 31)])
    assert init_return.annotate_init_returns(gone) == []
    assert module.read_text() == source
