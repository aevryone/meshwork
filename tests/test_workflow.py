"""Tests for the Workflow engine."""

import time

import pytest

from meshwork.workflow import Workflow, WorkflowError


class TestWorkflow:
    def test_simple_linear_workflow(self, mesh):
        wf = Workflow("test", mesh)

        @wf.step(name="step1")
        def step1(input_data, context):
            return {"context_updates": {"step1_done": True}}

        @wf.step(name="step2", after="step1")
        def step2(input_data, context):
            assert context["step1_done"] is True
            return {"context_updates": {"step2_done": True}}

        result = wf.run()
        assert result["step1_done"] is True
        assert result["step2_done"] is True

    def test_conditional_branching(self, mesh):
        wf = Workflow("branch", mesh)

        @wf.step(name="triage")
        def triage(input_data, context):
            return {"context_updates": {"issue_type": "billing"}}

        @wf.step(
            name="billing",
            after="triage",
            condition=lambda ctx: ctx.get("issue_type") == "billing",
        )
        def handle_billing(input_data, context):
            return {"context_updates": {"billing_done": True}}

        @wf.step(
            name="technical",
            after="triage",
            condition=lambda ctx: ctx.get("issue_type") == "technical",
        )
        def handle_technical(input_data, context):
            return {"context_updates": {"technical_done": True}}

        result = wf.run()
        assert result["billing_done"] is True
        assert "technical_done" not in result

    def test_step_with_input_data(self, mesh):
        wf = Workflow("input", mesh)

        @wf.step(name="process")
        def process(input_data, context):
            return {"context_updates": {"msg": input_data["message"]}}

        result = wf.run(input_data={"message": "hello"})
        assert result["msg"] == "hello"

    def test_step_history_tracked(self, mesh):
        wf = Workflow("history", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            return {}

        @wf.step(name="b", after="a")
        def step_b(input_data, context):
            return {}

        result = wf.run()
        assert len(result["_step_history"]) == 2
        assert result["_step_history"][0]["step"] == "a"
        assert result["_step_history"][1]["step"] == "b"

    def test_circular_dependency_raises(self, mesh):
        wf = Workflow("circular", mesh)

        @wf.step(name="a", after="b")
        def step_a(input_data, context):
            return {}

        @wf.step(name="b", after="a")
        def step_b(input_data, context):
            return {}

        with pytest.raises(WorkflowError, match="Circular"):
            wf.run()

    def test_unknown_dependency_raises(self, mesh):
        wf = Workflow("broken", mesh)

        @wf.step(name="a", after="nonexistent")
        def step_a(input_data, context):
            return {}

        with pytest.raises(WorkflowError, match="Unknown step"):
            wf.run()

    def test_step_failure_with_no_replacement(self, mesh):
        wf = Workflow("fail", mesh)

        @wf.step(name="bad", agent="support")
        def bad_step(input_data, context):
            raise RuntimeError("boom")

        mesh.register_agent(name="support", capabilities=["classify"])

        with pytest.raises(WorkflowError, match="no replacement"):
            wf.run()

    def test_multi_dependency(self, mesh):
        wf = Workflow("multi", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            return {"context_updates": {"a": True}}

        @wf.step(name="b")
        def step_b(input_data, context):
            return {"context_updates": {"b": True}}

        @wf.step(name="c", after=["a", "b"])
        def step_c(input_data, context):
            assert context["a"] is True
            assert context["b"] is True
            return {"context_updates": {"c": True}}

        result = wf.run()
        assert result["c"] is True

    def test_next_field_in_result(self, mesh):
        wf = Workflow("next", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            return {"next": "billing", "context_updates": {"routed": True}}

        result = wf.run()
        assert result["_last_next"] == "billing"


class TestParallelWorkflow:
    def test_parallel_branches_execute(self, mesh):
        """Steps with no interdependencies run in parallel — verified structurally."""
        wf = Workflow("parallel", mesh)

        @wf.step(name="slow_a")
        def slow_a(input_data, context):
            time.sleep(0.3)
            return {"context_updates": {"a_done": True}}

        @wf.step(name="slow_b")
        def slow_b(input_data, context):
            time.sleep(0.3)
            return {"context_updates": {"b_done": True}}

        @wf.step(name="final", after=["slow_a", "slow_b"])
        def final(input_data, context):
            return {"context_updates": {"final": True}}

        result = wf.run()

        assert result["a_done"] is True
        assert result["b_done"] is True
        assert result["final"] is True

        # Structural check: slow_a and slow_b are in the same layer (depth 0)
        layers = wf._resolve_layers()
        layer_0 = layers[0]
        assert "slow_a" in layer_0
        assert "slow_b" in layer_0
        assert "final" not in layer_0

    def test_parallel_context_merge_different_keys(self, mesh):
        wf = Workflow("merge", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            return {"context_updates": {"key_a": "value_a"}}

        @wf.step(name="b")
        def step_b(input_data, context):
            return {"context_updates": {"key_b": "value_b"}}

        result = wf.run()
        assert result["key_a"] == "value_a"
        assert result["key_b"] == "value_b"

    def test_parallel_conflicting_updates_declaration_order(self, mesh):
        """When parallel steps write the same key, declaration order wins."""
        wf = Workflow("conflict", mesh)

        @wf.step(name="first")
        def first(input_data, context):
            return {"context_updates": {"shared": "from_first"}}

        @wf.step(name="second")
        def second(input_data, context):
            return {"context_updates": {"shared": "from_second"}}

        result = wf.run()
        # "second" is declared after "first", so it overwrites
        assert result["shared"] == "from_second"

    def test_parallel_with_condition_skip(self, mesh):
        wf = Workflow("cond_parallel", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            return {"context_updates": {"a": True}}

        @wf.step(name="b", condition=lambda ctx: False)
        def step_b(input_data, context):
            return {"context_updates": {"b": True}}

        result = wf.run()
        assert result["a"] is True
        assert "b" not in result

    def test_single_step_no_thread_overhead(self, mesh):
        """Single-step layers use direct execution (no ThreadPoolExecutor)."""
        wf = Workflow("single", mesh)

        @wf.step(name="only")
        def only(input_data, context):
            return {"context_updates": {"done": True}}

        result = wf.run()
        assert result["done"] is True

    def test_parallel_step_failure_raises(self, mesh):
        wf = Workflow("par_fail", mesh)

        @wf.step(name="ok")
        def ok(input_data, context):
            return {"context_updates": {"ok": True}}

        @wf.step(name="bad", agent="support")
        def bad(input_data, context):
            raise RuntimeError("parallel boom")

        mesh.register_agent(name="support", capabilities=["classify"])

        with pytest.raises(WorkflowError):
            wf.run()
