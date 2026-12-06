"""server logs — the server's logs: how long they are kept."""

import base64

import typer
from rich.console import Console

from phoxtail.cli.server.utils import (
    LOG_RETENTION_DAYS,
    log_retention_script,
    ssh_check,
    ssh_live,
    ssh_run,
    verify_server_identity,
)
from phoxtail.cli.utils import tools
from phoxtail.cli.utils.config import find_config_file, get_project_name, slugify

console = Console()

app = typer.Typer(help="The server's logs.")

_FORMAT = "'{{.Name}} {{.HostConfig.LogConfig.Type}}'"


def _log_drivers(user: str, ip: str, list_ids: str, *, required: bool = False) -> dict[str, str]:
    """Each listed container's name and the log driver it was created with.

    The ids are listed first, on their own, so a failed listing fails here: in
    a pipe into `xargs -r` it would read as no containers at all. *required*
    also refuses an empty list.
    """
    nonempty = ' && { [ -n "$ids" ] || { echo "no containers" >&2; exit 3; }; }' if required else ""
    command = f'ids=$({list_ids}){nonempty} && {{ [ -z "$ids" ] || docker inspect --format {_FORMAT} $ids; }}'
    result = ssh_run(user, ip, command)
    if result.returncode == 3 and required:
        console.print(
            "[red]This project has no containers on the server.[/red] The server's log settings are applied;\n"
            "  deploy the project first, or check you are in the right project, then run this again."
        )
        raise typer.Exit(1)
    if result.returncode != 0:
        console.print(f"[red]Could not read the containers' log drivers:[/red] {result.stderr.strip()}")
        raise typer.Exit(1)
    drivers = {}
    for line in result.stdout.splitlines():
        name, _, driver = line.strip().lstrip("/").partition(" ")
        if name:
            drivers[name] = driver
    return drivers


def _not_journald(drivers: dict[str, str]) -> list[str]:
    return sorted(name for name, driver in drivers.items() if driver != "journald")


def _retention_in_force(user: str, ip: str) -> str | None:
    """journald's MaxRetentionSec after every drop-in, as the server reads it."""
    result = ssh_run(user, ip, "systemd-analyze cat-config systemd/journald.conf")
    values = [
        line.split("=", 1)[1].strip()
        for line in result.stdout.splitlines()
        if line.strip().startswith("MaxRetentionSec=")
    ]
    return values[-1] if values else None


@app.command("setup")
def setup(
    ip: str = typer.Argument(..., help="Server IP address."),
    days: int = typer.Option(
        LOG_RETENTION_DAYS,
        "--days",
        min=1,
        help="Days the server keeps its logs.",
    ),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Set up the server's logs: kept a number of days, then deleted.

    journald becomes the server's only log store and deletes what is older:
    every container logs into it, the text copies under /var/log and the
    firewall's log of blocked packets stop. New servers get this from `server provision`.

    The first run deletes the logs already older than that, restarts Docker
    and recreates the project's containers, so the site is down for about
    half a minute. Re-running with another --days changes only the period.

    Examples:
        phoxtail server logs setup 203.0.113.5
        phoxtail server logs setup 203.0.113.5 --days 30
    """
    if find_config_file() is None:
        console.print("[red]Error:[/red] No phoxtail.toml found. Run this command from a phoxtail project directory.")
        raise typer.Exit(1)
    tools.require(tools.SSH)

    project_dir = f"~/{slugify(get_project_name())}"
    project_ids = f"cd {project_dir} && docker compose ps -aq"

    console.print()
    # First, so an IP that is not this project's server is named as such,
    # not reported as unreachable.
    verify_server_identity(user, ip, console=console)
    with console.status(f"[bold cyan]Connecting to {user}@{ip}...[/bold cyan]"):
        if not ssh_check(user, ip, "echo ok"):
            console.print(f"[red]Cannot connect to {user}@{ip}.[/red]")
            raise typer.Exit(1)
    console.print(f"  [green]✓[/green] Connected to {user}@{ip}")

    # Sent inline: one SSH call, no file to copy first.
    encoded = base64.b64encode(log_retention_script().encode()).decode()
    if ssh_live(user, ip, f"echo {encoded} | base64 -d | sudo sh -s -- {days}") != 0:
        console.print("[red]The server's logs were not set up.[/red] The lines above say why.")
        raise typer.Exit(1)

    # A container keeps the log driver it was created with, stopped ones too.
    project = _log_drivers(user, ip, project_ids, required=True)
    if _not_journald(project):
        console.print("\n[bold]Recreating the containers so they log to journald[/bold]")
        # The images already running: a pull would deploy whatever was pushed since.
        if ssh_live(user, ip, f"cd {project_dir} && docker compose up -d --force-recreate --pull never") != 0:
            console.print("[red]Recreating the containers failed.[/red]")
            raise typer.Exit(1)
        project = _log_drivers(user, ip, project_ids, required=True)
        if stale := _not_journald(project):
            console.print(
                f"[red]Still keeping their own logs:[/red] {', '.join(stale)}\n"
                "  Stopped containers keep theirs until removed: [bold]docker rm[/bold] them, then run this again."
            )
            raise typer.Exit(1)

    others = {name: driver for name, driver in _log_drivers(user, ip, "docker ps -aq").items() if name not in project}
    if stale := _not_journald(others):
        console.print(
            f"  [yellow]![/yellow] Containers outside this project keep their own logs: {', '.join(stale)}\n"
            "    Recreate or remove them to bring them under the same rule."
        )

    in_force = _retention_in_force(user, ip)
    if in_force != f"{days}day":
        console.print(f"[red]journald keeps logs for {in_force or 'no set period'}, not {days} days.[/red]")
        raise typer.Exit(1)
    console.print(f"\n[green]✓[/green] The server keeps its logs {days} days.")
