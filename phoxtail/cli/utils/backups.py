"""What a database backup is called and how it is made, wherever it runs.

`db` makes backups on a laptop or through ssh; `server backups` writes the
nightly line that makes them on a server. Both name and dump them here.
"""

import re
import subprocess

import typer
from rich.console import Console

from phoxtail.cli.utils.config import get_project_name, slugify

console = Console()

# DJANGO_ENV becomes part of a file name and of a remote shell command, so it
# must be a plain word. No underscore: that is the separator in the name.
ENVIRONMENT = re.compile(r"[A-Za-z0-9-]+")

# The UTC time in every backup's name: its age, whatever happens to the file.
STAMP = "%Y-%m-%d_%H-%M-%S"

PG_DUMP = "PGPASSWORD=$POSTGRES_PASSWORD pg_dump -h localhost -U $POSTGRES_USER $POSTGRES_DB"


def database_label(environment: str | None, source: str) -> str:
    """``<slug>_<env>``: which site's database, and which environment's."""
    if not environment or not ENVIRONMENT.fullmatch(environment):
        problem = "is not set" if not environment else f"is not a plain word ({environment!r})"
        console.print(
            f"[red]Error:[/red] DJANGO_ENV in {source} {problem}. It names the backup (development, production, …)."
        )
        raise typer.Exit(1)
    return f"{slugify(get_project_name())}_{environment}"


def dump_into(name: str) -> str:
    """Shell, run in the db container, that dumps into ``/db-backups/<name>`` only when the dump is whole.

    The dump goes to a ``.partial`` file first and is renamed once pg_dump
    succeeded and wrote something, so a file with a backup's name is always
    a complete backup. A failed dump leaves nothing behind.
    """
    partial = f"/db-backups/{name}.partial"
    return (
        f"{PG_DUMP} > {partial} && test -s {partial} && mv {partial} /db-backups/{name}"
        f" || {{ rm -f {partial}; exit 1; }}"
    )


def read_environment(project_dir: str) -> str:
    """The shell that reads DJANGO_ENV from a server's own .env, which deploy never overwrites."""
    return f"grep -m1 '^DJANGO_ENV=' {project_dir}/.env"


def environment_from(result: subprocess.CompletedProcess[str], project_dir: str) -> str | None:
    """DJANGO_ENV as `read_environment` found it over ssh; None when the .env has none."""
    # grep exits 1 when the key is absent (reported by database_label); 2 means
    # no readable .env, and 255 is ssh itself failing.
    if result.returncode not in (0, 1):
        reason = "could not reach the server" if result.returncode == 255 else f"cannot read {project_dir}/.env"
        console.print(f"[red]Error:[/red] {reason}: {result.stderr.strip()}")
        raise typer.Exit(1)
    value = result.stdout.strip().partition("=")[2].strip()
    return value.strip("'\"") or None
