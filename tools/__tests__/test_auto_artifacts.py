"""Test the trust boundary between PR CI and the default-branch writer."""

import base64
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import artifact_metrics as metrics
from tools import auto_artifacts as auto

HEAD = "a" * 40
BASE = "b" * 40
PR = {
    "number": 42,
    "state": "open",
    "head": {"sha": HEAD, "repo": {"full_name": auto.REPO}},
    "base": {"sha": BASE},
}
TOKEN = "never-publish"
CODEX = {"id": 199175422, "login": "chatgpt-codex-connector[bot]"}


def test_workflow() -> None:
    workflow = yaml.load(
        Path(".github/workflows/pr-artifacts.yml").read_text(), Loader=yaml.BaseLoader
    )
    assert set(workflow["on"]["workflow_run"]["types"]) == {"requested", "completed"}
    assert "Review signal" in workflow["on"]["workflow_run"]["workflows"]
    assert "edited" in workflow["on"]["issue_comment"]["types"]
    assert workflow["on"]["schedule"]
    assert workflow["on"]["push"]["branches"] == ["main"]
    assert "github.sha" in workflow["concurrency"]["group"]
    job = workflow["jobs"]["reconcile"]
    assert job["continue-on-error"] == "true"
    assert {k for k, v in job["permissions"].items() if v == "write"} == {"pull-requests"}
    checkout, writer = job["steps"]
    assert checkout["with"] == {"ref": "refs/heads/main", "persist-credentials": "false"}
    assert writer["run"] == "python3 -m tools.auto_artifacts"

    relay = yaml.load(
        Path(".github/workflows/review-signal.yml").read_text(), Loader=yaml.BaseLoader
    )
    assert relay["permissions"] == {}
    assert relay["name"] == "Review signal"
    assert "pull_request_review" in relay["on"]
    assert relay["jobs"]["signal"]["steps"] == [{"run": "true"}]


