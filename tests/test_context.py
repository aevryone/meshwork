"""Tests for ContextBroker."""


class TestContextBroker:
    def test_update_and_get(self, mesh):
        ctx = mesh.context
        ctx.update("issue_1", {"status": "open"}, updated_by="support")
        assert ctx.get("issue_1") == {"status": "open"}

    def test_get_nonexistent(self, mesh):
        assert mesh.context.get("nope") is None

    def test_merge_updates(self, mesh):
        ctx = mesh.context
        ctx.update("issue_1", {"status": "open", "priority": "low"})
        ctx.update("issue_1", {"priority": "high"})
        value = ctx.get("issue_1")
        assert value["status"] == "open"
        assert value["priority"] == "high"

    def test_version_increments(self, mesh):
        ctx = mesh.context
        e1 = ctx.update("k", "v1")
        e2 = ctx.update("k", "v2")
        assert e1.version == 1
        assert e2.version == 2

    def test_history(self, mesh):
        ctx = mesh.context
        ctx.update("k", "v1", updated_by="a")
        ctx.update("k", "v2", updated_by="b")
        ctx.update("k", "v3", updated_by="c")

        history = ctx.history("k")
        assert len(history) == 3
        assert history[0].version == 1
        assert history[2].version == 3

    def test_snapshot(self, mesh):
        ctx = mesh.context
        ctx.update("a", 1)
        ctx.update("b", 2)
        snap = ctx.snapshot()
        assert snap == {"a": 1, "b": 2}

    def test_keys(self, mesh):
        ctx = mesh.context
        ctx.update("x", 1)
        ctx.update("y", 2)
        assert sorted(ctx.keys()) == ["x", "y"]

    def test_delete(self, mesh):
        ctx = mesh.context
        ctx.update("k", "v")
        ctx.delete("k")
        # After delete, in-memory cache is cleared but storage still has history
        assert ctx.keys() == []

    def test_get_entry(self, mesh):
        ctx = mesh.context
        ctx.update("k", {"data": True}, updated_by="agent1")
        entry = ctx.get_entry("k")
        assert entry is not None
        assert entry.updated_by == "agent1"
        assert entry.version == 1

    def test_define_schema(self, mesh):
        ctx = mesh.context
        ctx.define_schema("issue", {"status": {"type": "string"}})
        # Schema definition doesn't raise
        ctx.update("issue_1", {"status": "open"})
