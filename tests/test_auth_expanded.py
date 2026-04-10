"""Expanded auth tests — capability mismatches, empty capabilities, cross-feature
integration (auth + channel + workflow), and edge cases."""

from __future__ import annotations

import pytest

from meshwork.auth import AuthError, generate_token, validate_token
from meshwork.mesh import Mesh
from meshwork.types import MessageType
from meshwork.workflow import Workflow, WorkflowError

SECRET = "expanded-test-secret"


@pytest.fixture
def auth_mesh():
    m = Mesh(transport="memory", storage="sqlite", db_path=":memory:", auth_secret=SECRET)
    m.start()
    yield m
    m.stop()


class TestCapabilityEdgeCases:
    def test_empty_capabilities_valid_token(self, auth_mesh):
        """Agent with no capabilities can register with a valid token."""
        token = generate_token(SECRET, "empty_agent", [])
        agent = auth_mesh.register_agent("empty_agent", capabilities=[], token=token)
        assert agent.name == "empty_agent"
        assert agent.capabilities == []

    def test_capability_mismatch_rejects(self, auth_mesh):
        """Token generated for [cap1] rejects registration with [cap1, cap2]."""
        token = generate_token(SECRET, "agent", ["cap1"])
        with pytest.raises(AuthError, match="Invalid token"):
            auth_mesh.register_agent("agent", capabilities=["cap1", "cap2"], token=token)

    def test_subset_capabilities_rejects(self, auth_mesh):
        """Token for [cap1, cap2] rejects registration with [cap1] only."""
        token = generate_token(SECRET, "agent", ["cap1", "cap2"])
        with pytest.raises(AuthError, match="Invalid token"):
            auth_mesh.register_agent("agent", capabilities=["cap1"], token=token)

    def test_wrong_agent_name_rejects(self, auth_mesh):
        """Token for agent_a rejects registration as agent_b."""
        token = generate_token(SECRET, "agent_a", ["cap1"])
        with pytest.raises(AuthError, match="Invalid token"):
            auth_mesh.register_agent("agent_b", capabilities=["cap1"], token=token)


class TestAuthChannelIntegration:
    def test_registered_agent_can_send_and_receive(self, auth_mesh):
        """Full round-trip: register with token, create channel, send, receive."""
        caps = ["classify"]
        for name in ("sender", "receiver"):
            token = generate_token(SECRET, name, caps)
            auth_mesh.register_agent(name, capabilities=caps, token=token)

        ch = auth_mesh.create_channel("auth_test")
        ch.subscribe("receiver")
        msg = ch.send(from_agent="sender", content="secure message")
        received = ch.receive("receiver", timeout=1.0)
        assert received is not None
        assert received.content == "secure message"

    def test_deregistered_agent_cannot_send(self, auth_mesh):
        """After deregistration, agent is rejected by channel auth."""
        caps = ["cap1"]
        token = generate_token(SECRET, "temp", caps)
        auth_mesh.register_agent("temp", capabilities=caps, token=token)
        ch = auth_mesh.create_channel("auth_ch")
        # Can send while registered
        ch.send(from_agent="temp", content="ok")
        # Deregister
        auth_mesh.deregister_agent("temp")
        with pytest.raises(AuthError, match="not registered"):
            ch.send(from_agent="temp", content="should fail")


class TestAuthWorkflowIntegration:
    def test_workflow_runs_with_authenticated_agents(self, auth_mesh):
        """Workflow with auth-enabled mesh executes normally."""
        for name, caps in [("support", ["classify"]), ("billing", ["refund"])]:
            token = generate_token(SECRET, name, caps)
            auth_mesh.register_agent(name, capabilities=caps, token=token)

        wf = Workflow("auth_wf", auth_mesh)

        @wf.step(name="triage", agent="support")
        def triage(input_data, context):
            return {"context_updates": {"issue": "billing"}}

        @wf.step(name="process", agent="billing", after="triage")
        def process(input_data, context):
            return {"context_updates": {"resolved": True}}

        result = wf.run()
        assert result["resolved"] is True


class TestTokenEdgeCases:
    def test_unicode_agent_name(self):
        """Token generation works with unicode agent names."""
        token = generate_token(SECRET, "agente_español", ["cap1"])
        assert validate_token(SECRET, token, "agente_español", ["cap1"])

    def test_empty_secret_still_generates(self):
        """Empty secret produces a valid (though insecure) token."""
        token = generate_token("", "agent", ["cap1"])
        assert validate_token("", token, "agent", ["cap1"])
        assert not validate_token("different", token, "agent", ["cap1"])

    def test_long_capabilities_list(self):
        """Many capabilities don't break token generation."""
        caps = [f"cap_{i}" for i in range(100)]
        token = generate_token(SECRET, "agent", caps)
        assert validate_token(SECRET, token, "agent", caps)