def test_metrics(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    Path("coverage").mkdir()
    Path("coverage/coverage-summary.json").write_text(
        json.dumps({"total": {"lines": {"covered": 24, "total": 25}}})
    )
    Path("coverage/python.json").write_text(
        json.dumps({"totals": {"covered_lines": 0, "num_statements": 0}})
    )
    assert metrics.metrics() == "9600_na"
    with pytest.raises(ValueError):
        metrics.ratio(26, 25)


@pytest.fixture
def endpoints(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    marker = {
        "code_review": {"status": "completed", "commit_sha": HEAD, "has_any_findings": False},
        "security_review": {"commit_sha": HEAD, "has_unresolved_findings": True},
    }
    comment = {"user": CODEX, "body": f"<!-- codex-review-state:v1 {json.dumps(marker)} -->"}
    content = base64.b64encode(
        f"--bg-color-dark: #05070d; --text-color-dark: #ffffff; --green-dark: #123456; {TOKEN}".encode()
    ).decode()
    db: dict[str, Any] = {
        "pulls?per_page=100&page=1": [{**PR, "head": {"repo": None}}, PR],
        "pulls/42": PR,
        "pulls/42/files?per_page=100&page=1": [
            {"filename": f"adblock/{TOKEN}.js", "previous_filename": "nas_proxy/x.py"},
            {"filename": "AGENTS.md"},
            {"filename": "tests/a.py"},
            {"filename": "doc.md"},
            {"filename": "unclassified"},
        ],
        "pulls/42/reviews?per_page=100&page=1": [
            {"state": "APPROVED", "commit_id": HEAD},
            {"state": "CHANGES_REQUESTED", "commit_id": BASE},
        ],
        "issues/42/comments?per_page=100&page=1": [
            comment,
            {"user": CODEX, "body": TOKEN},
            {"user": {"id": 1}, "body": comment["body"]},
        ],
        f"pulls/42/artifacts?commit_oid={HEAD}": [],
        f"contents/{auto.THEME}?ref={BASE}": {"content": content},
        f"contents/{auto.THEME}?ref={HEAD}": {"content": content},
        f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={HEAD}&per_page=1": {
            "workflow_runs": [
                {
                    "id": 19,
                    "run_attempt": 2,
                    "conclusion": "success",
                    "head_repository": {"full_name": auto.REPO},
                }
            ]
        },
        "actions/runs/19/artifacts?per_page=100": {
            "artifacts": [{"name": f"pr-metrics-v1-42-{BASE}-2-9700_9800", "expired": False}]
        },
        "writes": {},
    }

    def fake(*args: str) -> str:
        assert args[:2] == ("gh", "api")
        path = args[2].removeprefix(auto.ROOT + "/")
        if len(args) == 3:
            return json.dumps(db[path])
        assert path.startswith("pulls/42/artifacts/automatic-")
        assert args[3:5] == ("-X", "PUT")
        assert f"commit_oid={HEAD}" in args
        assert TOKEN not in args[-1]
        assert HEAD in args[-1]
        if db.get("error") == path:
            raise OSError(TOKEN)
        db["writes"][path.split("/")[-1]] = args[-1][5:]
        return "{}"

    monkeypatch.setattr(auto, "run", fake)
    monkeypatch.setattr(
        auto,
        "snapshot",
        lambda url, sha, merged=False: {"statusCheckRollup": [{"state": "SUCCESS", "name": TOKEN}]},
    )
    return db


def test_all_and_repeat(endpoints: dict[str, Any]) -> None:
    auto.main()
    sent = endpoints["writes"]
    assert "97%" in sent["automatic-verification"]
    assert "98%" in sent["automatic-verification"]
    assert len(sent) == 4
    assert "#05070d" in sent["automatic-visual"]
    assert "Interface" in sent["automatic-architecture"]
    assert "APPROVED" in sent["automatic-review"]
    assert "CHANGES_REQUESTED" not in sent["automatic-review"]
    assert "unresolved findings" in sent["automatic-review"]
    endpoints[f"pulls/42/artifacts?commit_oid={HEAD}"] = [
        {"creator": {"login": auto.BOT}, "body": body, "name": name, "commit_oid": HEAD}
        for name, body in sent.items()
    ]
    sent.clear()
    auto.main()
    assert not sent
    endpoints[f"pulls/42/artifacts?commit_oid={HEAD}"][0]["creator"] = None
    auto.main()
    assert len(sent) == 1


def test_stale(endpoints: dict[str, Any]) -> None:
    endpoints["pulls/42"] = {**PR, "head": {"sha": BASE}}
    auto.main()
    assert not endpoints["writes"]


def test_retry(endpoints: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    endpoints["error"] = "pulls/42/artifacts/automatic-architecture"
    endpoints[f"contents/{auto.THEME}?ref={HEAD}"] = {}
    endpoints["issues/42/comments?per_page=100&page=1"] = [{}]
    endpoints["actions/runs/19/artifacts?per_page=100"]["artifacts"][0][
        "name"
    ] = f"pr-metrics-v1-42-{BASE}-2-99999_9800"
    auto.main()
    assert list(endpoints["writes"]) == ["automatic-verification"]
    output = capsys.readouterr().out
    assert output.count("::warning::") == 4 and TOKEN not in output


def test_early_event(endpoints: dict[str, Any]) -> None:
    endpoints["actions/runs/19/artifacts?per_page=100"]["artifacts"][0][
        "name"
    ] = f"pr-metrics-v1-42-{BASE}-1-9800_9800"
    endpoints["pulls/42/files?per_page=100&page=1"] = [{"filename": "README.md"}]
    endpoints["pulls/42/reviews?per_page=100&page=1"] = []
    auto.main()
    assert "pending" in endpoints["writes"]["automatic-verification"]
    assert len(endpoints["writes"]) == 3


def test_bad_css(endpoints: dict[str, Any]) -> None:
    endpoints[f"contents/{auto.THEME}?ref={HEAD}"]["content"] = base64.b64encode(
        b"--bg-color-dark: #05070d; --text-color-dark: #ffffff; --green-dark: #123456</style>;"
    ).decode()
    auto.main()
    assert "automatic-visual" not in endpoints["writes"]
    assert len(endpoints["writes"]) == 3


def test_components() -> None:
    diagram, areas = auto.structure(
        [
            {"filename": "vps_kernel_proxy/test.py", "previous_filename": "adblock/popup.html"},
            {"filename": "retriever/download.py"},
            {"filename": "nas_tools/main.c"},
        ]
    )
    assert areas == {"Interface", "NAS", "VPS", "Retriever"}
    assert "Interface" not in diagram


def test_coverage_inputs(endpoints: dict[str, Any]) -> None:
    artifact = endpoints["actions/runs/19/artifacts?per_page=100"]["artifacts"][0]
    artifact["name"] = f"pr-metrics-v1-42-{BASE}-2-na_10000"
    assert "no measured lines" in auto.ci_metrics(42, BASE, HEAD)
    artifact["expired"] = True
    assert "pending" in auto.ci_metrics(42, BASE, HEAD)


def test_real_palette(monkeypatch: pytest.MonkeyPatch) -> None:
    content = base64.b64encode(Path(auto.THEME).read_bytes()).decode()
    monkeypatch.setattr(auto, "api", lambda path: {"content": content})
    panel = auto.visual(BASE, HEAD)
    assert "Before" in panel and "After" in panel
    assert "<script" not in panel


def test_final_push(endpoints: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    merge = "c" * 40
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_SHA", merge)
    merged = {
        **PR,
        "state": "closed",
        "merged_at": "yesterday",
        "merge_commit_sha": merge,
        "base": {"ref": "main", "sha": BASE},
    }
    endpoints[f"commits/{merge}/pulls?per_page=100&page=1"] = [
        PR,
        {**merged, "merge_commit_sha": HEAD},
        merged,
    ]
    endpoints["pulls/42"] = merged
    auto.main()
    assert len(endpoints["writes"]) == 4
    endpoints["writes"].clear()
    endpoints["pulls/42"] = PR
    auto.main()
    assert not endpoints["writes"]


def test_merged_only_on_push(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools import pr_artifacts

    merged = {"headRefOid": HEAD, "isCrossRepository": False, "state": "MERGED"}
    monkeypatch.setattr(pr_artifacts, "run", lambda *args: json.dumps(merged))
    assert auto.snapshot("url", HEAD, merged=True) == merged
    with pytest.raises(ValueError):
        auto.snapshot("url", HEAD)
    with pytest.raises(ValueError):
        auto.snapshot("url", BASE, merged=True)
