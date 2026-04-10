"""Stress and edge-case tests for parallel workflow execution.

Verifies: many-worker contention, shared context key writes from parallel
branches, timeout under parallel load, and workflow-level deadline enforcement.
"""

from __future__ import annotations

import threading
import time

import pytest

from meshwork.workflow import Workflow, WorkflowError


class TestParallelContention:
    """Many parallel steps competing for context writes."""

    def test_ten_parallel_steps_all_complete(self, mesh):
        """10 independent steps at the same depth all run and merge."""
        wf = Workflow("fan_out", mesh)

        for i in range(10):
            name = f"step_{i}"

            @wf.step(name=name)
            def handler(input_data, context, _i=i):
                return {"context_updates": {f"key_{_i}": _i}}

        result = wf.run(max_workers=4)
        for i in range(10):
            assert result[f"key_{i}"] == i

    def test_parallel_steps_with_shared_key_last_writer_wins(self, mesh):
        """All parallel steps write the same key — declaration order determines winner."""
        wf = Workflow("contention", mesh)

        for i in range(5):
            @wf.step(name=f"writer_{i}")
            def handler(input_data, context, _i=i):
                return {"context_updates": {"shared": _i}}

        result = wf.run()
        # Last declared step wins in merge
        assert result["shared"] == 4

    def test_parallel_with_slow_and_fast_steps(self, mesh):
        """Fast steps don't block on slow steps; all complete."""
        wf = Workflow("mixed_speed", mesh)

        @wf.step(name="fast_a")
        def fast_a(input_data, context):
            return {"context_updates": {"fast_a": True}}

        @wf.step(name="slow_b")
        def slow_b(input_data, context):
            time.sleep(0.3)
            return {"context_updates": {"slow_b": True}}

        @wf.step(name="fast_c")
        def fast_c(input_data, context):
            return {"context_updates": {"fast_c": True}}

        @wf.step(name="collector", after=["fast_a", "slow_b", "fast_c"])
        def collector(input_data, context):
            assert context["fast_a"] is True
            assert context["slow_b"] is True
            assert context["fast_c"] is True
            return {"context_updates": {"collected": True}}

        result = wf.run()
        assert result["collected"] is True

    def test_diamond_dependency_graph(self, mesh):
        """A -> (B, C) -> D pattern executes correctly."""
        wf = Workflow("diamond", mesh)

        @wf.step(name="root")
        def root(input_data, context):
            return {"context_updates": {"root": True}}

        @wf.step(name="left", after="root")
        def left(input_data, context):
            assert context["root"] is True
            return {"context_updates": {"left": True}}

        @wf.step(name="right", after="root")
        def right(input_data, context):
            assert context["root"] is True
            return {"context_updates": {"right": True}}

        @wf.step(name="join", after=["left", "right"])
        def join(input_data, context):
            assert context["left"] is True
            assert context["right"] is True
            return {"context_updates": {"joined": True}}

        result = wf.run()
        assert result["joined"] is True
        steps = [s["step"] for s in result["_step_history"] if s["status"] == "completed"]
        assert "root" in steps
        assert "join" in steps


class TestParallelTimeout:
    def test_parallel_step_timeout_raises(self, mesh):
        """A step that exceeds its timeout in a parallel layer raises WorkflowError."""
        wf = Workflow("par_timeout", mesh)

        @wf.step(name="ok")
        def ok(input_data, context):
            return {"context_updates": {"ok": True}}

        @wf.step(name="hung", timeout=0.5)
        def hung(input_data, context):
            time.sleep(10)
            return {"context_updates": {"hung": True}}

        with pytest.raises(WorkflowError):
            wf.run()

    def test_workflow_deadline_kills_remaining_layers(self, mesh):
        """Overall workflow timeout prevents later layers from executing."""
        wf = Workflow("deadline", mesh)

        @wf.step(name="slow")
        def slow(input_data, context):
            time.sleep(0.8)
            return {"context_updates": {"slow": True}}

        @wf.step(name="unreachable", after="slow")
        def unreachable(input_data, context):
            return {"context_updates": {"reached": True}}

        with pytest.raises(WorkflowError, match="timed out"):
            wf.run(timeout=0.5)
