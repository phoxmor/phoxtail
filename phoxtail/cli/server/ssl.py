"""phoxtail server ssl — obtain a TLS certificate and activate HTTPS on a deployed server."""

import socket
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

from phoxtail.cli.server.utils import read_deploy_env, scp_to, ssh_check, ssh_live, ssh_run
from phoxtail.cli.utils import tools
from phoxtail.cli.utils.config import find_config_file, get_project_name, slugify

console = Console()

_DEPLOY_DIR = Path(".phoxtail/deploy")

# Twice a day, as in certbot's own cron example: `certbot renew` does
# nothing until a certificate is due, and a failed attempt is retried within
# hours. Off the hour, away from the top-of-the-hour spikes Let's Encrypt
# asks clients to avoid; 3:14 for π.
_RENEWAL_SCHEDULE = "14 3,15 * * *"
_RENEWAL_TIMES = "03:14 and 15:14 every day, server time"


def _dns_resolves_to(domain: str, ip: str) -> bool:
    try:
        return socket.gethostbyname(domain) == ip
    except socket.gaierror:
        return False


def _certificate_names(listing: str) -> set[str]:
    """The names on the certificate a ``certbot certificates`` listing shows.

    certbot 5 labels the line ``Identifiers:``, earlier releases ``Domains:``.
    """
    for line in listing.splitlines():
        label, _, names = line.strip().partition(": ")
        if label in ("Identifiers", "Domains"):
            return set(names.split())
    return set()


def _install_renewal_cron(user: str, ip: str, entry: str, marker: str) -> bool:
    """Make the server's renewal line the current one; True when it is.

    The line is phoxtail's by its ``# <marker>`` ending. A server set up
    before the line changed keeps its old one unless it is replaced here,
    so a differing line is shown and replaced on confirmation, and every
    other cron entry is left as it is.
    """
    import questionary

    ours = f"# {marker}[[:space:]]*$"
    current = ssh_run(user, ip, f"crontab -l 2>/dev/null | grep -E -- '{ours}'").stdout.strip()
    if current == entry:
        console.print("  [green]✓[/green] Renewal cron [dim](already installed)[/dim]")
        return True

    if current:
        console.print("\n  [yellow]The server's renewal cron is not the current one:[/yellow]")
        for line in current.splitlines():
            console.print(f"  [red]- {escape(line)}[/red]")
        console.print(f"  [green]+ {escape(entry)}[/green]")
        if not questionary.confirm("Replace it?", default=False).ask():
            console.print("  [yellow]![/yellow] Kept the server's renewal cron")
            return False

    # Our line out (old ones and any duplicates), the current one in.
    install = f"{{ crontab -l 2>/dev/null | grep -vE -- '{ours}'; echo '{entry}'; }} | crontab -"
    if not ssh_check(user, ip, install):
        return False
    verb = "replaced" if current else "installed"
    console.print(f"  [green]✓[/green] Renewal cron {verb} [dim](runs {_RENEWAL_TIMES})[/dim]")
    return True


