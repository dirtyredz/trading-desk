"""signals/ depends on contracts/ and config/ only; runtime/ wires the concrete stores."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src/trading_desk"
ALLOWED = ("trading_desk.contracts", "trading_desk.config", "trading_desk.signals")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
    return found


def test_signals_import_only_contracts_and_config() -> None:
    offending = [
        f"{path.relative_to(PACKAGE).as_posix()}: {module}"
        for path in sorted((PACKAGE / "signals").rglob("*.py"))
        for module in _imports(path)
        if module.startswith("trading_desk") and not module.startswith(ALLOWED)
    ]
    assert offending == []
