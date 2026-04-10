"""Tests for auth tokens and mesh/channel auth integration."""

from __future__ import annotations

import pytest

from meshwork.auth import AuthError, generate_token, validate_token
from meshwork.mesh import Mesh


SECRET = "test-secret-key"


class TestTokenGeneration:
    def test_deterministic(self):
        t1 = generate_token(SECRET, "agent_a", ["cap1", "cap2"])
        t2 = generate_token(SECRET, "agent_a", ["cap1", "cap2"])
        assert t1 == t2

    def test_different_agents(self):
        t1 = generate_token(SECRET, "agent_a", ["cap1"])
        t2 = generate_token(SECRET, "agent_b", ["cap1"])
        assert t1 != t2

    def test_different_secrets(self):
        t1 = generate_token("secret1", "agent_a", ["cap1"])
        t2 = generate_token("secret2", "agent_a", ["cap1"])
        assert t1 != t2

    def test_different_capabilities(self):
        t1 = generate_token(SECRET, "agent_a", ["cap1"])
        t2 = generate_token(SECRET, "agent_a", ["cap2"])
        assert t1 != t2

    def test_capability_order_irrelevant(self):
        t1 = generate_token(SECRET, "agent_a", ["cap2", "cap1"])
        t2 = generate_token(SECRET, "agent_a", ["cap1", "cap2"])
        assert t1 == t2

    def test_validate_valid(self):
        token = generate_token(SECRET, "agent_a", ["cap1"])
        assert validate_token(SECRET, token, "agent_a", ["cap1"]) is True

    def test_validate_invalid(self):
        assert validate_token(SECRET, "bad_token", "agent_a", ["cap1"]) is False


class TestMeshAuth:
    @pytest.fixture
    def auth_mesh(self):
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:", auth_secret=SECRET)
        m.start()
        yield m
        m.stop()

    def test_auth_disabled_by_default(self):
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        assert m.auth_enabled is False
        m.stop()

    def test_register_without_token_disabled(self, mesh):
        agent = mesh.register_agent("test", capabilities=["cap1"])
        assert agent.name == "test"

    def test_register_without_token_enabled(self, auth_mesh):
        with pytest.raises(AuthError, match="token required"):
            auth_mesh.register_agent("test", capabilities=["cap1"])

    def test_register_with_valid_token(self, auth_mesh):
        caps = ["classify", "triage"]
        token = generate_token(SECRET, "support", caps)
        agent = auth_mesh.register_agent("support", capabilities=caps, token=token)
        assert agent.name == "support"

    def test_register_with_invalid_token(self, auth_mesh):
        with pytest.raises(AuthError, match="Invalid token"):
            auth_mesh.register_agent("support", capabilities=["cap1"], token="wrong")


class TestChannelAuth:
    @pytest.fixture
    def auth_mesh(self):
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:", auth_secret=SECRET)
        m.start()
        yield m
        m.stop()

    def test_channel_send_unregistered_blocked(self, auth_mesh):
        caps = ["cap1"]
        token = generate_token(SECRET, "agent_a", caps)
        auth_mesh.register_agent("agent_a", capabilities=caps, token=token)
        ch = auth_mesh.create_channel("test_ch")
        with pytest.raises(AuthError, match="not registered"):
            ch.send(from_agent="unknown_agent", content="hello")

    def test_channel_send_registered_ok(self, auth_mesh):
        caps = ["cap1"]
        token = generate_token(SECRET, "agent_a", caps)
        auth_mesh.register_agent("agent_a", capabilities=caps, token=token)
        ch = auth_mesh.create_channel("test_ch")
        msg = ch.send(from_agent="agent_a", content="hello")
        assert msg.sender == "agent_a"
