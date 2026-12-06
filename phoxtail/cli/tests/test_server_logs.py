"""`server logs setup`: the retention script it sends, and how it checks the result."""

import base64
import re
import subprocess
from unittest.mock import patch

import pytest
import typer
from typer.testing import CliRunner

from phoxtail.cli.server import app
from phoxtail.cli.server.utils import TEMPLATES_DIR, log_retention_script

SCRIPT = TEMPLATES_DIR / "server" / "log-retention.sh"


def _done(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["ssh"], returncode, stdout=stdout, stderr="")


class Server:
    """Answers the read-only SSH calls the command makes."""

    def __init__(self, project, *, after_recreate=None, others="", retention="14day"):
        self.project = [project, after_recreate or project]
        self.others = others
        self.retention = retention
        self.recreated = False

    def run(self, user, ip, command):
        if "docker compose ps -aq" in command:
            # The real shell refuses an empty project list before inspecting.
            listed = self.project[self.recreated]
            return _done(listed, returncode=0 if listed else 3)
        if "ids=$(docker ps -aq)" in command:
            return _done(self.project[self.recreated] + self.others)
        if "cat-config" in command:
            return _done(f"[Journal]\nMaxRetentionSec=1month\n# zz-phoxtail.conf\nMaxRetentionSec={self.retention}\n")
        raise AssertionError(command)

    def live(self, user, ip, command):
        if "--force-recreate" in command:
            self.recreated = True
        return 0


ON_JOURNALD = "/site-web-1 journald\n/site-db-1 journald\n"


@pytest.fixture
def connect():
    started = []

    def start(server: Server, script_rc: int = 0):
        def live(user, ip, command):
            if "base64 -d" in command:
                return script_rc
            return server.live(user, ip, command)

        patches = [
            patch("phoxtail.cli.server.logs.tools.require"),
            patch("phoxtail.cli.server.logs.ssh_check", return_value=True),
            patch("phoxtail.cli.server.logs.verify_server_identity"),
            patch("phoxtail.cli.server.logs.ssh_live", side_effect=live),
            patch("phoxtail.cli.server.logs.ssh_run", side_effect=server.run),
        ]
        started.extend(patches)
        mocks = [p.start() for p in patches]
        return mocks[3], mocks[4]

    yield start
    for started_patch in started:
        started_patch.stop()


def _invoke(*args):
    return CliRunner().invoke(app, ["logs", "setup", "203.0.113.5", *args])


def _sent(command: str) -> tuple[str, str]:
    """The script and the days a remote command carries."""
    match = re.fullmatch(r"echo (\S+) \| base64 -d \| sudo sh -s -- (\d+)", command)
    assert match, command
    return base64.b64decode(match[1]).decode(), match[2]


def _commands(live) -> list[str]:
    return [call.args[2] for call in live.call_args_list]


def test_sends_the_script_with_fourteen_days_by_default(connect):
    live, _ = connect(Server(ON_JOURNALD))

    result = _invoke()

    assert result.exit_code == 0, result.output
    script, days = _sent(_commands(live)[0])
    assert script == log_retention_script()
    assert days == "14"


def test_days_can_be_set(connect):
    live, _ = connect(Server(ON_JOURNALD, retention="30day"))

    result = _invoke("--days", "30")

    assert result.exit_code == 0, result.output
    assert _sent(_commands(live)[0])[1] == "30"


def test_zero_days_is_refused(connect):
    live, _ = connect(Server(ON_JOURNALD))

    result = _invoke("--days", "0")

    assert result.exit_code != 0
    live.assert_not_called()


def test_containers_on_another_driver_are_recreated_without_a_pull(connect):
    live, _ = connect(Server("/site-web-1 json-file\n/site-db-1 journald\n", after_recreate=ON_JOURNALD))

    result = _invoke()

    assert result.exit_code == 0, result.output
    assert "docker compose up -d --force-recreate --pull never" in _commands(live)[1]


