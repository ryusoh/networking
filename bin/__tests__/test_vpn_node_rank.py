"""Tests for bin/vpn_node_rank.py.

All parsing, sibling expansion, ranking, and CLI verdict paths are tested
against deterministic fixtures and monkeypatched probes — no live network
access is performed.
"""

import importlib.util
import os

BIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(BIN_DIR, "vpn_node_rank.py")

_spec = importlib.util.spec_from_file_location("vpn_node_rank", SCRIPT)
vnr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vnr)

NETSTAT_SAMPLE = """Routing tables

Internet:
Destination        Gateway            Flags               Netif Expire
default            link#19            UCSg                utun4
default            192.168.1.1        UGScIg                en0
1.1.1.1            link#19            UHWIig              utun4
"""

SCUTIL_LIST_SAMPLE = """Available network connection services in the current set (*=enabled):
* (Disconnected)   37A7D20A-9B42-4ADE-8F2D-65BAF87AD974 VPN (com.liguangming.Shadowrocket) "Shadowrocket" [VPN]
* (Connected)      0FC13490-629C-493B-BFAA-630E6C58604C VPN (net.fiberlogic.jamjams-standalone) "c62s2.portablesubmarines.com" [VPN]
"""

SCUTIL_SHOW_SAMPLE = """* (Connected) 0FC13490-629C-493B-BFAA-630E6C58604C VPN "c62s2.portablesubmarines.com"
VPN <dictionary> {
  OnDemandEnabled : TRUE
  RemoteAddress : 144.34.180.123:443
}
"""

PING_MAC_CLEAN = """PING 104.193.9.150 (104.193.9.150): 56 data bytes
--- 104.193.9.150 ping statistics ---
10 packets transmitted, 10 packets received, 0.0% packet loss
round-trip min/avg/max/stddev = 149.000/157.610/215.665/19.699 ms
"""

PING_MAC_LOSS = """PING 144.34.180.123 (144.34.180.123): 56 data bytes
--- 144.34.180.123 ping statistics ---
10 packets transmitted, 8 packets received, 20.0% packet loss
round-trip min/avg/max/stddev = 220.744/229.718/252.375/11.254 ms
"""

PING_LINUX_DEAD = """PING 192.0.2.1 (192.0.2.1) 56(84) bytes of data.
--- 192.0.2.1 ping statistics ---
5 packets transmitted, 0 received, 100% packet loss, time 4099ms
"""


def test_parse_physical_iface_skips_utun():
    assert vnr.parse_physical_iface(NETSTAT_SAMPLE) == "en0"
    assert vnr.parse_physical_iface("default link#19 UCSg utun4\n") is None


def test_parse_connected_vpn_and_remote_address():
    assert vnr.parse_connected_vpn(SCUTIL_LIST_SAMPLE) == (
        "0FC13490-629C-493B-BFAA-630E6C58604C",
        "c62s2.portablesubmarines.com",
    )
    assert vnr.parse_connected_vpn("* (Disconnected) 123 VPN \"x\"\n") is None
    assert vnr.parse_remote_address(SCUTIL_SHOW_SAMPLE) == "144.34.180.123"
    assert vnr.parse_remote_address("RemoteAddress : [2001:db8::1]:443\n") == "2001:db8::1"


def test_expand_sibling_hosts_jms_pattern():
    hosts = vnr.expand_sibling_hosts("c62s2.portablesubmarines.com", "144.34.180.123")
    assert hosts == [
        "c62s1.portablesubmarines.com",
        "c62s2.portablesubmarines.com",
        "c62s3.portablesubmarines.com",
        "c62s4.portablesubmarines.com",
        "c62s5.portablesubmarines.com",
        "c62s801.portablesubmarines.com",
    ]
    # Custom suffix outside defaults is preserved.
    extra = vnr.expand_sibling_hosts("c62s802.portablesubmarines.com")
    assert extra[-1] == "c62s802.portablesubmarines.com"
    # --no-siblings keeps only the active target.
    single = vnr.expand_sibling_hosts(
        "c62s2.portablesubmarines.com", "144.34.180.123", include_siblings=False
    )
    assert single == ["c62s2.portablesubmarines.com"]
    # Non-hostname VPN label falls back to RemoteAddress IP.
    assert vnr.expand_sibling_hosts("Shadowrocket", "144.34.180.123") == [
        "144.34.180.123"
    ]


