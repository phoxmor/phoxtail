"""Tests for cli.db commands."""

import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
import typer
from rich.console import Console
from typer.testing import CliRunner

from phoxtail.cli.db import (
    app,
    backup_name,
    create,
    prune_backups,
    pull,
    push,
    restore,
    safety_name,
    scan_backups,
)
from phoxtail.cli.utils.backups import PG_DUMP, dump_into

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


STAMP = "2026-12-03_04-14-00"


@pytest.fixture
def stamp():
    """Backups made now are named for STAMP."""
    with patch("phoxtail.cli.db._stamp", return_value=STAMP):
        yield STAMP


def _env(**values):
    """A read_env_value fake: a development .env holding ``values``."""
    values = {"DJANGO_ENV": "development", **values}
    return lambda key, *args: values.get(key)


# ---------------------------------------------------------------------------
# pull
# ---------------------------------------------------------------------------


def _pull():
    return pull(ip="203.0.113.5", user="phoxtail")


class TestPull:
    """Tests for the db pull command.

    Every test patches ``verify_server_identity`` (network) and
    ``Confirm.ask`` (interactive gate) so ``pull`` runs through.
    """

    @pytest.fixture(autouse=True)
    def development_env(self, project_dir):
        (project_dir / ".env").write_text("DJANGO_ENV=development\n")

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    @patch("phoxtail.cli.db.typer.prompt", return_value="secret")
    def test_happy_path_with_superusers(
        self, mock_prompt, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """Full pull: dump, download, backup, restore, hostnames, passwords."""
        mock_run.return_value = _completed()

        # docker_manage for superuser discovery
        mock_manage.return_value = _completed(stdout="some noise\n__SUPERUSERS__:admin@test.com,editor@test.com")

        backups_dir = project_dir / "db-backups"
        dump_path = backups_dir / "remote_pull.sql"

        # Create the dump file so the restore step can open it
        backups_dir.mkdir()
        dump_path.write_text("-- SQL dump")

        _pull()

        # Server identity was checked before anything ran
        mock_verify.assert_called_once_with("phoxtail", "203.0.113.5")

        # SSH dump command
        ssh_call = mock_run.call_args_list[0]
        assert ssh_call[0][0][0] == "ssh"
        assert "pg_dump" in ssh_call[0][0][-1]

        # SCP download
        scp_call = mock_run.call_args_list[1]
        assert scp_call[0][0][0] == "scp"

        # Remote cleanup
        cleanup_call = mock_run.call_args_list[2]
        assert "rm -f" in cleanup_call[0][0][-1]

        # Restore via stdin
        restore_call = mock_run.call_args_list[3]
        restore_args = " ".join(restore_call[0][0])
        assert "DROP SCHEMA public CASCADE" in restore_args

        # Hostname update
        hostname_calls = [c for c in mock_docker_db.call_args_list if "UPDATE wagtailcore_site" in str(c)]
        assert len(hostname_calls) == 1

        # Password reset prompt was called
        mock_prompt.assert_called_once()

        # Dump file cleaned up
        assert not dump_path.exists()

    @patch("phoxtail.cli.db.Confirm.ask", return_value=False)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_declining_confirmation_aborts(self, mock_run, mock_verify, mock_confirm, project_dir):
        """Answering no at the confirmation gate exits cleanly, touching nothing."""
        with pytest.raises(typer.Exit) as exc_info:
            _pull()
        assert exc_info.value.exit_code == 0
        mock_run.assert_not_called()

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_no_superusers_found(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """When no superusers exist, skip password prompt."""
        mock_run.return_value = _completed()
        mock_manage.return_value = _completed(stdout="__SUPERUSERS__:")

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        _pull()

        # No prompt should have been triggered (would error if typer.prompt called)

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env())
    @patch("phoxtail.cli.db.subprocess.run")
    def test_domain_defaults_to_localhost(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """When DOMAIN env var is unset, defaults to 'localhost'."""
        mock_run.return_value = _completed()
        mock_manage.return_value = _completed(stdout="__SUPERUSERS__:")

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        _pull()

        # Hostname update should use 'localhost'
        hostname_call = [c for c in mock_docker_db.call_args_list if "UPDATE wagtailcore_site" in str(c)]
        assert len(hostname_call) == 1
        assert "localhost" in str(hostname_call[0])

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_ssh_failure_exits(self, mock_run, mock_env, mock_docker_db, mock_verify, mock_confirm, project_dir):
        """SSH failure raises typer.Exit."""
        mock_run.side_effect = [
            subprocess.CalledProcessError(1, "ssh", stderr="Connection refused"),
            _completed(),  # remote cleanup
        ]

        with pytest.raises(typer.Exit):
            _pull()

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_safety_backup_failure_stops_before_the_server(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir, capsys
    ):
        """Without a copy of the local database the pull does not replace it,
        and it finds that out before the server dumps or sends anything."""
        mock_docker_db.side_effect = subprocess.CalledProcessError(1, "pg_dump", stderr="db is not running")

        with pytest.raises(typer.Exit) as exc_info:
            _pull()

        assert exc_info.value.exit_code == 1
        mock_docker_db.assert_called_once()
        mock_run.assert_not_called()
        mock_manage.assert_not_called()
        out = capsys.readouterr().out
        assert "db is not running" in out
        assert "Nothing was changed" in out

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_restore_failure_exits(self, mock_run, mock_env, mock_docker_db, mock_verify, mock_confirm, project_dir):
        """Restore failure raises typer.Exit."""
        # SSH + SCP + cleanup succeed, restore fails
        mock_run.side_effect = [
            _completed(),  # ssh dump
            _completed(),  # scp download
            _completed(),  # remote cleanup
            _completed(returncode=1, stderr="restore error"),  # restore
        ]

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        with pytest.raises(typer.Exit):
            _pull()

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_dump_cleanup_on_failure(self, mock_run, mock_env, mock_docker_db, mock_verify, mock_confirm, project_dir):
        """Dump file is cleaned up even when pull fails."""
        mock_run.side_effect = [
            _completed(),  # ssh dump
            _completed(),  # scp download
            _completed(),  # remote cleanup
            _completed(returncode=1, stderr="error"),  # restore
        ]

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        dump_path = backups_dir / "remote_pull.sql"
        dump_path.write_text("-- SQL")

        with pytest.raises(typer.Exit):
            _pull()

        assert not dump_path.exists()

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_failed_download_removes_the_server_dump(
        self, mock_run, mock_env, mock_docker_db, mock_verify, mock_confirm, project_dir
    ):
        """A download that fails still removes the production dump the server made."""
        mock_run.side_effect = [
            _completed(),  # ssh dump
            subprocess.CalledProcessError(1, "scp", stderr="Connection lost"),
            _completed(),  # remote cleanup
        ]

        with pytest.raises(typer.Exit):
            _pull()

        assert mock_run.call_count == 3
        assert mock_run.call_args_list[2][0][0][-1] == "rm -f ~/phoxtail/remote_pull.sql"

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_the_server_dump_is_removed_once(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """After a download the dump is removed right away, and not again when a later step fails."""
        mock_run.side_effect = [
            _completed(),  # ssh dump
            _completed(),  # scp download
            _completed(),  # remote cleanup
            _completed(returncode=1, stderr="restore error"),  # restore
        ]
        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        with pytest.raises(typer.Exit):
            _pull()

        removals = [c for c in mock_run.call_args_list if "rm -f" in c[0][0][-1]]
        assert len(removals) == 1

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="mysite.local"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_custom_domain(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """Custom DOMAIN value is used for hostname update."""
        mock_run.return_value = _completed()
        mock_manage.return_value = _completed(stdout="__SUPERUSERS__:")

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        _pull()

        hostname_call = [c for c in mock_docker_db.call_args_list if "UPDATE wagtailcore_site" in str(c)]
        assert "mysite.local" in str(hostname_call[0])

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run")
    def test_superuser_marker_ignores_noise(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir
    ):
        """Superuser parsing ignores Django shell startup noise."""
        mock_run.return_value = _completed()
        mock_manage.return_value = _completed(stdout="Python 3.11.0\nType 'help'...\n__SUPERUSERS__:admin@test.com")

        backups_dir = project_dir / "db-backups"
        backups_dir.mkdir()
        (backups_dir / "remote_pull.sql").write_text("-- SQL")

        with patch("phoxtail.cli.db.typer.prompt", return_value="pw"):
            _pull()

        # Password set command was issued
        assert mock_manage.call_count == 2  # discovery + password set


# ---------------------------------------------------------------------------
# backup
# ---------------------------------------------------------------------------


class TestPullSafetyCopy:
    """pull keeps the local database it replaces as <slug>_<env>_<stamp>_before-pull.sql."""

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage", return_value=_completed(stdout="__SUPERUSERS__:"))
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run", return_value=_completed())
    def test_safety_copy_is_named_after_the_local_database(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, project_dir, stamp
    ):
        (project_dir / "db-backups").mkdir()
        (project_dir / "db-backups" / "remote_pull.sql").write_text("-- SQL dump")
        pull(ip="203.0.113.5", user="phoxtail")
        assert mock_docker_db.call_args_list[0][0][0] == dump_into(f"phoxtail_development_{stamp}_before-pull.sql")

    @patch("phoxtail.cli.db.Confirm.ask")
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_missing_environment_stops_before_anything(
        self, mock_run, mock_docker_db, mock_verify, mock_confirm, project_dir
    ):
        with pytest.raises(typer.Exit) as exc_info:
            pull(ip="203.0.113.5", user="phoxtail")
        assert exc_info.value.exit_code == 1
        assert not (project_dir / "db-backups").exists()
        mock_verify.assert_not_called()
        mock_confirm.assert_not_called()
        mock_run.assert_not_called()
        mock_docker_db.assert_not_called()


class TestSafetyName:
    def test_named_for_the_time_and_the_step(self, stamp):
        """A backup like any other: the time in its name is its age."""
        assert safety_name("production", "push") == f"phoxtail_production_{stamp}_before-push.sql"
        assert safety_name("development", "restore") == f"phoxtail_development_{stamp}_before-restore.sql"

    @pytest.mark.parametrize("environment", [None, "", "prod_eu", "a;b"])
    def test_environment_must_be_a_plain_word(self, environment):
        with pytest.raises(typer.Exit):
            safety_name(environment, "pull")


# ---------------------------------------------------------------------------
# push
# ---------------------------------------------------------------------------


class TestPush:
    """db push: the server's database is kept as <slug>_<server env>_<stamp>_before-push.sql."""

    IP = "203.0.113.5"

    @pytest.fixture(autouse=True)
    def deploy_env(self, project_dir):
        deploy = project_dir / ".phoxtail" / "deploy"
        deploy.mkdir(parents=True)
        (deploy / ".env").write_text("DOMAIN=example.com\nDJANGO_ENV=staging\n")

    @staticmethod
    def _runs(environment="DJANGO_ENV=production\n", safety=None):
        """subprocess.run results in push's order."""
        return [
            _completed(stdout=environment),  # server's DJANGO_ENV
            _completed(stdout="-- local dump"),  # local pg_dump
            _completed(),  # upload
            safety or _completed(),  # server safety copy
            _completed(),  # server restore
            _completed(),  # hostnames
            _completed(),  # cleanup
        ]

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_happy_path(self, mock_run, mock_verify, mock_confirm, project_dir, stamp):
        mock_run.side_effect = self._runs()
        push(ip=self.IP, user="phoxtail")

        commands = [c[0][0] for c in mock_run.call_args_list]
        # The environment is read from the server's .env, not the stale local deploy copy.
        assert commands[0][-1] == "grep -m1 '^DJANGO_ENV=' ~/phoxtail/.env"
        copy = dump_into(f"phoxtail_production_{stamp}_before-push.sql")
        assert commands[3][-1] == f"cd ~/phoxtail && docker compose exec -T db sh -c '{copy}'"
        # The server is restored only after its copy was taken.
        assert "DROP SCHEMA public CASCADE" in commands[4][-1]
        assert "example.com" in mock_run.call_args_list[5][1]["input"]
        # The copy is kept: only the uploaded dump is cleaned up.
        assert commands[6][-1] == "rm -f ~/phoxtail/db-backups/local_push.sql"

    @patch("phoxtail.cli.db.Confirm.ask")
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_missing_server_environment_stops_before_anything(self, mock_run, mock_verify, mock_confirm, project_dir):
        mock_run.side_effect = [_completed(returncode=1)]
        with pytest.raises(typer.Exit) as exc_info:
            push(ip=self.IP, user="phoxtail")
        assert exc_info.value.exit_code == 1
        mock_confirm.assert_not_called()
        assert mock_run.call_count == 1  # only the env read

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_failed_safety_copy_leaves_the_server_database_alone(
        self, mock_run, mock_verify, mock_confirm, project_dir
    ):
        mock_run.side_effect = self._runs(safety=_completed(returncode=1, stderr="disk full"))
        with pytest.raises(typer.Exit):
            push(ip=self.IP, user="phoxtail")
        commands = [" ".join(c[0][0]) for c in mock_run.call_args_list]
        assert not any("DROP SCHEMA" in c for c in commands)

    @patch("phoxtail.cli.db.Confirm.ask", return_value=False)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_declining_touches_nothing(self, mock_run, mock_verify, mock_confirm, project_dir):
        mock_run.side_effect = self._runs()
        with pytest.raises(typer.Exit) as exc_info:
            push(ip=self.IP, user="phoxtail")
        assert exc_info.value.exit_code == 0
        assert mock_run.call_count == 1  # only the env read


class TestBackupName:
    """A backup is named after the database it holds, not where it was made."""

    def test_slug_environment_and_utc_time(self):
        name = backup_name("production")
        assert re.fullmatch(r"phoxtail_production_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.sql", name)

    def test_time_is_utc(self):
        frozen = datetime(2026, 10, 28, 10, 19, 28, tzinfo=UTC)
        with patch("phoxtail.cli.db.datetime") as mock_datetime:
            mock_datetime.now.return_value = frozen
            assert backup_name("development") == "phoxtail_development_2026-10-28_10-19-28.sql"
        mock_datetime.now.assert_called_once_with(UTC)

    @pytest.mark.parametrize("environment", [None, ""])
    def test_missing_environment_stops(self, environment):
        with pytest.raises(typer.Exit) as exc_info:
            backup_name(environment)
        assert exc_info.value.exit_code == 1

    @pytest.mark.parametrize("environment", ["prod_eu", "prod eu", "x;rm -rf ~", "../production"])
    def test_environment_that_is_not_a_plain_word_stops(self, environment):
        """It lands in a file name and a remote shell command."""
        with pytest.raises(typer.Exit):
            backup_name(environment)


class TestBackup:
    """Tests for the local db backups create."""

    @pytest.fixture
    def env_file(self, project_dir):
        (project_dir / ".env").write_text("DJANGO_ENV=development\n")

    @patch("phoxtail.cli.db.docker_db")
    def test_backup_success(self, mock_docker_db, env_file):
        mock_docker_db.return_value = _completed()
        create(ip=None)
        mock_docker_db.assert_called_once()
        command = mock_docker_db.call_args[0][0]
        name = re.search(r"phoxtail_development_[\d_-]+\.sql", command)[0]
        assert command == dump_into(name)


class TestDumpInto:
    """A file under a backup's name is only ever a complete dump."""

    def test_dumps_to_partial_then_renames(self):
        name = "phoxtail_production_2026-10-28_10-19-28.sql"
        partial = f"/db-backups/{name}.partial"
        assert dump_into(name) == (
            f"{PG_DUMP} > {partial} && test -s {partial} && mv {partial} /db-backups/{name}"
            f" || {{ rm -f {partial}; exit 1; }}"
        )

    @pytest.mark.parametrize(
        ("dump", "leaves"),
        [
            ("echo '-- dump'", ["x.sql"]),  # success: only the named file
            ("true", []),  # empty dump: nothing
            ("{ echo partial; false; }", []),  # wrote data, then failed: nothing
        ],
    )
    def test_shell_behaviour(self, tmp_path, dump, leaves):
        """Run the real shell against a scratch folder standing in for /db-backups."""
        backups = tmp_path / "db-backups"
        backups.mkdir()
        script = dump_into("x.sql").replace(PG_DUMP, dump).replace("/db-backups", str(backups))
        result = subprocess.run(["sh", "-c", script], capture_output=True)
        assert (result.returncode == 0) == bool(leaves)
        assert sorted(p.name for p in backups.iterdir()) == leaves

    @patch("phoxtail.cli.db.docker_db")
    def test_quoted_environment_is_read(self, mock_docker_db, project_dir):
        (project_dir / ".env").write_text('DJANGO_ENV="development"\n')
        mock_docker_db.return_value = _completed()
        create(ip=None)
        assert "/db-backups/phoxtail_development_" in mock_docker_db.call_args[0][0]

    @patch("phoxtail.cli.db.docker_db")
    def test_missing_environment_dumps_nothing(self, mock_docker_db, project_dir):
        with pytest.raises(typer.Exit) as exc_info:
            create(ip=None)
        assert exc_info.value.exit_code == 1
        mock_docker_db.assert_not_called()

    @patch("phoxtail.cli.db.docker_db")
    def test_backup_failure_exits(self, mock_docker_db, env_file):
        mock_docker_db.side_effect = subprocess.CalledProcessError(1, "pg_dump", stderr="no db")
        with pytest.raises(typer.Exit):
            create(ip=None)


class TestBackupRemote:
    """Tests for db backups create <ip>: dump on the server, keep it there, copy it here."""

    IP = "203.0.113.5"

    def _run(self, environment="DJANGO_ENV=production\n", dump=None, download=None):
        """subprocess.run fake: env read, server dump, download, in that order.

        A successful download writes the file scp was told to write.
        """

        def scp(cmd, **kwargs):
            if download is not None:
                Path(cmd[-1]).write_text("-- half a dump")
                return download
            Path(cmd[-1]).write_text("-- dump")
            return _completed()

        steps = iter([lambda cmd, **kw: _completed(stdout=environment), lambda cmd, **kw: dump or _completed(), scp])
        return lambda cmd, **kwargs: next(steps)(cmd, **kwargs)

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_happy_path(self, mock_run, mock_verify, project_dir):
        mock_run.side_effect = self._run()
        create(ip=self.IP, user="phoxtail")

        mock_verify.assert_called_once_with("phoxtail", self.IP)
        env_call, dump_call, scp_call = (c[0][0] for c in mock_run.call_args_list)

        # The environment comes from the server's own .env.
        assert env_call[0] == "ssh"
        assert env_call[-1] == "grep -m1 '^DJANGO_ENV=' ~/phoxtail/.env"
        # ssh must not swallow the answer meant for a prompt that follows.
        assert mock_run.call_args_list[0][1]["stdin"] is subprocess.DEVNULL

        # The dump is written into the server's db-backups and checked non-empty.
        assert dump_call[0] == "ssh"
        assert dump_call[-2] == "phoxtail@203.0.113.5"
        name = re.search(r"phoxtail_production_[\d_-]+\.sql", dump_call[-1])[0]
        assert dump_call[-1] == f"cd ~/phoxtail && docker compose exec -T db sh -c '{dump_into(name)}'"

        # The same file is downloaded under a .partial name, then renamed.
        assert scp_call[0] == "scp"
        assert scp_call[-2] == f"phoxtail@203.0.113.5:~/phoxtail/db-backups/{name}"
        assert scp_call[-1] == str(project_dir / "db-backups" / f"{name}.partial")
        assert sorted(p.name for p in (project_dir / "db-backups").iterdir()) == [name]

        # Nothing is deleted on either side, except a failed dump's .partial.
        removals = re.findall(r"rm -f (\S+);", " ".join(" ".join(c[0][0]) for c in mock_run.call_args_list))
        assert removals == [f"/db-backups/{name}.partial"]

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_environment_is_the_servers_not_the_local_one(self, mock_run, mock_verify, project_dir):
        """A stale local deploy .env must not name the server's backup."""
        (project_dir / ".env").write_text("DJANGO_ENV=development\n")
        deploy = project_dir / ".phoxtail" / "deploy"
        deploy.mkdir(parents=True)
        (deploy / ".env").write_text("DJANGO_ENV=staging\n")
        mock_run.side_effect = self._run(environment="DJANGO_ENV='production'\n")

        create(ip=self.IP, user="phoxtail")

        assert "/db-backups/phoxtail_production_" in mock_run.call_args_list[1][0][0][-1]

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_custom_user(self, mock_run, mock_verify, project_dir):
        mock_run.side_effect = self._run()
        create(ip=self.IP, user="deploy")
        mock_verify.assert_called_once_with("deploy", self.IP)
        assert all("deploy@203.0.113.5" in " ".join(c[0][0]) for c in mock_run.call_args_list)

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_missing_server_environment_dumps_nothing(self, mock_run, mock_verify, project_dir):
        mock_run.side_effect = [_completed(returncode=1, stdout="")]
        with pytest.raises(typer.Exit) as exc_info:
            create(ip=self.IP, user="phoxtail")
        assert exc_info.value.exit_code == 1
        assert mock_run.call_count == 1  # only the env read

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_dump_failure_downloads_nothing(self, mock_run, mock_verify, project_dir):
        mock_run.side_effect = self._run(dump=_completed(returncode=1, stderr="no such service: db"))
        with pytest.raises(typer.Exit) as exc_info:
            create(ip=self.IP, user="phoxtail")
        assert exc_info.value.exit_code == 1
        assert mock_run.call_count == 2  # no scp

    @patch("phoxtail.cli.db.console.print")
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_download_failure_points_at_the_server_copy(self, mock_run, mock_verify, mock_print, project_dir):
        mock_run.side_effect = self._run(download=_completed(returncode=1, stderr="Permission denied"))
        with pytest.raises(typer.Exit) as exc_info:
            create(ip=self.IP, user="phoxtail")
        assert exc_info.value.exit_code == 1
        message = mock_print.call_args[0][0]
        assert "Permission denied" in message
        assert "safe on the server: ~/phoxtail/db-backups/phoxtail_production_" in message
        # The half-written download is gone; nothing carries a backup's name.
        assert list((project_dir / "db-backups").iterdir()) == []

    @pytest.mark.parametrize(
        ("returncode", "reason"),
        [(255, "could not reach the server"), (2, "cannot read ~/phoxtail/.env")],
    )
    @patch("phoxtail.cli.utils.backups.console.print")
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_environment_read_failure_is_named(
        self, mock_run, mock_verify, mock_print, project_dir, returncode, reason
    ):
        """Not reported as "DJANGO_ENV is not set" when the read itself failed."""
        mock_run.side_effect = [_completed(returncode=returncode, stderr="boom")]
        with pytest.raises(typer.Exit):
            create(ip=self.IP, user="phoxtail")
        assert mock_print.call_args[0][0] == f"[red]Error:[/red] {reason}: boom"
        assert mock_run.call_count == 1

    @patch("phoxtail.cli.db.subprocess.run")
    @patch("phoxtail.cli.db.verify_server_identity", side_effect=typer.Exit(1))
    def test_wrong_server_touches_nothing(self, mock_verify, mock_run, project_dir):
        with pytest.raises(typer.Exit):
            create(ip=self.IP, user="phoxtail")
        mock_run.assert_not_called()


class TestBackupCommandLine:
    """Through Typer: the IP is optional and --user defaults to phoxtail."""

    @patch("phoxtail.cli.db._backup_remote")
    @patch("phoxtail.cli.db._backup_local")
    def test_no_ip_backs_up_locally(self, mock_local, mock_remote):
        result = CliRunner().invoke(app, ["backups", "create"])
        assert result.exit_code == 0, result.output
        mock_local.assert_called_once_with()
        mock_remote.assert_not_called()

    @patch("phoxtail.cli.db._backup_remote")
    @patch("phoxtail.cli.db._backup_local")
    def test_ip_backs_up_the_server(self, mock_local, mock_remote):
        result = CliRunner().invoke(app, ["backups", "create", "203.0.113.5"])
        assert result.exit_code == 0, result.output
        mock_remote.assert_called_once_with("203.0.113.5", "phoxtail")
        mock_local.assert_not_called()

    @patch("phoxtail.cli.db._backup_remote")
    def test_user_option(self, mock_remote):
        result = CliRunner().invoke(app, ["backups", "create", "203.0.113.5", "-u", "deploy"])
        assert result.exit_code == 0, result.output
        mock_remote.assert_called_once_with("203.0.113.5", "deploy")


# ---------------------------------------------------------------------------
# restore
# ---------------------------------------------------------------------------


class TestRestore:
    """Tests for the db restore command."""

    @pytest.fixture(autouse=True)
    def development_env(self, project_dir):
        (project_dir / ".env").write_text("DJANGO_ENV=development\n")

    @patch("phoxtail.cli.db.docker_db")
    @patch("rich.prompt.Confirm.ask", return_value=True)
    def test_restore_success(self, mock_confirm, mock_docker_db, stamp):
        mock_docker_db.return_value = _completed()
        restore(backup_file="2026-03-15_12-00-00.sql")

        assert mock_docker_db.call_count == 2  # safety backup + restore
        assert mock_docker_db.call_args_list[0][0][0] == dump_into(f"phoxtail_development_{stamp}_before-restore.sql")
        # Restore command references the backup file
        restore_call = mock_docker_db.call_args_list[1][0][0]
        assert "2026-03-15_12-00-00.sql" in restore_call

    @patch("phoxtail.cli.db.docker_db")
    @patch("rich.prompt.Confirm.ask", return_value=False)
    def test_restore_cancelled(self, mock_confirm, mock_docker_db):
        with pytest.raises(typer.Exit) as exc_info:
            restore(backup_file="backup.sql")
        assert exc_info.value.exit_code == 0
        mock_docker_db.assert_not_called()

    @patch("phoxtail.cli.db.docker_db")
    @patch("rich.prompt.Confirm.ask", return_value=True)
    def test_restore_failure_exits(self, mock_confirm, mock_docker_db):
        mock_docker_db.side_effect = [
            _completed(),  # safety backup succeeds
            subprocess.CalledProcessError(1, "psql", stderr="restore error"),
        ]
        with pytest.raises(typer.Exit):
            restore(backup_file="backup.sql")

    @patch("phoxtail.cli.db.docker_db")
    @patch("rich.prompt.Confirm.ask")
    def test_missing_environment_stops_before_anything(self, mock_confirm, mock_docker_db, project_dir):
        (project_dir / ".env").write_text("DOMAIN=localhost\n")
        with pytest.raises(typer.Exit) as exc_info:
            restore(backup_file="backup.sql")
        assert exc_info.value.exit_code == 1
        mock_confirm.assert_not_called()
        mock_docker_db.assert_not_called()

    @patch("phoxtail.cli.db.docker_db")
    @patch("rich.prompt.Confirm.ask", return_value=True)
    def test_an_earlier_safety_copy_restores(self, mock_confirm, mock_docker_db, stamp):
        """The copy taken first is named for now, so it never overwrites the file restored."""
        mock_docker_db.return_value = _completed()
        earlier = "phoxtail_development_2026-12-01_10-00-00_before-restore.sql"
        restore(backup_file=earlier)
        assert mock_docker_db.call_args_list[0][0][0] == dump_into(f"phoxtail_development_{stamp}_before-restore.sql")
        assert f"/db-backups/{earlier}" in mock_docker_db.call_args_list[1][0][0]


# ---------------------------------------------------------------------------
# backups prune
# ---------------------------------------------------------------------------


def _ago(days: float) -> str:
    """The stamp a backup made *days* days ago carries."""
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%d_%H-%M-%S")


class TestPruneBackups:
    """prune_backups: this project's backups older than the period go; nothing else is touched."""

    @pytest.fixture
    def backups(self, project_dir):
        folder = project_dir / "db-backups"
        folder.mkdir()
        return folder

    @staticmethod
    def _make(folder: Path, *names: str) -> None:
        for name in names:
            (folder / name).write_text("-- dump")

    def test_deletes_only_what_is_older_than_the_period(self, backups):
        old, recent = f"phoxtail_production_{_ago(31)}.sql", f"phoxtail_production_{_ago(29)}.sql"
        self._make(backups, old, recent)
        pruned = prune_backups(backups, 30)
        assert [b.path.name for b in pruned.deleted] == [old]
        assert sorted(p.name for p in backups.iterdir()) == [recent]

    def test_zero_days_deletes_them_all(self, backups):
        names = [f"phoxtail_production_{_ago(1 / 24)}.sql", f"phoxtail_development_{_ago(5)}_before-pull.sql"]
        self._make(backups, *names, "pre-demo.sql.gz")
        pruned = prune_backups(backups, 0)
        assert sorted(b.path.name for b in pruned.deleted) == sorted(names)
        assert [p.name for p in backups.iterdir()] == ["pre-demo.sql.gz"]

    def test_age_is_the_time_in_the_name_not_the_files_date(self, backups):
        """A copy or a touch makes a file look new; its name does not change."""
        old, recent = f"phoxtail_development_{_ago(40)}.sql", f"phoxtail_development_{_ago(1)}.sql"
        self._make(backups, old, recent)
        long_ago = (datetime.now(UTC) - timedelta(days=400)).timestamp()
        os.utime(backups / recent, (long_ago, long_ago))
        prune_backups(backups, 30)
        assert sorted(p.name for p in backups.iterdir()) == [recent]

    def test_safety_copies_and_unfinished_dumps_age_the_same_way(self, backups):
        names = [
            f"phoxtail_production_{_ago(31)}_before-push.sql",
            f"phoxtail_development_{_ago(31)}_before-pull.sql",
            f"phoxtail_development_{_ago(31)}.sql.partial",
            f"phoxtail_development_{_ago(31)}_before-restore.sql.partial",
        ]
        self._make(backups, *names)
        pruned = prune_backups(backups, 30)
        assert {b.path.name: b.kind for b in pruned.deleted} == {
            names[0]: "before push",
            names[1]: "before pull",
            names[2]: "unfinished",
            names[3]: "unfinished",
        }
        assert list(backups.iterdir()) == []

    def test_files_it_does_not_recognise_are_left(self, backups):
        others = [
            "2026-08-12_15-43-14.sql",  # before backups were named for their project
            "phoxtail_development_before-pull.sql",  # a safety copy from before it carried a time
            "pre-demo-2026-11-25.sql.gz",
            "remote_pull.sql",
            f"other_production_{_ago(90)}.sql",  # another project's
            f"phoxtail_production_{_ago(90)}.sql.gz",
            f"phoxtail_prod_eu_{_ago(90)}.sql",
        ]
        self._make(backups, *others)
        (backups / "kept-by-hand").mkdir()
        assert sorted(p.name for p in scan_backups(backups).unmanaged) == sorted([*others, "kept-by-hand"])
        pruned = prune_backups(backups, 0)
        assert pruned.deleted == []
        assert len(list(backups.iterdir())) == len(others) + 1

    def test_an_impossible_date_is_left_alone(self, backups):
        """Shaped like a backup's name, but no such day: not one of its backups."""
        name = "phoxtail_production_2026-13-40_10-00-00.sql"
        self._make(backups, name)
        assert [p.name for p in scan_backups(backups).unmanaged] == [name]
        prune_backups(backups, 0)
        assert (backups / name).exists()

    def test_a_file_that_cannot_be_deleted_does_not_stop_the_rest(self, backups):
        stuck, other = f"phoxtail_production_{_ago(32)}.sql", f"phoxtail_production_{_ago(31)}.sql"
        self._make(backups, stuck, other)
        real_unlink = Path.unlink

        def unlink(path, missing_ok=False):
            if path.name == stuck:
                raise PermissionError(13, "Permission denied")
            real_unlink(path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", unlink):
            pruned = prune_backups(backups, 30)
        assert [b.path.name for b in pruned.deleted] == [other]
        assert [(b.path.name, reason) for b, reason in pruned.failed] == [(stuck, "Permission denied")]
        assert sorted(p.name for p in backups.iterdir()) == [stuck]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root deletes in a read-only folder")
    def test_a_read_only_folder_records_why(self, backups):
        """The real error, from the file system."""
        old = f"phoxtail_production_{_ago(31)}.sql"
        self._make(backups, old)
        backups.chmod(0o555)
        try:
            pruned = prune_backups(backups, 30)
        finally:
            backups.chmod(0o755)
        assert [(b.path.name, reason) for b, reason in pruned.failed] == [(old, "Permission denied")]
        assert (backups / old).exists()

    def test_dry_run_deletes_nothing(self, backups):
        old = f"phoxtail_production_{_ago(31)}.sql"
        self._make(backups, old)
        pruned = prune_backups(backups, 30, dry_run=True)
        assert [b.path.name for b in pruned.deleted] == [old]
        assert (backups / old).exists()

    def test_no_folder_is_nothing_to_prune(self, project_dir):
        pruned = prune_backups(project_dir / "db-backups", 30)
        assert (pruned.deleted, pruned.failed) == ([], [])


class TestPruneCommand:
    """phoxtail db backups prune: the report, and --days / --dry-run."""

    @pytest.fixture
    def backups(self, project_dir):
        folder = project_dir / "db-backups"
        folder.mkdir()
        self.old = f"phoxtail_production_{_ago(45)}.sql"
        self.recent = f"phoxtail_production_{_ago(10)}.sql"
        for name in (self.old, self.recent, "pre-demo.sql.gz"):
            (folder / name).write_text("-- dump")
        return folder

    def _invoke(self, *args):
        return CliRunner().invoke(app, ["backups", "prune", *args], env={"COLUMNS": "200"})

    def test_dry_run_reports_and_keeps_everything(self, backups):
        result = self._invoke("--dry-run")
        assert result.exit_code == 0, result.output
        assert "Would delete" in result.output
        assert self.old in result.output
        assert "1 backup older than 30 days (7 B) would be deleted." in result.output
        # Only what it would do: the rest is `db backups list`'s.
        assert self.recent not in result.output
        assert "pre-demo.sql.gz" not in result.output
        assert len(list(backups.iterdir())) == 3

    def test_deletes_and_says_so(self, backups):
        result = self._invoke()
        assert result.exit_code == 0, result.output
        assert "1 backup older than 30 days (7 B) was deleted." in result.output
        assert sorted(p.name for p in backups.iterdir()) == sorted(["pre-demo.sql.gz", self.recent])

    def test_off_a_terminal_each_name_stays_on_one_line(self, backups):
        """The nightly job writes to the journal at 80 columns or less: a name must stay searchable."""
        safety = f"phoxtail_production_{_ago(40)}_before-restore.sql"
        (backups / safety).write_text("-- dump")
        result = CliRunner().invoke(app, ["backups", "prune", "--dry-run"], env={"COLUMNS": "40"})
        assert result.exit_code == 0, result.output
        assert f"  {safety}  before restore, 40 days, 7 B" in result.output.splitlines()

    def test_in_a_terminal_it_is_a_table(self, backups):
        out = StringIO()
        with patch("phoxtail.cli.db.console", Console(force_terminal=True, width=200, file=out)):
            result = self._invoke("--dry-run")
        assert result.exit_code == 0, result.output
        text = out.getvalue()
        assert "Would delete" in text
        assert "┏" in text and "Name" in text
        assert self.old in text

    def test_days(self, backups):
        result = self._invoke("--days", "60")
        assert result.exit_code == 0, result.output
        assert "No backups older than 60 days." in result.output
        assert len(list(backups.iterdir())) == 3

    def test_zero_days_deletes_every_backup(self, backups):
        result = self._invoke("--days", "0")
        assert result.exit_code == 0, result.output
        assert "2 backups older than 0 days (14 B) were deleted." in result.output
        assert [p.name for p in backups.iterdir()] == ["pre-demo.sql.gz"]

    def test_days_cannot_be_negative(self, backups):
        assert self._invoke("--days", "-1").exit_code == 2
        assert len(list(backups.iterdir())) == 3

    def test_a_failed_delete_is_named_and_fails_the_run(self, backups):
        """The nightly job's journal must show it."""
        real_unlink = Path.unlink

        def unlink(path, missing_ok=False):
            if path.name == self.old:
                raise PermissionError(13, "Permission denied")
            real_unlink(path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", unlink):
            result = self._invoke()
        assert result.exit_code == 1
        assert f"Could not delete {self.old}: Permission denied" in result.output
        assert "No backups older than" not in result.output
        assert (backups / self.old).exists()


class TestListCommand:
    """phoxtail db backups list: every file in db-backups/, and which ones prune manages."""

    @pytest.fixture
    def backups(self, project_dir):
        folder = project_dir / "db-backups"
        folder.mkdir()
        self.made = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)
        self.backup = f"phoxtail_production_{self.made.strftime('%Y-%m-%d_%H-%M-%S')}_before-push.sql"
        (folder / self.backup).write_text("-- dump")
        (folder / "pre-demo.sql.gz").write_text("gz")
        (folder / "old-exports").mkdir()
        return folder

    def test_json(self, backups):
        result = CliRunner().invoke(app, ["backups", "list", "--json"])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output) == [
            {"name": self.backup, "kind": "before push", "made": self.made.isoformat(), "size": 7, "managed": True},
            {"name": "old-exports", "kind": None, "made": None, "size": None, "managed": False},
            {"name": "pre-demo.sql.gz", "kind": None, "made": None, "size": 2, "managed": False},
        ]

    def test_one_list_for_every_file(self, backups):
        result = CliRunner().invoke(app, ["backups", "list"], env={"COLUMNS": "40"})
        assert result.exit_code == 0, result.output
        lines = result.output.splitlines()
        assert f"  {self.backup}  before push, 3 days, 7 B" in lines
        assert "  old-exports/  not managed" in lines
        assert "  pre-demo.sql.gz  not managed, 2 B" in lines

    def test_no_files(self, project_dir):
        result = CliRunner().invoke(app, ["backups", "list"])
        assert result.exit_code == 0
        assert "No files in db-backups/." in result.output


class TestOldBackupsNoticed:
    """A backup or a pull names the local backups past 30 days, and deletes none of them."""

    @pytest.fixture
    def old(self, project_dir):
        (project_dir / ".env").write_text("DJANGO_ENV=development\n")
        (project_dir / "db-backups").mkdir()
        old = project_dir / "db-backups" / f"phoxtail_development_{_ago(31)}.sql"
        old.write_text("-- dump")
        return old

    @patch("phoxtail.cli.db.docker_db")
    def test_after_a_local_backup(self, mock_docker_db, old, capsys):
        create(ip=None)
        assert old.exists()
        assert "1 local backup older than 30 days: phoxtail db backups prune deletes it." in capsys.readouterr().out

    @patch("phoxtail.cli.db.docker_db")
    def test_nothing_said_when_none_is_old(self, mock_docker_db, old, capsys):
        old.unlink()
        create(ip=None)
        assert "older than" not in capsys.readouterr().out

    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.subprocess.run")
    def test_after_a_server_backup_it_counts_the_local_ones(self, mock_run, mock_verify, old, capsys):
        """The server's folder is the nightly job's; the line is about the laptop's."""
        mock_run.side_effect = [
            _completed(stdout="DJANGO_ENV=production\n"),  # the server's environment
            _completed(),  # dump
            _completed(),  # download
        ]
        with patch("pathlib.Path.replace"):
            create(ip="203.0.113.5", user="phoxtail")
        assert old.exists()
        assert "1 local backup older than 30 days" in capsys.readouterr().out

    @patch("phoxtail.cli.db.Confirm.ask", return_value=True)
    @patch("phoxtail.cli.db.verify_server_identity")
    @patch("phoxtail.cli.db.docker_manage", return_value=_completed(stdout="__SUPERUSERS__:"))
    @patch("phoxtail.cli.db.docker_db")
    @patch("phoxtail.cli.db.read_env_value", side_effect=_env(DOMAIN="localhost"))
    @patch("phoxtail.cli.db.subprocess.run", return_value=_completed())
    def test_after_a_pull(
        self, mock_run, mock_env, mock_docker_db, mock_manage, mock_verify, mock_confirm, old, capsys
    ):
        (old.parent / "remote_pull.sql").write_text("-- SQL dump")
        pull(ip="203.0.113.5", user="phoxtail")
        assert old.exists()
        assert "1 local backup older than 30 days" in capsys.readouterr().out
