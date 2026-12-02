"""Anki Knowledge Graph Bridge (tools/research/anki_graph_bridge.py).

Interfaces with the Anki repo's graph/ directory to provide PageRank lookup
scoped strictly to the target deck (金融). The repo root defaults to
~/dev/anki and can be overridden with the ANKI_REPO_ROOT environment variable.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


def _default_anki_repo_root() -> Path:
    env_root = os.environ.get("ANKI_REPO_ROOT")
    if env_root:
        return Path(env_root)
    return Path.home() / "dev" / "anki"


ANKI_REPO_ROOT = _default_anki_repo_root()
if str(ANKI_REPO_ROOT) not in sys.path and ANKI_REPO_ROOT.exists():
    sys.path.insert(0, str(ANKI_REPO_ROOT))

CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
CJK_MIN_RUN = 2

STOPWORDS = {
    "the",
    "and",
    "for",
    "are",
    "what",
    "how",
    "with",
    "concept",
    "explain",
    "from",
    "between",
    "that",
    "this",
    "does",
    "have",
    # Common domain-agnostic words that cause cross-domain noise
    "about",
    "after",
    "also",
    "based",
    "been",
    "both",
    "could",
    "each",
    "first",
    "given",
    "into",
    "just",
    "like",
    "made",
    "make",
    "many",
    "method",
    "model",
    "more",
    "most",
    "must",
    "number",
    "only",
    "order",
    "other",
    "over",
    "point",
    "same",
    "should",
    "since",
    "some",
    "state",
    "still",
    "such",
    "system",
    "their",
    "there",
    "these",
    "they",
    "through",
    "total",
    "under",
    "using",
    "value",
    "very",
    "where",
    "which",
    "while",
    "would",
}


class AnkiGraphBridge:
    """Bridge for querying an Anki knowledge-graph repo scoped to a target deck."""

    def __init__(self, target_deck: str = "金融", repo_root: Path = ANKI_REPO_ROOT):
        self.target_deck = target_deck
        self.repo_root = repo_root
        self.graph_path = repo_root / "graph" / "graph_data.json"
        self.nodes: list[dict[str, Any]] = []
        self.links: list[dict[str, Any]] = []
        self.term_index: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._nodes_by_id: dict[Any, dict[str, Any]] = {}
        self._adjacency: dict[Any, set[Any]] | None = None
        self._load_graph_data()

    def _load_graph_data(self) -> None:
        """Loads and filters nodes and links strictly for the target deck, building term index."""
        if not self.graph_path.exists():
            return
        try:
            data = json.loads(self.graph_path.read_text(encoding="utf-8"))
            raw_nodes = data.get("nodes", [])
            raw_links = data.get("links", [])

            filtered_node_ids = set()
            for node in raw_nodes:
                self._process_node(node, filtered_node_ids)

            for link in raw_links:
                self._process_link(link, filtered_node_ids)
        except Exception as e:
            sys.stderr.write(
                f"Warning: AnkiGraphBridge could not load graph data from {self.graph_path}: {e}\n"
            )

    def _process_node(self, node: dict[str, Any], filtered_node_ids: set[Any]) -> None:
        deck_name = node.get("deck") or node.get("d") or ""
        if deck_name == self.target_deck:
            self.nodes.append(node)
            filtered_node_ids.add(node.get("id"))
            self._nodes_by_id[node.get("id")] = node
            label = node.get("label") or node.get("l") or ""
            if label:
                self.term_index[label.lower()].append(node)
                words = re.findall(r"\b[A-Za-z0-9_-]{3,}\b", label)
                for w in words:
                    wl = w.lower()
                    if wl not in STOPWORDS:
                        self.term_index[wl].append(node)
                for bigram in self._cjk_bigrams(label):
                    self.term_index[bigram].append(node)

    def _process_link(self, link: dict[str, Any], filtered_node_ids: set[Any]) -> None:
        src = link.get("source") or link.get("s")
        tgt = link.get("target") or link.get("t")
        if src in filtered_node_ids and tgt in filtered_node_ids:
            self.links.append(link)

    @staticmethod
    def _cjk_runs(text: str) -> list[str]:
        """CJK character runs of at least CJK_MIN_RUN characters."""
        return [r for r in CJK_RUN_RE.findall(text) if len(r) >= CJK_MIN_RUN]

    @classmethod
    def _cjk_bigrams(cls, text: str) -> set[str]:
        return {run[i : i + 2] for run in cls._cjk_runs(text) for i in range(len(run) - 1)}

    def _course_prefix(self, chunk: dict[str, Any]) -> str | None:
        """Extract the short course code (e.g. cs232) from a chunk file_path."""
        fpath = chunk.get("file_path", "")
        parts = fpath.split("/")
        if len(parts) > 1:
            m = re.match(r"(cs2\d\d)", parts[1], re.IGNORECASE)
            if m:
                return m.group(1).lower()
        return None

    def _get_candidate_nodes(self, text_words: set[str]) -> dict[str, dict[str, Any]]:
        candidate_nodes: dict[str, dict[str, Any]] = {}
        for w in text_words:
            if w in self.term_index:
                for node in self.term_index[w]:
                    nid = node.get("id") or node.get("l") or ""
                    candidate_nodes[nid] = node
        return candidate_nodes

    def _label_matches(self, label: str, text_words: set[str], norm_text: str) -> bool:
        runs = self._cjk_runs(label)
        if runs and max(runs, key=len) in norm_text:
            return True
        label_words = set(re.findall(r"\b[A-Za-z0-9_-]{3,}\b", label.lower()))
        significant = {w for w in label_words if len(w) >= 5} - STOPWORDS
        if not significant:
            return False
        overlap = significant & text_words
        return (len(significant) == 1 and len(overlap) == 1) or len(overlap) >= 2

    def _verify_candidates(
        self,
        candidate_nodes: dict[str, dict[str, Any]],
        text_words: set[str],
        norm_text: str = "",
    ) -> dict[str, dict[str, Any]]:
        return {
            nid: node
            for nid, node in candidate_nodes.items()
            if self._label_matches(node.get("label") or node.get("l") or "", text_words, norm_text)
        }

    def _filter_and_score_matches(
        self, verified: dict[str, dict[str, Any]], domain_prefix: str | None
    ) -> list[tuple[str, float, str]]:
        matches = []
        for node in verified.values():
            label = node.get("label") or node.get("l") or ""
            node_course = node.get("course")
            if domain_prefix and not (
                (node_course and str(node_course).lower() == domain_prefix.lower())
                or label.lower().startswith(domain_prefix.lower())
            ):
                continue
            pr = float(node.get("pagerank") or node.get("p") or 0.0)
            matches.append((label, pr, self.target_deck))
        return matches

    def get_related_hubs(
        self, text: str, top_n: int = 3, domain_prefix: str | None = None
    ) -> list[tuple[str, float, str]]:
        """Scans input text for concept labels present in the target deck's knowledge graph.

        Uses a two-phase approach: fast index lookup for candidates, then a
        post-filter requiring >= 2 significant (>= 5 char, non-stopword) words
        from the label to appear in the input text. This prevents cross-domain
        noise from single common-word overlaps (e.g., 'model', 'rate').

        If ``domain_prefix`` is provided, only hubs whose label starts with that
        prefix are returned. This keeps related-concept suggestions inside the
        same course (e.g. cs232 labels for a cs232 chunk). When no same-domain
        hub matches, the caller should omit the hub section.
        """
        if not text or not self.nodes:
            return []

        norm_text = text.lower()
        text_words = set(re.findall(r"\b[A-Za-z0-9_-]{3,}\b", norm_text))
        text_words |= self._cjk_bigrams(norm_text)

        candidate_nodes = self._get_candidate_nodes(text_words)
        verified = self._verify_candidates(candidate_nodes, text_words, norm_text)
        matches = self._filter_and_score_matches(verified, domain_prefix)

        matches.sort(key=lambda x: x[1], reverse=True)
        return matches[:top_n]

    def score_chunk_pagerank(self, chunk: dict[str, Any]) -> float:
        """Calculate aggregate PageRank score for concept hubs matching a chunk (Vector 1)."""
        heading = chunk.get("heading", "")
        content = chunk.get("content", "")
        text = f"{heading} {content}"
        domain_prefix = self._course_prefix(chunk)
        hubs = self.get_related_hubs(text, top_n=5, domain_prefix=domain_prefix)
        if not hubs:
            return 0.0
        return sum(h[1] for h in hubs)

    def _build_adjacency(self) -> dict[Any, set[Any]]:
        if self._adjacency is None:
            adjacency: dict[Any, set[Any]] = defaultdict(set)
            for link in self.links:
                src = link.get("source") or link.get("s")
                tgt = link.get("target") or link.get("t")
                if src != tgt:
                    adjacency[src].add(tgt)
                    adjacency[tgt].add(src)
            self._adjacency = adjacency
        return self._adjacency

    def get_neighbor_hubs(self, guids: list[Any], top_n: int = 5) -> list[tuple[str, float, str]]:
        """1-hop graph neighbors of the given node ids within the target deck.

        Neighbors are ranked by how many of the given nodes link to them, then by
        PageRank; the given nodes themselves are excluded.
        """
        seeds = set(guids)
        adjacency = self._build_adjacency()
        link_counts: dict[Any, int] = defaultdict(int)
        for guid in seeds:
            for neighbor in adjacency.get(guid, ()):
                if neighbor not in seeds and neighbor in self._nodes_by_id:
                    link_counts[neighbor] += 1

        def pagerank(nid: Any) -> float:
            node = self._nodes_by_id[nid]
            return float(node.get("pagerank") or node.get("p") or 0.0)

        ranked = sorted(link_counts, key=lambda nid: (link_counts[nid], pagerank(nid)), reverse=True)
        return [
            (
                self._nodes_by_id[nid].get("label") or self._nodes_by_id[nid].get("l") or "",
                pagerank(nid),
                self.target_deck,
            )
            for nid in ranked[:top_n]
        ]