def test_parse_ping_output_clean_loss_and_dead():
    clean = vnr.parse_ping_output(PING_MAC_CLEAN)
    assert clean["tx"] == 10 and clean["rx"] == 10
    assert clean["loss"] == 0.0
    assert clean["avg_ms"] == 157.61
    assert vnr.classify_result(clean) == "clean"

    degraded = vnr.parse_ping_output(PING_MAC_LOSS)
    assert degraded["loss"] == 20.0
    assert vnr.classify_result(degraded) == "degraded"

    dead = vnr.parse_ping_output(PING_LINUX_DEAD)
    assert dead["rx"] == 0 and dead["avg_ms"] is None
    assert vnr.classify_result(dead) == "unreachable"


def test_rank_results_orders_by_loss_then_rtt():
    items = [
        {"host": "s2", "ip": "1.1.1.2", "rx": 8, "loss": 20.0, "avg_ms": 230.0, "error": None},
        {"host": "s5", "ip": "1.1.1.5", "rx": 10, "loss": 0.0, "avg_ms": 158.0, "error": None},
        {"host": "s1", "ip": "1.1.1.1", "rx": 10, "loss": 0.0, "avg_ms": 120.0, "error": None},
        {"host": "s3", "ip": None, "rx": 0, "loss": 100.0, "avg_ms": None, "error": "dns"},
    ]
    assert [r["host"] for r in vnr.rank_results(items)] == ["s1", "s5", "s2", "s3"]


def test_build_ping_cmd_platform_flags():
    mac = vnr.build_ping_cmd("1.2.3.4", "en0", 10, 0.2, 5, platform="darwin")
    assert mac == ["ping", "-c", "10", "-i", "0.2", "-t", "5", "-b", "en0", "1.2.3.4"]
    linux = vnr.build_ping_cmd("1.2.3.4", "eth0", 5, 0.5, 4, platform="linux")
    assert linux == ["ping", "-c", "5", "-i", "0.5", "-w", "4", "-I", "eth0", "1.2.3.4"]


