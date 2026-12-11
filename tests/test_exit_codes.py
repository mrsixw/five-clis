"""Exit codes: the standalone copies stay in step and nothing exits bare."""

import ast
from pathlib import Path

import pytest

from fiveclis.constants import ExitCode

ROOT = Path(__file__).parent.parent
STANDALONE_SCRIPTS = [ROOT / "utils" / "preamble.py", ROOT / "utils" / "rename.py"]
SCANNED = sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "utils").glob("*.py"))
EXIT_CALLERS = {"exit", "SystemExit"}


def _module_constant(path: Path, name: str):
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{path.name} does not define {name}")


@pytest.mark.parametrize("path", STANDALONE_SCRIPTS, ids=lambda p: p.name)
def test_standalone_exit_failure_matches_the_enum(path):
    assert _module_constant(path, "EXIT_FAILURE") == ExitCode.FAILURE


def _bare_exits(path: Path):
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in EXIT_CALLERS and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, int):
                yield node.lineno


@pytest.mark.parametrize("path", SCANNED, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_exit_call_uses_an_integer_literal(path):
    assert list(_bare_exits(path)) == []
