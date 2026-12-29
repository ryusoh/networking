# VPN & Proxy Diagnostics Runbook

Operational reference for the macOS VPN, fake-ip TUN, and proxy diagnostic
scripts in `bin/`. For the underlying 2026-07-28 investigation and TCP-over-TCP
/ QUIC protocol rationale, see
[streaming-stalls.md](research/streaming-stalls.md).

## Symptom-to-Tool Triage

| Symptom                                                                          | Tool                              | Fix / Action                                                       |
| :------------------------------------------------------------------------------- | :-------------------------------- | :----------------------------------------------------------------- |
| Internet dead after VPN disconnect (`SSL_ERROR_SYSCALL` or timeouts)             | `bin/vpn-recover`                 | Run `bin/vpn-recover --fix`                                        |
| Direct domains fail (`DNS_PROBE_FINISHED_BAD_CONFIG`) while proxied sites work   | `bin/shadowrocket-dns-fix`        | Run `bin/shadowrocket-dns-fix --fix`                               |
| System proxy / TUN shows connected, `curl` fails with 503 or `SSL_ERROR_SYSCALL` | `bin/vpn-proxy-check`             | Run `bin/vpn-proxy-check --fix`                                    |
| Ping and DNS work, HTTPS/TLS handshakes hang or drop large packets               | `bin/vpn-mtu-check`               | Run `bin/vpn-mtu-check --fix`                                      |
| Cannot tell whether failure is DNS, proxy path, rule/node, or remote host        | `bin/proxy_path_diag.py <host>`   | Follow verdict (`dns` / `proxy-path` / `rule-or-node` / `host-up`) |
| Mail can receive but sending times out, even when TCP connects                   | `bin/smtp_path_diag.py <host>`    | Compare SMTP over TLS before changing nodes                        |
| Flipping proxy nodes in UI until a blocked host answers                          | `bin/proxy_watch.py <host>`       | Watch per-poll status lines until exit 0                           |
| App/installer update loops forever ("installing updates") while proxy/TUN active | `bin/resumable_fetch.py`          | Pre-fetch the stalled asset with resume, then relaunch the app     |
| thinkorswim stuck on "installing updates" after a proxy drop                     | `bin/tos-launch`                  | Probe the path; starts with `skip_update` when it is dead          |
| Video stalls despite high parallel speedtest results                             | `bin/stream-check --watch <port>` | Pick node with fewest sub-540p seconds                             |
| Choosing the cleanest upstream VPN node on lossy paths                           | `bin/vpn_node_rank.py`            | Rank sibling nodes directly over physical interface                |

## Script Reference

### `bin/stream-check`

Single-stream throughput and freeze detector (HLS playback fails on sequential
1-stream freezes that multi-connection speedtests mask).

```bash
bin/stream-check [--watch] [proxy-spec] [probe-url]
```

- `proxy-spec`: port (`7897`), URL (`http://127.0.0.1:7897`, `socks5h://...`),
  or empty for direct.
- `--watch`: downloads a 40 MB object (default probe uses Cloudflare speedtest
  20 MB / 40 MB), samples every second, and reports stretches below the ~0.3 MB/s
  540p threshold.
- Approximate HLS thresholds: 540p ~2 Mbps, 720p ~3 Mbps, 1080p ~8 Mbps, 4K
  ~20 Mbps.

### `bin/vpn-recover`

Diagnoses and repairs macOS fallout left behind by Astrill (WireGuard /
StealthVPN) or proxy-VPN (Shadowrocket, Clash Verge, mihomo) teardown: stale
`default` routes pointing at dead `utun*` interfaces, leftover `198.18.x.x`
fake-ip DNS servers, zombie tunnel-provider processes (`MacPacketTunnel`,
`neagent`), and poisoned DNS/ARP caches.

```bash
bin/vpn-recover        # diagnose only (no sudo)
bin/vpn-recover --fix  # apply repairs (prompts for sudo when required)
```

Exit codes: `0` healthy, `1` problems found or post-fix verification failed.

### `bin/vpn-mtu-check`

Detects and repairs MTU / path-MTU blackholes on macOS `utun*` tunnels where
small packets (ping, DNS) succeed but TLS handshakes stall.

```bash
bin/vpn-mtu-check        # diagnose only (no sudo)
bin/vpn-mtu-check --fix  # adjust MTU to working ceiling (needs sudo)
```

