#!/usr/bin/env python3
"""vpn_node_rank — rank VPN upstream servers by real packet loss and RTT.

Measures upstream nodes directly over the physical interface (e.g. en0),
bypassing utun* so userspace TUN stubs that synthesize local 0.5 ms ICMP
replies cannot mask real packet loss.

Usage:
  vpn_node_rank.py [options] [host ...]
  vpn_node_rank.py --country US

When no hosts are given, discovers the active VPN service via `scutil --nc`
(falling back to Shadowrocket `MacPacketTunnel` sockets when `scutil --nc`
has no real remote address) and expands JustMySocks/Jamjams `c<N>s<M>.<domain>`
sibling nodes (s1..s5, s801). Automatically bypasses `198.18.0.0/15` fake-ip
TUN DNS via direct `dig` / DoH when system DNS returns a fake-ip. Runs probes
in parallel (~3 s total) and looks up each node's Country (City) via
ip-api.com without disconnecting the active VPN.

Exit codes:
  0 = active node (or best explicit host) has packet loss below --loss-warn
  1 = active node degraded / no healthy node found
  2 = usage or discovery error
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_CANARY = "223.5.5.5"
DEFAULT_SIBLING_SUFFIXES = ("s1", "s2", "s3", "s4", "s5", "s801")
TUNNEL_IF_PREFIXES = ("utun", "tun", "ppp", "ipsec", "lo")
FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
DEFAULT_BYPASS_DNS = ("223.5.5.5", "1.1.1.1", "8.8.8.8")
DOH_RESOLVE_URL = "https://dns.google/resolve?name=%s&type=A"
PACKET_TUNNEL_PROCS = ("MacPacketTunnel",)
GEO_BATCH_URL = "http://ip-api.com/batch?fields=status,countryCode,city,query"

_LSOF_REMOTE_RE = re.compile(
    r"\b(TCP|UDP)\s+\S+->(\[[^\]]+\]|[^:\s]+):(\d+)(?:\s+\((\w+)\))?"
)

_CONNECTED_RE = re.compile(
    r'^\*\s+\(Connected\)\s+([0-9A-Fa-f-]+)\s+.*?"([^"]+)"'
)
_REMOTE_ADDR_RE = re.compile(r"^\s*RemoteAddress\s*:\s*(\S+)", re.IGNORECASE)
_JMS_HOST_RE = re.compile(r"^(c\d+)(s\d+)\.([A-Za-z0-9.-]+)$")
_PKT_RE = re.compile(
    r"(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets\s+)?received,"
    r".*?([0-9]+(?:\.[0-9]+)?)%\s+packet loss"
)
_RTT_RE = re.compile(
    r"(?:round-trip|rtt)\s+min/avg/max/(?:stddev|mdev)\s*=\s*"
    r"([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+)\s*ms"
)


def parse_physical_iface(netstat_out):
    """Return the first non-tunnel default-route interface from netstat."""
    for line in netstat_out.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] != "default":
            continue
        iface = parts[-1]
        if not iface.startswith(TUNNEL_IF_PREFIXES):
            return iface
    return None


def parse_connected_vpn(scutil_nc_list):
    """Return (uuid, service_name) for the first connected VPN service."""
    for line in scutil_nc_list.splitlines():
        match = _CONNECTED_RE.search(line)
        if match:
            return match.group(1), match.group(2)
    return None


def _strip_port(addr):
    """Strip trailing :port from an IPv4/hostname address."""
    if not addr:
        return None
    if addr.startswith("["):
        end = addr.find("]")
        return addr[1:end] if end != -1 else addr
    if addr.count(":") == 1:
        host, port = addr.rsplit(":", 1)
        if port.isdigit():
            return host
    return addr


def parse_remote_address(scutil_nc_show):
    """Extract the server host/IP from `scutil --nc show <uuid>` output."""
    for line in scutil_nc_show.splitlines():
        match = _REMOTE_ADDR_RE.match(line)
        if match:
            return _strip_port(match.group(1))
    return None


def _looks_like_target(value):
    """True if value looks like an IP address or a dotted hostname."""
    if not value or " " in value:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return "." in value and all(
            part and re.match(r"^[A-Za-z0-9-]+$", part)
            for part in value.split(".")
        )


def expand_sibling_hosts(service_name, remote_host=None, include_siblings=True):
    """Build candidate host list from the active VPN name / RemoteAddress.

    When include_siblings is True and a JustMySocks/Jamjams hostname
    (`c<N>s<M>.<domain>`) is detected, returns the standard sibling nodes
    plus the active node itself.
    """
    candidates = [service_name or "", remote_host or ""]
    if include_siblings:
        for cand in candidates:
            match = _JMS_HOST_RE.match(cand.strip())
            if match:
                prefix, active_s, domain = match.groups()
                suffixes = list(DEFAULT_SIBLING_SUFFIXES)
                if active_s not in suffixes:
                    suffixes.append(active_s)
                return ["%s%s.%s" % (prefix, s, domain) for s in suffixes]
    for cand in (service_name, remote_host):
        if _looks_like_target(cand):
            return [cand]
    return []


def parse_ping_output(text):
    """Parse ping summary lines into a metrics dict."""
    pkt = _PKT_RE.search(text)
    rtt = _RTT_RE.search(text)
    if not pkt:
        return {
            "tx": 0,
            "rx": 0,
            "loss": 100.0,
            "min_ms": None,
            "avg_ms": None,
            "max_ms": None,
        }
    return {
        "tx": int(pkt.group(1)),
        "rx": int(pkt.group(2)),
        "loss": float(pkt.group(3)),
        "min_ms": float(rtt.group(1)) if rtt else None,
        "avg_ms": float(rtt.group(2)) if rtt else None,
        "max_ms": float(rtt.group(3)) if rtt else None,
    }


def parse_country_filter(raw):
    """Parse comma-separated ISO country codes (e.g. 'US,CA') into a frozenset."""
    if not raw:
        return None
    codes = {part.strip().upper() for part in raw.split(",") if part.strip()}
    return frozenset(codes) if codes else None


def lookup_geo_batch(ips, timeout=6):
    """Resolve countryCode + city for multiple IPs via a single ip-api.com POST.

    Returns {ip: {"country": str, "city": str}}. Returns {} on network error so
    geolocation failures never block ranking.
    """
    unique_ips = sorted({ip for ip in ips if ip})
    if not unique_ips:
        return {}
    req = Request(
        GEO_BATCH_URL,
        data=json.dumps(unique_ips).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            items = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {}
    out = {}
    for item in items if isinstance(items, list) else []:
        if item.get("status") == "success" and item.get("query"):
            out[item["query"]] = {
                "country": (item.get("countryCode") or "").upper(),
                "city": item.get("city") or "",
            }
    return out


def format_geo(geo):
    """Format a geo dict as 'US (Los Angeles)' or '-' when unavailable."""
    if not geo or not geo.get("country"):
        return "-"
    if geo.get("city"):
        return "%s (%s)" % (geo["country"], geo["city"])
    return geo["country"]


def matches_country(result, allowed_countries):
    """True if allowed_countries is unset or result's country is allowed."""
    if not allowed_countries:
        return True
    country = (result.get("geo") or {}).get("country")
    return bool(country and country.upper() in allowed_countries)


