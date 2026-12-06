"""server deploy — copy configs to server and start the application."""

import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel

from phoxtail.cli.server.backups import check_nightly_backups
from phoxtail.cli.server.utils import (
    _SCP_OPTS,
    read_deploy_env,
    scp_to,
    ssh_check,
    ssh_live,
    ssh_run,
    verify_server_identity,
)
from phoxtail.cli.utils import tools
from phoxtail.cli.utils.config import (
    find_config_file,
    get_docker_registry,
    get_project_name,
    slugify,
)

console = Console()

_DEPLOY_DIR = Path(".phoxtail/deploy")


def _read_image(user: str, ip: str, image: str) -> tuple[bool, str]:
    """Whether the server can read the image from the registry, and why not.

    Asks the registry for the manifest, which needs both a valid credential and
    read access to the package. Presence of a login in ~/.docker/config.json
    proves neither: a token that has expired, been revoked, or never covered
    this package leaves the file untouched.
    """
    result = ssh_run(user, ip, f"docker manifest inspect {image} >/dev/null")
    return result.returncode == 0, result.stderr.strip()


def _has_certificate(user: str, ip: str, project_dir: str, domain: str) -> bool:
    """Whether the server holds a certificate for the domain.

    certbot runs alone (--no-deps): its dependencies would pull the site image
    again, and nothing here needs them.
    """
    return ssh_check(
        user,
        ip,
        f"cd {project_dir} && docker compose run --rm -T --no-deps --entrypoint sh certbot"
        f" -c 'test -f /etc/letsencrypt/live/{domain}/fullchain.pem' 2>/dev/null",
    )


def _upload_config(user: str, ip: str, local: Path, remote: str, *, replace: bool) -> None:
    """Copy one config file to the server, leaving an existing copy alone.

    With ``replace``, an existing copy that differs from the local one is shown
    as a diff and replaced on confirmation. Only for a file that is pure
    template output: `.env` holds the secrets, and the server's `nginx.conf`
    is the HTTPS one `server ssl` wrote, which the local file is not.
    """
    import difflib

    import questionary
    from rich.syntax import Syntax

    name = Path(remote).name
    if not ssh_check(user, ip, f"test -f {remote}"):
        with console.status(f"  Copying {name}..."):
            if not scp_to(user, ip, local, remote):
                console.print(f"  [red]✗[/red] Failed to copy {name}")
                raise typer.Exit(1)
        console.print(f"  [green]✓[/green] {name} uploaded")
        return

    if not replace:
        console.print(
            f"  [green]✓[/green] {name} [dim](already on server — delete {remote} on server to replace)[/dim]"
        )
        return

    current = ssh_run(user, ip, f"cat {remote}")
    if current.returncode != 0:
        console.print(f"  [red]✗[/red] Could not read {remote}: {current.stderr.strip()}")
        raise typer.Exit(1)
    diff = "".join(
        difflib.unified_diff(
            current.stdout.splitlines(keepends=True),
            local.read_text().splitlines(keepends=True),
            fromfile=f"server: {remote}",
            tofile=f"local: {local}",
        )
    )
    if not diff:
        console.print(f"  [green]✓[/green] {name} [dim](up to date)[/dim]")
        return

    console.print(f"\n  [yellow]{name} on the server differs from {local}:[/yellow]")
    console.print(Syntax(diff, "diff"))
    if not questionary.confirm(f"Replace the server's {name}?", default=False).ask():
        console.print(f"  [yellow]![/yellow] Kept the server's {name}; this deploy runs it as it is")
        return

    with console.status(f"  Copying {name}..."):
        if not scp_to(user, ip, local, remote):
            console.print(f"  [red]✗[/red] Failed to copy {name}")
            raise typer.Exit(1)
    console.print(f"  [green]✓[/green] {name} replaced")


