"""Database management commands for Phoxtail."""

import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Confirm
from rich.table import Table

from phoxtail.cli.server.utils import (
    _SCP_OPTS,
    _SSH_MUX,
    BACKUP_RETENTION_DAYS,
    read_deploy_env,
    verify_server_identity,
)
from phoxtail.cli.utils import tools
from phoxtail.cli.utils.backups import (
    ENVIRONMENT,
    STAMP,
    database_label,
    dump_into,
    environment_from,
    read_environment,
)
from phoxtail.cli.utils.config import get_project_name, slugify
from phoxtail.cli.utils.docker import docker_db, docker_env, docker_manage
from phoxtail.cli.utils.env import read_env_value

app = typer.Typer()
backups_app = typer.Typer(help="The database's backups.")
app.add_typer(backups_app, name="backups")
console = Console()

DUMP_FILENAME = "remote_pull.sql"
PUSH_DUMP_FILENAME = "local_push.sql"


@app.command(name="pull")
def pull(
    ip: str = typer.Argument(..., help="Server IP address."),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Pull the database from a remote server.

    Backs up the local database first, then creates a pg_dump on the
    remote, downloads it via SCP, and restores it locally. If the local
    backup cannot be taken, nothing else happens.
    """
    # The daemon too, so a stopped Docker is named, with how to start it,
    # before the server is contacted at all.
    tools.require(tools.SSH, tools.SCP, tools.COMPOSE, daemon=True)
    safety = safety_name(read_env_value("DJANGO_ENV"), "pull")
    backups_dir = Path.cwd() / "db-backups"
    backups_dir.mkdir(exist_ok=True)
    local_dump_path = backups_dir / DUMP_FILENAME
    local_domain = read_env_value("DOMAIN") or "localhost"

    verify_server_identity(user, ip)

    remote_host = f"{user}@{ip}"
    project_dir = f"~/{slugify(get_project_name())}"

    if not Confirm.ask(
        f"This will replace the local [bold]{get_project_name()}[/bold] database "
        f"with the one from [bold]{ip}[/bold]. Continue?",
        default=False,
    ):
        raise typer.Exit(0)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task(description="Starting...", total=None)
        server_dump = False
        try:
            # 1. Safety backup of the local database, before anything else:
            #    the restore below replaces it, so without a copy the pull
            #    does not go on — and stopping here costs the server nothing.
            progress.update(task, description="Creating safety backup...")
            try:
                docker_db(dump_into(safety))
            except subprocess.CalledProcessError as e:
                progress.stop()
                console.print(
                    f"[red]Error:[/red] Could not back up the local database first: {e.stderr or e}\n"
                    "  Nothing was changed, here or on the server."
                )
                raise typer.Exit(1) from None

            # 2. Dump on remote. From here the server may hold a dump to remove.
            progress.update(task, description="Dumping database on remote...")
            server_dump = True
            remote_cmd = (
                f"cd {project_dir} && "
                f"docker compose exec -T db sh -c "
                f"'PGPASSWORD=$POSTGRES_PASSWORD pg_dump -h localhost"
                f" -U $POSTGRES_USER $POSTGRES_DB'"
                f" > {DUMP_FILENAME}"
            )
            subprocess.run(
                ["ssh", *_SSH_MUX, remote_host, remote_cmd],
                check=True,
                capture_output=True,
                text=True,
            )

            # 3. Download.
            progress.update(task, description="Downloading dump...")
            subprocess.run(
                [
                    "scp",
                    *_SCP_OPTS,
                    f"{remote_host}:{project_dir}/{DUMP_FILENAME}",
                    str(local_dump_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            # Clean up remote dump file (failure is non-critical).
            _remove_server_dump(remote_host, project_dir)
            server_dump = False

            # 4. Restore: drop schema, recreate, load dump via stdin
            #    (avoids dependency on the db-backups bind mount).
            progress.update(task, description="Restoring into local database...")
            restore_cmd = [
                "docker",
                "compose",
                "exec",
                "-T",
                "db",
                "sh",
                "-c",
                "PGPASSWORD=$POSTGRES_PASSWORD psql -h localhost"
                " -U $POSTGRES_USER -d $POSTGRES_DB"
                " -v ON_ERROR_STOP=1 --single-transaction"
                ' -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
                ' GRANT ALL ON SCHEMA public TO \\"$POSTGRES_USER\\";'
                ' GRANT ALL ON SCHEMA public TO public;"'
                " -f -",
            ]
            with open(local_dump_path) as f:
                result = subprocess.run(restore_cmd, stdin=f, capture_output=True, text=True)
            if result.returncode != 0:
                raise subprocess.CalledProcessError(
                    result.returncode,
                    restore_cmd,
                    output=result.stdout,
                    stderr=result.stderr,
                )

            # 5. Update Wagtail Site hostnames to local domain.
            progress.update(task, description=f"Updating hostnames to {local_domain}...")
            docker_db(
                "PGPASSWORD=$POSTGRES_PASSWORD psql -h localhost"
                " -U $POSTGRES_USER -d $POSTGRES_DB"
                ' -c "UPDATE wagtailcore_site SET hostname = CASE'
                "  WHEN hostname = ("
                "    SELECT hostname FROM wagtailcore_site"
                "    WHERE is_default_site = true LIMIT 1"
                f"  ) THEN '{local_domain}'"
                "  ELSE CONCAT("
                "    SPLIT_PART(hostname, '.', 1),"
                f"   '.{local_domain}'"
                "  )"
                ' END"'
            )

            # 6. Reset all superuser passwords for local access.
            progress.update(task, description="Resetting superuser passwords...")
            result = docker_manage(
                "shell",
                "-c",
                (
                    "from django.contrib.auth import get_user_model;"
                    "User = get_user_model();"
                    "emails = ','.join(User.objects.filter(is_superuser=True)"
                    ".values_list('email', flat=True));"
                    "print('__SUPERUSERS__:' + emails)"
                ),
            )
            # Use a unique marker to ignore Django shell startup noise.
            marker_line = next(
                (line for line in result.stdout.splitlines() if line.startswith("__SUPERUSERS__:")),
                None,
            )
            raw = (marker_line or "").removeprefix("__SUPERUSERS__:")
            superuser_emails = [e for e in raw.split(",") if e]

            if superuser_emails:
                progress.stop()
                console.print(f"  Superusers: {', '.join(superuser_emails)}")
                new_password = typer.prompt(
                    "Set local password for all superusers",
                    hide_input=True,
                    confirmation_prompt=False,
                )
                docker_manage(
                    "shell",
                    "-c",
                    (
                        "from django.contrib.auth import get_user_model;"
                        "User = get_user_model();"
                        f"pw={new_password!r};"
                        "[u.set_password(pw) or u.save()"
                        " for u in User.objects.filter(is_superuser=True)]"
                    ),
                )
                console.print("[green bold]✓ Database pulled and restored[/green bold]")
            else:
                console.print(
                    "[green bold]✓ Database pulled and restored[/green bold]\n"
                    "  [yellow]No superuser found — run:[/yellow] "
                    "phoxtail manage createsuperuser"
                )
        except subprocess.CalledProcessError as e:
            stderr = e.stderr if e.stderr else str(e)
            console.print(f"[red]Error:[/red] {stderr}")
            raise typer.Exit(1)
        finally:
            if local_dump_path.exists():
                local_dump_path.unlink()
            # A dump or download that failed leaves the production dump on the server.
            if server_dump:
                _remove_server_dump(remote_host, project_dir)

    _mention_old(backups_dir)


def _remove_server_dump(remote_host: str, project_dir: str) -> None:
    """Remove the dump `pull` left on the server; a failure here is not the pull's."""
    subprocess.run(
        ["ssh", *_SSH_MUX, remote_host, f"rm -f {project_dir}/{DUMP_FILENAME}"],
        capture_output=True,
    )


@app.command(name="push")
def push(
    ip: str = typer.Argument(..., help="Server IP address."),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Push the local database to a remote server.

    Dumps the local database, uploads it, takes a remote safety backup,
    then restores the local dump on the server. Rewrites Wagtail site
    hostnames to the production domain from .phoxtail/deploy/.env.
    """
    tools.require(tools.SSH, tools.SCP, tools.COMPOSE)
    verify_server_identity(user, ip)

    remote_domain = read_deploy_env("DOMAIN")
    if not remote_domain:
        console.print(
            "[red]Error:[/red] DOMAIN not set in .phoxtail/deploy/.env — "
            "cannot rewrite Wagtail hostnames for production."
        )
        raise typer.Exit(1)

    remote_host = f"{user}@{ip}"
    project_dir = f"~/{slugify(get_project_name())}"
    safety = safety_name(
        _remote_environment(remote_host, project_dir), "push", source=f"the server's {project_dir}/.env"
    )

    if not Confirm.ask(
        f"This will REPLACE the [bold]{get_project_name()}[/bold] database on "
        f"[bold]{ip}[/bold] ({remote_domain}) with your local database. Continue?",
        default=False,
    ):
        raise typer.Exit(0)

    remote_dump_path = f"{project_dir}/db-backups/{PUSH_DUMP_FILENAME}"

    backups_dir = Path.cwd() / "db-backups"
    backups_dir.mkdir(exist_ok=True)
    local_dump_path = backups_dir / PUSH_DUMP_FILENAME

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task(description="Starting...", total=None)
        try:
            # 1. Dump local database.
            progress.update(task, description="Dumping local database...")
            result = subprocess.run(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    "db",
                    "sh",
                    "-c",
                    "PGPASSWORD=$POSTGRES_PASSWORD pg_dump -h localhost -U $POSTGRES_USER $POSTGRES_DB",
                ],
                capture_output=True,
                text=True,
                env=docker_env(),
            )
            if result.returncode != 0:
                console.print(f"[red]Failed to dump local database:[/red] {result.stderr.strip()}")
                raise typer.Exit(1)
            local_dump_path.write_text(result.stdout)

            # 2. Upload dump to remote db-backups dir (bind-mounted into container).
            progress.update(task, description="Uploading dump to server...")
            subprocess.run(
                ["scp", *_SCP_OPTS, str(local_dump_path), f"{remote_host}:{remote_dump_path}"],
                check=True,
                capture_output=True,
                text=True,
            )

            # 3. Remote safety backup — must succeed before the remote schema is dropped.
            progress.update(task, description="Creating remote safety backup...")
            result = subprocess.run(
                [
                    "ssh",
                    *_SSH_MUX,
                    remote_host,
                    f"cd {project_dir} && docker compose exec -T db sh -c '{dump_into(safety)}'",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                console.print(
                    f"[red]Remote safety backup failed:[/red] {result.stderr.strip()}\n"
                    "[red]Aborting — remote database not modified.[/red]"
                )
                raise typer.Exit(1)

            # 4. Restore: drop remote schema and load the uploaded dump.
            progress.update(task, description="Restoring on remote server...")
            result = subprocess.run(
                [
                    "ssh",
                    *_SSH_MUX,
                    remote_host,
                    f"cd {project_dir} && docker compose exec -T db sh -c "
                    f"'PGPASSWORD=$POSTGRES_PASSWORD psql -h localhost"
                    f" -U $POSTGRES_USER -d $POSTGRES_DB"
                    f" -v ON_ERROR_STOP=1 --single-transaction"
                    f' -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
                    f' GRANT ALL ON SCHEMA public TO \\"$POSTGRES_USER\\";'
                    f' GRANT ALL ON SCHEMA public TO public;"'
                    f" -f /db-backups/{PUSH_DUMP_FILENAME}'",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                console.print(f"[red]Failed to restore on remote:[/red] {result.stderr.strip()}")
                raise typer.Exit(1)

            # 5. Rewrite Wagtail site hostnames to the production domain.
            #    SQL is piped via stdin to avoid quoting issues with shell escaping.
            progress.update(task, description=f"Updating hostnames to {remote_domain}...")
            update_sql = (
                f"UPDATE wagtailcore_site SET hostname = CASE "
                f"WHEN hostname = ("
                f"  SELECT hostname FROM wagtailcore_site"
                f"  WHERE is_default_site = true LIMIT 1"
                f") THEN '{remote_domain}' "
                f"ELSE CONCAT(SPLIT_PART(hostname, '.', 1), '.{remote_domain}') "
                f"END;"
            )
            result = subprocess.run(
                [
                    "ssh",
                    *_SSH_MUX,
                    remote_host,
                    f"cd {project_dir} && docker compose exec -T db sh -c "
                    f"'PGPASSWORD=$POSTGRES_PASSWORD psql -h localhost"
                    f" -U $POSTGRES_USER -d $POSTGRES_DB -v ON_ERROR_STOP=1'",
                ],
                input=update_sql,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                console.print(f"[red]Failed to update hostnames:[/red] {result.stderr.strip()}")
                raise typer.Exit(1)

            console.print("[green bold]✓ Database pushed to server[/green bold]")

        except subprocess.CalledProcessError as e:
            stderr = e.stderr if e.stderr else str(e)
            console.print(f"[red]Error:[/red] {stderr}")
            raise typer.Exit(1)
        finally:
            if local_dump_path.exists():
                local_dump_path.unlink()
            subprocess.run(
                ["ssh", *_SSH_MUX, remote_host, f"rm -f {remote_dump_path}"],
                capture_output=True,
            )


def _stamp() -> str:
    return datetime.now(UTC).strftime(STAMP)


def backup_name(environment: str | None, source: str = ".env") -> str:
    """Name a backup after the database it holds: ``<slug>_<env>_<UTC time>.sql``.

    The environment is the one recorded next to that database, never the
    place the command runs, so a copy moved anywhere still says what it is.
    """
    return f"{database_label(environment, source)}_{_stamp()}.sql"


def safety_name(environment: str | None, step: str, source: str = ".env") -> str:
    """Name the copy a step takes before replacing a database.

    ``<slug>_<env>_<UTC time>_before-<step>.sql``: a backup like any other,
    kept and pruned by the time in its name.
    """
    return f"{database_label(environment, source)}_{_stamp()}_before-{step}.sql"


def _remote_environment(remote_host: str, project_dir: str) -> str | None:
    """Read DJANGO_ENV from the server's own .env, which deploy never overwrites."""
    result = subprocess.run(
        ["ssh", *_SSH_MUX, remote_host, read_environment(project_dir)],
        stdin=subprocess.DEVNULL,  # ssh would otherwise read the answer meant for the prompt after it
        capture_output=True,
        text=True,
    )
    return environment_from(result, project_dir)


@backups_app.command(name="create")
def create(
    ip: str | None = typer.Argument(None, help="Server IP address. Omit to back up the local database."),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Create a database backup, locally or on a server.

    Saves an SQL dump named ``<slug>_<DJANGO_ENV>_<UTC time>.sql`` to
    db-backups/. With an IP, the dump is made on the server, kept in the
    server's db-backups/, and copied into the local db-backups/.

    Examples:
        phoxtail db backups create
        phoxtail db backups create 203.0.113.5
    """
    if ip is None:
        tools.require(tools.COMPOSE)
        _backup_local()
    else:
        tools.require(tools.SSH, tools.SCP)
        _backup_remote(ip, user)
    _mention_old(Path.cwd() / "db-backups")


def _backup_local() -> None:
    name = backup_name(read_env_value("DJANGO_ENV"))
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        progress.add_task(description="Creating database backup...", total=None)
        try:
            docker_db(dump_into(name))
            console.print(f"[green bold]✓ Database backup created:[/green bold] db-backups/{name}")
        except subprocess.CalledProcessError as e:
            stderr = e.stderr if e.stderr else str(e)
            console.print(f"[red]Error:[/red] {stderr}")
            raise typer.Exit(1)


def _backup_remote(ip: str, user: str) -> None:
    verify_server_identity(user, ip)

    remote_host = f"{user}@{ip}"
    project_dir = f"~/{slugify(get_project_name())}"
    name = backup_name(_remote_environment(remote_host, project_dir), source=f"the server's {project_dir}/.env")
    remote_path = f"{project_dir}/db-backups/{name}"
    backups_dir = Path.cwd() / "db-backups"
    backups_dir.mkdir(exist_ok=True)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task(description="Dumping database on server...", total=None)
        result = subprocess.run(
            [
                "ssh",
                *_SSH_MUX,
                remote_host,
                f"cd {project_dir} && docker compose exec -T db sh -c '{dump_into(name)}'",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            console.print(f"[red]Server backup failed:[/red] {result.stderr.strip()}")
            raise typer.Exit(1)

        progress.update(task, description="Downloading backup...")
        # Downloaded under a .partial name too, for the same reason as the dump.
        partial = backups_dir / f"{name}.partial"
        result = subprocess.run(
            ["scp", *_SCP_OPTS, f"{remote_host}:{remote_path}", str(partial)],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            partial.replace(backups_dir / name)
        else:
            partial.unlink(missing_ok=True)
            console.print(
                f"[red]Download failed:[/red] {result.stderr.strip()}\n"
                f"  The backup is safe on the server: {remote_path}"
            )
            raise typer.Exit(1)

    console.print(f"[green bold]✓ Server backup created:[/green bold] {remote_path}\n  Copied to db-backups/{name}")


@app.command(name="restore")
def restore(
    backup_file: str = typer.Argument(
        ...,
        help="Backup filename in db-backups/ (e.g., mysite_production_2026-03-15_12-00-00.sql)",
    ),
) -> None:
    """Restore the database from a backup file.

    A safety backup of the current state is created automatically before restoring.
    The restore runs in a single transaction and will roll back on error.
    """
    tools.require(tools.COMPOSE)
    safety = safety_name(read_env_value("DJANGO_ENV"), "restore")
    if not Confirm.ask(
        f"This will replace the current database with [bold]{backup_file}[/bold]. Continue?",
        default=False,
    ):
        raise typer.Exit(0)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        try:
            progress.add_task(description="Creating safety backup of current state...", total=None)
            docker_db(dump_into(safety))

            progress.add_task(description=f"Restoring from {backup_file}...", total=None)
            docker_db(
                "PGPASSWORD=$POSTGRES_PASSWORD psql -h localhost"
                " -U $POSTGRES_USER -d $POSTGRES_DB"
                " -v ON_ERROR_STOP=1 --single-transaction"
                ' -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
                ' GRANT ALL ON SCHEMA public TO \\"$POSTGRES_USER\\";'
                ' GRANT ALL ON SCHEMA public TO public;"'
                f" -f /db-backups/{backup_file}"
            )
            console.print(f"[green bold]✓ Database restored from {backup_file}[/green bold]")
        except subprocess.CalledProcessError as e:
            stderr = e.stderr if e.stderr else str(e)
            console.print(f"[red]Error:[/red] {stderr}")
            raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Listing and pruning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Backup:
    """A file in db-backups/ whose name says it is this project's backup."""

    path: Path
    kind: str
    made: datetime
    age: timedelta
    size: int


@dataclass
class Folder:
    """What db-backups/ holds: this project's backups, and every other file."""

    backups: list[Backup] = field(default_factory=list)
    unmanaged: list[Path] = field(default_factory=list)


@dataclass
class Pruned:
    """What one prune did (or, on a dry run, would do) to a folder."""

    deleted: list[Backup] = field(default_factory=list)
    # Due, but deleting failed: the backup and why.
    failed: list[tuple[Backup, str]] = field(default_factory=list)


def _backup_pattern(slug: str) -> re.Pattern[str]:
    """The names this project's backups carry, with the time they were made."""
    return re.compile(
        rf"{re.escape(slug)}_{ENVIRONMENT.pattern}"
        r"_(?P<stamp>\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})"
        r"(?:_before-(?P<step>[a-z]+))?\.sql(?P<partial>\.partial)?"
    )


def _kind(match: re.Match[str]) -> str:
    if match["partial"]:
        return "unfinished"
    return f"before {match['step']}" if match["step"] else "backup"


def scan_backups(folder: Path) -> Folder:
    """Sort what *folder* holds into this project's backups and the rest.

    A backup's age is the UTC time in its name, which every copy carries:
    a file's own date changes when it is copied or touched.
    """
    pattern = _backup_pattern(slugify(get_project_name()))
    now = datetime.now(UTC)
    found = Folder()
    if not folder.is_dir():
        return found
    for path in sorted(folder.iterdir()):
        match = pattern.fullmatch(path.name) if path.is_file() else None
        if match is None:
            found.unmanaged.append(path)
            continue
        try:
            made = datetime.strptime(match["stamp"], STAMP).replace(tzinfo=UTC)
        except ValueError:  # shaped like a time, but no such day or hour
            found.unmanaged.append(path)
            continue
        try:
            size = path.stat().st_size
        except FileNotFoundError:  # gone since the folder was read: a dump finishing, or a prune
            continue
        found.backups.append(Backup(path, _kind(match), made, now - made, size))
    return found


def prune_backups(folder: Path, days: int, *, dry_run: bool = False) -> Pruned:
    """Delete this project's backups in *folder* made more than *days* days ago; 0 is all of them."""
    due = [backup for backup in scan_backups(folder).backups if backup.age > timedelta(days=days)]
    if dry_run:
        return Pruned(deleted=due)
    pruned = Pruned()
    # One file that cannot go must not keep the rest.
    for backup in due:
        try:
            backup.path.unlink(missing_ok=True)
        except OSError as e:
            pruned.failed.append((backup, e.strerror or str(e)))
        else:
            pruned.deleted.append(backup)
    return pruned


def _count(n: int, noun: str = "backup") -> str:
    return f"{n} {noun}{'s' * (n != 1)}"


def _age(age: timedelta) -> str:
    if age.days >= 1:
        return f"{age.days} day{'s' * (age.days != 1)}"
    hours = int(age.total_seconds() // 3600)
    return f"{hours} hour{'s' * (hours != 1)}" if hours >= 1 else "under an hour"


def _size(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _row(backup: Backup) -> tuple[str, str, str, str]:
    return backup.path.name, backup.kind, _age(backup.age), _size(backup.size)


def _show(rows: list[tuple[str, str, str, str]], title: str) -> None:
    """A table in a terminal; elsewhere one line per file, so the journal keeps each name whole."""
    if not console.is_terminal:
        console.print(f"{title}:", highlight=False)
        for name, *details in rows:
            console.print(f"  {escape(name)}  {', '.join(d for d in details if d)}", highlight=False, soft_wrap=True)
        return
    table = Table(title=title, expand=True)
    table.add_column("Name", style="cyan", overflow="fold")
    table.add_column("Kind", style="blue", no_wrap=True)
    table.add_column("Age", justify="right", no_wrap=True)
    table.add_column("Size", justify="right", no_wrap=True)
    for name, *details in rows:
        table.add_row(escape(name), *details)
    console.print(table)


def _mention_old(folder: Path) -> None:
    """After a command adds a backup: how many are past the usual period. Deletes nothing."""
    due = prune_backups(folder, BACKUP_RETENTION_DAYS, dry_run=True).deleted
    if due:
        console.print(
            f"  {_count(len(due), 'local backup')} older than {BACKUP_RETENTION_DAYS} days:"
            f" [bold]phoxtail db backups prune[/bold] deletes {'it' if len(due) == 1 else 'them'}."
        )


def _emit_json(data: object) -> None:
    # Plain echo, not console.print: Rich would wrap a long name with a newline.
    typer.echo(json.dumps(data))


@backups_app.command(name="list")
def list_backups(
    json_output: bool = typer.Option(False, "--json", help="Print the files as a JSON array, for scripting."),
) -> None:
    """List the files in db-backups/: this project's backups, and any other file.

    Examples:
        phoxtail db backups list
        phoxtail db backups list --json
    """
    found = scan_backups(Path.cwd() / "db-backups")
    if json_output:
        _emit_json(
            [
                {
                    "name": b.path.name,
                    "kind": b.kind,
                    "made": b.made.isoformat(),
                    "size": b.size,
                    "managed": True,
                }
                for b in found.backups
            ]
            + [
                {
                    "name": path.name,
                    "kind": None,
                    "made": None,
                    "size": path.stat().st_size if path.is_file() else None,
                    "managed": False,
                }
                for path in found.unmanaged
            ]
        )
        return
    if not found.backups and not found.unmanaged:
        console.print("[dim]No files in db-backups/.[/dim]")
        return
    rows = [_row(b) for b in found.backups] + [
        (
            f"{path.name}/" if path.is_dir() else path.name,
            "not managed",
            "",
            _size(path.stat().st_size) if path.is_file() else "",
        )
        for path in found.unmanaged
    ]
    _show(rows, "db-backups/")


@backups_app.command(name="prune")
def prune(
    days: int = typer.Option(
        BACKUP_RETENTION_DAYS,
        "--days",
        min=0,
        help="Days a backup is kept; 0 deletes them all.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would be deleted, and delete nothing.",
    ),
) -> None:
    """Delete the backups made more than a number of days ago.

    A backup's age is the time in its name. Only this project's backups in
    db-backups/ are deleted, safety copies and unfinished dumps included;
    any other file is left alone.

    Examples:
        phoxtail db backups prune --dry-run
        phoxtail db backups prune --days 90
    """
    pruned = prune_backups(Path.cwd() / "db-backups", days, dry_run=dry_run)
    if pruned.deleted:
        _show([_row(b) for b in pruned.deleted], "Would delete" if dry_run else "Deleted")
        total = _size(sum(backup.size for backup in pruned.deleted))
        verb = "would be" if dry_run else ("was" if len(pruned.deleted) == 1 else "were")
        console.print(f"\n{_count(len(pruned.deleted))} older than {days} days ({total}) {verb} deleted.")
    elif not pruned.failed:
        console.print(f"No backups older than {days} days.")
    if pruned.failed:
        console.print()
        for backup, reason in pruned.failed:
            console.print(
                f"[red]Could not delete[/red] {escape(backup.path.name)}: {escape(reason)}",
                highlight=False,
                soft_wrap=True,
            )
        raise typer.Exit(1)
