"""`server backups setup` and deploy's check of the nightly backup line, against a stand-in crontab."""

import os
import re
import subprocess
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from phoxtail.cli.db import scan_backups
from phoxtail.cli.server import app
from phoxtail.cli.server.backups import check_nightly_backups, cron_line
from phoxtail.cli.utils.backups import STAMP

SSL_LINE = (
    "14 3,15 * * * cd $HOME/phoxtail && docker compose run --rm -T --no-deps certbot renew -q  # phoxtail-ssl-phoxtail"
)


class Server:
    """Runs the commands meant for the server in a local shell.

    ``crontab`` is a stand-in that keeps the table in a file; ``docker``
    answers the image check: a new image has the command, an old one exits 2
    as a phoxtail without it does, and a broken one fails another way.
    """

    def __init__(self, tmp_path, *, crontab: str = "", image: str = "new", deployed: bool = True):
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.table = tmp_path / "crontab"
        self.table.write_text(crontab)
        # Like crontab, it reads the whole new table before replacing the old one.
        (bin_dir / "crontab").write_text(
            '#!/bin/sh\nif [ "$1" = "-l" ]; then cat "$TABLE"; else cat > "$TABLE.new"; mv "$TABLE.new" "$TABLE"; fi\n'
        )
        answer = {
            "new": "exit 0",
            "old": "echo '│ No such command' >&2; exit 2",
            "broken": "echo 'no such service: web' >&2; exit 1",
        }
        (bin_dir / "docker").write_text(f"#!/bin/sh\n{answer[image]}\n")
        for tool in bin_dir.iterdir():
            tool.chmod(0o755)
        home = self.home = tmp_path / "home"
        (home / "phoxtail").mkdir(parents=True)
        if deployed:
            (home / "phoxtail" / "docker-compose.yaml").write_text("services: {}\n")
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "TABLE": str(self.table),
            "HOME": str(home),
        }
        self.commands: list[str] = []

    def run(self, user, ip, command):
        self.commands.append(command)
        return subprocess.run(["sh", "-c", command], env=self.env, capture_output=True, text=True)

    def check(self, user, ip, command):
        return self.run(user, ip, command).returncode == 0

    @property
    def lines(self) -> list[str]:
        return self.table.read_text().splitlines()


@pytest.fixture
def server(tmp_path):
    started = []

    def start(*, environment: str | None = "production", **kwargs) -> Server:
        fake = Server(tmp_path, **kwargs)
        # The server's own .env, read by setup; None leaves DJANGO_ENV out.
        setting = "" if environment is None else f"DJANGO_ENV={environment}\n"
        (fake.home / "phoxtail" / ".env").write_text(f"DOMAIN=example.com\n{setting}")
        for target, side_effect in (("ssh_run", fake.run), ("ssh_check", fake.check)):
            started.append(patch(f"phoxtail.cli.server.backups.{target}", side_effect=side_effect))
        started.append(patch("phoxtail.cli.server.backups.verify_server_identity"))
        started.append(patch("phoxtail.cli.server.backups.tools.require"))
        for p in started:
            p.start()
        return fake

    yield start
    for p in started:
        p.stop()


def test_the_line():
    """Each night: a dump into the server's folder, then a prune in the site's own image, both into the journal."""
    line = cron_line("mysite", "mysite_production", 30)
    assert line.startswith(
        "14 4 * * * cd $HOME/mysite && { docker compose exec -T db sh -c 'n=mysite_production_$(date"
    )
    assert line.endswith(
        "; docker compose run --rm -T --no-deps --pull never"
        " -v ./db-backups:/app/db-backups web phoxtail db backups prune --days 30;"
        " } 2>&1 | systemd-cat -t phoxtail-backups-mysite  # phoxtail-backups-mysite"
    )
    # Cron ends the command at a bare %: every one is escaped.
    assert re.search(r"(?<!\\)%", line) is None


def test_the_stamp_is_the_one_prune_reads():
    """The time the shell writes is the time prune parses, once cron unescapes it."""
    assert f"date -u +{STAMP}" in cron_line("mysite", "mysite_production", 30).replace("\\%", "%")


class TestTheNightlyDump:
    """The dump the line runs in the db container, run here by sh against a stand-in pg_dump."""

    @staticmethod
    def _run(tmp_path, pg_dump: str):
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "pg_dump").write_text(f"#!/bin/sh\n{pg_dump}\n")
        (bin_dir / "pg_dump").chmod(0o755)
        folder = tmp_path / "db-backups"
        folder.mkdir()
        line = cron_line("phoxtail", "phoxtail_production", 30).replace("\\%", "%")  # as cron hands it on
        script = re.search(r"sh -c '([^']*)'", line)[1].replace("/db-backups", str(folder))
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "POSTGRES_USER": "u", "POSTGRES_DB": "d"}
        result = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True)
        return result, folder

    def test_a_whole_dump_is_a_backup_prune_manages(self, tmp_path, project_dir):
        result, folder = self._run(tmp_path, "echo '-- dump'")
        assert result.returncode == 0, result.stderr
        found = scan_backups(folder)
        assert [b.kind for b in found.backups] == ["backup"]
        assert found.unmanaged == []

    def test_a_failed_dump_leaves_nothing(self, tmp_path, project_dir):
        result, folder = self._run(tmp_path, "exit 1")
        assert result.returncode == 1
        assert list(folder.iterdir()) == []


