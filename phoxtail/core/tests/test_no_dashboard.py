"""Core stands on its own: the dashboard builds on it, never the other way
round."""

from pathlib import Path

CORE = Path(__file__).resolve().parents[1]


def test_core_loads_nothing_of_the_dashboard():
    """The dashboard builds on core, never the other way round."""
    users = [
        str(path.relative_to(CORE))
        for path in CORE.rglob("*")
        if path.suffix in {".html", ".py", ".css", ".js"}
        and "tests" not in path.parts
        and "phoxtail_dashboard/" in path.read_text()
    ]
    assert users == []
