"""Manage remote servers for Phoxtail projects."""

import typer

app = typer.Typer(help="Manage remote servers for Phoxtail projects.")


def _register_commands() -> None:
    # Nested verb groups
    from phoxtail.cli.server.backups import app as backups_app
    from phoxtail.cli.server.logs import app as logs_app

    app.add_typer(backups_app, name="backups")
    app.add_typer(logs_app, name="logs")

    # Flat verbs
    from phoxtail.cli.server.deploy import deploy
    from phoxtail.cli.server.provision import provision
    from phoxtail.cli.server.ssl import ssl

    app.command("provision")(provision)
    app.command("deploy")(deploy)
    app.command("ssl")(ssl)


_register_commands()