class TestDeploy:
    """Deploy only checks: it names a server with no nightly backups, and writes nothing."""

    def test_a_missing_line_is_named(self, server, capsys):
        fake = server(crontab=SSL_LINE + "\n")
        check_nightly_backups("u", "203.0.113.5", "phoxtail")
        assert "no nightly database backups" in capsys.readouterr().out
        assert fake.lines == [SSL_LINE]
        assert not any("| crontab -" in c or "docker" in c for c in fake.commands)

    def test_a_line_in_place_says_nothing(self, server, capsys):
        server(crontab=f"{SSL_LINE}\n{cron_line('phoxtail', 'phoxtail_production', 90)}\n")
        check_nightly_backups("u", "203.0.113.5", "phoxtail")
        assert capsys.readouterr().out == ""

    def test_a_line_on_an_image_without_the_command_is_named(self, server, capsys):
        """A rollback to an older image keeps the line; the job would fail every night, unseen."""
        fake = server(crontab=f"{cron_line('phoxtail', 'phoxtail_production', 30)}\n", image="old")
        check_nightly_backups("u", "203.0.113.5", "phoxtail")
        out = capsys.readouterr().out
        assert "cannot be pruned" in out and "Release and deploy" in out
        assert fake.lines == [cron_line("phoxtail", "phoxtail_production", 30)]

    def test_an_unread_crontab_is_not_called_missing(self, capsys):
        """ssh failing is not the same as the line missing."""
        failed = subprocess.CompletedProcess([], 255, stdout="", stderr="Connection reset")
        with patch("phoxtail.cli.server.backups.ssh_run", return_value=failed):
            check_nightly_backups("u", "203.0.113.5", "phoxtail")
        out = capsys.readouterr().out
        assert "Could not read the crontab" in out
        assert "no nightly" not in out

    def test_another_projects_line_is_not_this_ones(self, server, capsys):
        server(crontab=cron_line("other", "other_production", 30) + "\n")
        check_nightly_backups("u", "203.0.113.5", "phoxtail")
        assert "no nightly database backups" in capsys.readouterr().out


class TestSetup:
    """`server backups setup <ip> [--days N]`: writes the period, 30 when omitted."""

    def _invoke(self, *args):
        return CliRunner().invoke(app, ["backups", "setup", "203.0.113.5", *args])

    def test_days_replace_the_period(self, server):
        fake = server(crontab=f"{cron_line('phoxtail', 'phoxtail_production', 30)}\n{SSL_LINE}\n")
        result = self._invoke("--days", "90")
        assert result.exit_code == 0, result.output
        assert "A backup every night, each kept 90 days" in result.output
        assert fake.lines == [SSL_LINE, cron_line("phoxtail", "phoxtail_production", 90)]

    def test_without_days_it_is_30_again(self, server):
        fake = server(crontab=f"{cron_line('phoxtail', 'phoxtail_production', 90)}\n")
        result = self._invoke()
        assert result.exit_code == 0, result.output
        assert fake.lines == [cron_line("phoxtail", "phoxtail_production", 30)]

    def test_a_missing_line_is_added_beside_the_others(self, server):
        other = cron_line("other", "other_production", 90)
        fake = server(crontab=f"{SSL_LINE}\n{other}\n")
        result = self._invoke()
        assert result.exit_code == 0, result.output
        assert "A backup every night, each kept 30 days" in result.output
        assert fake.lines == [SSL_LINE, other, cron_line("phoxtail", "phoxtail_production", 30)]

    def test_the_same_line_is_not_written_again(self, server):
        fake = server(crontab=f"{cron_line('phoxtail', 'phoxtail_production', 30)}\n")
        result = self._invoke()
        assert result.exit_code == 0, result.output
        assert not any("| crontab -" in c for c in fake.commands)

    def test_a_line_written_another_way_is_replaced(self, server):
        odd = "0 4 * * * echo pruned  # phoxtail-backups-phoxtail"
        fake = server(crontab=f"{odd}\n")
        result = self._invoke("--days", "7")
        assert result.exit_code == 0, result.output
        assert fake.lines == [cron_line("phoxtail", "phoxtail_production", 7)]

    def test_refused_where_the_project_is_not_deployed(self, server):
        fake = server(deployed=False)
        result = self._invoke("--days", "90")
        assert result.exit_code == 1
        assert "not deployed" in result.output
        assert fake.lines == []

    def test_fails_on_an_image_without_the_command(self, server):
        fake = server(image="old")
        result = self._invoke()
        assert result.exit_code == 1
        assert "Release and deploy" in result.output
        assert fake.lines == []

    def test_fails_when_the_image_cannot_be_checked(self, server):
        fake = server(image="broken")
        result = self._invoke()
        assert result.exit_code == 1
        assert "no such service: web" in result.output
        assert fake.lines == []

    def test_the_name_carries_the_servers_environment(self, server):
        fake = server(environment="staging")
        result = self._invoke()
        assert result.exit_code == 0, result.output
        assert fake.lines == [cron_line("phoxtail", "phoxtail_staging", 30)]

    @pytest.mark.parametrize("environment", [None, "prod_eu"])
    def test_no_line_without_a_plain_environment(self, server, environment):
        """A backup must say which environment it holds; an unnamed one is not written."""
        fake = server(environment=environment)
        result = self._invoke()
        assert result.exit_code == 1
        assert "DJANGO_ENV" in result.output
        assert fake.lines == []

    def test_no_line_without_the_servers_env_file(self, server):
        fake = server()
        (fake.home / "phoxtail" / ".env").unlink()
        result = self._invoke()
        assert result.exit_code == 1
        assert "cannot read ~/phoxtail/.env" in result.output
        assert fake.lines == []

    def test_days_must_be_positive(self, server):
        fake = server()
        assert self._invoke("--days", "0").exit_code == 2
        assert fake.commands == []
