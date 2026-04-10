"""Expanded MCP integration tests — multi-tool discovery, sequential calls,
error tool handling, message handler dispatch, and reconnect behavior."""

from __future__ import annotations

import os
import sys

import pytest

from meshwork.bridge.mcp import MCPBridge, MCPConnection
from meshwork.models import Message
from meshwork.types import MessageType


@pytest.fixture
def mock_server_cmd():
    return [sys.executable, os.path.join(os.path.dirname(__file__), "mock_mcp_server.py")]


class TestMultiToolDiscovery:
    def test_all_tools_discovered(self, mesh, mock_server_cmd):
        """Mock server exposes echo, add, fail — all should appear in tools list."""
        bridge = MCPBridge(mesh)
        bridge.connect("multi", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["multi"]
            assert "echo" in conn.tools
            assert "add" in conn.tools
            assert "fail" in conn.tools
        finally:
            bridge.disconnect_all()

    def test_capabilities_include_all_tools(self, mesh, mock_server_cmd):
        """Agent capabilities include mcp:name:tool for every discovered tool."""
        bridge = MCPBridge(mesh)
        agent = bridge.connect("multi", server_command=mock_server_cmd)
        try:
            assert "mcp:multi:echo" in agent.capabilities
            assert "mcp:multi:add" in agent.capabilities
            assert "mcp:multi:fail" in agent.capabilities
            assert "mcp:multi" in agent.capabilities  # base capability
        finally:
            bridge.disconnect_all()


class TestSequentialToolCalls:
    def test_call_add_tool(self, mesh, mock_server_cmd):
        """Add tool returns sum of two numbers."""
        bridge = MCPBridge(mesh)
        bridge.connect("calc", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["calc"]
            result = conn.call_tool("add", {"a": 3, "b": 7})
            content = result.get("content", [])
            assert len(content) > 0
            assert content[0]["text"] == "10"
        finally:
            bridge.disconnect_all()

    def test_multiple_sequential_calls(self, mesh, mock_server_cmd):
        """Three calls in sequence — each gets correct, independent results."""
        bridge = MCPBridge(mesh)
        bridge.connect("seq", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["seq"]

            r1 = conn.call_tool("echo", {"text": "first"})
            r2 = conn.call_tool("add", {"a": 10, "b": 20})
            r3 = conn.call_tool("echo", {"text": "third"})

            assert "first" in r1["content"][0]["text"]
            assert r2["content"][0]["text"] == "30"
            assert "third" in r3["content"][0]["text"]
        finally:
            bridge.disconnect_all()

    def test_many_sequential_calls(self, mesh, mock_server_cmd):
        """20 sequential calls don't leak state or break framing."""
        bridge = MCPBridge(mesh)
        bridge.connect("many", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["many"]
            for i in range(20):
                result = conn.call_tool("add", {"a": i, "b": 1})
                assert result["content"][0]["text"] == str(i + 1)
        finally:
            bridge.disconnect_all()


class TestErrorToolHandling:
    def test_fail_tool_returns_error(self, mesh, mock_server_cmd):
        """Tool that returns JSON-RPC error surfaces as error dict."""
        bridge = MCPBridge(mesh)
        bridge.connect("err", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["err"]
            result = conn.call_tool("fail", {})
            assert "error" in result
        finally:
            bridge.disconnect_all()

    def test_error_tool_doesnt_break_subsequent_calls(self, mesh, mock_server_cmd):
        """After an error tool call, subsequent calls still work."""
        bridge = MCPBridge(mesh)
        bridge.connect("recover", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["recover"]
            conn.call_tool("fail", {})  # error
            result = conn.call_tool("echo", {"text": "still works"})
            assert "still works" in result["content"][0]["text"]
        finally:
            bridge.disconnect_all()


class TestMessageHandlerDispatch:
    def test_handler_dispatches_echo(self, mesh, mock_server_cmd):
        """Message with tool=echo in context dispatches correctly."""
        bridge = MCPBridge(mesh)
        bridge.connect("dispatch", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["dispatch"]
            msg = Message(
                type=MessageType.REQUEST, sender="caller",
                context={"tool": "echo", "arguments": {"text": "dispatched"}},
            )
            result = conn._handle_message(msg)
            assert result["tool"] == "echo"
            assert "dispatched" in str(result["result"])
        finally:
            bridge.disconnect_all()

    def test_handler_dispatches_add(self, mesh, mock_server_cmd):
        """Message with tool=add in context dispatches correctly."""
        bridge = MCPBridge(mesh)
        bridge.connect("dispatch", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["dispatch"]
            msg = Message(
                type=MessageType.REQUEST, sender="caller",
                context={"tool": "add", "arguments": {"a": 5, "b": 3}},
            )
            result = conn._handle_message(msg)
            assert result["tool"] == "add"
            assert result["result"]["content"][0]["text"] == "8"
        finally:
            bridge.disconnect_all()

    def test_handler_error_tool_in_message(self, mesh, mock_server_cmd):
        """Message dispatching to fail tool returns error in result."""
        bridge = MCPBridge(mesh)
        bridge.connect("dispatch", server_command=mock_server_cmd)
        try:
            conn = bridge._connections["dispatch"]
            msg = Message(
                type=MessageType.REQUEST, sender="caller",
                context={"tool": "fail", "arguments": {}},
            )
            result = conn._handle_message(msg)
            assert result["tool"] == "fail"
            assert "error" in result["result"]
        finally:
            bridge.disconnect_all()


class TestMCPLifecycle:
    def test_disconnect_then_reconnect(self, mesh, mock_server_cmd):
        """Disconnect and reconnect to the same server name."""
        bridge = MCPBridge(mesh)
        agent1 = bridge.connect("cycle", server_command=mock_server_cmd)
        bridge.disconnect("cycle")
        assert mesh.get_agent(agent1.name) is None

        agent2 = bridge.connect("cycle", server_command=mock_server_cmd)
        assert mesh.get_agent(agent2.name) is not None
        conn = bridge._connections["cycle"]
        result = conn.call_tool("echo", {"text": "reconnected"})
        assert "reconnected" in result["content"][0]["text"]
        bridge.disconnect_all()

    def test_disconnect_all_clears_everything(self, mesh, mock_server_cmd):
        """disconnect_all removes all connections and agents."""
        bridge = MCPBridge(mesh)
        bridge.connect("a", server_command=mock_server_cmd)
        bridge.connect("b", server_command=mock_server_cmd)
        assert len(bridge.connections) == 2

        bridge.disconnect_all()
        assert len(bridge.connections) == 0
        assert mesh.get_agent("mcp_a") is None
        assert mesh.get_agent("mcp_b") is None
