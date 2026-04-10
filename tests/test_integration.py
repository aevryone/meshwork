"""Integration test: 3-agent workflow with context flow and failure recovery."""

import pytest

from meshwork.mesh import Mesh
from meshwork.workflow import Workflow, WorkflowError
from meshwork.types import AgentStatus, MessageType


class TestThreeAgentWorkflow:
    """Critical test from spec: 3 agents pass a customer issue through
    triage -> specialist -> confirmation, with context verified at each handoff."""

    def test_full_customer_issue_workflow(self, mesh, mock_agents):
        """Happy path: issue flows through triage -> billing -> confirmation."""
        wf = Workflow("handle_customer_issue", mesh)
        channel = mesh.create_channel("customer_issue_123")

        @wf.step(name="triage", agent="support")
        def triage(input_data, context):
            # Support agent triages the issue
            mesh.context.update("customer_issue_123", {
                "customer_id": "c_789",
                "issue_type": "billing",
                "priority": "high",
                "verified": True,
                "conversation_summary": "Customer reported duplicate charge on inv_456",
            }, updated_by="support")

            channel.send(
                from_agent="support",
                type=MessageType.HANDOFF,
                content="Customer needs refund for invoice #456",
                context={"customer_id": "c_789", "verified": True},
            )

            return {
                "next": "billing",
                "context_updates": {
                    "issue_type": "billing",
                    "verified": True,
                    "customer_id": "c_789",
                },
            }

        @wf.step(
            name="billing",
            agent="billing",
            after="triage",
            condition=lambda ctx: ctx.get("issue_type") == "billing",
        )
        def handle_billing(input_data, context):
            # Verify context was passed correctly from triage
            assert context["verified"] is True
            assert context["customer_id"] == "c_789"

            mesh.context.update("customer_issue_123", {
                "refund_processed": True,
                "refund_amount": 49.99,
            }, updated_by="billing")

            channel.send(
                from_agent="billing",
                type=MessageType.HANDOFF,
                content="Refund of $49.99 processed for inv_456",
                context={"refund_processed": True},
            )

            return {
                "next": "confirm",
                "context_updates": {"refund_processed": True, "refund_amount": 49.99},
            }

        @wf.step(name="confirm", agent="research", after="billing")
        def confirm(input_data, context):
            # Verify full context chain
            assert context["verified"] is True
            assert context["refund_processed"] is True
            assert context["refund_amount"] == 49.99

            channel.send(
                from_agent="research",
                type=MessageType.RESPONSE,
                content="Issue resolved: refund processed and confirmed",
            )

            return {
                "next": "done",
                "context_updates": {"resolved": True},
            }

        # Run the workflow
        result = wf.run(input_data={"customer_message": "I was charged twice for my subscription"})

        # Verify final context
        assert result["issue_type"] == "billing"
        assert result["verified"] is True
        assert result["refund_processed"] is True
        assert result["refund_amount"] == 49.99
        assert result["resolved"] is True

        # Verify step history
        steps = [s["step"] for s in result["_step_history"]]
        assert steps == ["triage", "billing", "confirm"]

        # Verify context broker has the data
        ctx = mesh.context.get("customer_issue_123")
        assert ctx["refund_processed"] is True

        # Verify channel message history
        history = channel.history()
        assert len(history) == 3
        assert history[0].sender == "support"
        assert history[1].sender == "billing"
        assert history[2].sender == "research"

    def test_technical_issue_routing(self, mesh, mock_agents):
        """Verify conditional branching routes to technical path."""
        wf = Workflow("tech_issue", mesh)

        @wf.step(name="triage", agent="support")
        def triage(input_data, context):
            return {"context_updates": {"issue_type": "technical"}}

        @wf.step(
            name="billing",
            after="triage",
            condition=lambda ctx: ctx.get("issue_type") == "billing",
        )
        def billing(input_data, context):
            return {"context_updates": {"billing_done": True}}

        @wf.step(
            name="technical",
            agent="research",
            after="triage",
            condition=lambda ctx: ctx.get("issue_type") == "technical",
        )
        def technical(input_data, context):
            return {"context_updates": {"technical_done": True}}

        result = wf.run()
        assert result.get("technical_done") is True
        assert "billing_done" not in result

        # billing step should be skipped
        statuses = {s["step"]: s["status"] for s in result["_step_history"]}
        assert statuses["billing"] == "skipped"
        assert statuses["technical"] == "completed"


class TestAgentFailureRecovery:
    """Kill one agent mid-workflow and verify recovery."""

    def test_agent_failure_with_replacement(self, mesh):
        """Agent fails -> workflow retries with a replacement agent that has the same capability."""
        mesh.register_agent(name="billing_primary", capabilities=["refund", "invoice_lookup"])
        mesh.register_agent(name="billing_backup", capabilities=["refund", "invoice_lookup"])

        call_count = [0]

        wf = Workflow("recovery_test", mesh)

        @wf.step(name="triage")
        def triage(input_data, context):
            return {"context_updates": {"issue_type": "billing"}}

        @wf.step(name="process_refund", agent="billing_primary", after="triage")
        def process_refund(input_data, context):
            call_count[0] += 1
            if call_count[0] == 1:
                # First call (primary) fails
                raise RuntimeError("billing_primary crashed")
            # Second call (retry with backup) succeeds
            return {"context_updates": {"refund_processed": True}}

        result = wf.run()
        assert call_count[0] == 2  # called once (fail), retried once (success)
        assert result["refund_processed"] is True
        assert len(result["_step_failures"]) == 1
        assert result["_step_failures"][0]["agent"] == "billing_primary"

    def test_agent_deregistered_mid_workflow(self, mesh):
        """Deregister an agent before its step runs."""
        mesh.register_agent(name="support", capabilities=["classify"])
        mesh.register_agent(name="billing", capabilities=["refund"])

        wf = Workflow("deregister_test", mesh)

        @wf.step(name="triage", agent="support")
        def triage(input_data, context):
            # Deregister billing agent during triage
            mesh.deregister_agent("billing")
            return {"context_updates": {"triaged": True}}

        @wf.step(name="refund", agent="billing", after="triage")
        def refund(input_data, context):
            raise RuntimeError("should not reach if agent gone")

        # Billing agent is gone by the time refund runs, and no replacement exists
        with pytest.raises(WorkflowError):
            wf.run()

    def test_no_failures_in_context(self, mesh):
        """Verify _step_failures is empty on clean run."""
        mesh.register_agent(name="a1", capabilities=["do_stuff"])

        wf = Workflow("clean", mesh)

        @wf.step(name="work")
        def work(input_data, context):
            return {"context_updates": {"done": True}}

        result = wf.run()
        assert result["_step_failures"] == []
        assert result["done"] is True


class TestConcurrentWorkflows:
    """Run two workflows simultaneously, verify they don't corrupt each other's context."""

    def test_concurrent_isolation(self, mesh):
        import threading

        mesh.register_agent(name="agent1", capabilities=["process"])
        results = {}

        def run_workflow(wf_name, value):
            wf = Workflow(wf_name, mesh)

            @wf.step(name="process")
            def process(input_data, context):
                return {"context_updates": {"value": value}}

            results[wf_name] = wf.run(input_data={"source": wf_name})

        t1 = threading.Thread(target=run_workflow, args=("wf_a", "alpha"))
        t2 = threading.Thread(target=run_workflow, args=("wf_b", "beta"))

        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        assert results["wf_a"]["value"] == "alpha"
        assert results["wf_b"]["value"] == "beta"
