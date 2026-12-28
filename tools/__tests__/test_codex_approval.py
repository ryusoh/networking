"""Automatic reviews must preserve human decisions and bind to the verified head."""

import json
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from tools import codex_approval as approval

REPO = "owner/repo"
HEAD = "a" * 40
BOT = {"id": 41898282, "type": "Bot", "login": "github-actions[bot]"}


def connection(*nodes, more=False):
    return {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}


def snapshot(**changes):
    pr = {
        "state": "OPEN",
        "isDraft": False,
        "baseRefName": "main",
        "headRefOid": HEAD,
        "headRepository": {"nameWithOwner": REPO},
        "author": {"login": "owner"},
        "reviewDecision": None,
        "labels": connection(),
        "reviewRequests": {"totalCount": 0},
        "reviewThreads": connection({"isResolved": True}),
    }
    return {"data": {"repository": {"pullRequest": pr | changes}}}


def summary(head=HEAD, unresolved=False, **extra):
    review = {
        "commit_sha": head,
        "status": "completed",
        "has_unresolved_findings": unresolved,
    }
    return {
        "user": {
            "id": 199175422,
            "type": "Bot",
            "login": "chatgpt-codex-connector[bot]",
        },
        "body": "<!-- codex-pull-request-review-summary -->\n<!-- codex-review-state:v1 "
        + json.dumps({"code_review": review, **extra})
        + " -->",
    }


def run(monkeypatch, *responses):
    api = Mock(side_effect=responses)
    monkeypatch.setattr(approval, "gh", api)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("DEFAULT_BRANCH", "main")
    monkeypatch.setenv("PR_NUMBER", "8")
    approval.main()
    assert api.call_count == len(responses)
    writes = [c for c in api.call_args_list if "POST" in c.args]
    assert writes == ([api.call_args] if responses[-1] == {} else [])
    return api.call_args.args


def test_approve_only_verified_head(monkeypatch):
    reviews = [[{"user": BOT, "state": "APPROVED", "commit_id": "older"}]]
    comments = [[summary()]]
    args = run(
        monkeypatch, snapshot(), reviews, comments, reviews, comments, snapshot(), {}
    )
    assert args[:4] == ("api", "--method", "POST", "repos/owner/repo/pulls/8/reviews")
    assert "event=APPROVE" in args and f"commit_id={HEAD}" in args


def test_protected_approval_preserves_human_signoff_notice(monkeypatch):
    pr = snapshot(reviewDecision="APPROVED")
    security = {
        "commit_sha": HEAD,
        "status": "completed",
        "has_unresolved_findings": None,
        "has_any_findings": None,
    }
    comments = [[summary(security_review=security)]]
    args = run(monkeypatch, pr, [[]], comments, [[]], comments, pr, {})
    assert "event=APPROVE" in args and f"commit_id={HEAD}" in args
    assert "human sign-off" in args[-1]


@pytest.mark.parametrize(
    "pr",
    [
        snapshot(state="CLOSED"),
        snapshot(isDraft=True),
        snapshot(baseRefName="other"),
        snapshot(headRepository=None),
        snapshot(headRepository={"nameWithOwner": "fork/repo"}),
        snapshot(author={"login": "github-actions"}),
        snapshot(author={"login": "github-actions[bot]"}),
        snapshot(labels=connection({"name": "Hold"})),
        snapshot(reviewRequests={"totalCount": 1}),
        snapshot(reviewDecision="CHANGES_REQUESTED"),
        snapshot(reviewDecision="REVIEW_REQUIRED"),
        snapshot(reviewThreads=connection(more=True)),
        snapshot(reviewThreads=connection({"isResolved": False})),
    ],
)
def test_scope(monkeypatch, pr):
    closed = pr["data"]["repository"]["pullRequest"]["state"] == "CLOSED"
    run(monkeypatch, pr, *([] if closed else [[[]], [[summary()]]]))


@pytest.mark.parametrize(
    "comments",
    [
        [],
        [summary("old")],
        [summary(), summary()],
        [summary() | {"user": {"id": 1}}],
        [summary() | {"body": "<!-- codex-review-state:v1 bad -->"}],
        [
            summary()
            | {
                "body": "<!-- codex-pull-request-review-summary -->\n<!-- codex-review-state:v1 bad -->"
            }
        ],
        [summary(security_review={"commit_sha": HEAD, "status": "running"})],
        [
            summary(
                security_review={
                    "commit_sha": HEAD,
                    "status": "completed",
                    "has_unresolved_findings": True,
                    "has_any_findings": True,
                }
            )
        ],
        [summary(unresolved=True)],
    ],
)
def test_invalid_evidence(monkeypatch, comments):
    run(monkeypatch, snapshot(), [[]], [comments])


