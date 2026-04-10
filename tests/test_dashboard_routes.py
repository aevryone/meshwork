"""Tests for dashboard API routes using Flask test client."""

from __future__ import annotations

import pytest


@pytest.fixture
def app():
    """Create a Flask app with an in-memory Mesh for testing."""
    try:
        from meshwork.dashboard.app import create_app
    except (ImportError, SystemExit):
        pytest.skip("Flask not installed")

    from meshwork.mesh import Mesh

    mesh = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
    mesh.start(recover=False)
    mesh.register_agent(name="test_agent", capabilities=["search"])
    ch = mesh.create_channel("test_channel")
    ch.send(from_agent="test_agent", content="hello")
    mesh.context.update("test_key", {"status": "open"}, updated_by="test_agent")

    application = create_app(mesh=mesh)
    application.config["TESTING"] = True
    yield application

    mesh.stop()


@pytest.fixture
def client(app):
    return app.test_client()


class TestDashboardRoutes:
    def test_index(self, client):
        resp = client.get("/")
        assert resp.status_code == 200

    def test_api_agents(self, client):
        resp = client.get("/api/agents")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        assert len(data) >= 1
        names = [a["name"] for a in data]
        assert "test_agent" in names

    def test_api_channels(self, client):
        resp = client.get("/api/channels")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        assert "test_channel" in data

    def test_api_context(self, client):
        resp = client.get("/api/context")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, dict)
        assert "test_key" in data

    def test_api_context_key(self, client):
        resp = client.get("/api/context/test_key")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["value"] == {"status": "open"}
        assert "history" in data

    def test_api_messages(self, client):
        resp = client.get("/api/messages/test_channel")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        assert len(data) >= 1
        assert data[0]["content"] == "hello"

    def test_api_messages_nonexistent(self, client):
        resp = client.get("/api/messages/no_such_channel")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data == []

    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "healthy"
        assert data["storage"] == "ok"
        assert data["agents"] >= 1
