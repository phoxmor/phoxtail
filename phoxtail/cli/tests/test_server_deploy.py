"""How `server deploy` treats a config file the server already has."""

import subprocess
from unittest.mock import patch

import pytest
import typer

from phoxtail.cli.server.deploy import _has_certificate, _upload_config, deploy

REMOTE = "~/site/docker-compose.yaml"


def _cat(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["ssh"], returncode, stdout=stdout, stderr=stderr)


@pytest.fixture
def local(tmp_path):
    path = tmp_path / "docker-compose.prod.yaml"
    path.write_text("image: nginx:1.31\n")
    return path


@pytest.fixture
def server():
    with (
        patch("phoxtail.cli.server.deploy.ssh_check") as check,
        patch("phoxtail.cli.server.deploy.ssh_run") as run,
        patch("phoxtail.cli.server.deploy.scp_to", return_value=True) as scp,
        patch("questionary.confirm") as confirm,
    ):
        yield check, run, scp, confirm


def test_missing_file_is_uploaded(server, local):
    check, run, scp, confirm = server
    check.return_value = False

    _upload_config("u", "203.0.113.5", local, REMOTE, replace=True)

    scp.assert_called_once_with("u", "203.0.113.5", local, REMOTE)
    run.assert_not_called()
    confirm.assert_not_called()


def test_identical_file_is_left_without_asking(server, local):
    check, run, scp, confirm = server
    check.return_value = True
    run.return_value = _cat(local.read_text())

    _upload_config("u", "203.0.113.5", local, REMOTE, replace=True)

    scp.assert_not_called()
    confirm.assert_not_called()


def test_different_file_is_replaced_on_yes(server, local):
    check, run, scp, confirm = server
    check.return_value = True
    run.return_value = _cat("image: nginx:latest\n")
    confirm.return_value.ask.return_value = True

    _upload_config("u", "203.0.113.5", local, REMOTE, replace=True)

    scp.assert_called_once_with("u", "203.0.113.5", local, REMOTE)


@pytest.mark.parametrize("answer", [False, None], ids=["no", "cancelled"])
def test_different_file_is_kept_unless_confirmed(server, local, answer):
    check, run, scp, confirm = server
    check.return_value = True
    run.return_value = _cat("image: nginx:latest\n")
    confirm.return_value.ask.return_value = answer

    _upload_config("u", "203.0.113.5", local, REMOTE, replace=True)

    scp.assert_not_called()


def test_unreadable_server_copy_stops_the_deploy(server, local):
    check, run, scp, confirm = server
    check.return_value = True
    run.return_value = _cat(returncode=1, stderr="Permission denied")

    with pytest.raises(typer.Exit):
        _upload_config("u", "203.0.113.5", local, REMOTE, replace=True)

    scp.assert_not_called()
    confirm.assert_not_called()


def test_existing_file_without_replace_is_never_read(server, local):
    # `.env` holds the secrets, and `nginx.conf` on the server is the HTTPS one:
    # neither may be printed or overwritten.
    check, run, scp, confirm = server
    check.return_value = True

    _upload_config("u", "203.0.113.5", local, "~/site/.env", replace=False)

    run.assert_not_called()
    scp.assert_not_called()
    confirm.assert_not_called()


def test_the_certificate_check_runs_certbot_alone():
    """Its dependencies would pull the site image a second time."""
    with patch("phoxtail.cli.server.deploy.ssh_check", return_value=True) as check:
        assert _has_certificate("u", "203.0.113.5", "~/site", "example.com")
    command = check.call_args.args[2]
    assert "docker compose run --rm -T --no-deps --entrypoint sh certbot" in command
    assert "test -f /etc/letsencrypt/live/example.com/fullchain.pem" in command


def test_a_deploy_ends_by_checking_the_nightly_backups(project_dir):
    """The nightly job is checked once the containers run: the image it needs is then in place."""
    deploy_dir = project_dir / ".phoxtail" / "deploy"
    deploy_dir.mkdir(parents=True)
    for name in (".env", "docker-compose.prod.yaml", "nginx.conf"):
        (deploy_dir / name).write_text("same\n")
    order = []
    with (
        patch("phoxtail.cli.server.deploy.tools.require"),
        patch("phoxtail.cli.server.deploy.verify_server_identity"),
        patch("phoxtail.cli.server.deploy.ssh_check", return_value=True),
        patch("phoxtail.cli.server.deploy.ssh_run", return_value=_cat("same\n")),
        patch("phoxtail.cli.server.deploy.scp_to", return_value=True),
        patch("phoxtail.cli.server.deploy.get_docker_registry", return_value="ghcr.io/example"),
        patch("phoxtail.cli.server.deploy._read_image", return_value=(True, "")),
        patch("phoxtail.cli.server.deploy.read_deploy_env", return_value="example.com"),
        patch("phoxtail.cli.server.deploy._has_certificate", return_value=True),
        patch("phoxtail.cli.server.deploy.ssh_live", side_effect=lambda *a, **k: order.append("up") or 0),
        patch("phoxtail.cli.server.deploy.check_nightly_backups", side_effect=lambda *a: order.append(a)) as check,
        patch("questionary.confirm") as confirm,
    ):
        confirm.return_value.ask.return_value = True
        deploy(ip="203.0.113.5", user="phoxtail")
    check.assert_called_once_with("phoxtail", "203.0.113.5", "phoxtail")
    assert order == ["up", ("phoxtail", "203.0.113.5", "phoxtail")]