def test_main_recommends_clean_sibling_when_active_degraded(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(
        vnr,
        "detect_active_vpn",
        lambda: ("c62s2.portablesubmarines.com", "144.34.180.123"),
    )
    fake = {
        "223.5.5.5": {"host": "223.5.5.5", "ip": "223.5.5.5", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 8.0, "avg_ms": 17.0, "max_ms": 30.0, "error": None},
        "c62s1.portablesubmarines.com": {"host": "c62s1.portablesubmarines.com", "ip": "95.163.196.228", "tx": 10, "rx": 9, "loss": 10.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 260.0, "error": None},
        "c62s2.portablesubmarines.com": {"host": "c62s2.portablesubmarines.com", "ip": "144.34.180.123", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 252.0, "error": None},
        "c62s3.portablesubmarines.com": {"host": "c62s3.portablesubmarines.com", "ip": "144.168.59.96", "tx": 10, "rx": 6, "loss": 40.0, "min_ms": 188.0, "avg_ms": 224.0, "max_ms": 303.0, "error": None},
        "c62s4.portablesubmarines.com": {"host": "c62s4.portablesubmarines.com", "ip": "23.106.128.134", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 86.0, "avg_ms": 94.0, "max_ms": 117.0, "error": None},
        "c62s5.portablesubmarines.com": {"host": "c62s5.portablesubmarines.com", "ip": "104.193.9.150", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 149.0, "avg_ms": 158.0, "max_ms": 216.0, "error": None},
        "c62s801.portablesubmarines.com": {"host": "c62s801.portablesubmarines.com", "ip": None, "tx": 0, "rx": 0, "loss": 100.0, "min_ms": None, "avg_ms": None, "max_ms": None, "error": "dns: nodename"},
    }
    monkeypatch.setattr(vnr, "probe_host", lambda h, *_a, **_kw: fake[h])
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: {})

    rc = vnr.main(["vpn_node_rank.py"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "switch to c62s5.portablesubmarines.com" in out
    assert "* c62s2.portablesubmarines.com" in out


def test_main_country_filter_skips_non_us_and_picks_clean_us(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(
        vnr,
        "detect_active_vpn",
        lambda: ("c62s2.portablesubmarines.com", "144.34.180.123"),
    )
    fake = {
        "223.5.5.5": {"host": "223.5.5.5", "ip": "223.5.5.5", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 8.0, "avg_ms": 17.0, "max_ms": 30.0, "error": None},
        "c62s1.portablesubmarines.com": {"host": "c62s1.portablesubmarines.com", "ip": "95.163.196.228", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 200.0, "avg_ms": 210.0, "max_ms": 225.0, "error": None},
        "c62s2.portablesubmarines.com": {"host": "c62s2.portablesubmarines.com", "ip": "144.34.180.123", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 252.0, "error": None},
        "c62s3.portablesubmarines.com": {"host": "c62s3.portablesubmarines.com", "ip": "144.168.59.96", "tx": 10, "rx": 6, "loss": 40.0, "min_ms": 188.0, "avg_ms": 224.0, "max_ms": 303.0, "error": None},
        "c62s4.portablesubmarines.com": {"host": "c62s4.portablesubmarines.com", "ip": "23.106.128.134", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 85.0, "avg_ms": 94.0, "max_ms": 110.0, "error": None},
        "c62s5.portablesubmarines.com": {"host": "c62s5.portablesubmarines.com", "ip": "104.193.9.150", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 149.0, "avg_ms": 158.0, "max_ms": 216.0, "error": None},
        "c62s801.portablesubmarines.com": {"host": "c62s801.portablesubmarines.com", "ip": "176.122.136.83", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 250.0, "error": None},
    }
    geos = {
        "95.163.196.228": {"country": "US", "city": "Los Angeles"},
        "144.34.180.123": {"country": "US", "city": "Los Angeles"},
        "144.168.59.96": {"country": "US", "city": "Los Angeles"},
        "23.106.128.134": {"country": "JP", "city": "Osaka"},
        "104.193.9.150": {"country": "NL", "city": "Amsterdam"},
        "176.122.136.83": {"country": "US", "city": "Los Angeles"},
    }
    monkeypatch.setattr(vnr, "probe_host", lambda h, *_a, **_kw: dict(fake[h]))
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: geos)

    rc = vnr.main(["vpn_node_rank.py", "--country", "US"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "NL (Amsterdam)" in out
    assert "JP (Osaka)" in out
    assert "wrong-region" in out
    assert "switch to c62s1.portablesubmarines.com (US)" in out


def test_main_country_filter_warns_when_active_in_wrong_country(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(
        vnr,
        "detect_active_vpn",
        lambda: ("c62s5.portablesubmarines.com", "104.193.9.150"),
    )
    fake = {
        "223.5.5.5": {"host": "223.5.5.5", "ip": "223.5.5.5", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 8.0, "avg_ms": 17.0, "max_ms": 30.0, "error": None},
        "c62s1.portablesubmarines.com": {"host": "c62s1.portablesubmarines.com", "ip": "95.163.196.228", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 200.0, "avg_ms": 210.0, "max_ms": 225.0, "error": None},
        "c62s2.portablesubmarines.com": {"host": "c62s2.portablesubmarines.com", "ip": "144.34.180.123", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 252.0, "error": None},
        "c62s3.portablesubmarines.com": {"host": "c62s3.portablesubmarines.com", "ip": "144.168.59.96", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 252.0, "error": None},
        "c62s4.portablesubmarines.com": {"host": "c62s4.portablesubmarines.com", "ip": "23.106.128.134", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 85.0, "avg_ms": 94.0, "max_ms": 110.0, "error": None},
        "c62s5.portablesubmarines.com": {"host": "c62s5.portablesubmarines.com", "ip": "104.193.9.150", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 149.0, "avg_ms": 158.0, "max_ms": 216.0, "error": None},
        "c62s801.portablesubmarines.com": {"host": "c62s801.portablesubmarines.com", "ip": "176.122.136.83", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 250.0, "error": None},
    }
    geos = {
        "95.163.196.228": {"country": "US", "city": "Los Angeles"},
        "144.34.180.123": {"country": "US", "city": "Los Angeles"},
        "144.168.59.96": {"country": "US", "city": "Los Angeles"},
        "23.106.128.134": {"country": "JP", "city": "Osaka"},
        "104.193.9.150": {"country": "NL", "city": "Amsterdam"},
        "176.122.136.83": {"country": "US", "city": "Los Angeles"},
    }
    monkeypatch.setattr(vnr, "probe_host", lambda h, *_a, **_kw: dict(fake[h]))
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: geos)

    rc = vnr.main(["vpn_node_rank.py", "--country", "US"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "is outside --country US" in out
    assert "switch to c62s1.portablesubmarines.com (US)" in out


def test_main_country_filter_reports_when_all_us_degraded(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(
        vnr,
        "detect_active_vpn",
        lambda: ("c62s2.portablesubmarines.com", "144.34.180.123"),
    )
    fake = {
        "223.5.5.5": {"host": "223.5.5.5", "ip": "223.5.5.5", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 8.0, "avg_ms": 17.0, "max_ms": 30.0, "error": None},
        "c62s1.portablesubmarines.com": {"host": "c62s1.portablesubmarines.com", "ip": "95.163.196.228", "tx": 10, "rx": 9, "loss": 10.0, "min_ms": 200.0, "avg_ms": 210.0, "max_ms": 225.0, "error": None},
        "c62s2.portablesubmarines.com": {"host": "c62s2.portablesubmarines.com", "ip": "144.34.180.123", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 252.0, "error": None},
        "c62s3.portablesubmarines.com": {"host": "c62s3.portablesubmarines.com", "ip": "144.168.59.96", "tx": 10, "rx": 6, "loss": 40.0, "min_ms": 188.0, "avg_ms": 224.0, "max_ms": 303.0, "error": None},
        "c62s4.portablesubmarines.com": {"host": "c62s4.portablesubmarines.com", "ip": "23.106.128.134", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 85.0, "avg_ms": 94.0, "max_ms": 110.0, "error": None},
        "c62s5.portablesubmarines.com": {"host": "c62s5.portablesubmarines.com", "ip": "104.193.9.150", "tx": 10, "rx": 10, "loss": 0.0, "min_ms": 149.0, "avg_ms": 158.0, "max_ms": 216.0, "error": None},
        "c62s801.portablesubmarines.com": {"host": "c62s801.portablesubmarines.com", "ip": "176.122.136.83", "tx": 10, "rx": 8, "loss": 20.0, "min_ms": 220.0, "avg_ms": 230.0, "max_ms": 250.0, "error": None},
    }
    geos = {
        "95.163.196.228": {"country": "US", "city": "Los Angeles"},
        "144.34.180.123": {"country": "US", "city": "Los Angeles"},
        "144.168.59.96": {"country": "US", "city": "Los Angeles"},
        "23.106.128.134": {"country": "JP", "city": "Osaka"},
        "104.193.9.150": {"country": "NL", "city": "Amsterdam"},
        "176.122.136.83": {"country": "US", "city": "Los Angeles"},
    }
    monkeypatch.setattr(vnr, "probe_host", lambda h, *_a, **_kw: dict(fake[h]))
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: geos)

    rc = vnr.main(["vpn_node_rank.py", "--country", "US"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "no clean US sibling was found" in out
    assert "switch to c62s5" not in out


def test_main_rejects_country_with_no_geo(capsys):
    rc = vnr.main(["vpn_node_rank.py", "--country", "US", "--no-geo"])
    assert rc == 2
    assert "--country requires geolocation" in capsys.readouterr().err


def test_main_exits_zero_when_active_healthy(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(
        vnr,
        "detect_active_vpn",
        lambda: ("c62s5.portablesubmarines.com", "104.193.9.150"),
    )
    monkeypatch.setattr(
        vnr,
        "probe_host",
        lambda h, *_a, **_kw: {
            "host": h,
            "ip": "104.193.9.150",
            "tx": 10,
            "rx": 10,
            "loss": 0.0,
            "min_ms": 149.0,
            "avg_ms": 158.0,
            "max_ms": 180.0,
            "error": None,
        },
    )
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: {})
    rc = vnr.main(["vpn_node_rank.py", "--no-siblings"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "active node c62s5.portablesubmarines.com is healthy" in out


def test_main_blames_local_isp_when_canary_degraded(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(vnr, "detect_active_vpn", lambda: (None, None))
    monkeypatch.setattr(
        vnr,
        "probe_host",
        lambda h, *_a, **_kw: {
            "host": h,
            "ip": "1.2.3.4",
            "tx": 10,
            "rx": 7,
            "loss": 30.0,
            "min_ms": 10.0,
            "avg_ms": 20.0,
            "max_ms": 50.0,
            "error": None,
        },
    )
    monkeypatch.setattr(vnr, "lookup_geo_batch", lambda ips, **_kw: {})
    rc = vnr.main(["vpn_node_rank.py", "example.com"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "local ISP/Wi-Fi baseline" in out


def test_main_errors_when_no_vpn_and_no_hosts(monkeypatch, capsys):
    monkeypatch.setattr(vnr, "detect_physical_iface", lambda: "en0")
    monkeypatch.setattr(vnr, "detect_active_vpn", lambda: (None, None))
    rc = vnr.main(["vpn_node_rank.py"])
    assert rc == 2
    assert "no active VPN server detected" in capsys.readouterr().err


def test_is_fake_ip_range():
    assert vnr.is_fake_ip("198.18.0.171") is True
    assert vnr.is_fake_ip("198.19.255.1") is True
    assert vnr.is_fake_ip("96.45.188.76") is False
    assert vnr.is_fake_ip("198.20.0.1") is False
    assert vnr.is_fake_ip("bad") is False


def test_parse_packet_tunnel_remote_picks_dominant_external_peer():
    lsof_sample = """COMMAND     PID USER   FD   TYPE DEVICE SIZE/OFF NODE NAME
MacPacket 40438   lz   12u  IPv4 0x1    0t0      TCP 127.0.0.1:1082 (LISTEN)
MacPacket 40438   lz   11u  IPv4 0x2    0t0      TCP 127.0.0.1:1082->127.0.0.1:49824 (ESTABLISHED)
MacPacket 40438   lz   80u  IPv4 0x3    0t0      UDP 192.168.1.4:63971->223.5.5.5:53
MacPacket 40438   lz   19u  IPv4 0x4    0t0      TCP 192.168.1.4:50826->17.57.145.150:5223 (ESTABLISHED)
MacPacket 40438   lz   16u  IPv4 0x5    0t0      TCP 192.168.1.4:49825->104.243.20.224:443 (ESTABLISHED)
MacPacket 40438   lz   17u  IPv4 0x6    0t0      TCP 192.168.1.4:49826->104.243.20.224:443 (ESTABLISHED)
MacPacket 40438   lz   18u  IPv4 0x7    0t0      TCP 192.168.1.4:49827->104.243.20.224:443 (ESTABLISHED)
MacPacket 40438   lz   20u  IPv4 0x8    0t0      TCP 192.168.1.4:49828->198.18.0.10:443 (ESTABLISHED)
MacPacket 40438   lz   21u  IPv4 0x9    0t0      TCP 192.168.1.4:49829->203.0.113.5:443 (CLOSE_WAIT)
"""
    assert vnr.parse_packet_tunnel_remote(lsof_sample) == "104.243.20.224"
    assert (
        vnr.parse_packet_tunnel_remote(
            "MacPacket 1 lz 1u IPv4 0x1 0t0 TCP 192.168.1.4:5000->96.45.188.76:443 (SYN_SENT)\n"
        )
        == "96.45.188.76"
    )
    assert vnr.parse_packet_tunnel_remote("") is None
    assert (
        vnr.parse_packet_tunnel_remote(
            "MacPacket 1 lz 1u IPv4 0x1 0t0 TCP 127.0.0.1:1082->127.0.0.1:5000 (ESTABLISHED)\n"
        )
        is None
    )


def test_detect_active_vpn_falls_back_to_packet_tunnel(monkeypatch):
    scutil_list = '* (Connected) 37A7D20A-9B42-4ADE-8F2D-65BAF87AD974 VPN (com.liguangming.Shadowrocket) "Shadowrocket" [VPN]\n'
    scutil_show = '* (Connected) 37A7D20A-9B42-4ADE-8F2D-65BAF87AD974 VPN "Shadowrocket"\nVPN <dictionary> {\n  RemoteAddress : Shadowrocket\n}\n'

    class _Proc:
        def __init__(self, stdout):
            self.stdout = stdout

    monkeypatch.setattr(vnr.sys, "platform", "darwin")
    monkeypatch.setattr(vnr.shutil, "which", lambda cmd: "/usr/sbin/scutil")
    monkeypatch.setattr(
        vnr.subprocess,
        "run",
        lambda cmd, **_kw: _Proc(scutil_list if "list" in cmd else scutil_show),
    )
    monkeypatch.setattr(vnr, "detect_packet_tunnel_remote", lambda: "104.243.20.224")
    assert vnr.detect_active_vpn() == ("Shadowrocket", "104.243.20.224")

    monkeypatch.setattr(
        vnr.subprocess,
        "run",
        lambda cmd, **_kw: _Proc(SCUTIL_LIST_SAMPLE if "list" in cmd else SCUTIL_SHOW_SAMPLE),
    )
    monkeypatch.setattr(
        vnr,
        "detect_packet_tunnel_remote",
        lambda: (_ for _ in ()).throw(AssertionError("should not probe lsof")),
    )
    assert vnr.detect_active_vpn() == (
        "c62s2.portablesubmarines.com",
        "144.34.180.123",
    )


def test_parse_dig_ipv4_skips_cname_and_fake_ip():
    out = "alias.example.com.\n198.18.0.171\n96.45.188.76\n"
    assert vnr.parse_dig_ipv4(out) == "96.45.188.76"
    assert vnr.parse_dig_ipv4("198.18.0.171\n") is None


def test_resolve_ipv4_bypasses_fake_ip(monkeypatch):
    monkeypatch.setattr(
        vnr.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(2, 1, 6, "", ("198.18.0.171", 0))],
    )
    monkeypatch.setattr(vnr, "resolve_bypass_ipv4", lambda host: "96.45.188.76")
    assert vnr.resolve_ipv4("c62s2.portablesubmarines.com") == ("96.45.188.76", None)


def test_resolve_ipv4_fails_clearly_when_bypass_unavailable(monkeypatch):
    monkeypatch.setattr(
        vnr.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(2, 1, 6, "", ("198.18.0.171", 0))],
    )
    monkeypatch.setattr(vnr, "resolve_bypass_ipv4", lambda host: None)
    assert vnr.resolve_ipv4("c62s2.portablesubmarines.com") == (
        None,
        "fake-ip 198.18.0.171 (TUN DNS bypass failed)",
    )


def test_resolve_ipv4_does_not_bypass_real_ip(monkeypatch):
    monkeypatch.setattr(
        vnr.socket,
        "getaddrinfo",
        lambda *_a, **_kw: [(2, 1, 6, "", ("96.45.188.76", 0))],
    )
    monkeypatch.setattr(
        vnr,
        "resolve_bypass_ipv4",
        lambda host: (_ for _ in ()).throw(AssertionError("should not bypass")),
    )
    assert vnr.resolve_ipv4("c62s2.portablesubmarines.com") == ("96.45.188.76", None)
