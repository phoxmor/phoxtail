"""SSL certificate management commands."""

import subprocess
import sys

import typer
from rich.console import Console
from rich.markup import escape

from phoxtail.cli.utils import tools
from phoxtail.cli.utils.docker import docker_env
from phoxtail.cli.utils.env import read_env_value

app = typer.Typer()
console = Console()


@app.command()
def obtain(
    wildcard: bool = typer.Option(
        False,
        "--wildcard",
        "-w",
        help="Obtain a wildcard certificate (requires DNS-01 challenge)",
    ),
) -> None:
    """Obtain SSL certificates via Let's Encrypt.

    Reads DOMAIN and DOMAIN_EMAIL from .env.
    Standard certificates use HTTP-01 (webroot) challenge.
    Wildcard certificates use DNS-01 (manual) challenge.

    Examples:
        phoxtail ssl obtain
        phoxtail ssl obtain --wildcard
    """
    tools.require(tools.COMPOSE)
    domain = read_env_value("DOMAIN")
    email = read_env_value("DOMAIN_EMAIL")

    if not domain or not email:
        console.print("[red]Error:[/red] DOMAIN and DOMAIN_EMAIL must be set in .env")
        raise typer.Exit(1)

    if wildcard:
        cmd = [
            "docker",
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "-it",
            "--entrypoint",
            "/bin/sh",
            "certbot",
            "-c",
            f"certbot certonly --manual --preferred-challenges=dns "
            f"-d {domain} -d *.{domain} "
            f"--email {email} --agree-tos --no-eff-email",
        ]
    else:
        cmd = [
            "docker",
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "-it",
            "--entrypoint",
            "/bin/sh",
            "certbot",
            "-c",
            # mcp.<domain> is the MCP server's own origin, on the same
            # certificate; --expand lets a certificate already issued for
            # the first two names grow to the third instead of asking.
            f"certbot certonly --webroot --webroot-path /var/www/certbot "
            f"-d {domain} -d www.{domain} -d mcp.{domain} --expand "
            f"--email {email} --agree-tos --no-eff-email",
        ]

    env = docker_env()
    # certbot runs alone (--no-deps) so the request never pulls the site
    # image. nginx answers the webroot challenge, so the command stops here
    # when it is not running, before certbot sends a request that cannot
    # pass.
    if not wildcard:
        running = subprocess.run(
            ["docker", "compose", "ps", "-q", "--status", "running", "nginx"],
            env=env,
            capture_output=True,
            text=True,
        )
        if running.returncode != 0:
            console.print(f"[red]Error:[/red] {escape(running.stderr.strip() or 'docker compose ps failed')}")
            raise typer.Exit(running.returncode)
        if not running.stdout.strip():
            console.print(
                "[red]Error:[/red] nginx is not running, and it serves the challenge.\n"
                "Start the site with [bold]phoxtail docker up --detach[/bold], then re-run."
            )
            raise typer.Exit(1)
    sys.exit(subprocess.call(cmd, env=env))


@app.command()
def renew() -> None:
    """Renew SSL certificates and reload nginx.

    Examples:
        phoxtail ssl renew
    """
    tools.require(tools.COMPOSE)
    env = docker_env()
    result = subprocess.call(["docker", "compose", "run", "--rm", "--no-deps", "certbot", "renew", "-q"], env=env)
    if result != 0:
        console.print("[red]Error:[/red] Certificate renewal failed")
        raise typer.Exit(1)

    result = subprocess.call(["docker", "compose", "exec", "nginx", "nginx", "-s", "reload"], env=env)
    if result != 0:
        console.print("[red]Error:[/red] Nginx reload failed")
        raise typer.Exit(1)

    console.print("[green bold]✓ Certificates renewed and nginx reloaded[/green bold]")
