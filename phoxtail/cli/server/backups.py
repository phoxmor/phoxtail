"""server backups — the server's database backups: made every night, kept a number of days."""

import shlex
import subprocess

import typer
from rich.console import Console
from rich.markup import escape

from phoxtail.cli.server.utils import BACKUP_RETENTION_DAYS, ssh_check, ssh_run, verify_server_identity
from phoxtail.cli.utils import tools
from phoxtail.cli.utils.backups import STAMP, database_label, dump_into, environment_from, read_environment
from phoxtail.cli.utils.config import find_config_file, get_project_name, slugify

console = Console()

app = typer.Typer(help="The server's nightly database backups.")

# Daily, an hour after the certificate renewal at 03:14.
_SCHEDULE = "14 4 * * *"

# What a phoxtail too old to have the command exits with: a usage error.
_NO_SUCH_COMMAND = 2


def _marker(slug: str) -> str:
    return f"phoxtail-backups-{slug}"


def _prune(args: str) -> str:
    """Run `db backups prune` in the site's own image, on the server's db-backups/.

    The images already pulled: production compose pulls on every run otherwise.
    """
    return (
        "docker compose run --rm -T --no-deps --pull never"
        f" -v ./db-backups:/app/db-backups web phoxtail db backups prune {args}"
    )


def _dump(label: str) -> str:
    """Dump the database into the server's db-backups/, named for the moment it runs.

    The name is made once, inside the db container, so the partial file and the
    backup share it. Every ``%`` is written ``\\%``: cron reads a bare one as the
    end of the command.
    """
    stamp = STAMP.replace("%", "\\%")
    return f"docker compose exec -T db sh -c 'n={label}_$(date -u +{stamp}).sql; {dump_into('$n')}'"


def cron_line(slug: str, label: str, days: int) -> str:
    """The crontab line that backs up the server's database every night, then prunes.

    *label* is ``<slug>_<env>``, the start of every backup's name. The prune
    runs whether or not the dump succeeded: a failed night must not keep old
    backups past their period. Both write to the journal.
    """
    marker = _marker(slug)
    return (
        f"{_SCHEDULE} cd $HOME/{slug} && {{ {_dump(label)}; {_prune(f'--days {days}')}; }}"
        f" 2>&1 | systemd-cat -t {marker}  # {marker}"
    )


def _ours(slug: str) -> str:
    """The grep pattern that finds phoxtail's line for *slug* by its ending."""
    return f"# {_marker(slug)}[[:space:]]*$"


def _current_line(user: str, ip: str, slug: str) -> subprocess.CompletedProcess[str]:
    """phoxtail's line for *slug* in the deploy user's crontab, as grep found it."""
    return ssh_run(user, ip, f"crontab -l 2>/dev/null | grep -E -- '{_ours(slug)}'")


def _image_problem(user: str, ip: str, slug: str) -> str | None:
    """Why the site's image cannot run the nightly job, or None when it can."""
    check = ssh_run(user, ip, f"cd $HOME/{slug} && {_prune('--help')} >/dev/null")
    if check.returncode == 0:
        return None
    if check.returncode == _NO_SUCH_COMMAND:
        return "The site's image cannot run `phoxtail db backups prune`. Release and deploy a phoxtail that has it."
    reason = next((line.strip() for line in reversed(check.stderr.splitlines()) if line.strip()), "no output")
    return f"Could not check the site's image:\n    {escape(reason)}"


def install_backups_job(user: str, ip: str, slug: str, label: str, days: int) -> bool:
    """Put the nightly line that backs up and keeps backups *days* days in the deploy user's crontab.

    The line is phoxtail's by its ``# phoxtail-backups-<slug>`` ending;
    every other cron entry is left as it is.
    """
    problem = _image_problem(user, ip, slug)
    if problem:
        console.print(f"  [red]✗[/red] {problem}")
        return False

    entry = cron_line(slug, label, days)
    if _current_line(user, ip, slug).stdout.strip() != entry:
        # The line holds quotes and backslashes: printed as one quoted word, unchanged.
        others = f"crontab -l 2>/dev/null | grep -vE -- '{_ours(slug)}'"
        install = f"{{ {others}; printf '%s\\n' {shlex.quote(entry)}; }} | crontab -"
        if not ssh_check(user, ip, install):
            console.print("  [red]✗[/red] Could not write the deploy user's crontab.")
            return False
        current = _current_line(user, ip, slug).stdout.strip()
        if current != entry:
            console.print(f"  [red]✗[/red] The crontab does not hold the line just written:\n    {escape(current)}")
            return False
    console.print(f"  [green]✓[/green] A backup every night, each kept {days} days [dim](at 04:14, server time)[/dim]")
    return True


def check_nightly_backups(user: str, ip: str, slug: str) -> None:
    """For deploy: say so when the server has no nightly backups, or they cannot run. Changes nothing."""
    found = _current_line(user, ip, slug)
    # grep exits 1 when no line matches; anything else means the crontab was not read.
    if found.returncode not in (0, 1):
        console.print("  [yellow]![/yellow] Could not read the crontab to check the nightly backups.")
        return
    if not found.stdout.strip():
        console.print(
            "  [yellow]![/yellow] The server makes no nightly database backups and never prunes them."
            f" Run [bold]phoxtail server backups setup {ip}[/bold]."
        )
        return
    # The line stays when an older image is deployed; the job would then fail every night, unseen.
    problem = _image_problem(user, ip, slug)
    if problem:
        console.print(f"  [yellow]![/yellow] The nightly backups cannot be pruned. {problem}")


@app.command("setup")
def setup(
    ip: str = typer.Argument(..., help="Server IP address."),
    days: int = typer.Option(
        BACKUP_RETENTION_DAYS,
        "--days",
        min=1,
        help="Days the server keeps its database backups.",
    ),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Back up the server's database every night, and keep each backup a number of days.

    Every night at 04:14 (server time) the server dumps the database into the
    project's db-backups/, then deletes the backups there made more than that
    many days ago. Run it again to change the period.

    The backups are named for the DJANGO_ENV in the server's .env, read now:
    run it again if that changes.

    Examples:
        phoxtail server backups setup 203.0.113.5
        phoxtail server backups setup 203.0.113.5 --days 90
    """
    if find_config_file() is None:
        console.print("[red]Error:[/red] No phoxtail.toml found. Run this command from a phoxtail project directory.")
        raise typer.Exit(1)
    tools.require(tools.SSH)

    slug = slugify(get_project_name())

    console.print()
    # First, so an IP that is not this project's server is named as such,
    # not reported as unreachable.
    verify_server_identity(user, ip, console=console)
    with console.status(f"[bold cyan]Connecting to {user}@{ip}...[/bold cyan]"):
        if not ssh_check(user, ip, "echo ok"):
            console.print(f"[red]Cannot connect to {user}@{ip}.[/red]")
            raise typer.Exit(1)
    console.print(f"  [green]✓[/green] Connected to {user}@{ip}")

    if not ssh_check(user, ip, f"test -f $HOME/{slug}/docker-compose.yaml"):
        console.print(
            f"[red]This project is not deployed on {ip} yet.[/red] Run [bold]phoxtail server deploy {ip}[/bold] first."
        )
        raise typer.Exit(1)

    # Read once, here: the name says which environment's database it holds.
    project_dir = f"~/{slug}"
    environment = environment_from(ssh_run(user, ip, read_environment(project_dir)), project_dir)
    label = database_label(environment, source=f"the server's {project_dir}/.env")

    if not install_backups_job(user, ip, slug, label, days):
        raise typer.Exit(1)
