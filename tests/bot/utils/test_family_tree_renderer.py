from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from bot.utils.family_tree_renderer import (
    FamilyTreeRenderUnavailable,
    ensure_graphviz_runtime,
    render_family_tree_image,
)


class _FakeService:
    def get_user_display_name(self, *, user_id: int) -> str | None:
        return {1: "Root", 2: "Leaf"}.get(user_id)

    def get_relationship_display_name(self, relationship_type: str) -> str:
        return {
            "owns_pet": "Pet/Owner",
            "owned_by": "Owner/Pet",
        }.get(relationship_type, relationship_type)


def test_ensure_graphviz_runtime_rejects_missing_python_package(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "graphviz", None)
    monkeypatch.delitem(sys.modules, "graphviz.backend", raising=False)

    with pytest.raises(FamilyTreeRenderUnavailable, match="Python package"):
        ensure_graphviz_runtime()


def test_render_family_tree_image_builds_graph_and_returns_png(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {"edges": [], "labels": []}

    class FakeDigraph:
        def __init__(self, *_args, **_kwargs) -> None:
            self.graph_attrs = []

        def attr(self, *args, **kwargs) -> None:
            self.graph_attrs.append((args, kwargs))
            if "label" in kwargs:
                captured["labels"].append(kwargs["label"])

        def node(self, node_id: str, **kwargs) -> None:
            captured.setdefault("nodes", []).append((node_id, kwargs))

        def edge(self, source: str, target: str, **kwargs) -> None:
            captured["edges"].append((source, target, kwargs))

        def pipe(self, format: str = "png") -> bytes:
            assert format == "png"
            return b"png-data"

    class FakeSource:
        def __init__(self, _source: str) -> None:
            pass

        def pipe(self, format: str = "png") -> bytes:
            assert format == "png"
            return b"ready"

    fake_backend = SimpleNamespace(ExecutableNotFound=RuntimeError)
    fake_graphviz = SimpleNamespace(Digraph=FakeDigraph, Source=FakeSource)
    monkeypatch.setitem(sys.modules, "graphviz", fake_graphviz)
    monkeypatch.setitem(sys.modules, "graphviz.backend", fake_backend)

    result = render_family_tree_image(
        service=_FakeService(),
        root_user_id=1,
        root_display_name="Root",
        entries=[
            SimpleNamespace(
                depth=1,
                source_user_id=1,
                target_user_id=2,
                relationship_type="owns_pet",
                reverse_relationship_type="owned_by",
                status="accepted",
                request_id="REL-123",
                created_at="2026-04-01T12:00:00+00:00",
            )
        ],
        max_depth=3,
    )

    assert result.filename == "family_tree_1.png"
    assert result.png_bytes == b"png-data"
    edge = captured["edges"][0]
    assert edge[0] == "user_1"
    assert edge[1] == "user_2"
    assert "reverse=Owner/Pet" in edge[2]["label"]
    assert "id=REL-123" in edge[2]["label"]
    assert any("edges 1" in label for label in captured["labels"])


def test_render_family_tree_image_reports_missing_system_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeExecutableNotFound(RuntimeError):
        pass

    class FakeSource:
        def __init__(self, _source: str) -> None:
            pass

        def pipe(self, format: str = "png") -> bytes:
            raise FakeExecutableNotFound("missing dot")

    fake_backend = SimpleNamespace(ExecutableNotFound=FakeExecutableNotFound)
    fake_graphviz = SimpleNamespace(Source=FakeSource)
    monkeypatch.setitem(sys.modules, "graphviz", fake_graphviz)
    monkeypatch.setitem(sys.modules, "graphviz.backend", fake_backend)

    with pytest.raises(FamilyTreeRenderUnavailable, match="system executable"):
        ensure_graphviz_runtime()
