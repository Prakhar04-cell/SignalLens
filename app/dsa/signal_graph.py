"""DSA Component 3: Adjacency List Graph for Cross-Modality Signal Conflict Detection.

Models each extracted forensic signal as a vertex and connects signals across
different modalities (`metadata`, `vision`, `text`) with typed weighted edges:
  - `supports`: two signals in different modalities agree on polarity
  - `conflicts_with`: two signals in different modalities disagree on authenticity
    polarity (e.g., Authentic EXIF metadata vs. Synthetic FFT spectral grid)

Complexity:
  - Graph construction: O(V^2) where V is the small set of extracted signals (typically 5-15)
  - BFS / conflict traversal: O(V + E)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GraphEdge:
    """Directed edge in the signal adjacency list."""

    source: str
    target: str
    relation: str  # "supports" | "conflicts_with"
    weight: float
    rationale: str


class SignalGraph:
    """Undirected (symmetric adjacency list) cross-modality signal graph."""

    CONFLICT_PAIRS = {
        ("authentic", "manipulated"),
        ("manipulated", "authentic"),
        ("authentic", "synthetic"),
        ("synthetic", "authentic"),
        ("manipulated", "synthetic"),
        ("synthetic", "manipulated"),
    }

    SUPPORT_POLARITIES = {"authentic", "manipulated", "synthetic"}

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.adj: dict[str, list[GraphEdge]] = {}

    def add_node(self, signal: dict[str, Any]) -> None:
        """Insert a signal node into the graph adjacency list."""
        key = signal["signal_key"]
        self.nodes[key] = dict(signal)
        if key not in self.adj:
            self.adj[key] = []

    def add_edge(
        self,
        source_key: str,
        target_key: str,
        relation: str,
        weight: float,
        rationale: str,
    ) -> None:
        """Add an undirected edge by appending symmetric GraphEdge records."""
        if source_key not in self.adj or target_key not in self.adj:
            raise KeyError("Both source and target nodes must exist before adding an edge")
        self.adj[source_key].append(
            GraphEdge(
                source=source_key,
                target=target_key,
                relation=relation,
                weight=round(weight, 4),
                rationale=rationale,
            )
        )
        self.adj[target_key].append(
            GraphEdge(
                source=target_key,
                target=source_key,
                relation=relation,
                weight=round(weight, 4),
                rationale=rationale,
            )
        )

    @classmethod
    def build_from_signals(cls, signals: list[dict[str, Any]]) -> SignalGraph:
        """Construct a cross-modality SignalGraph from extracted forensic signals."""
        graph = cls()
        for sig in signals:
            graph.add_node(sig)

        keys = list(graph.nodes.keys())
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                s1 = graph.nodes[keys[i]]
                s2 = graph.nodes[keys[j]]

                # Focus edges on cross-modality interactions
                if s1["modality"] == s2["modality"]:
                    continue

                p1 = s1["polarity"]
                p2 = s2["polarity"]
                edge_weight = min(float(s1["contribution"]), float(s2["contribution"]))
                if edge_weight <= 0.05:
                    continue

                if (p1, p2) in cls.CONFLICT_PAIRS:
                    graph.add_edge(
                        s1["signal_key"],
                        s2["signal_key"],
                        relation="conflicts_with",
                        weight=edge_weight,
                        rationale=(
                            f"{s1['modality']} ({p1}) contradicts "
                            f"{s2['modality']} ({p2})"
                        ),
                    )
                elif p1 == p2 and p1 in cls.SUPPORT_POLARITIES:
                    graph.add_edge(
                        s1["signal_key"],
                        s2["signal_key"],
                        relation="supports",
                        weight=edge_weight,
                        rationale=(
                            f"{s1['modality']} and {s2['modality']} "
                            f"corroborate {p1}"
                        ),
                    )
        return graph

    def bfs_reachable(self, start_key: str, relation_filter: str | None = None) -> list[str]:
        """Run Breadth-First Search from `start_key` using `collections.deque`."""
        if start_key not in self.adj:
            return []
        visited: set[str] = {start_key}
        queue: deque[str] = deque([start_key])
        order: list[str] = []

        while queue:
            current = queue.popleft()
            order.append(current)
            for edge in self.adj[current]:
                if relation_filter and edge.relation != relation_filter:
                    continue
                if edge.target not in visited:
                    visited.add(edge.target)
                    queue.append(edge.target)
        return order

    def connected_components(self, relation_filter: str | None = None) -> list[list[str]]:
        """Find connected components across the adjacency list using BFS."""
        seen: set[str] = set()
        components: list[list[str]] = []
        for node_key in self.nodes:
            if node_key in seen:
                continue
            comp = self.bfs_reachable(node_key, relation_filter=relation_filter)
            seen.update(comp)
            components.append(comp)
        return components

    def detect_conflicts(self) -> list[dict[str, Any]]:
        """Return unique cross-modality conflict edges sorted by weight descending."""
        seen_pairs: set[tuple[str, str]] = set()
        conflicts: list[dict[str, Any]] = []

        for source_key, edges in self.adj.items():
            for edge in edges:
                if edge.relation != "conflicts_with":
                    continue
                pair = tuple(sorted((edge.source, edge.target)))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                conflicts.append(
                    {
                        "source": edge.source,
                        "target": edge.target,
                        "source_modality": self.nodes[edge.source]["modality"],
                        "target_modality": self.nodes[edge.target]["modality"],
                        "source_polarity": self.nodes[edge.source]["polarity"],
                        "target_polarity": self.nodes[edge.target]["polarity"],
                        "weight": edge.weight,
                        "rationale": edge.rationale,
                    }
                )

        conflicts.sort(key=lambda item: item["weight"], reverse=True)
        return conflicts

    def summary(self) -> dict[str, Any]:
        """Return structural metrics, adjacency list, nodes, edges, and conflicts."""
        conflicts = self.detect_conflicts()
        seen_support: set[tuple[str, str]] = set()
        support_edges: list[dict[str, Any]] = []
        support_weight = 0.0
        for edges in self.adj.values():
            for edge in edges:
                if edge.relation == "supports":
                    pair = tuple(sorted((edge.source, edge.target)))
                    if pair not in seen_support:
                        seen_support.add(pair)
                        support_weight += edge.weight
                        support_edges.append(
                            {
                                "source": edge.source,
                                "target": edge.target,
                                "relation": "supports",
                                "source_modality": self.nodes[edge.source]["modality"],
                                "target_modality": self.nodes[edge.target]["modality"],
                                "source_polarity": self.nodes[edge.source]["polarity"],
                                "target_polarity": self.nodes[edge.target]["polarity"],
                                "weight": edge.weight,
                                "rationale": edge.rationale,
                            }
                        )

        conflict_weight = sum(c["weight"] for c in conflicts)
        total_weight = conflict_weight + support_weight
        conflict_ratio = round(conflict_weight / total_weight, 4) if total_weight > 0 else 0.0

        nodes_out = [
            {
                "signal_key": n["signal_key"],
                "modality": n["modality"],
                "label": n.get("label", n["signal_key"]),
                "polarity": n["polarity"],
                "score": round(float(n.get("score", 0.0)), 4),
                "contribution": round(float(n.get("contribution", 0.0)), 4),
            }
            for n in self.nodes.values()
        ]
        all_edges = [
            {**c, "relation": "conflicts_with"} for c in conflicts
        ] + support_edges
        adjacency_list = {
            key: [
                {
                    "target": e.target,
                    "relation": e.relation,
                    "weight": e.weight,
                    "rationale": e.rationale,
                }
                for e in edge_list
            ]
            for key, edge_list in self.adj.items()
        }

        return {
            "node_count": len(self.nodes),
            "edge_count": len(conflicts) + len(seen_support),
            "conflict_count": len(conflicts),
            "support_count": len(seen_support),
            "conflict_ratio": conflict_ratio,
            "support_components": len(self.connected_components(relation_filter="supports")),
            "conflicts": conflicts,
            "nodes": nodes_out,
            "edges": all_edges,
            "adjacency_list": adjacency_list,
        }