def classify_result(result, loss_warn=5.0):
    """Label one probe result as clean / minor-loss / degraded / unreachable."""
    if result.get("error") or result["rx"] == 0 or result["loss"] >= 100.0:
        return "unreachable"
    if result["loss"] >= loss_warn:
        return "degraded"
    if result["loss"] > 0.0:
        return "minor-loss"
    return "clean"


def rank_results(results, allowed_countries=None):
    """Sort probe results best-first: matching country, lowest loss, lowest RTT."""
    return sorted(
        results,
        key=lambda r: (
            0 if matches_country(r, allowed_countries) else 1,
            1 if r.get("error") else 0,
            r["loss"],
            r["avg_ms"] if r["avg_ms"] is not None else float("inf"),
            r["host"],
        ),
    )


def detect_physical_iface():
    """Find the active non-tunnel default-route interface on macOS."""
    if not shutil.which("netstat"):
        return None
    out = subprocess.run(
        ["netstat", "-rn", "-f", "inet"],
        capture_output=True,
        text=True,
        timeout=5,
    ).stdout
    return parse_physical_iface(out)


def is_fake_ip(addr):
    """Return True if addr is an IPv4 address in the 198.18.0.0/15 fake-ip range."""
    try:
        return ipaddress.IPv4Address(addr) in FAKE_IP_NET
    except ValueError:
        return False


