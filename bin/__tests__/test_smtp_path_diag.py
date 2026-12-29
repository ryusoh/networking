"""SMTP path checks with scripted curl and DNS results, no network."""

import io
from pathlib import Path
import subprocess

import pytest


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    import smtp_path_diag

    return smtp_path_diag


def reply(code="250", tls="0.4", rc=0, peer="198.18.0.7"):
    return subprocess.CompletedProcess([], rc, f"{code} 0.01 {tls} 0.7 {peer}", "timeout" if rc else "")


def test_default_requires_encrypted_smtp_on_both_ports(smtp, monkeypatch, capsys):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return reply() if cmd[-1].startswith("smtps:") else reply("000", "0", 28)

    monkeypatch.setattr(smtp.subprocess, "run", run)
    monkeypatch.setattr(smtp.ppd, "resolve_doh", lambda *a, **kw: pytest.fail("extra DNS"))
    assert smtp.main(["mail.example"]) == 1
    assert {cmd[-1] for cmd in calls} == {"smtps://mail.example:465", "smtp://mail.example:587"}
    for cmd in calls:
        assert cmd[:2] == ["curl", "-q"]
        assert cmd[cmd.index("--request") + 1] == "NOOP"
        assert cmd[cmd.index("--noproxy") + 1] == "*"
        assert "--ssl-reqd" in cmd and "--insecure" not in cmd
        assert "--interface" not in cmd and "--resolve" not in cmd
    out = capsys.readouterr().out
    assert "465 OK" in out
    failure = next(line for line in out.splitlines() if "587 FAIL" in line)
    assert "timeout" in failure and "tcp=0.01s" in failure and "tls=0s" in failure
    assert "198.18.0.7 (fake-ip)" in failure


@pytest.mark.parametrize("result", [reply("220"), reply(tls="0"), reply(rc=60)])
def test_partial_or_failed_handshake_is_never_success(smtp, monkeypatch, result):
    monkeypatch.setattr(smtp.subprocess, "run", lambda *a, **kw: result)
    assert smtp.main(["mail.example"]) == 1


def test_curl_timeout_is_reported_for_each_port(smtp, monkeypatch, capsys):
    def timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(smtp.subprocess, "run", timeout)
    assert smtp.main(["mail.example"]) == 1
    assert capsys.readouterr().out.count("FAIL") == 2


def test_unconnected_curl_reports_its_error(smtp, monkeypatch):
    error = subprocess.CompletedProcess([], 6, "000 0 0 0.1 ", "could not resolve")
    monkeypatch.setattr(smtp.subprocess, "run", lambda *a, **kw: error)
    ok, message = smtp.probe("mail.example", 465)
    assert not ok and "could not resolve" in message


def test_pinned_probe_rejects_wrong_peer(smtp, monkeypatch):
    monkeypatch.setattr(smtp.subprocess, "run", lambda *a, **kw: reply())
    ok, message = smtp.probe("mail.example", 465, "1.1.1.1")
    assert not ok and "unexpected peer" in message


def test_comparison_skips_invalid_private_and_synthetic_answers(smtp, monkeypatch):
    records = ["invalid", "127.0.0.1", "198.19.0.1", "::ffff:0:c612:ad", "ff02::1"]
    monkeypatch.setattr(smtp.ppd, "resolve_doh", lambda *a, **kw: (records, None))
    assert list(smtp.comparison_addresses("mail.example")) == []


def test_comparison_keeps_hostname_and_never_masks_system_failure(smtp, monkeypatch, capsys):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if "--resolve" not in cmd:
            return reply("000", "0", 28)
        peer = cmd[cmd.index("--resolve") + 1].split(":", 2)[2].strip("[]")
        return reply(peer=peer)

    def dns(url, timeout):
        if url.endswith("type=AAAA"):
            return io.BytesIO(b'{"Answer":[{"type":28,"data":"2606:4700:4700::1111"}]}')
        return io.BytesIO(b'{"Answer":[{"type":1,"data":"198.18.0.1"},{"type":1,"data":"1.1.1.1"}]}')

    monkeypatch.setattr(smtp.ppd, "urlopen", dns)
    monkeypatch.setattr(smtp.subprocess, "run", run)
    assert smtp.main(["mail.example", "--compare", "en0"]) == 1
    assert capsys.readouterr().out.count(" OK ") == 8
    assert len(calls) == 10
    for port in (465, 587):
        for address in ("1.1.1.1", "[2606:4700:4700::1111]"):
            pair = [cmd for cmd in calls if f"mail.example:{port}:{address}" in cmd]
            assert len(pair) == 2 and sum("--interface" in cmd for cmd in pair) == 1
            assert sum("if!en0" in cmd for cmd in pair) == 1
            assert all(cmd[-1].endswith(f"//mail.example:{port}") for cmd in pair)


def test_successful_system_check_reports_missing_comparison(smtp, monkeypatch, capsys):
    monkeypatch.setattr(smtp.ppd, "resolve_doh", lambda *a, **kw: ([], "unavailable"))
    monkeypatch.setattr(smtp.subprocess, "run", lambda *a, **kw: reply())
    assert smtp.main(["mail.example", "--compare", "en0"]) == 0
    assert "unavailable" in capsys.readouterr().out


def test_rejects_credentials_in_hostname(smtp):
    with pytest.raises(SystemExit) as exc:
        smtp.main(["user:secret@mail.example"])
    assert exc.value.code == 2
