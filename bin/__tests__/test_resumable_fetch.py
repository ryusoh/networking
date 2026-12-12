"""Tests for bin/resumable_fetch.py.

Transfer behaviour is exercised against a loopback HTTP server that supports
byte ranges and can truncate the first response, mirroring the proxy drops the
tool exists for. No external network access.
"""

import hashlib
import importlib.util
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

BIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(BIN_DIR, "resumable_fetch.py")

_spec = importlib.util.spec_from_file_location("resumable_fetch", SCRIPT)
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

PAYLOAD = bytes(range(256)) * 1024  # 256 KB
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()


class RangeHandler(BaseHTTPRequestHandler):
    """Serves `payload`; honours Range unless `ignore_range`, truncates on demand."""

    protocol_version = "HTTP/1.1"
    payload = PAYLOAD
    truncate_first = 0
    ignore_range = False
    hits = 0
    range_requests = 0

    def log_message(self, *args):
        """Silence request logging."""

    def do_GET(self):
        """Answer one GET, honouring Range and the truncate counter."""
        cls = type(self)
        cls.hits += 1
        body = cls.payload
        start = 0
        requested = self.headers.get("Range")
        if requested and not cls.ignore_range:
            cls.range_requests += 1
            start = int(requested.split("=", 1)[1].split("-", 1)[0])
            body = cls.payload[start:]
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d"
                             % (start, len(cls.payload) - 1, len(cls.payload)))
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        if cls.truncate_first > 0:
            cls.truncate_first -= 1
            self.wfile.write(body[: len(body) // 2])
            self.wfile.flush()
            self.close_connection = True
            return
        self.wfile.write(body)


@pytest.fixture(name="server_factory")
def server_factory_fixture():
    """Start loopback HTTP servers and shut them down after the test."""
    servers = []

    def start(**attributes):
        settings = dict(payload=PAYLOAD, truncate_first=0, ignore_range=False,
                        hits=0, range_requests=0)
        settings.update(attributes)
        handler = type("Handler", (RangeHandler,), settings)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        return server, handler

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def asset_url(server):
    """URL of the served asset on a test server."""
    return "http://127.0.0.1:%d/asset.bin" % server.server_address[1]


def test_human_bytes_scales_units():
    assert rf.human_bytes(0) == "0 B"
    assert rf.human_bytes(1536) == "1.5 KB"
    assert rf.human_bytes(1048576) == "1.0 MB"


def test_proxy_arg_accepts_port_and_url():
    assert rf.proxy_arg("") == ""
    assert rf.proxy_arg("1082") == "http://127.0.0.1:1082"
    assert rf.proxy_arg("socks5h://127.0.0.1:7897") == "socks5h://127.0.0.1:7897"


def test_default_output_strips_query_and_handles_trailing_slash():
    assert rf.default_output("https://h/a/b.jar?version-id=1") == "b.jar"
    assert rf.default_output("https://h/dir/") == "download.bin"
    assert rf.default_output("https://h/x.zip#frag") == "x.zip"


def test_file_size_and_sha256(tmp_path):
    missing = tmp_path / "absent"
    assert rf.file_size(str(missing)) == 0
    target = tmp_path / "data"
    target.write_bytes(b"abc")
    assert rf.file_size(str(target)) == 3
    assert rf.sha256_file(str(target)) == hashlib.sha256(b"abc").hexdigest()


def test_parse_curl_stats():
    assert rf.parse_curl_stats("12 34.5") == (12, 34.5)
    assert rf.parse_curl_stats("") == (0, 0.0)
    assert rf.parse_curl_stats("garbage") == (0, 0.0)


def test_build_curl_resumes_only_with_partial_file(tmp_path):
    target = tmp_path / "asset"
    direct = rf.build_curl("https://h/a", str(target), "", 30, True)
    assert "-C" not in direct and "--noproxy" in direct
    target.write_bytes(b"partial")
    resumed = rf.build_curl("https://h/a", str(target), "http://127.0.0.1:1082", 30, True)
    assert "-C" in resumed and "http://127.0.0.1:1082" in resumed
    assert "--noproxy" not in resumed


def test_build_curl_without_resume_flag(tmp_path):
    target = tmp_path / "asset"
    target.write_bytes(b"partial")
    argv = rf.build_curl("https://h/a", str(target), "", 30, False)
    assert "-C" not in argv


def test_verify_size_and_digest(tmp_path):
    target = tmp_path / "data"
    target.write_bytes(b"abc")
    assert rf.verify(str(target), 3, None) == (True, [])
    assert rf.verify(str(target), 3, hashlib.sha256(b"abc").hexdigest()) == (True, [])


def test_verify_reports_mismatches(tmp_path):
    target = tmp_path / "data"
    target.write_bytes(b"abc")
    ok, problems = rf.verify(str(target), 4, "00" * 32)
    assert not ok
    assert any("size 3 != expected 4" in problem for problem in problems)
    assert any("sha256" in problem for problem in problems)


def test_backoff_is_exponential_and_capped():
    assert [rf.backoff_seconds(n) for n in (1, 2, 3, 6)] == [1, 2, 4, 10]


def test_report_attempt_quiet(capsys):
    rf.report_attempt(1, 3, 0, 100, 50.0, 18, True)
    assert capsys.readouterr().out == ""


def test_report_attempt_prints_progress(capsys):
    rf.report_attempt(2, 3, 100, 300, 2048.0, 0, False)
    out = capsys.readouterr().out
    assert "attempt 2/3" in out and "done" in out


def test_fetch_resumes_after_truncated_transfer(server_factory, tmp_path, monkeypatch):
    server, handler = server_factory(truncate_first=1)
    monkeypatch.setattr(rf.time, "sleep", lambda _seconds: None)
    target = tmp_path / "asset.bin"
    ok, attempts = rf.fetch(asset_url(server), str(target), "", 3, 5, True)
    assert ok and attempts == 2
    assert target.read_bytes() == PAYLOAD
    assert handler.range_requests >= 1


def test_fetch_restarts_when_server_ignores_ranges(server_factory, tmp_path, monkeypatch):
    server, _handler = server_factory(ignore_range=True, truncate_first=1)
    monkeypatch.setattr(rf.time, "sleep", lambda _seconds: None)
    target = tmp_path / "asset.bin"
    ok, attempts = rf.fetch(asset_url(server), str(target), "", 4, 5, True)
    assert ok
    assert attempts <= 4
    assert target.read_bytes() == PAYLOAD


def test_fetch_gives_up_after_retries(server_factory, tmp_path, monkeypatch):
    server, _handler = server_factory(truncate_first=99)
    monkeypatch.setattr(rf.time, "sleep", lambda _seconds: None)
    target = tmp_path / "asset.bin"
    ok, attempts = rf.fetch(asset_url(server), str(target), "", 2, 5, True)
    assert not ok and attempts == 2


def test_main_fetches_and_verifies(server_factory, tmp_path, capsys):
    server, _handler = server_factory()
    target = tmp_path / "asset.bin"
    code = rf.main(["resumable_fetch.py", asset_url(server), "-o", str(target),
                    "--expect-bytes", str(len(PAYLOAD)), "--sha256", PAYLOAD_SHA,
                    "--retries", "2", "--quiet"])
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["verified"] is True
    assert summary["bytes"] == len(PAYLOAD)


def test_main_fails_verification(server_factory, tmp_path):
    server, _handler = server_factory()
    target = tmp_path / "asset.bin"
    code = rf.main(["resumable_fetch.py", asset_url(server), "-o", str(target),
                    "--expect-bytes", "1", "--quiet"])
    assert code == 1


def test_main_fails_when_transfer_never_completes(server_factory, tmp_path, monkeypatch):
    server, _handler = server_factory(truncate_first=99)
    monkeypatch.setattr(rf.time, "sleep", lambda _seconds: None)
    target = tmp_path / "asset.bin"
    code = rf.main(["resumable_fetch.py", asset_url(server), "-o", str(target),
                    "--retries", "2", "--quiet"])
    assert code == 1


def test_main_rejects_bad_retries(tmp_path):
    code = rf.main(["resumable_fetch.py", "https://h/a", "-o", str(tmp_path / "a"),
                    "--retries", "0"])
    assert code == 2


def test_main_requires_curl(monkeypatch, tmp_path):
    monkeypatch.setattr(rf.shutil, "which", lambda _name: None)
    code = rf.main(["resumable_fetch.py", "https://h/a", "-o", str(tmp_path / "a")])
    assert code == 2