@pytest.mark.parametrize(
    "state", ["APPROVED", "DISMISSED", "CHANGES_REQUESTED", "PENDING"]
)
def test_blocked_review(monkeypatch, state):
    user = {"id": 2} if state == "CHANGES_REQUESTED" else BOT
    reviews = [[{"user": user, "state": state, "commit_id": HEAD}]]
    run(monkeypatch, snapshot(), reviews, [[summary()]])


def test_recheck_before_write(monkeypatch):
    comments = [[summary()]]
    run(monkeypatch, snapshot(), [[]], comments, [[]], [[]])
    run(
        monkeypatch,
        snapshot(),
        [[]],
        comments,
        [[]],
        comments,
        snapshot(headRefOid="new"),
    )


def test_graphql_error(monkeypatch):
    with pytest.raises(RuntimeError, match="Incomplete"):
        run(monkeypatch, {"errors": ["failed"]})


def test_scheduled_retry(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("DEFAULT_BRANCH", "main")
    monkeypatch.delenv("PR_NUMBER", raising=False)
    pages = [
        [{"number": 1, "draft": True}, {"number": 2, "draft": False}],
        [{"number": 3, "draft": False}],
    ]
    monkeypatch.setattr(approval, "gh", Mock(return_value=pages))
    approve = Mock()
    monkeypatch.setattr(approval, "approve", approve)
    approval.main()
    assert approve.call_args_list == [call(REPO, 1), call(REPO, 2), call(REPO, 3)]


def test_trusted_workflow():
    workflow = Path(".github/workflows/codex-approval.yml").read_text()
    assert "pull_request_target" not in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "github.event.comment.user.id == 199175422" in workflow
    assert (
        "github.event.comment.user.login == 'chatgpt-codex-connector[bot]'" in workflow
    )
    assert "ref: refs/heads/main" in workflow
    assert "persist-credentials: false" in workflow
    assert "contents: read" in workflow
    assert workflow.count(": write") == 1 and "pull-requests: write" in workflow
    assert "run: python3 tools/codex_approval.py" in workflow


def test_code_only_security_placeholder():
    inactive = dict(
        commit_sha=None,
        status=None,
        has_any_findings=None,
        has_unresolved_findings=None,
    )
    comment = summary(security_review=inactive)
    assert approval.codex_review([comment], HEAD) is True
    marker = '\n<!-- codex-security-review:v1 {"status":"running"} -->'
    assert (
        approval.codex_review([dict(comment, body=comment["body"] + marker)], HEAD)
        is False
    )
    for update in (
        dict(status="running"),
        dict(status="failed"),
        dict(commit_sha="old"),
        dict(has_unresolved_findings=True),
    ):
        assert (
            approval.codex_review([summary(security_review=inactive | update)], HEAD)
            is False
        )


def test_reconcile_security_finding_without_dismissing_other_reviews(monkeypatch):
    pr = snapshot(reviewThreads=connection({"isResolved": False}))["data"][
        "repository"
    ]["pullRequest"]
    own = dict(
        id=17,
        state="APPROVED",
        user={"id": 41898282},
        commit_id=HEAD,
        body=approval.approval_body(HEAD),
    )
    reviews = [
        own,
        dict(own, id=18, user={"id": 42}),
        dict(own, id=19, body="Other workflow"),
    ]
    finding = summary(
        security_review=dict(
            commit_sha=HEAD, status="completed", has_unresolved_findings=True
        )
    )
    evidence = (reviews, [finding])
    api = Mock()
    monkeypatch.setattr(approval, "gh", api)
    monkeypatch.setattr(approval, "snapshot", Mock(return_value=pr))
    monkeypatch.setattr(approval, "review_data", Mock(return_value=evidence))
    approval.approve(REPO, 8)
    api.assert_called_once()
    assert api.call_args.args[:4] == (
        "api",
        "--method",
        "PUT",
        f"repos/{REPO}/pulls/8/reviews/17/dismissals",
    )
    assert approval.obsolete(reviews, HEAD, True) == []
    assert approval.obsolete(reviews, "new", True) == [17]
    api.reset_mock()
    monkeypatch.setattr(
        approval, "review_data", Mock(side_effect=[evidence, (reviews, [summary()])])
    )
    approval.approve(REPO, 8)
    api.assert_not_called()
