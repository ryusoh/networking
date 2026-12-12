#!/usr/bin/env python3
"""resumable_fetch — fetch one large asset through a flaky proxy path, with resume.

Answers "why does this 90 MB download never finish": proxies behind fake-ip TUN
clients drop mid-transfer (TLS reset, truncated gzip, HTTP 503 on CONNECT), and
installers that cannot resume restart the same object from byte 0 on every
launch. This fetches the object once, resuming across drops, so the next app
launch finds the asset already staged.

Usage: resumable_fetch.py URL [options]
  -o, --output PATH     destination (default: basename of the URL path)
  --proxy SPEC          local proxy port (1082) or URL (http://127.0.0.1:1082,
                        socks5h://127.0.0.1:7897); default is direct
  --expect-bytes N      fail unless the finished file is exactly N bytes
  --sha256 HEX          fail unless the finished file has this SHA-256
  --retries N           attempts before giving up (default 6)
  --stall-seconds S     abort an attempt after S seconds below 1 KB/s (default 30)
  --quiet               only print the final result

Each attempt runs `curl -C -`, so a dropped transfer continues from the bytes
already on disk instead of restarting. A server that rejects byte ranges is
detected (curl exit 33) and retried once from zero.

Exit codes: 0 = fetched and verified, 1 = failed or verification mismatch,
2 = usage error. Stdlib only; curl performs the transfer.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

DEFAULT_RETRIES = 6
CONNECT_TIMEOUT = 15
MIN_SPEED_BYTES = 1024
MAX_BACKOFF_SECONDS = 10
CURL_CANNOT_RESUME = 33

# curl exit codes seen when a proxy path drops a transfer mid-stream.
CURL_ERROR_HINTS = {
    7: "connection refused",
    18: "partial transfer (stalled or truncated)",
    22: "HTTP error status",
    28: "timeout or stalled below --stall-seconds",
    33: "server rejects byte ranges",
    35: "TLS handshake failed",
    52: "empty reply from server",
    56: "connection reset by peer",
}


def human_bytes(count):
    """Format a byte count as B/KB/MB/GB."""
    value = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return "%.1f %s" % (value, unit) if unit != "B" else "%d B" % count
        value /= 1024.0
    return "%.1f GB" % value  # pragma: no cover - unreachable


def proxy_arg(spec):
    """Turn a port number or proxy URL into a curl `-x` target."""
    if not spec:
        return ""
    if spec.isdigit():
        return "http://127.0.0.1:%s" % spec
    return spec


def default_output(url):
    """Derive a destination filename from the last URL path segment."""
    path = url.split("#", 1)[0].split("?", 1)[0]
    name = path.rsplit("/", 1)[-1]
    return name or "download.bin"


def file_size(path):
    """Size of an existing file, or 0 when it does not exist."""
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def sha256_file(path):
    """Streaming SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_curl(url, output, proxy, stall_seconds, resume):
    """curl argv for one attempt; `resume` continues from the existing file."""
    argv = [shutil.which("curl") or "curl", "-sS", "-f", "-L",
            "--connect-timeout", str(CONNECT_TIMEOUT)]
    if resume and file_size(output) > 0:
        argv += ["-C", "-"]
    if proxy:
        argv += ["-x", proxy]
    else:
        argv += ["--noproxy", "*"]
    argv += ["--speed-limit", str(MIN_SPEED_BYTES),
             "--speed-time", str(stall_seconds),
             "-o", output,
             "-w", "%{size_download} %{speed_download}",
             url]
    return argv


def parse_curl_stats(stdout):
    """Parse `-w '%{size_download} %{speed_download}'` into (bytes, bytes/s)."""
    parts = stdout.split()
    try:
        return int(float(parts[0])), float(parts[1])
    except (IndexError, ValueError):
        return 0, 0.0


def run_attempt(argv):
    """Run curl once; return (returncode, bytes, bytes_per_second, stderr)."""
    result = subprocess.run(argv, capture_output=True, text=True)
    downloaded, speed = parse_curl_stats(result.stdout)
    return result.returncode, downloaded, speed, result.stderr.strip()


def verify(output, expect_bytes, sha256):
    """Return (ok, list_of_problem_strings) for the finished file."""
    problems = []
    size = file_size(output)
    if expect_bytes is not None and size != expect_bytes:
        problems.append("size %d != expected %d" % (size, expect_bytes))
    if sha256:
        actual = sha256_file(output)
        if actual.lower() != sha256.lower():
            problems.append("sha256 %s != expected %s" % (actual, sha256.lower()))
    return not problems, problems


def report_attempt(number, retries, before, after, speed, code, quiet):
    """Print one attempt's progress line."""
    if quiet:
        return
    delta = after - before
    total = human_bytes(after)
    rate = human_bytes(int(speed)) + "/s" if speed else "no data"
    hint = CURL_ERROR_HINTS.get(code, "curl exit %d" % code) if code else "done"
    print("attempt %d/%d: +%s (total %s, %s) %s"
          % (number, retries, human_bytes(delta), total, rate, hint))


def backoff_seconds(attempt):
    """Exponential backoff capped at MAX_BACKOFF_SECONDS."""
    return min(2 ** (attempt - 1), MAX_BACKOFF_SECONDS)


def fetch(url, output, proxy, retries, stall_seconds, quiet):
    """Download with resume up to `retries` attempts; return (ok, attempts)."""
    resume = True
    for attempt in range(1, retries + 1):
        before = file_size(output)
        argv = build_curl(url, output, proxy, stall_seconds, resume)
        code, _downloaded, speed, stderr = run_attempt(argv)
        after = file_size(output)
        report_attempt(attempt, retries, before, after, speed, code, quiet)
        if code == 0:
            return True, attempt
        if code == CURL_CANNOT_RESUME and before > 0:
            if not quiet:
                print("server rejects byte ranges; restarting from zero")
            open(output, "wb").close()
            resume = False
            continue
        if stderr and not quiet:
            print("  %s" % stderr.splitlines()[-1][:200])
        if attempt < retries:
            time.sleep(backoff_seconds(attempt))
    return False, retries


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="resumable_fetch.py",
        description="Fetch one large asset through a flaky proxy path, with resume.")
    parser.add_argument("url", help="asset URL to fetch")
    parser.add_argument("-o", "--output", help="destination path")
    parser.add_argument("--proxy", default="",
                        help="proxy port (1082) or URL; default direct")
    parser.add_argument("--expect-bytes", type=int, default=None,
                        help="required final size in bytes")
    parser.add_argument("--sha256", default="", help="required SHA-256 hex digest")
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES,
                        help="attempts before giving up (default %d)" % DEFAULT_RETRIES)
    parser.add_argument("--stall-seconds", type=int, default=30,
                        help="abort an attempt after N seconds below 1 KB/s")
    parser.add_argument("--quiet", action="store_true", help="only print the result")
    return parser.parse_args(argv)


def main(argv):
    """CLI entry point; returns the process exit code."""
    args = parse_args(argv[1:])
    if args.retries < 1 or args.stall_seconds < 1:
        print("error: --retries and --stall-seconds must be >= 1", file=sys.stderr)
        return 2
    if not shutil.which("curl"):
        print("error: curl not found on PATH", file=sys.stderr)
        return 2

    output = args.output or default_output(args.url)
    proxy = proxy_arg(args.proxy)
    target = "direct" if not proxy else proxy
    if not args.quiet:
        print("fetch %s -> %s via %s" % (args.url, output, target))

    started = time.time()
    ok, attempts = fetch(args.url, output, proxy, args.retries,
                         args.stall_seconds, args.quiet)
    elapsed = time.time() - started
    if not ok:
        print("FAILED after %d attempt(s), %s on disk"
              % (attempts, human_bytes(file_size(output))), file=sys.stderr)
        return 1

    verified, problems = verify(output, args.expect_bytes, args.sha256)
    size = file_size(output)
    speed = size / elapsed if elapsed > 0 else 0.0
    summary = {"path": output, "bytes": size, "attempts": attempts,
               "seconds": round(elapsed, 1), "bytes_per_second": int(speed),
               "verified": verified}
    print(json.dumps(summary))
    if not verified:
        for problem in problems:
            print("VERIFY FAILED: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