def test_a_stopped_container_on_another_driver_counts_too(connect):
    """`docker compose ps -a`: a stopped container keeps its logs as well."""
    live, run = connect(Server("/site-certbot-1 json-file\n", after_recreate=ON_JOURNALD))

    _invoke()

    assert any("docker compose ps -aq" in call.args[2] for call in run.call_args_list)
    assert len(_commands(live)) == 2


def test_containers_already_on_journald_are_left_running(connect):
    live, _ = connect(Server(ON_JOURNALD))

    result = _invoke()

    assert result.exit_code == 0, result.output
    assert len(_commands(live)) == 1


def test_a_container_left_on_its_own_logs_fails(connect):
    stale = "/site-certbot-1 json-file\n"
    connect(Server(stale, after_recreate=ON_JOURNALD + stale))

    result = _invoke()

    assert result.exit_code == 1
    assert "site-certbot-1" in result.output


def test_a_project_with_no_containers_fails_rather_than_passes(connect):
    """No containers found most likely means the wrong project, not a clean one."""
    connect(Server(""))

    result = _invoke()

    assert result.exit_code == 1
    assert "no containers on the server" in result.output


def test_containers_outside_the_project_are_named_not_touched(connect):
    live, _ = connect(Server(ON_JOURNALD, others="/stray-1 json-file\n"))

    result = _invoke()

    assert result.exit_code == 0, result.output
    assert "stray-1" in result.output
    assert len(_commands(live)) == 1


def test_a_period_the_server_does_not_apply_fails(connect):
    connect(Server(ON_JOURNALD, retention="1month"))

    result = _invoke()

    assert result.exit_code == 1
    assert "1month" in result.output


def test_a_failed_script_stops_before_touching_containers(connect):
    server = Server(ON_JOURNALD)
    _, run = connect(server, script_rc=4)

    result = _invoke()

    assert result.exit_code == 1
    run.assert_not_called()


@pytest.mark.parametrize("days", ["", "0", "014", "7d", "-1"])
def test_script_refuses_days_that_are_not_a_whole_number_above_zero(days):
    result = subprocess.run(["sh", str(SCRIPT), days], capture_output=True, text=True)

    assert result.returncode == 2
    assert "DAYS must be" in result.stderr


def test_script_is_valid_sh():
    assert subprocess.run(["sh", "-n", str(SCRIPT)]).returncode == 0


def _in_local_sh(user, ip, command):
    return subprocess.run(["sh", "-c", command], capture_output=True, text=True)


@pytest.mark.parametrize(
    ("list_ids", "required"),
    [("false", False), ("false", True), ("true", True)],
    ids=["listing-fails", "required-listing-fails", "required-listing-empty"],
)
def test_the_listing_fails_in_a_real_shell(list_ids, required):
    """The command the server runs, run here: no pipe hides the listing's status."""
    from phoxtail.cli.server.logs import _log_drivers

    with patch("phoxtail.cli.server.logs.ssh_run", side_effect=_in_local_sh), pytest.raises(typer.Exit):
        _log_drivers("u", "203.0.113.5", list_ids, required=required)


def test_an_empty_host_listing_is_no_containers_in_a_real_shell():
    from phoxtail.cli.server.logs import _log_drivers

    with patch("phoxtail.cli.server.logs.ssh_run", side_effect=_in_local_sh):
        assert _log_drivers("u", "203.0.113.5", "true") == {}


def test_another_servers_ip_is_named_before_any_connection(tmp_path):
    """The project's recorded server is checked first, so a typo is not reported as unreachable."""
    deploy = tmp_path / ".phoxtail" / "deploy"
    deploy.mkdir(parents=True)
    (deploy / ".env").write_text("SERVER_IP=203.0.113.5\n")

    with (
        patch("phoxtail.cli.server.logs.tools.require"),
        patch("phoxtail.cli.server.logs.ssh_check") as check,
        patch("phoxtail.cli.server.utils.ssh_run") as identity_run,
    ):
        result = CliRunner().invoke(app, ["logs", "setup", "203.0.113.6"])

    assert result.exit_code == 1
    assert "IP mismatch" in result.output
    check.assert_not_called()
    identity_run.assert_not_called()