def ssl(
    ip: str = typer.Argument(..., help="Server IP address."),
    domain: str | None = typer.Option(
        None,
        "--domain",
        "-d",
        help="Domain name. Reads DOMAIN from .phoxtail/deploy/.env if omitted.",
    ),
    email: str | None = typer.Option(
        None,
        "--email",
        "-e",
        help="Let's Encrypt email. Reads DOMAIN_EMAIL from .phoxtail/deploy/.env if omitted.",
    ),
    user: str = typer.Option("phoxtail", "--user", "-u", help="Deploy username on the server."),
    www: bool | None = typer.Option(
        None,
        "--www/--no-www",
        help=(
            "Put www.{domain} on the certificate, or leave it off; a name already on the"
            " certificate stays. Default: on when it points at the server."
        ),
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Test the ACME challenge without saving a certificate. Skips the nginx.conf and cron steps.",
    ),
    staging: bool = typer.Option(
        False,
        "--staging",
        help="Issue a certificate from Let's Encrypt's test CA. Trusted by nobody, but exercises the full flow.",
    ),
    skip_dns_check: bool = typer.Option(False, "--skip-dns-check", help="Skip DNS resolution verification."),
) -> None:
    """Obtain a TLS certificate and switch nginx to HTTPS.

    Reads DOMAIN and DOMAIN_EMAIL from .phoxtail/deploy/.env automatically,
    so in most cases the command is just:

        phoxtail server ssl 203.0.113.5

    What it does:
    1. Checks SSH + Docker on the server.
    2. Verifies the DNS A records of the domain and mcp.<domain> point to <ip>.
       www.<domain> is included when it points to <ip> too.
    3. Runs certbot HTTP-01 on the server. A missing name is added, none is
       dropped, and a certificate that already names them all is renewed
       only when it is due.
    4. Generates production nginx.conf locally, serving exactly the names
       the certificate covers, and uploads it.
    5. Reloads nginx inside the running container.
    6. Installs the renewal cron job, or replaces an outdated one (asks first).

    Re-running is safe — a current certificate and a current renewal cron
    are left as they are, and an expired certificate is renewed.

    Testing flags (use before the real run):

      --dry-run   Asks Let's Encrypt to simulate the HTTP-01 challenge without
                  saving anything. nginx stays on initial.conf. No cleanup needed
                  afterwards. Use this first to confirm your domain is reachable.

      --staging   Runs the full pipeline — real cert issuance, nginx switch,
                  cron — but against Let's Encrypt's test CA, so browsers show
                  a certificate warning. Use this to test the complete flow end-
                  to-end. You must delete the staging cert before issuing a real
                  one (the cert existence check will skip issuance otherwise).

    Examples:
        phoxtail server ssl 203.0.113.5
        phoxtail server ssl 203.0.113.5 --dry-run
        phoxtail server ssl 203.0.113.5 --staging
        phoxtail server ssl 203.0.113.5 --domain example.com
        phoxtail server ssl 203.0.113.5 --no-www
        phoxtail server ssl 203.0.113.5 --skip-dns-check --www
    """
    if find_config_file() is None:
        console.print("[red]Error:[/red] No phoxtail.toml found. Run this command from a phoxtail project directory.")
        raise typer.Exit(1)
    tools.require(tools.SSH, tools.SCP)

    domain = domain or read_deploy_env("DOMAIN")
    email = email or read_deploy_env("DOMAIN_EMAIL")

    if not domain:
        console.print(
            "[red]Error:[/red] Domain is required.\n"
            "  Pass [bold]--domain example.com[/bold] or set DOMAIN in .phoxtail/deploy/.env"
        )
        raise typer.Exit(1)

    if not email:
        console.print(
            "[red]Error:[/red] Email is required.\n"
            "  Pass [bold]--email you@example.com[/bold] or set DOMAIN_EMAIL in .phoxtail/deploy/.env"
        )
        raise typer.Exit(1)

    if www is None and skip_dns_check:
        console.print(
            "[red]Error:[/red] Without the DNS check, nothing tells whether www points at this server.\n"
            "  Pass [bold]--www[/bold] or [bold]--no-www[/bold]."
        )
        raise typer.Exit(1)

    domain = domain.strip()
    email = email.strip()
    project_slug = slugify(get_project_name())
    project_dir = f"~/{project_slug}"
    cron_dir = f"$HOME/{project_slug}"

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

        # ------------------------------------------------------------------
        # 2. Docker check
        # ------------------------------------------------------------------
        if not ssh_check(user, ip, "command -v docker"):
            console.print("[red]Docker not found on server.[/red]")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] Docker available")

        # ------------------------------------------------------------------
        # 3. DNS check
        # ------------------------------------------------------------------
        # The MCP server is its own origin, mcp. in front of the site, and
        # is named on the same certificate; its record must resolve too.
        # www is optional: a site has it when its record points here, and a
        # www left off a certificate that nginx serves is a browser warning.
        if www is None:
            www = _dns_resolves_to(f"www.{domain}", ip)
            if not www:
                console.print(f"  [dim]–[/dim] www.{domain} does not point here [dim](left out)[/dim]")
        wanted = [domain, f"mcp.{domain}"] + ([f"www.{domain}"] if www else [])
        if not skip_dns_check:
            for name in wanted:
                with console.status(f"  Checking DNS for {name}..."):
                    dns_ok = _dns_resolves_to(name, ip)
                if dns_ok:
                    console.print(f"  [green]✓[/green] DNS: {name} → {ip}")
                else:
                    console.print(
                        f"\n  [red]✗[/red]  DNS check failed: {name} does not resolve to {ip}.\n"
                        "\n"
                        "  Let's Encrypt will reject the HTTP-01 challenge if the A record\n"
                        "  hasn't propagated yet. Wait for DNS, then re-run.\n"
                        "\n"
                        "  To skip this check:  [bold]--skip-dns-check[/bold]"
                    )
                    raise typer.Exit(1)

        # ------------------------------------------------------------------
        # 4. The names the certificate already holds
        # ------------------------------------------------------------------
        # certbot's own listing says which names the certificate holds. The
        # request asks for those and every wanted name, so a missing name is
        # added and a held one is never dropped: a rerun cannot break an
        # address that works today. A dry run reads the listing too, to
        # simulate the same request the real run would make.
        listing = ssh_run(
            user,
            ip,
            f"cd {project_dir} && docker compose run --rm -T --no-deps certbot certificates"
            f" --cert-name {domain} 2>/dev/null",
        )
        # An unread listing must stop the run: taken as "no certificate",
        # the request below would drop every name it did not ask for.
        if listing.returncode != 0:
            console.print("  [red]✗[/red] Could not read the server's certificates")
            raise typer.Exit(1)
        held = _certificate_names(listing.stdout)
        names = wanted + sorted(held - set(wanted))

        covered = held >= set(wanted)

        # ------------------------------------------------------------------
        # 5. Obtain, renew or simulate certificate (HTTP-01 webroot)
        # ------------------------------------------------------------------
        # certbot runs alone (--no-deps) so the request never pulls the
        # site image. nginx answers the challenge, so the run stops here
        # when it is not running, before certbot sends a request that
        # cannot pass.
        running = 'test -n "$(docker compose ps -q --status running nginx)"'
        if not ssh_check(user, ip, f"cd {project_dir} && {running}"):
            console.print(
                "  [red]✗[/red] nginx is not running, and it serves the challenge.\n"
                f"  Start the site with [bold]phoxtail server deploy {ip}[/bold], then re-run."
            )
            raise typer.Exit(1)
        extra_flags = ""
        if dry_run:
            extra_flags += " --dry-run"
        elif staging:
            extra_flags += " --staging"
        # --cert-name keeps one lineage under live/{domain}/, the path
        # nginx reads; without it a changed name set may start another.
        # --keep-until-expiring lets certbot judge the date: a certificate
        # that already names every name is renewed only when it is due, so
        # a rerun repairs an expired one and leaves a current one alone.
        name_flags = "".join(f" -d {name}" for name in names)
        certbot_cmd = (
            f"certonly --webroot --webroot-path /var/www/certbot"
            f" --cert-name {domain}{name_flags} --expand --keep-until-expiring --non-interactive"
            f" --email {email} --agree-tos --no-eff-email"
            f"{extra_flags}"
        )
        if dry_run:
            console.print(f"\n  [bold cyan]→[/bold cyan] Simulating ACME challenge for [bold]{domain}[/bold]")
            console.print("  [dim]Dry run — no certificate will be saved[/dim]")
        else:
            if covered:
                console.print(
                    f"\n  [bold cyan]→[/bold cyan] Renewing certificate for [bold]{domain}[/bold] if it is due"
                )
            else:
                console.print(f"\n  [bold cyan]→[/bold cyan] Obtaining certificate for [bold]{domain}[/bold]")
            if staging:
                console.print("  [yellow]⚠[/yellow]  Staging mode — certificate will not be trusted by browsers")
        rc = ssh_live(
            user,
            ip,
            f"cd {project_dir} && docker compose run --rm -T --no-deps certbot {certbot_cmd}",
        )
        if rc != 0:
            console.print("  [red]✗[/red] Certificate issuance failed")
            raise typer.Exit(1)
        if dry_run:
            console.print(f"  [green]✓[/green] ACME challenge simulation passed for {domain}")
            console.print()
            console.print(
                Panel(
                    "[green]Dry run passed![/green]"
                    "\n\n"
                    "  Let's Encrypt can reach your server and complete the HTTP-01\n"
                    "  challenge. No certificate was saved, nothing to clean up.\n\n"
                    "  Ready for the real run:\n"
                    f"  [cyan]phoxtail server ssl {ip}[/cyan]",
                    border_style="green",
                    expand=False,
                )
            )
            return
        console.print(f"  [green]✓[/green] Certificate {'current' if covered else 'obtained'} for {domain}")

        # ------------------------------------------------------------------
        # 6. Generate production nginx.conf locally
        # ------------------------------------------------------------------
        _DEPLOY_DIR.mkdir(parents=True, exist_ok=True)
        nginx_local = _DEPLOY_DIR / "nginx.prod.conf"
        console.print("\n  [bold cyan]→[/bold cyan] Generating production nginx.conf")
        # This same CLI, not whichever `phoxtail` PATH finds first — run as
        # `python -m phoxtail`, there may be none on PATH at all.
        rc = subprocess.call(
            [
                sys.executable,
                "-m",
                "phoxtail",
                "nginx",
                "create",
                "production",
                "--domain",
                domain,
                "--www" if f"www.{domain}" in names else "--no-www",
                "--output",
                str(nginx_local),
                "--force",
            ]
        )
        if rc != 0:
            console.print("  [red]✗[/red] Failed to generate production nginx.conf")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] Production nginx.conf generated")

        # ------------------------------------------------------------------
        # 7. Upload nginx.conf to server
        # ------------------------------------------------------------------
        remote_nginx = f"{project_dir}/nginx.conf"
        with console.status("  Uploading nginx.conf..."):
            if not scp_to(user, ip, nginx_local, remote_nginx):
                console.print("  [red]✗[/red] Failed to upload nginx.conf")
                raise typer.Exit(1)
        console.print("  [green]✓[/green] nginx.conf uploaded")

        # ------------------------------------------------------------------
        # 8. Reload nginx
        # ------------------------------------------------------------------
        console.print("\n  [bold cyan]→[/bold cyan] Reloading nginx")
        rc = ssh_live(user, ip, f"cd {project_dir} && docker compose exec -T nginx nginx -s reload")
        if rc != 0:
            console.print("  [red]✗[/red] Nginx reload failed")
            raise typer.Exit(1)
        console.print("  [green]✓[/green] Nginx reloaded")

        # ------------------------------------------------------------------
        # 9. Renewal cron — brought up to date; the marker says which line is phoxtail's
        # ------------------------------------------------------------------
        cron_marker = f"phoxtail-ssl-{project_slug}"
        renew_cmd = (
            f"cd {cron_dir} && docker compose run --rm -T --no-deps certbot renew -q"
            f" && docker compose exec -T nginx nginx -s reload"
        )
        cron_entry = f"{_RENEWAL_SCHEDULE} {renew_cmd}  # {cron_marker}"

        cron_success = _install_renewal_cron(user, ip, cron_entry, cron_marker)
        if not cron_success:
            console.print("  [yellow]⚠[/yellow]  Renewal cron is not the current one — renew manually with:")
            console.print(f"  [dim]{renew_cmd}[/dim]")

        # ------------------------------------------------------------------
        # Done
        # ------------------------------------------------------------------
        console.print()
        renewal_line = (
            f"  [dim]Renewal:[/dim]   cron — {_RENEWAL_TIMES}\n"
            if cron_success
            else f"  [dim]Renewal:[/dim]   [yellow]manual[/yellow] — {renew_cmd}\n"
        )
        console.print(
            Panel(
                "[green]HTTPS activated![/green]"
                "\n\n"
                f"  [dim]Site:[/dim]      https://{domain}\n"
                f"  [dim]Cert:[/dim]      /etc/letsencrypt/live/{domain}/\n"
                f"  [dim]Names:[/dim]     {', '.join(names)}\n"
                + renewal_line
                + (
                    "\n  [yellow]Staging cert — run without --staging to issue a trusted cert.[/yellow]"
                    if staging
                    else ""
                ),
                border_style="green",
                expand=False,
            )
        )

    except KeyboardInterrupt:
        console.print("\n[dim]Cancelled.[/dim]")
        raise typer.Exit(0)
