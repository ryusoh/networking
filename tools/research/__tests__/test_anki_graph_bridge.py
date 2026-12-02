"""Unit tests for tools/research/anki_graph_bridge.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tools.research.anki_graph_bridge import AnkiGraphBridge


def test_default_anki_repo_root_respects_env_var(tmp_path: Path) -> None:
    from tools.research.anki_graph_bridge import _default_anki_repo_root

    old_env = os.environ.get("ANKI_REPO_ROOT")
    try:
        os.environ["ANKI_REPO_ROOT"] = str(tmp_path)
        assert _default_anki_repo_root() == tmp_path
    finally:
        if old_env is None:
            os.environ.pop("ANKI_REPO_ROOT", None)
        else:
            os.environ["ANKI_REPO_ROOT"] = old_env


def test_anki_graph_bridge_missing_file(tmp_path: Path) -> None:
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)
    assert bridge.nodes == []
    assert bridge.links == []
    assert bridge.get_related_hubs("Sample text") == []


def test_anki_graph_bridge_filtering_and_hubs(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    graph_data = {
        "nodes": [
            {"id": "n1", "l": "Paxos", "d": "金融", "p": 0.85},
            {"id": "n2", "l": "Vector Clocks", "d": "金融", "p": 0.95},
            {"id": "n3", "l": "Japanese Grammar", "d": "言語日語", "p": 0.99},
        ],
        "links": [
            {"s": "n1", "t": "n2"},
            {"s": "n1", "t": "n3"},
        ],
    }
    (graph_dir / "graph_data.json").write_text(json.dumps(graph_data), encoding="utf-8")

    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)
    assert len(bridge.nodes) == 2
    assert len(bridge.links) == 1

    hubs = bridge.get_related_hubs("This card discusses Paxos consensus and Vector Clocks.")
    assert len(hubs) == 2
    # Vector Clocks has higher PageRank (0.95 vs 0.85)
    assert hubs[0][0] == "Vector Clocks"
    assert hubs[1][0] == "Paxos"


def test_related_hubs_filtered_to_same_course_prefix(tmp_path: Path) -> None:
    """Cross-course hubs must be excluded when a domain prefix is supplied."""
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    graph_data = {
        "nodes": [
            {"id": "n1", "l": "Paxos", "course": "cs231", "d": "金融", "p": 0.85},
            {"id": "n2", "l": "BGP Peering", "course": "cs232", "d": "金融", "p": 0.95},
            {"id": "n3", "l": "Vector Clocks", "course": "cs231", "d": "金融", "p": 0.90},
        ],
    }
    (graph_dir / "graph_data.json").write_text(json.dumps(graph_data), encoding="utf-8")

    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)

    text = "This chunk covers Paxos consensus, Vector Clocks, and BGP Peering in distributed systems."
    all_hubs = bridge.get_related_hubs(text)
    assert len(all_hubs) == 3

    cs231_hubs = bridge.get_related_hubs(text, domain_prefix="cs231")
    labels = {h[0] for h in cs231_hubs}
    assert labels == {"Paxos", "Vector Clocks"}
    assert "BGP Peering" not in labels

    cs232_hubs = bridge.get_related_hubs(text, domain_prefix="cs232")
    assert [h[0] for h in cs232_hubs] == ["BGP Peering"]


def test_score_chunk_pagerank(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    graph_data = {
        "nodes": [
            {"id": "n1", "l": "Paxos", "d": "金融", "p": 0.85},
            {"id": "n2", "l": "Vector Clocks", "d": "金融", "p": 0.95},
        ],
    }
    (graph_dir / "graph_data.json").write_text(json.dumps(graph_data), encoding="utf-8")
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)

    chunk_high = {"heading": "Vector Clocks", "content": "Logical clocks in distributed systems."}
    chunk_med = {"heading": "Paxos Protocol", "content": "Consensus algorithm for replicated state."}
    chunk_none = {"heading": "Unrelated", "content": "Plain text with no hubs."}

    assert bridge.score_chunk_pagerank(chunk_high) == 0.95
    assert bridge.score_chunk_pagerank(chunk_med) == 0.85
    assert bridge.score_chunk_pagerank(chunk_none) == 0.0


def _write_graph(tmp_path: Path, graph_data: dict) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "graph_data.json").write_text(json.dumps(graph_data), encoding="utf-8")


def test_cjk_labels_are_indexed_and_matched(tmp_path: Path) -> None:
    """CJK concept titles match when their longest run appears in the text."""
    _write_graph(
        tmp_path,
        {
            "nodes": [
                {"id": "n1", "l": "分布式共识协议", "d": "金融", "p": 0.8},
                {"id": "n2", "l": "无关概念", "d": "金融", "p": 0.9},
                {"id": "n3", "l": "单", "d": "金融", "p": 0.7},
            ],
            "links": [],
        },
    )
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)

    assert "分布" in bridge.term_index
    hubs = bridge.get_related_hubs("本文讨论分布式共识协议的容错机制")
    assert [h[0] for h in hubs] == ["分布式共识协议"]
    assert bridge.get_related_hubs("完全不相干的文本 about nothing") == []


def test_cjk_and_ascii_labels_coexist(tmp_path: Path) -> None:
    _write_graph(
        tmp_path,
        {
            "nodes": [
                {"id": "n1", "l": "Paxos", "d": "金融", "p": 0.5},
                {"id": "n2", "l": "共识算法", "d": "金融", "p": 0.6},
            ],
            "links": [],
        },
    )
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)
    labels = {h[0] for h in bridge.get_related_hubs("Paxos 是一种共识算法")}
    assert labels == {"Paxos", "共识算法"}


def test_get_neighbor_hubs_ranks_by_seed_links_then_pagerank(tmp_path: Path) -> None:
    _write_graph(
        tmp_path,
        {
            "nodes": [
                {"id": "s1", "l": "Seed One", "d": "金融", "p": 0.1},
                {"id": "s2", "l": "Seed Two", "d": "金融", "p": 0.1},
                {"id": "a", "l": "Shared Neighbor", "d": "金融", "p": 0.2},
                {"id": "b", "l": "Popular Single", "d": "金融", "p": 0.9},
                {"id": "c", "l": "Quiet Single", "d": "金融", "p": 0.3},
                {"id": "x", "l": "Other Deck", "d": "言語日語", "p": 0.99},
            ],
            "links": [
                {"s": "s1", "t": "a"},
                {"s": "s2", "t": "a"},
                {"s": "s1", "t": "b"},
                {"s": "c", "t": "s2"},
                {"s": "s1", "t": "x"},
                {"s": "s1", "t": "s2"},
                {"s": "s1", "t": "s1"},
            ],
        },
    )
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)

    hubs = bridge.get_neighbor_hubs(["s1", "s2"], top_n=3)
    assert [h[0] for h in hubs] == ["Shared Neighbor", "Popular Single", "Quiet Single"]
    assert hubs[0][2] == "金融"
    assert bridge.get_neighbor_hubs(["s1", "s2"], top_n=1)[0][0] == "Shared Neighbor"
    assert bridge.get_neighbor_hubs(["unknown"]) == []


def test_get_neighbor_hubs_accepts_long_link_keys(tmp_path: Path) -> None:
    _write_graph(
        tmp_path,
        {
            "nodes": [
                {"id": "a", "label": "A", "deck": "金融", "pagerank": 0.4},
                {"id": "b", "label": "B", "deck": "金融", "pagerank": 0.6},
            ],
            "links": [{"source": "a", "target": "b"}],
        },
    )
    bridge = AnkiGraphBridge(target_deck="金融", repo_root=tmp_path)
    assert bridge.get_neighbor_hubs(["a"]) == [("B", 0.6, "金融")]
