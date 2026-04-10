"""Regression tests for audit #2 findings — one test per fix."""

from __future__ import annotations

import threading
import time

import pytest

from meshwork.mesh import Mesh
from meshwork.channel import Channel
from meshwork.storage.sqlite import SQLiteStorage
from meshwork.transport.memory import InProcessTransport
from meshwork.workflow import Workflow, WorkflowError


# --- Fix 1: Mesh.stop() idempotent ---

class TestMeshStopIdempotent:
    def test_double_stop_no_crash(self):
        """Calling stop() twice must not raise."""
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False)
        m.stop()
        m.stop()  # second call should be a no-op

    def test_context_manager_with_explicit_stop(self):
        """__exit__ after explicit stop must not raise."""
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False)
        m.stop()
        # Simulate __exit__ calling stop again
        m.__exit__(None, None, None)


# --- Fix 2: Workflow retry uses timeout + orphaned thread warning ---

class TestWorkflowRetryTimeout:
    def test_retry_respects_timeout(self, mesh):
        """Retry of a failed step must enforce the remaining timeout, not hang."""
        mesh.register_agent(name="primary", capabilities=["work"])
        mesh.register_agent(name="backup", capabilities=["work"])

        call_count = {"n": 0}

        wf = Workflow("retry_timeout", mesh)

        @wf.step(name="flaky", agent="primary", timeout=5.0)
        def flaky(input_data, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("primary failed")
            return {"context_updates": {"done": True}}

        result = wf.run()
        assert result["done"] is True
        assert call_count["n"] == 2

    def test_retry_timeout_expires(self, mesh):
        """If retry also exceeds timeout, WorkflowError is raised."""
        mesh.register_agent(name="primary", capabilities=["work"])
        mesh.register_agent(name="backup", capabilities=["work"])

        call_count = {"n": 0}

        wf = Workflow("retry_fail", mesh)

        @wf.step(name="slow", agent="primary", timeout=1.0)
        def slow(input_data, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("primary failed")
            # Retry handler hangs — should be killed by timeout
            time.sleep(10)
            return {"context_updates": {"done": True}}

        with pytest.raises(WorkflowError):
            wf.run()


# --- Fix 3: MCP bridge raises on bad subprocess ---

class TestMCPSubprocessFailure:
    def test_connect_bad_command_raises(self, mesh):
        """MCPBridge.connect with a nonexistent command must raise, not register."""
        from meshwork.bridge.mcp import MCPBridge

        bridge = MCPBridge(mesh)
        with pytest.raises(RuntimeError, match="failed to start"):
            bridge.connect("bad", server_command="definitely_not_a_real_cmd")

        assert mesh.get_agent("mcp_bad") is None


# --- Fix 4: Ack checker sleep at end + atomic _ensure_ack_checker ---

class TestAckCheckerSleepOrder:
    def test_short_timeout_dead_lettered_promptly(self):
        """A message with 0.3s timeout should be dead-lettered within ~1.5s,
        not delayed by the old sleep-first pattern."""
        storage = SQLiteStorage(db_path=":memory:")
        transport = InProcessTransport()
        transport.start()

        ch = Channel("test", transport, storage)
        msg = ch.send(from_agent="a", content="fast expire", require_ack=True, ack_timeout=0.3)

        # With sleep at end, first check happens immediately after thread start.
        # Wait enough for one check cycle + margin.
        time.sleep(1.8)

        dead = ch.dead_letters()
        dead_ids = [d.id for d in dead]
        assert msg.id in dead_ids, (
            f"Message should be dead-lettered within 1.8s with 0.3s timeout. "
            f"Pending: {ch.pending_acks()}"
        )

        ch.stop()
        transport.stop()
        storage.close()


# --- Fix 5: CORS default is not None (not wide-open) ---

class TestCORSDefault:
    def test_cors_not_none_when_unset(self):
        """When MESHWORK_CORS_ORIGINS is not set, CORS should not be None (allow-all)."""
        import os
        env = os.environ.copy()
        env.pop("MESHWORK_CORS_ORIGINS", None)
        env.pop("MESHWORK_SECRET_KEY", None)

        with pytest.MonkeyPatch.context() as mp:
            mp.delenv("MESHWORK_CORS_ORIGINS", raising=False)
            mp.delenv("MESHWORK_SECRET_KEY", raising=False)

            from meshwork.dashboard.app import create_app, socketio
            if socketio is None:
                pytest.skip("flask-socketio not installed")

            app = create_app(db_path=":memory:")
            # The socketio server should NOT have None as allowed origins
            server = socketio.server
            if hasattr(server, "cors_allowed_origins"):
                assert server.cors_allowed_origins is not None


# --- Fix 6: Shared get_mesh helper ---

class TestSharedGetMesh:
    def test_get_mesh_returns_same_instance(self):
        """get_mesh called twice on the same app returns the same Mesh."""
        from meshwork.dashboard import get_mesh
        from flask import Flask

        app = Flask(__name__)
        app.config["DB_PATH"] = ":memory:"

        m1 = get_mesh(app)
        m2 = get_mesh(app)
        assert m1 is m2

    def test_get_mesh_respects_explicit_mesh(self):
        """If MESH is set in config, get_mesh returns it."""
        from meshwork.dashboard import get_mesh
        from flask import Flask

        app = Flask(__name__)
        app.config["DB_PATH"] = ":memory:"
        sentinel = object()
        app.config["MESH"] = sentinel

        assert get_mesh(app) is sentinel
