"""Tests for MCPBridge (with mocked subprocess and real mock server)."""

import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest

from meshwork.bridge.mcp import MCPBridge, MCPConnection
from meshwork.models import Message
from meshwork.types import MessageType


@pytest.fixture
def mock_server_cmd():
    return [sys.executable, os.path.join(os.path.dirname(__file__), "mock_mcp_server.py")]


class TestMCPBridge:
    def test_connect_raises_on_bad_command(self, mesh):
        bridge = MCPBridge(mesh)
        with pytest.raises(RuntimeError, match="failed to start"):
            bridge.connect("test", server_command="nonexistent_cmd")
        # Agent should NOT be registered
        assert mesh.get_agent("mcp_test") is None

    def test_disconnect_deregisters(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("test", server_command=mock_server_cmd)
        bridge.disconnect("test")
        assert mesh.get_agent("mcp_test") is None

    def test_connections_info(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("test", server_command=mock_server_cmd)
        info = bridge.connections
        assert "test" in info
        assert info["test"]["agent"] == "mcp_test"
        bridge.disconnect_all()

    def test_custom_agent_name(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        agent = bridge.connect("test", server_command=mock_server_cmd, agent_name="my_agent")
        assert agent.name == "my_agent"
        bridge.disconnect_all()

    def test_handle_message_without_tool(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("test", server_command=mock_server_cmd)
        conn = bridge._connections["test"]

        msg = Message(type=MessageType.REQUEST, sender="caller", context={})
        result = conn._handle_message(msg)
        assert "error" in result
        bridge.disconnect_all()


class TestMCPIntegration:
    """Integration tests using a real mock MCP server subprocess."""

    def test_tool_discovery(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        agent = bridge.connect("mock", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["mock"]
            assert "echo" in conn.tools
            assert "mcp:mock:echo" in agent.capabilities
        finally:
            bridge.disconnect_all()

    def test_call_echo_tool(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("mock", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["mock"]
            result = conn.call_tool("echo", {"text": "hello world"})
            assert result is not None
            content = result.get("content", [])
            assert len(content) > 0
            assert "hello world" in content[0].get("text", "")
        finally:
            bridge.disconnect_all()

    def test_call_unknown_tool(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("mock", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["mock"]
            result = conn.call_tool("nonexistent", {})
            assert "error" in result
        finally:
            bridge.disconnect_all()

    def test_full_lifecycle(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        agent = bridge.connect("mock", server_command=mock_server_cmd)
        assert agent.name == "mcp_mock"
        assert mesh.get_agent("mcp_mock") is not None

        conn = bridge._connections["mock"]
        assert "echo" in conn.tools

        result = conn.call_tool("echo", {"text": "lifecycle"})
        assert result is not None

        bridge.disconnect("mock")
        assert mesh.get_agent("mcp_mock") is None

    def test_handle_message_with_tool(self, mesh, mock_server_cmd):
        bridge = MCPBridge(mesh)
        bridge.connect("mock", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["mock"]
            msg = Message(
                type=MessageType.REQUEST,
                sender="caller",
                context={"tool": "echo", "arguments": {"text": "via handler"}},
            )
            result = conn._handle_message(msg)
            assert result["tool"] == "echo"
            assert result["result"] is not None
        finally:
            bridge.disconnect_all()