def _is_external_ipv4(addr):
    """Return True if addr is a globally routable IPv4 address outside fake-ip space."""
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return False
    return ip.is_global and ip not in FAKE_IP_NET


def _lsof_external_peer(line):
    """Extract an active external IPv4 peer from one `lsof -nP -i` line."""
    match = _LSOF_REMOTE_RE.search(line)
    if not match:
        return None
    proto, host, port, state = match.groups()
    if proto == "TCP" and state not in ("ESTABLISHED", "SYN_SENT"):
        return None
    if proto == "UDP" and port == "53":
        return None
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host if _is_external_ipv4(host) else None


def parse_packet_tunnel_remote(lsof_out):
    """Return the dominant external IPv4 peer from packet-tunnel socket output."""
    counts = Counter()
    for line in lsof_out.splitlines():
        peer = _lsof_external_peer(line)
        if peer:
            counts[peer] += 1
    if not counts:
        return None
    return min(counts, key=lambda ip: (-counts[ip], ip))


def detect_packet_tunnel_remote():
    """Inspect Shadowrocket's packet-tunnel sockets on macOS for its active upstream IP."""
    if sys.platform != "darwin":
        return None
    if not shutil.which("pgrep") or not shutil.which("lsof"):
        return None
    for proc in PACKET_TUNNEL_PROCS:
        pids_out = subprocess.run(
            ["pgrep", "-x", proc], capture_output=True, text=True, timeout=5
        ).stdout.split()
        if not pids_out:
            continue
        lsof_out = subprocess.run(
            ["lsof", "-nP", "-i", "-a", "-p", ",".join(pids_out)],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
        remote = parse_packet_tunnel_remote(lsof_out)
        if remote:
            return remote
    return None


def detect_active_vpn():
    """Return (service_name, remote_host) for the connected macOS VPN, or (None, None)."""
    if sys.platform != "darwin" or not shutil.which("scutil"):
        return None, None
    list_out = subprocess.run(
        ["scutil", "--nc", "list"], capture_output=True, text=True, timeout=5
    ).stdout
    conn = parse_connected_vpn(list_out)
    if not conn:
        return None, None
    uuid, name = conn
    show_out = subprocess.run(
        ["scutil", "--nc", "show", uuid],
        capture_output=True,
        text=True,
        timeout=5,
    ).stdout
    remote = parse_remote_address(show_out)
    if not _looks_like_target(remote) and not _looks_like_target(name):
        remote = detect_packet_tunnel_remote() or remote
    return name, remote


def parse_dig_ipv4(text):
    """Return the first non-fake-ip IPv4 address from `dig +short` output."""
    for line in text.splitlines():
        cand = line.strip()
        try:
            ip = ipaddress.IPv4Address(cand)
        except ValueError:
            continue
        if ip not in FAKE_IP_NET:
            return str(ip)
    return None


def _resolve_via_dig(host, dns_servers):
    """Query explicit DNS servers via `dig` to bypass fake-ip TUN DNS."""
    if not shutil.which("dig"):
        return None
    for server in dns_servers:
        try:
            proc = subprocess.run(
                ["dig", "+short", "+time=2", "+tries=1", "@%s" % server, host, "A"],
                capture_output=True,
                text=True,
                timeout=4,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        ip = parse_dig_ipv4(proc.stdout)
        if ip:
            return ip
    return None


def _resolve_via_doh(host, timeout=4):
    """Resolve host A record via Google DoH JSON API, ignoring fake-ips."""
    req = Request(
        DOH_RESOLVE_URL % quote(host, safe=""),
        headers={"Accept": "application/dns-json"},
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    for ans in payload.get("Answer") or []:
        if ans.get("type") != 1:
            continue
        data = str(ans.get("data") or "").strip()
        try:
            ip = ipaddress.IPv4Address(data)
        except ValueError:
            continue
        if ip not in FAKE_IP_NET:
            return str(ip)
    return None


def resolve_bypass_ipv4(host, dns_servers=DEFAULT_BYPASS_DNS):
    """Resolve host to a real IPv4 address bypassing system/TUN fake-ip DNS."""
    return _resolve_via_dig(host, dns_servers) or _resolve_via_doh(host)


def resolve_ipv4(host, dns_servers=None):
    """Resolve host to an IPv4 address string, or return (None, error)."""
    try:
        ipaddress.IPv4Address(host)
        return host, None
    except ValueError:
        pass
    if dns_servers is not None:
        ip = resolve_bypass_ipv4(host, dns_servers=dns_servers)
        return (ip, None) if ip else (None, "bypass dns failed")
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET)
    except OSError as exc:
        return None, str(exc)
    addrs = [info[4][0] for info in infos]
    for addr in addrs:
        if not is_fake_ip(addr):
            return addr, None
    ip = resolve_bypass_ipv4(host)
    if ip:
        return ip, None
    return None, "fake-ip %s (TUN DNS bypass failed)" % addrs[0]


def build_ping_cmd(ip, iface, count, interval, timeout, platform=None):
    """Construct OS-appropriate ping command bound to iface when provided."""
    plat = platform or sys.platform
    if plat == "darwin":
        cmd = ["ping", "-c", str(count), "-i", str(interval), "-t", str(timeout)]
        if iface:
            cmd += ["-b", iface]
        cmd.append(ip)
        return cmd
    cmd = ["ping", "-c", str(count), "-i", str(interval), "-w", str(timeout)]
    if iface:
        cmd += ["-I", iface]
    cmd.append(ip)
    return cmd


def probe_host(host, iface, count=10, interval=0.2, timeout=5):
    """Resolve host and measure real ICMP loss/RTT directly over iface."""
    ip, err = resolve_ipv4(host)
    if err:
        return {
            "host": host,
            "ip": None,
            "tx": 0,
            "rx": 0,
            "loss": 100.0,
            "min_ms": None,
            "avg_ms": None,
            "max_ms": None,
            "error": "dns: %s" % err,
        }
    cmd = build_ping_cmd(ip, iface, count, interval, timeout)
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout + 5
        )
    except subprocess.TimeoutExpired:
        return {
            "host": host,
            "ip": ip,
            "tx": count,
            "rx": 0,
            "loss": 100.0,
            "min_ms": None,
            "avg_ms": None,
            "max_ms": None,
            "error": "ping timeout",
        }
    parsed = parse_ping_output(proc.stdout + "\n" + proc.stderr)
    parsed["host"] = host
    parsed["ip"] = ip
    parsed["error"] = None
    return parsed


def format_row(
    result, active_target=None, loss_warn=5.0, allowed_countries=None, show_geo=True
):
    """Render one benchmark result as an aligned summary line."""
    is_active = bool(
        active_target
        and (
            result["host"] == active_target
            or result.get("ip") == active_target
        )
    )
    marker = "*" if is_active else " "
    status = classify_result(result, loss_warn=loss_warn)
    if allowed_countries and not matches_country(result, allowed_countries):
        status = "%s, wrong-region" % status
    ip_str = result.get("ip") or "-"
    geo_col = "  %-18s" % format_geo(result.get("geo")) if show_geo else ""
    if result.get("error"):
        return "%s %-30s %-15s%s  FAIL (%s)" % (
            marker,
            result["host"],
            ip_str,
            geo_col,
            result["error"],
        )
    if result["avg_ms"] is not None:
        rtt_str = "%.0f / %.0f / %.0f ms" % (
            result["min_ms"],
            result["avg_ms"],
            result["max_ms"],
        )
    else:
        rtt_str = "-"
    return "%s %-30s %-15s%s  %5.1f%% loss  %-20s  [%s]" % (
        marker,
        result["host"],
        ip_str,
        geo_col,
        result["loss"],
        rtt_str,
        status,
    )


def _find_active_result(ranked, active_name, active_ip):
    for res in ranked:
        if active_name and res["host"] == active_name:
            return res
        if active_ip and (res["host"] == active_ip or res.get("ip") == active_ip):
            return res
    return None


def _region_label(allowed_countries):
    return "/".join(sorted(allowed_countries)) if allowed_countries else ""


def _node_tag(result):
    country = (result.get("geo") or {}).get("country")
    return "%s (%s)" % (result["host"], country) if country else result["host"]


def _verdict_no_active(best, loss_warn, allowed_countries):
    region = _region_label(allowed_countries)
    prefix = "best %s node" % region if region else "best node"
    if classify_result(best, loss_warn) in ("clean", "minor-loss"):
        print(
            "verdict: %s is %s (%.1f%% loss, %.0f ms avg)."
            % (prefix, _node_tag(best), best["loss"], best["avg_ms"] or 0.0)
        )
        return 0
    scope = " in %s" % region if region else ""
    print(
        "verdict: no clean node found%s (best: %s at %.1f%% loss)."
        % (scope, _node_tag(best), best["loss"])
    )
    return 1


def _verdict_active_issue(active, reason, best, loss_warn, allowed_countries):
    best_ok = best is not None and classify_result(best, loss_warn) in (
        "clean",
        "minor-loss",
    )
    if best_ok and best["host"] != active["host"]:
        print(
            "verdict: active node %s %s — switch to %s (%.1f%% loss, %.0f ms avg)."
            % (
                _node_tag(active),
                reason,
                _node_tag(best),
                best["loss"],
                best["avg_ms"] or 0.0,
            )
        )
        return 1
    region = _region_label(allowed_countries)
    scope = " %s" % region if region else ""
    extra = (
        " (best%s: %s at %.1f%% loss)" % (scope, _node_tag(best), best["loss"])
        if best is not None and best["host"] != active["host"]
        else ""
    )
    print(
        "verdict: active node %s %s and no clean%s sibling was found%s."
        % (_node_tag(active), reason, scope, extra)
    )
    return 1


def _print_verdict(
    ranked, canary_res, active_name, active_ip, loss_warn, allowed_countries=None
):
    print()
    if canary_res and classify_result(canary_res, loss_warn) in (
        "degraded",
        "unreachable",
    ):
        print(
            "verdict: local ISP/Wi-Fi baseline (%s) shows %.1f%% loss — "
            "fix local network before blaming VPN nodes."
            % (canary_res["host"], canary_res["loss"])
        )
        return 1

    eligible = [r for r in ranked if matches_country(r, allowed_countries)]
    best = eligible[0] if eligible else None
    active = _find_active_result(ranked, active_name, active_ip)
    if best is None:
        print(
            "verdict: no tested node matched --country %s."
            % _region_label(allowed_countries)
        )
        return 1
    if active is None:
        return _verdict_no_active(best, loss_warn, allowed_countries)

    active_status = classify_result(active, loss_warn)
    if not matches_country(active, allowed_countries):
        reason = "is outside --country %s" % _region_label(allowed_countries)
        return _verdict_active_issue(
            active, reason, best, loss_warn, allowed_countries
        )
    if active_status in ("clean", "minor-loss"):
        print(
            "verdict: active node %s is healthy (%.1f%% loss, %.0f ms avg)."
            % (_node_tag(active), active["loss"], active["avg_ms"] or 0.0)
        )
        return 0
    reason = "is %s (%.1f%% loss)" % (active_status, active["loss"])
    return _verdict_active_issue(
        active, reason, best, loss_warn, allowed_countries
    )


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("hosts", nargs="*", help="explicit hostnames/IPs to rank")
    parser.add_argument("--iface", default=None, help="physical interface (e.g. en0)")
    parser.add_argument("--count", type=int, default=10, help="ICMP probes per host")
    parser.add_argument("--interval", type=float, default=0.2, help="probe interval (s)")
    parser.add_argument("--timeout", type=int, default=5, help="ping deadline (s)")
    parser.add_argument(
        "--loss-warn", type=float, default=5.0, help="degraded loss threshold (%%)"
    )
    parser.add_argument(
        "--canary", default=DEFAULT_CANARY, help="local ISP canary IP"
    )
    parser.add_argument(
        "--country",
        default=None,
        help="comma-separated ISO country codes to require (e.g. US or US,CA)",
    )
    parser.add_argument(
        "--no-geo",
        action="store_true",
        help="skip IP geolocation lookup",
    )
    parser.add_argument(
        "--no-siblings",
        action="store_true",
        help="only test the active VPN server without sibling expansion",
    )
    return parser


def _attach_geo(raw_results, enabled):
    """Attach ip-api.com geo dicts onto resolved probe results in place."""
    if not enabled:
        return
    geo_map = lookup_geo_batch([r.get("ip") for r in raw_results if r.get("ip")])
    for res in raw_results:
        ip = res.get("ip")
        if ip and ip in geo_map:
            res["geo"] = geo_map[ip]


def _run_probes(hosts, canary, iface, args):
    """Probe the ISP canary and all candidate hosts in parallel."""
    targets = [canary] + hosts if canary else list(hosts)
    with ThreadPoolExecutor(max_workers=min(8, len(targets))) as pool:
        futures = {
            h: pool.submit(
                probe_host, h, iface, args.count, args.interval, args.timeout
            )
            for h in targets
        }
        canary_res = futures[canary].result() if canary else None
        raw_results = [futures[h].result() for h in hosts]
    return canary_res, raw_results


def _print_table(
    raw_results, active_name, active_ip, loss_warn, allowed_countries, show_geo
):
    """Sort and print benchmark rows; return the ranked list."""
    resolved = [r for r in raw_results if not r.get("error")]
    failed = [r for r in raw_results if r.get("error")]
    ranked = (
        rank_results(resolved, allowed_countries=allowed_countries)
        if resolved
        else rank_results(failed, allowed_countries=allowed_countries)
    )

    active_marker = (
        active_name if any(r["host"] == active_name for r in ranked) else active_ip
    )
    for res in ranked:
        print(
            format_row(
                res,
                active_target=active_marker,
                loss_warn=loss_warn,
                allowed_countries=allowed_countries,
                show_geo=show_geo,
            )
        )
    if resolved:
        for res in failed:
            if not res["error"].startswith("dns:"):
                print(
                    format_row(
                        res,
                        active_target=active_marker,
                        loss_warn=loss_warn,
                        allowed_countries=allowed_countries,
                        show_geo=show_geo,
                    )
                )
    return ranked


def main(argv):
    args = build_parser().parse_args(argv[1:])
    allowed_countries = parse_country_filter(args.country)
    if allowed_countries and args.no_geo:
        print(
            "vpn_node_rank: --country requires geolocation (do not combine with --no-geo).",
            file=sys.stderr,
        )
        return 2

    iface = args.iface or detect_physical_iface()
    active_name, active_ip = detect_active_vpn()

    hosts = list(args.hosts) or expand_sibling_hosts(
        active_name, active_ip, include_siblings=not args.no_siblings
    )
    if not hosts:
        print(
            "vpn_node_rank: no active VPN server detected; pass hostnames/IPs explicitly.",
            file=sys.stderr,
        )
        return 2

    region_note = (
        ", country=%s" % _region_label(allowed_countries) if allowed_countries else ""
    )
    print(
        "== VPN upstream node rank (iface: %s, %d pings each, bypassing utun%s) =="
        % (iface or "default", args.count, region_note)
    )
    if active_name or active_ip:
        print("active VPN: %s (%s)" % (active_name or "-", active_ip or "-"))

    canary_res, raw_results = _run_probes(hosts, args.canary, iface, args)
    _attach_geo(raw_results, enabled=not args.no_geo)
    if canary_res:
        print(
            "ISP canary: %s"
            % format_row(canary_res, loss_warn=args.loss_warn, show_geo=False).strip()
        )
    print()

    ranked = _print_table(
        raw_results,
        active_name,
        active_ip,
        args.loss_warn,
        allowed_countries,
        show_geo=not args.no_geo,
    )
    return _print_verdict(
        ranked,
        canary_res,
        active_name,
        active_ip,
        args.loss_warn,
        allowed_countries=allowed_countries,
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv))
