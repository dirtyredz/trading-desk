"""Check that the declared source layout is importable."""

import trading_desk


def test_package_import() -> None:
    assert trading_desk.__name__ == "trading_desk"
