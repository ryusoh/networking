"""Tests for bin/tos-launch.

The proxy probe and the app launch run through the TOS_* test hooks, so these
tests never touch scutil, curl, or a real thinkorswim install. macOS-only,
matching the script's own platform guard.
"""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

BIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(BIN_DIR, "tos-launch")

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="tos-launch targets macOS only"
)

APP = "/Applications/thinkorswim/thinkorswim.app"


def _write_stub(directory, name, body):
    path = directory / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture(name="harness")
def harness_fixture(tmp_path):
    """Build an env with stubbed open/curl/scutil and readable call logs."""
    stub_dir = tmp_path / "stub"
    stub_dir.mkdir()
    open_log = tmp_path / "open.log"
    curl_log = tmp_path / "curl.log"
    scutil_file = tmp_path / "scutil.out"

    _write_stub(stub_dir, "open",
                'printf "%s\\n" "$@" >> "$OPEN_LOG"\nexit "${OPEN_EXIT:-0}"\n')
    _write_stub(stub_dir, "curl",
                'printf "%s\\n" "$@" >> "$CURL_LOG"\n'
                'printf "%s" "$CURL_CODE"\nexit 0\n')
    _write_stub(stub_dir, "scutil", 'cat "$SCUTIL_FILE"\nexit 0\n')

    def build(*, enabled="1", proxy="127.0.0.1", port="1082",
              curl_code="200", open_exit="0", app=APP):
        scutil_file.write_text(
            "<dictionary> {\n"
            "  HTTPEnable : %s\n"
            "  HTTPPort : %s\n"
            "  HTTPProxy : %s\n"
            "}\n" % (enabled, port, proxy)
        )
        env = dict(os.environ)
        env.update({
            "TOS_APP": app,
            "TOS_OPEN": str(stub_dir / "open"),
            "TOS_CURL": str(stub_dir / "curl"),
            "TOS_SCUTIL": str(stub_dir / "scutil"),
            "TOS_CANARY": "https://canary.example/",
            "OPEN_LOG": str(open_log),
            "CURL_LOG": str(curl_log),
            "SCUTIL_FILE": str(scutil_file),
            "CURL_CODE": curl_code,
            "OPEN_EXIT": open_exit,
        })
        return env

    def read(path):
        return path.read_text() if path.exists() else ""

    return SimpleNamespace(build=build, read=read, open_log=open_log,
                           curl_log=curl_log)


def _run(env, *args):
    return subprocess.run([SCRIPT, *args], capture_output=True, text=True,
                          env=env, check=False)


def test_healthy_path_launches_normally(harness):
    result = _run(harness.build())
    assert result.returncode == 0
    assert harness.read(harness.open_log).splitlines() == ["-a", APP]
    assert "normally" in result.stdout


def test_dead_path_falls_back_to_skip_update(harness):
    result = _run(harness.build(curl_code="000"))
    assert result.returncode == 0
    assert harness.read(harness.open_log).splitlines() == [
        "-a", APP, "--args", "skip_update",
    ]
    assert "skip_update" in result.stderr


def test_skip_update_flag_forces_skip_on_live_path(harness):
    result = _run(harness.build(), "--skip-update")
    assert result.returncode == 0
    assert harness.read(harness.open_log).splitlines() == [
        "-a", APP, "--args", "skip_update",
    ]


def test_check_reports_alive_and_launches_nothing(harness):
    result = _run(harness.build(), "--check")
    assert result.returncode == 0
    assert "alive" in result.stdout
    assert harness.read(harness.open_log) == ""


def test_check_reports_dead_and_launches_nothing(harness):
    result = _run(harness.build(curl_code="000"), "--check")
    assert result.returncode == 1
    assert "dead" in result.stderr
    assert harness.read(harness.open_log) == ""


def test_proxy_override_is_probed(harness):
    result = _run(harness.build(), "--proxy", "http://127.0.0.1:9999")
    assert result.returncode == 0
    curl_args = harness.read(harness.curl_log).splitlines()
    assert "--proxy" in curl_args
    assert "http://127.0.0.1:9999" in curl_args
    assert "http://127.0.0.1:9999" in result.stdout


def test_no_system_proxy_probes_directly(harness):
    result = _run(harness.build(enabled="0"))
    assert result.returncode == 0
    assert "--proxy" not in harness.read(harness.curl_log).splitlines()
    assert "direct" in result.stdout


def test_empty_probe_result_counts_as_dead(harness):
    result = _run(harness.build(curl_code=""))
    assert result.returncode == 0
    assert "--args" in harness.read(harness.open_log).splitlines()


def test_missing_app_bundle_exits_1(harness):
    result = _run(harness.build(app="/nonexistent/thinkorswim.app"))
    assert result.returncode == 1
    assert "not found" in result.stderr
    assert harness.read(harness.open_log) == ""


def test_launch_failure_exits_1(harness):
    result = _run(harness.build(open_exit="1"))
    assert result.returncode == 1


def test_unknown_argument_exits_2(harness):
    result = _run(harness.build(), "--bogus")
    assert result.returncode == 2
    assert "unknown argument" in result.stderr


def test_proxy_without_value_exits_2(harness):
    result = _run(harness.build(), "--proxy")
    assert result.returncode == 2


def test_help_prints_usage(harness):
    result = _run(harness.build(), "--help")
    assert result.returncode == 0
    assert "Usage:" in result.stdout
