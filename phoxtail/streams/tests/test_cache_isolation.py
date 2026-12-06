"""Each test starts with empty block caches, whatever ran before it.

The pair in ``isolation_pair.py`` runs in a pytest of its own, in a fixed
order and one process, so the check does not depend on how this suite is
ordered or split.
"""

import subprocess
import sys
from pathlib import Path

PAIR = Path(__file__).with_name("isolation_pair.py")
REPO = Path(__file__).parents[3]


def test_a_test_does_not_inherit_cached_blocks():
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(PAIR), "-p", "no:xdist", "-p", "no:cacheprovider", "-q"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout
