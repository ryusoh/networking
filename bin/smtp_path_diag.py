#!/usr/bin/env python3
"""Check SMTP submission over verified TLS without logging in or sending mail."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import re
import subprocess
import sys

import proxy_path_diag as ppd


def comparison_addresses(host):
    """Select one public endpoint per family for a matched pair of probes."""
    for ipv6 in (False, True):
        records, error = ppd.resolve_doh(host, ipv6=ipv6)
        for record in records:
            try:
                addr = ipaddress.ip_address(record)
            except ValueError:
                continue
            if addr.is_global and not addr.is_multicast and not ppd.is_fake_ip(record):
                yield f"[{addr}]" if addr.version == 6 else str(addr)
                break
        else:
            family = "AAAA" if ipv6 else "A"
            print(f"Skipping {family} comparison: {error or 'no public address'}")


def probe_result(result, address):
    fields = result.stdout.split()
    if len(fields) != 5:
        return False, result.stderr.strip() or f"missing probe data (curl exit {result.returncode})"
    code, tcp, tls, total, peer = fields
    detail = f"SMTP={code} tcp={tcp}s tls={tls}s total={total}s peer={peer}"
    if ppd.is_fake_ip(peer):
        detail += " (fake-ip)"
    if result.returncode:
        return False, f"{detail} curl exit {result.returncode} {result.stderr.strip()}"
    if address and ipaddress.ip_address(peer) != ipaddress.ip_address(address.strip("[]")):
        return False, f"{detail} unexpected peer"
    return code == "250" and float(tls) > 0, detail


def probe(host, port, address=None, interface=None):
    scheme = "smtps" if port == 465 else "smtp"
    cmd = [
        "curl", "-q", "-sS", "--noproxy", "*", "--ssl-reqd", "--request", "NOOP",
        "--connect-timeout", str(ppd.CONNECT_TIMEOUT), "--max-time", str(ppd.TOTAL_TIMEOUT),
        "--output", "/dev/null", "--write-out",
        "%{response_code} %{time_connect} %{time_appconnect} %{time_total} %{remote_ip}",
    ]
    if address:
        cmd += ["--resolve", f"{host}:{port}:{address}"]
    if interface:
        cmd += ["--interface", f"if!{interface}"]
    cmd.append(f"{scheme}://{host}:{port}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=ppd.TOTAL_TIMEOUT + 2)
        return probe_result(result, address)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return False, str(exc)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SMTP hostname, e.g. smtp.gmail.com")
    parser.add_argument(
        "--compare", metavar="IFACE",
        help="also query Google DNS and test public IPs via this interface (may bypass VPN)",
    )
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", args.host):
        parser.error("expected a hostname without credentials, port or URL")

    routes = [("system", None, None)]
    if args.compare:
        for address in comparison_addresses(args.host):
            routes.append((f"pinned {address}", address, None))
            routes.append((f"{args.compare} {address}", address, args.compare))

    system_ok = True
    with ThreadPoolExecutor(max_workers=6) as pool:
        checks = [
            (label, port, pool.submit(probe, args.host, port, address, interface))
            for label, address, interface in routes for port in (465, 587)
        ]
        for label, port, job in checks:
            ok, detail = job.result()
            print(f"{label} {port} {'OK' if ok else 'FAIL'} {detail}")
            if label == "system" and not ok:
                system_ok = False
    return 0 if system_ok else 1


if __name__ == "__main__":
    sys.exit(main())