def deploy(
    ip: str = typer.Argument(..., help="Server IP address."),
    user: str = typer.Option(
        "phoxtail",
        "--user",
        "-u",
        help="Deploy username on the server.",
    ),
) -> None:
    """Deploy the project to a remote server.

    Generates config files locally, copies them to the server,
    then pulls the image from GHCR and starts the containers.

    The Docker image must already be pushed to GHCR before running this:
        phoxtail docker release

    Re-running is safe — completed steps are skipped, pull+start always runs.
    It warns when the server makes no nightly database backups, or its
    image cannot run them; `server backups setup` sets them up.

    Examples:
        phoxtail server deploy 203.0.113.5
        phoxtail server deploy 203.0.113.5 --user myuser
    """
    import questionary

    if find_config_file() is None:
        console.print("[red]Error:[/red] No phoxtail.toml found. Run this command from a phoxtail project directory.")
        raise typer.Exit(1)
    tools.require(tools.SSH, tools.SCP)

    project_dir = f"~/{slugify(get_project_name())}"
    # This same CLI, not whichever `phoxtail` PATH finds first — run as
    # `python -m phoxtail`, there may be none on PATH at all.
    phoxtail = [sys.executable, "-m", "phoxtail"]
    local_configs = [
        (
            _DEPLOY_DIR / ".env",
            ["env", "create", "production", "--server-ip", ip, "--output", str(_DEPLOY_DIR / ".env")],
            ".env",
        ),
        (
            _DEPLOY_DIR / "docker-compose.prod.yaml",
            [
                "docker",
                "create",
                "compose",
                "production",
                "--registry",
                "--output",
                str(_DEPLOY_DIR / "docker-compose.prod.yaml"),
            ],
            "docker-compose.yaml",
        ),
        (
            _DEPLOY_DIR / "nginx.conf",
            ["nginx", "create", "initial", "--output", str(_DEPLOY_DIR / "nginx.conf")],
            "nginx.conf",
        ),
    ]

    console.print()

    try:
        # ------------------------------------------------------------------
        # 1. SSH connectivity
        # ------------------------------------------------------------------
        with console.status(f"[bold cyan]Connecting to {user}@{ip}...[/bold cyan]"):
            if not ssh_check(user, ip, "echo ok"):
                console.print(f"[red]Cannot connect to {user}@{ip}.[/red]")
                raise typer.Exit(1)
        console.print(f"  [green]✓[/green] Connected to {user}@{ip}")

        verify_server_identity(user, ip, write_sentinel=True, console=console)

        # ------------------------------------------------------------------
        # 2. Docker check — only prerequisite on the server
        # ------------------------------------------------------------------
        if not ssh_check(user, ip, "command -v docker"):
            console.print("[red]Docker not found on server.[/red]\n  Cloud-init may not have finished.")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] Docker available")

        # ------------------------------------------------------------------
        # 3. Project directory
        # ------------------------------------------------------------------
        ssh_run(user, ip, f"mkdir -p {project_dir}/db-backups")
        console.print("  [green]✓[/green] Project directory ready")

        # ------------------------------------------------------------------
        # 4. Local config files — generate any that are missing
        # ------------------------------------------------------------------
        _DEPLOY_DIR.mkdir(parents=True, exist_ok=True)
        console.print("\n[bold]Local configuration[/bold]")
        for local_path, args, _ in local_configs:
            if local_path.exists():
                console.print(
                    f"  [green]✓[/green] {local_path.name} [dim](exists — delete {local_path} to regenerate)[/dim]"
                )
                continue
            console.print(f"\n  [bold cyan]→[/bold cyan] {local_path.name}")
            rc = subprocess.call([*phoxtail, *args])
            if rc != 0:
                console.print(f"  [red]✗[/red] Failed to generate {local_path.name}")
                raise typer.Exit(1)
            console.print(f"  [green]✓[/green] {local_path.name}")

        # ------------------------------------------------------------------
        # 5. Copy config files to server
        # ------------------------------------------------------------------
        console.print("\n[bold]Uploading config files[/bold]")
        for local_path, _, remote_name in local_configs:
            _upload_config(
                user,
                ip,
                local_path,
                f"{project_dir}/{remote_name}",
                replace=remote_name == "docker-compose.yaml",
            )

        # phoxtail.toml — always upload so the server stays in sync with local
        config_file = find_config_file()
        if config_file:
            remote_toml = f"{project_dir}/phoxtail.toml"
            with console.status("  Copying phoxtail.toml..."):
                if not scp_to(user, ip, config_file, remote_toml):
                    console.print("  [red]✗[/red] Failed to copy phoxtail.toml")
                    raise typer.Exit(1)
            console.print("  [green]✓[/green] phoxtail.toml uploaded")

        # ------------------------------------------------------------------
        # 6. GHCR login
        # ------------------------------------------------------------------
        console.print()
        registry = get_docker_registry()
        image = f"{registry}/{slugify(get_project_name())}:latest" if registry else None

        if image and _read_image(user, ip, image)[0]:
            console.print("  [green]✓[/green] GHCR [dim](image readable)[/dim]")
        else:
            console.print(
                Panel(
                    "A GitHub Personal Access Token with [bold]read:packages[/bold] scope\n"
                    "is needed to pull the image from GHCR.\n\n"
                    "  [dim]GitHub → Settings → Developer settings →\n"
                    "  Personal access tokens → read:packages[/dim]",
                    border_style="cyan",
                    expand=False,
                )
            )
            gh_user = questionary.text("GitHub username:").ask()
            gh_token = questionary.password("Personal Access Token:").ask()
            if not gh_user or not gh_token:
                console.print("[dim]Cancelled.[/dim]")
                raise typer.Exit(0)

            result = subprocess.run(
                [
                    "ssh",
                    *_SCP_OPTS,
                    f"{user}@{ip}",
                    f"docker login ghcr.io -u {gh_user} --password-stdin",
                ],
                input=gh_token,
                text=True,
                capture_output=True,
            )
            if result.returncode != 0:
                console.print(f"[red]GHCR login failed:[/red] {result.stderr.strip()}")
                raise typer.Exit(1)
            console.print("  [green]✓[/green] GHCR login successful")

            if image:
                readable, why = _read_image(user, ip, image)
                if not readable:
                    console.print(
                        Panel(
                            f"Signed in, but [bold]{image}[/bold] is still unreadable.\n"
                            f"  [dim]{why or 'no detail from the registry'}[/dim]\n\n"
                            "If this is an access problem, the credentials are fine and the\n"
                            "package is not visible to this account — a package is private on\n"
                            "first push and is not linked to its repository automatically.\n\n"
                            "  [dim]GitHub → Packages → the package → Package settings →\n"
                            "  Manage Actions access, or change visibility[/dim]\n\n"
                            "Continuing; the pull below will report the registry's own error.",
                            title="[yellow]Image not readable yet[/yellow]",
                            border_style="yellow",
                            expand=False,
                        )
                    )

        # ------------------------------------------------------------------
        # 7. Confirm before deploying
        # ------------------------------------------------------------------
        domain = read_deploy_env("DOMAIN")
        console.print(
            f"\n  [dim]Project:[/dim]  {get_project_name()}\n"
            f"  [dim]Server:[/dim]   {ip}\n"
            f"  [dim]Domain:[/dim]   {domain or 'not configured'}"
        )
        confirmed = questionary.confirm("Deploy?", default=False).ask()
        if not confirmed:
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

        # ------------------------------------------------------------------
        # 8. Pull image and start containers (always runs)
        # ------------------------------------------------------------------
        console.print("\n  [bold cyan]→[/bold cyan] Pulling image and starting containers")
        rc = ssh_live(
            user,
            ip,
            f"cd {project_dir} && docker compose pull && docker compose up -d",
        )
        if rc != 0:
            console.print("  [red]✗[/red] Deployment failed")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] Containers started")

        # ------------------------------------------------------------------
        # 9. Nightly backups: set by `server backups setup`, only checked here
        # ------------------------------------------------------------------
        check_nightly_backups(user, ip, slugify(get_project_name()))

        # ------------------------------------------------------------------
        # Done
        # ------------------------------------------------------------------
        ssl_active = bool(domain and _has_certificate(user, ip, project_dir, domain))

        if ssl_active:
            app_url = f"https://{domain}"
            next_steps = ""
        else:
            app_url = f"http://{ip}"
            next_steps = (
                "\n\n"
                "  [dim]Next — point your domain's DNS A record "
                f"to {ip}, then run:[/dim]\n"
                f"  [cyan]phoxtail server ssl {ip}[/cyan]"
            )

        console.print()
        console.print(
            Panel(
                f"[green]Deployment complete![/green]\n\n  [dim]Application:[/dim]  {app_url}{next_steps}",
                border_style="green",
                expand=False,
            )
        )

    except KeyboardInterrupt:
        console.print("\n[dim]Cancelled.[/dim]")
        raise typer.Exit(0)
