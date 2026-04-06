from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class _RelationshipServiceLike(Protocol):
    def get_user_display_name(self, *, user_id: int) -> str | None: ...

    def get_relationship_display_name(self, relationship_type: str) -> str: ...


@dataclass(frozen=True, slots=True)
class FamilyTreeRenderResult:
    filename: str
    png_bytes: bytes


class FamilyTreeRenderUnavailable(RuntimeError):
    pass


def ensure_graphviz_runtime() -> None:
    try:
        import graphviz
        from graphviz.backend import ExecutableNotFound
    except ImportError as exc:  # pragma: no cover - exercised via fallback tests
        raise FamilyTreeRenderUnavailable("Graphviz Python package is not installed.") from exc

    try:
        graphviz.Source("digraph readiness { root -> child }").pipe(format="png")
    except ExecutableNotFound as exc:  # pragma: no cover - exercised via fallback tests
        raise FamilyTreeRenderUnavailable("Graphviz system executable is not available.") from exc
    except Exception as exc:  # pragma: no cover - defensive fallback
        raise FamilyTreeRenderUnavailable("Graphviz runtime validation failed.") from exc


def render_family_tree_image(
    *,
    service: _RelationshipServiceLike,
    root_user_id: int,
    root_display_name: str,
    entries: list[object],
    max_depth: int,
) -> FamilyTreeRenderResult:
    ensure_graphviz_runtime()
    try:
        import graphviz
        from graphviz.backend import ExecutableNotFound
    except ImportError as exc:  # pragma: no cover - exercised via fallback tests
        raise FamilyTreeRenderUnavailable("Graphviz Python package is not installed.") from exc

    graph = graphviz.Digraph("family_tree", format="png")
    graph.attr(rankdir="TB", bgcolor="transparent", pad="0.3", nodesep="0.35", ranksep="0.6")
    graph.attr("node", shape="box", style="rounded,filled", fillcolor="#f8f4ec", color="#6e4f2d", fontname="Helvetica")
    graph.attr("edge", color="#7a6a58", fontname="Helvetica", fontsize="10")

    root_node_id = f"user_{root_user_id}"
    graph.node(root_node_id, label=_escape_label(root_display_name), fillcolor="#ffe5b4", penwidth="2")

    for entry in entries:
        source_node_id = f"user_{entry.source_user_id}"
        target_node_id = f"user_{entry.target_user_id}"
        source_name = service.get_user_display_name(user_id=entry.source_user_id) or f"User {entry.source_user_id}"
        target_name = service.get_user_display_name(user_id=entry.target_user_id) or f"User {entry.target_user_id}"
        relationship_label = service.get_relationship_display_name(entry.relationship_type)
        since = str(getattr(entry, "created_at", "") or "")[:10] or "unknown"
        status = str(getattr(entry, "status", "unknown") or "unknown")
        request_id = getattr(entry, "request_id", None) or "n/a"
        reverse_label = getattr(entry, "reverse_relationship_type", None)
        reverse_display = service.get_relationship_display_name(reverse_label) if reverse_label else None

        source_fill = "#ffe5b4" if entry.source_user_id == root_user_id else "#f8f4ec"
        target_fill = "#ffe5b4" if entry.target_user_id == root_user_id else "#f8f4ec"
        graph.node(source_node_id, label=_escape_label(source_name), fillcolor=source_fill)
        graph.node(target_node_id, label=_escape_label(target_name), fillcolor=target_fill)
        label_parts = [relationship_label]
        if reverse_display and reverse_display != relationship_label:
            label_parts.append(f"reverse={reverse_display}")
        label_parts.append(f"status={status}")
        label_parts.append(f"depth={entry.depth}")
        label_parts.append(f"since={since}")
        label_parts.append(f"id={request_id}")
        edge_label = "\\n".join((label_parts[0], " | ".join(label_parts[1:3]), " | ".join(label_parts[3:])))
        edge_color = "#2b8a3e" if status == "accepted" else "#7a6a58"
        graph.edge(source_node_id, target_node_id, label=_escape_label(edge_label), color=edge_color, penwidth="1.4")

    graph.attr(
        label=_escape_label(f"Family Tree for {root_display_name} (depth {max_depth}, edges {len(entries)})"),
        labelloc="t",
        fontsize="18",
    )

    try:
        png_bytes = graph.pipe(format="png")
    except ExecutableNotFound as exc:  # pragma: no cover - exercised via fallback tests
        raise FamilyTreeRenderUnavailable("Graphviz system executable is not available.") from exc
    except Exception as exc:  # pragma: no cover - defensive fallback
        raise FamilyTreeRenderUnavailable("Family tree image rendering failed.") from exc

    return FamilyTreeRenderResult(
        filename=f"family_tree_{root_user_id}.png",
        png_bytes=png_bytes,
    )


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')
