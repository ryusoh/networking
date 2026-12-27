"""Tests for tools.task_harness state ledger in networking."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools.task_harness import (
    GateItem,
    TaskState,
    load_state,
    main,
    parse_work_orders,
    save_state,
)

SAMPLE_MARKDOWN = """
# Action Items

### Work Order 1: First item
- **File**: `src/first.py`
- **Tag**: `[trivial]`
- **Find**: `old_func()`
- **Change**: Replace with `new_func()`
- **Verify**: `pytest tests/test_first.py`

### Work Order 2: Second item to skip
- **Files**: `src/second.py`, `src/helper.py`
- **Tag**: `[skip]`
- **Find**: `complex_logic()`
- **Change**: Hand off to human
- **Verify**: `make verify`

### Work Order 3: Third item
- **File**: `src/third.py`
- **Tag**: `[low]`
- **Find**: `target_line`
- **Change**: Update target line
- **Verify**: `pytest tests/test_third.py`
"""


def test_parse_work_orders() -> None:
    state = parse_work_orders(SAMPLE_MARKDOWN, source_doc="docs/task.md")
    assert state.total_gates == 3
    assert state.task_id == "task"
    assert state.gates[0].number == 1
    assert state.gates[0].title == "First item"
    assert state.gates[0].tag == "trivial"
    assert state.gates[0].file == "src/first.py"
    assert state.gates[0].status == "PENDING"
    assert state.gates[0].verification == "pytest tests/test_first.py"

    assert state.gates[1].number == 2
    assert state.gates[1].tag == "skip"
    assert state.gates[1].status == "SKIPPED"
    assert state.mounts is not None
    assert "src" in state.mounts
    assert "src/first.py" in state.mounts["src"]


def test_save_and_load_state(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state = TaskState(
        task_id="test-task",
        source_doc="test.md",
        total_gates=1,
        current_gate_index=0,
        gates=[
            GateItem(
                id="gate-1",
                number=1,
                title="Title",
                tag="low",
                file="test.py",
                status="PENDING",
            )
        ],
        mounts={"root": ["test.py"]},
    )
    save_state(state, state_file)
    assert state_file.is_file()

    loaded = load_state(state_file)
    assert loaded.task_id == "test-task"
    assert len(loaded.gates) == 1
    assert loaded.gates[0].title == "Title"
    assert loaded.mounts == {"root": ["test.py"]}


def test_cli_lifecycle(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    # 1. init
    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)]
    )
    assert ret == 0
    capsys.readouterr()

    # 2. current
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "current"])
    assert ret == 0
    captured = capsys.readouterr()
    current_json = json.loads(captured.out)
    assert current_json["number"] == 1
    assert current_json["status"] == "PENDING"

    _git(tmp_path, "init", "-q", "-b", "main")
    first = _commit(tmp_path, "src/first.py")
    # 3. record-commit for gate 1
    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "record-commit", "1", first]
    )
    assert ret == 0
    capsys.readouterr()

    # 4. current should now be gate 3 (since gate 2 is SKIPPED)
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "current"])
    assert ret == 0
    captured = capsys.readouterr()
    current_json = json.loads(captured.out)
    assert current_json["number"] == 3

    # 5. verify-all should fail before gate 3 is done
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "verify-all"])
    assert ret == 1
    capsys.readouterr()

    third = _commit(tmp_path, "src/third.py")
    # 6. record-commit for gate 3
    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "record-commit", "3", third]
    )
    assert ret == 0
    capsys.readouterr()

    # 7. verify-all should now pass
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "verify-all"])
    assert ret == 0
    capsys.readouterr()

    # 8. status check
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "status"])
    assert ret == 0
    status_out = capsys.readouterr().out
    assert "2/3 done, 1 skipped, 0 pending" in status_out


def test_render_worker_prompt(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    main(["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)])
    capsys.readouterr()

    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "render-worker-prompt", "1"]
    )
    assert ret == 0
    prompt = capsys.readouterr().out
    assert "Work Order Execution Task: Gate 1" in prompt
    assert "src/first.py" in prompt
    assert "pytest tests/test_first.py" in prompt
    assert "Scoped Toolset (OCS Routing)" in prompt
    assert "ruff (lint)" in prompt


def test_reconcile_state(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    main(["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)])
    capsys.readouterr()

    # Reconcile when uncommitted
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "reconcile"])
    assert ret == 0
    summary = capsys.readouterr().out
    assert "0/3 DONE, 1 SKIPPED, 2 PENDING" in summary
    assert "Program Counter -> Gate 1" in summary


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        text=True,
    ).strip()


def _commit(repo: Path, filename: str, content: str = "fixed") -> str:
    path = repo / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _git(repo, "add", filename)
    _git(repo, "commit", "-qm", "change")
    return _git(repo, "rev-parse", "HEAD")


ORDER = """### Work Order 1: Verify output
- **File**: `src/first.py`
- **Accept**: Retries stop on the third failure
- **Verify**: `pytest tests/test_limits.py`
- **Protected**: `tests/test_limits.py`
"""


@pytest.fixture
def ledger(tmp_path: Path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "tests/test_limits.py")
    (tmp_path / "task.md").write_text(ORDER, encoding="utf-8")

    def run(*args: str) -> int:
        return main(
            ["--repo", str(tmp_path), "--state-file", str(tmp_path / "ledger.json"), *args]
        )

    assert run("init", "task.md") == 0
    return run


def test_reject_invalid_commits(ledger, tmp_path: Path) -> None:
    _git(tmp_path, "switch", "-qc", "other")
    detached = _commit(tmp_path, "src/first.py")
    _git(tmp_path, "switch", "-q", "main")
    unrelated = _commit(tmp_path, "src/wrong.py")
    for sha in ["0" * 40, "HEAD", "--help", detached, unrelated]:
        assert ledger("record-commit", "1", "--", sha) == 1
        assert ledger("verify-all") == 1
    relevant = _commit(tmp_path, "src/first.py")
    assert ledger("record-commit", "1", relevant[:10]) == 0
    assert load_state(tmp_path / "ledger.json").gates[0].commit == relevant
    assert ledger("verify-all") == 0


@pytest.mark.parametrize("command", ["reconcile", "verify-all"])
def test_stale_done_is_a_failure(ledger, tmp_path: Path, command: str, capsys) -> None:
    _git(tmp_path, "switch", "-qc", "other")
    sha = _commit(tmp_path, "src/first.py")
    assert ledger("record-commit", "1", sha) == 0
    _git(tmp_path, "switch", "-q", "main")
    assert ledger(command) == 1
    capsys.readouterr()
    assert ledger("current") == 0
    assert json.loads(capsys.readouterr().out)["status"] == "FAILED"
    assert ledger("verify-all") == 1


def test_reject_weakened_acceptance_check(ledger, tmp_path: Path) -> None:
    (tmp_path / "tests/test_limits.py").write_text("pass", encoding="utf-8")
    _git(tmp_path, "add", "tests/test_limits.py")
    sha = _commit(tmp_path, "src/first.py")
    assert ledger("record-commit", "1", sha) == 1
    assert ledger("verify-all") == 1


@pytest.mark.parametrize("text", ["No orders", ORDER + ORDER])
def test_reject_invalid_plan(tmp_path: Path, text: str) -> None:
    (tmp_path / "orders.md").write_text(text, encoding="utf-8")
    assert main(["--repo", str(tmp_path), "init", "orders.md"]) == 1


def test_verify_rejects_unknown_status(ledger, tmp_path: Path) -> None:
    path = tmp_path / "ledger.json"
    state = load_state(path)
    digest, state.contract_digest = state.contract_digest, ""
    save_state(state, path)
    assert ledger("verify-all") == 1
    state.contract_digest = digest
    state.gates[0].status = "UNKNOWN"
    save_state(state, path)
    assert ledger("verify-all") == 1
    assert ledger("current") == 1


def test_contract_drift_and_overwrite(ledger, tmp_path: Path) -> None:
    sha = _commit(tmp_path, "src/first.py")
    assert ledger("record-commit", "1", sha) == 0
    assert ledger("init", "task.md") == 1
    changed = ORDER.replace("pytest tests/test_limits.py", "true")
    (tmp_path / "task.md").write_text(changed, encoding="utf-8")
    assert ledger("verify-all") == 1
    path = tmp_path / "ledger.json"
    state = load_state(path)
    state.gates[0].verification = "true"
    save_state(state, path)
    assert ledger("render-worker-prompt", "1") == 1
    assert ledger("verify-all") == 1


def test_failure_feedback_and_escalation(ledger, tmp_path: Path, capsys) -> None:
    failure = [
        "record-failure",
        "1",
        "--expected",
        "3 retries",
        "--actual",
        "4 retries",
        "--attempt",
        "checked the counter",
    ]
    assert ledger(*failure) == 0
    capsys.readouterr()
    assert ledger("render-worker-prompt", "1") == 0
    prompt = capsys.readouterr().out
    for part in [
        "3 retries",
        "4 retries",
        "checked the counter",
        "Retries stop",
        "tests/test_limits.py",
    ]:
        assert part in prompt
    assert ledger(*failure) == 1
    assert load_state(tmp_path / "ledger.json").gates[0].status == "ESCALATED"
    assert ledger("render-worker-prompt", "1") == 1
    assert ledger("verify-all") == 1


def test_block_dirty_protected_check(ledger, tmp_path: Path) -> None:
    path = tmp_path / "tests/test_limits.py"
    path.write_text("pass", encoding="utf-8")
    assert ledger("render-worker-prompt", "1") == 1
    _git(tmp_path, "add", "tests/test_limits.py")
    path.write_text("fixed", encoding="utf-8")
    assert ledger("current") == 1


def test_reject_sensitive_diagnostics_and_cap_budget(ledger, tmp_path: Path) -> None:
    prefix = ["record-failure", "1", "--expected", "3", "--actual", "4", "--attempt"]
    for invalid in ("token=confidential", "a" * 241, ""):
        assert ledger(*prefix, invalid) == 1
        assert load_state(tmp_path / "ledger.json").gates[0].failures == []
    for attempt in ("count", "increments"):
        assert ledger(*prefix, attempt) == 0
    assert ledger(*prefix, "bounds") == 1
    assert load_state(tmp_path / "ledger.json").gates[0].status == "ESCALATED"
    assert ledger("render-worker-prompt", "1") == 1


def test_only_deliberate_skips_resolve(tmp_path: Path) -> None:
    (tmp_path / "task.md").write_text(
        "### Work Order 1: fix\n- **Accept**: Handle [skip] in user text", encoding="utf-8"
    )
    prefix = ["--repo", str(tmp_path)]
    assert main([*prefix, "init", "task.md"]) == 0
    assert main([*prefix, "verify-all"]) == 1
    assert main([*prefix, "skip", "1"]) == 1
    assert main([*prefix, "skip", "1", "--reason", "deferred by owner"]) == 0
    assert main([*prefix, "verify-all"]) == 0


def test_wrapped_contract_fields_survive_resume(tmp_path: Path, capsys) -> None:
    plan = tmp_path / "wrapped.md"
    plan.write_text(
        "### Work Order 1: retries\n"
        "- **Files:** `a.py`,\n  `b.py`\n"
        "- **Accept:** Retry timeouts,\n  never retry permanent failures\n"
        "- **Verify:** `pytest\n  tests/test_retries.py`\n"
        "- **Change:** Update the policy\n"
    )
    args = ["--repo", str(tmp_path), "--state-file", str(tmp_path / "ledger.json")]
    assert main(args + ["init", "wrapped.md"]) == 0
    assert main(args + ["render-worker-prompt", "1"]) == 0
    output = capsys.readouterr().out
    assert "never retry permanent failures" in output
    assert "a.py, b.py" in output
    assert "pytest tests/test_retries.py" in output
    plan.write_text(plan.read_text().replace("never retry", "always retry"))
    assert main(args + ["reconcile"]) == 1


def test_mixed_work_order_headings() -> None:
    plan = parse_work_orders(
        "### WO-02 `[low]` Harden contract\n- **File:** graph/builder.py\n"
        "#### WO-05: Next [DONE]\n- **File:** other.py\n"
        "### Item 8: Final\n"
    )
    assert [g.number for g in plan.gates] == [2, 5, 8]
    assert plan.gates[0].file == "graph/builder.py"
    assert plan.gates[0].tag == "low"
    assert plan.gates[1].status == "PENDING"


def test_reject_changed_instructions(tmp_path: Path) -> None:
    doc = tmp_path / "orders.md"
    plan = "### Work Order 1: fix\n- **Find:** old\n- **Change:** use new\n"
    doc.write_text(plan)
    args = ["--repo", str(tmp_path), "--state-file", str(tmp_path / "ledger.json")]
    assert main(args + ["init", "orders.md"]) == 0
    for word in ("old", "new"):
        doc.write_text(plan.replace(word, "different"))
        assert main(args + ["reconcile"]) == 1
        assert main(args + ["render-worker-prompt", "1"]) == 1