Exit codes: `0` no MTU issue, `1` MTU issue detected (or non-macOS host).

### `bin/vpn-proxy-check`

Detects and clears dead Shadowrocket/Clash local-proxy blackholes on macOS when
a system proxy or TUN is active without upstream connectivity.

```bash
bin/vpn-proxy-check        # diagnose only
bin/vpn-proxy-check --fix  # clear dead proxy settings (needs sudo)
```

Exit codes: `0` proxy healthy, `1` dead proxy detected (or non-macOS host).

### `bin/shadowrocket-dns-fix`

Detects and repairs Shadowrocket's circular `dns-server = system` loop in
fake-ip TUN mode, where DIRECT-routed domains resolve through the tunnel's own
`198.18.x.x` resolver and time out.

```bash
bin/shadowrocket-dns-fix              # diagnose only
bin/shadowrocket-dns-fix --fix [dns]  # set explicit upstream DNS (default 223.5.5.5) and restart app
```

Exit codes: `0` healthy or repaired, `1` vulnerable config found or repair
verification failed.

### `bin/proxy_path_diag.py`

End-to-end path diagnosis for a single host behind a fake-ip/TUN proxy client.
Checks system DNS (flagging `198.18.0.0/15` fake-ip answers), DoH ground truth
(`dns.google`), `scutil` / common local proxy ports, and per-path `curl`
TCP/TLS/HTTP timings, printing a verdict (`dns`, `proxy-path`, `rule-or-node`,
or `host-up`).

```bash
python3 bin/proxy_path_diag.py <host> [extra_https_url ...]
```

Exit codes: `0` host reachable, `1` unreachable, `2` usage error.

### `bin/smtp_path_diag.py`

A fake-IP tunnel can accept TCP while the remote SMTP greeting or TLS
handshake stalls. Test the sending protocol before changing credentials or
switching nodes. The probe uses curl with certificate verification, implicit
TLS on 465 and mandatory STARTTLS on 587. It sends `NOOP` without logging in
or submitting mail. A successful check requires an encrypted SMTP 250 reply.

```bash
python3 bin/smtp_path_diag.py smtp.gmail.com
python3 bin/smtp_path_diag.py smtp.gmail.com --compare en0
```

- `system` uses the hostname and normal socket routing, including any TUN.
  SMTP probes ignore curl configuration and environment proxies. A nonzero
  `tcp` time with `tls=0` means TCP connected but TLS never completed. A
  `(fake-ip)` peer identifies the local tunnel. Its outbound policy can
  still be either DIRECT or PROXY.
- `--compare` also queries Google DNS over HTTPS and tests one public address
  per available family. Each pair keeps the same IP, port and TLS hostname.
  `pinned` uses normal routing to that IP, which can match different rules
  from the hostname. The interface row binds to the named interface. Use a
  physical interface only when direct connections outside the VPN are wanted.
- If the interface succeeds and the normal path fails repeatedly, check the
  active routing rule. For Shadowrocket, a reversible local module with
  `DOMAIN,smtp.gmail.com,DIRECT` under `[Rule]` limits the exception to that
  hostname. Verify the match in Test Rules, then repeat the **system** probe.
  DNS answers rotate, so keep the rule hostname-based and recheck intermittent
  failures. Authentication and delivery remain untested.

Exit codes: `0` both system probes passed, `1` either failed, `2` usage error.
Comparison results never override the system result.

### `bin/proxy_watch.py`

Companion to `proxy_path_diag.py` that polls `<host>` through the discovered
local proxy while you switch nodes in the client UI.

```bash
python3 bin/proxy_watch.py <host> [--interval S] [--url URL]
```

Default `--interval` is `10` seconds; default `--url` is `https://<host>/`.
Exit codes: `0` host became reachable, `130` interrupted, `2` usage error.

### `bin/resumable_fetch.py`

Fetches one large asset through a proxy path that drops transfers, using
`curl -C -` so every attempt continues from the bytes already on disk. Bootstrap
updaters that cannot resume (install4j/JNLP launchers, Electron auto-updaters)
restart the same object from byte 0 on each launch, so a repeatedly dropped
90 MB download looks like an infinite "installing updates" loop.

