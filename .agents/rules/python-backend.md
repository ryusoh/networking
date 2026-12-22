---
paths:
  - 'nas_proxy/**'
  - 'nas_tools/**'
  - 'retriever/**'
  - 'vps_kernel_proxy/**'
  - 'vps_user_proxy/**'
  - 'vmware/**'
  - 'bin/**'
  - 'tools/**'
  - 'pyproject.toml'
---

# Python, C & Shell Tooling Rules

- **Python test suite (`make test-py`):** Builds `nas_tools` C binaries (`wol`, `netmon`, `lan_scanner`, `speedtest`) first, then runs pytest over `nas_proxy`, `retriever`, `vps_kernel_proxy`, `nas_tools`, `bin`, and `tools` with `--cov-fail-under=94`. On macOS, pass `PY=/Users/lz/dev/.venv/bin/python3` if system `python3` lacks `pytest`/`xenon`. For `tools/research/anki_density*.py` (requires `jieba`), use `./venv/bin/python`.
- **Docker/macOS binary mismatch:** A prior `make precommit-docker` run can leave Linux-arch binaries in the checkout, causing `Exec format error` in `make test-py` / `make test-nas`. Fix with `make -C nas_tools clean all && make -C nas_proxy clean` (`docs/ci-gotchas.md`).
- **Complexity & mutation:** `make lint` runs `xenon --max-average A --max-modules C --max-absolute C` over `nas_proxy`, `retriever`, `vps_kernel_proxy`, `nas_tools`, and `bin`. Survey targets with `python3 -m radon cc nas_proxy retriever vps_kernel_proxy nas_tools bin -s -n B`. `make mutate-py` (mutmut) is informational only; rank least-covered files with `python3 bin/coverage_rank.py --limit 5`.
- **Privileged & toolchain-gated tests:** Raw-socket tests (`nas_tools` `test_netmon_run` ICMP, `test_lan_scanner_run` `eth0`) and `vps_kernel_proxy` `test_ebpf.py`'s `test_compilation_success` (Linux + `clang` + `<bpf/bpf_helpers.h>`) self-skip via `skipUnless`; guard new privileged or toolchain-dependent tests the same way. `make test-ebpf` is ignored (`-@`) without `ebpf-builder`.
- **Acceptance vs unit tests:** Keep real loopback TCP acceptance tests in `nas_proxy/__tests__/test_socks5_bridge_acceptance.py` and mocked unit tests in `test_cache_proxy.py`.
- **C, Python & macOS bash 3.2:** Reuse pooled structures in `nas_proxy` (`conn_pool.c`) to avoid per-request `malloc`/`memcpy`. Cache repeated I/O or subprocess calls with `functools.lru_cache` and prefer set/dict lookups in Python. In `bin/*.sh` on macOS `/bin/bash` 3.2, expand possibly-empty arrays as `${arr[@]+"${arr[@]}"}` under `set -u`, use BSD `stat -f%z <file>`, and note `ping` uses `-t <seconds>` and `-W <milliseconds>`.
