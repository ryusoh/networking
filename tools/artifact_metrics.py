"""Encode the two existing test suites' line coverage in basis points."""

import json
from pathlib import Path


def ratio(covered: int, total: int) -> str:
    if type(covered) is not int or type(total) is not int or not 0 <= covered <= total:
        raise ValueError("invalid line counts")
    return str(round(10000 * covered / total)) if total else "na"


def metrics() -> str:
    js = json.loads(Path("coverage/coverage-summary.json").read_text())["total"]["lines"]
    py = json.loads(Path("coverage/python.json").read_text())["totals"]
    return f"{ratio(js['covered'], js['total'])}_{ratio(py['covered_lines'], py['num_statements'])}"


if __name__ == "__main__":
    print(metrics())