```bash
python3 bin/resumable_fetch.py <url> [-o PATH] [--proxy SPEC] [--expect-bytes N] \
    [--sha256 HEX] [--retries N] [--stall-seconds S] [--quiet]
```

- `--proxy`: port (`1082`) or URL (`http://127.0.0.1:1082`, `socks5h://...`);
  default is direct. Use the same path the app uses, from `proxy_path_diag.py`.
- `--stall-seconds`: abort an attempt after N seconds below 1 KB/s (default 30)
  so a silent stall retries instead of hanging.
- `--expect-bytes` / `--sha256`: checked after the final attempt; a mismatch is
  a failure, not a retry.
- Prints one line of JSON (`path`, `bytes`, `attempts`, `seconds`,
  `bytes_per_second`, `verified`).

Exit codes: `0` fetched and verified, `1` failed or verification mismatch,
`2` usage error.

### `bin/tos-launch`

Starts thinkorswim without the launcher's update loop. The launcher fetches the
update index before it starts the client; when the proxy path is dead the fetch
fails, the launcher falls back to the update path, that fails too, and the
window sits on "installing updates" indefinitely. The launcher honours a literal
`skip_update` argument (`com.devexperts.jnlp.UpdateManager`) that skips the
check and starts the installed version.

```bash
bin/tos-launch                 # probe the path, then start the app
bin/tos-launch --skip-update   # always start with skip_update
bin/tos-launch --check         # report path state only; start nothing
bin/tos-launch --proxy URL     # probe URL instead of the scutil system proxy
```

One canary request (8 s) picks the mode: alive → normal launch, so the update
check still runs; dead → `open -a thinkorswim.app --args skip_update`, so the
updater cannot block startup. The app opens either way, but login still needs a
working proxy, so repair the tunnel before signing in. `open` ignores `--args`
when thinkorswim is already running.

Exit codes: `0` started, or `--check` saw a live path; `1` nothing started (dead
path under `--check`, missing app bundle, launch failure); `2` usage error.

### `bin/vpn_node_rank.py`

Ranks VPN upstream servers directly over the physical interface (bypassing
`utun*` so userspace TUN stubs cannot mask real packet loss). Discovers the
active VPN via `scutil --nc` (falling back to Shadowrocket `MacPacketTunnel`
sockets when `scutil --nc` has no real remote address), bypasses
`198.18.0.0/15` fake-ip TUN DNS via direct `dig` / DoH, and expands
JustMySocks/Jamjams `c<N>s<M>.<domain>` sibling nodes (`s1..s5`, `s801`) unless
`--no-siblings` is passed.

```bash
python3 bin/vpn_node_rank.py [options] [host ...]
```

Key options: `--iface`, `--count`, `--interval`, `--timeout`, `--loss-warn`,
`--canary`, `--country` (comma-separated ISO codes, e.g. `US,CA`), `--no-geo`,
`--no-siblings`.
Exit codes: `0` active/best node below `--loss-warn`, `1` degraded or no healthy
node found, `2` usage or discovery error.

## Core Operational Rules

- **Do not stack VPN clients:** running a system VPN (e.g. Shadowrocket)
  alongside another proxy/TUN client (e.g. mihomo) nests TCP-over-TCP and
  multiplies multi-second freezes. Run `bin/vpn-recover` after tearing down a
  stacked client.
- **Benchmark freeze rate, not parallel speedtests:** pick nodes by fewest
  sub-540p seconds in `bin/stream-check --watch` at watching hours rather than
  aggregate speedtest throughput.
- **Do not quit a stalled app update:** a bootstrap updater without resume
  support restarts the current object from byte 0, so quitting mid-download
  repeats the same work on every launch. Watch the staging `*.tmp` size or the
  updater log to tell "slow" from "stuck", then pre-fetch the object with
  `bin/resumable_fetch.py` and relaunch. If the updater is already looping,
  `bin/tos-launch` starts the installed version with `skip_update` while you
  repair the proxy path.
- **Self-hosted QUIC alternative:** when upstream paths remain lossy, moving the
  tunnel to a QUIC-based protocol (Hysteria2 or TUIC) on your own VPS replaces
  multi-second TCP RTO stalls with fast Probe Timeout (PTO) probes; see
  [vps_user_proxy/README.md](../vps_user_proxy/README.md).
