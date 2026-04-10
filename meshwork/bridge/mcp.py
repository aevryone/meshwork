"""MCP Bridge — connect MCP servers as capabilities in meshwork."""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import uuid
from typing import Any

from meshwork.models import Agent, Message
from meshwork.types import AgentStatus, MessageType

logger = logging.getLogger("meshwork")


class MCPBridge:
    def __init__(self, mesh: Any):
        self._mesh = mesh
        self._connections: dict[str, MCPConnection] = {}

    def connect(
        self,
        name: str,
        server_command: str | list[str],
        agent_name: str | None = None,
    ) -> Agent:
        if isinstance(server_command, str):
            server_command = server_command.split()

        agent_name = agent_name or f"mcp_{name}"
        conn = MCPConnection(name, server_command, self._mesh, agent_name)
        conn.start()
        self._connections[name] = conn
        return conn.agent

    def disconnect(self, name: str) -> None:
        conn = self._connections.pop(name, None)
        if conn:
            conn.stop()

    def disconnect_all(self) -> None:
        for name in list(self._connections):
            self.disconnect(name)

    @property
    def connections(self) -> dict[str, Any]:
        return {
            name: {"agent": conn.agent.name, "tools": conn.tools}
            for name, conn in self._connections.items()
        }


class MCPConnection:
    def __init__(
        self,
        name: str,
        server_command: list[str],
        mesh: Any,
        agent_name: str,
    ):
        self._name = name
        self._server_command = server_command
        self._mesh = mesh
        self._agent_name = agent_name
        self._process: subprocess.Popen | None = None
        self._tools: list[str] = []
        self._agent: Agent | None = None
        self._request_id = 0
        self._lock = threading.Lock()

    @property
    def agent(self) -> Agent:
        if self._agent is None:
            raise RuntimeError("MCP connection not started")
        return self._agent

    @property
    def tools(self) -> list[str]:
        return list(self._tools)

    def start(self) -> None:
        try:
            self._process = subprocess.Popen(
                self._server_command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except (FileNotFoundError, PermissionError) as e:
            logger.error("Failed to start MCP server '%s': %s", self._name, e)
            raise RuntimeError(
                f"MCP server '{self._name}' failed to start: {e}"
            ) from e

        self._send_initialize()
        self._tools = self._discover_tools()

        capabilities = [f"mcp:{self._name}"] + [f"mcp:{self._name}:{t}" for t in self._tools]
        self._agent = self._mesh.register_agent(
            name=self._agent_name,
            capabilities=capabilities,
            provider="mcp",
            handler=self._handle_message,
        )
        logger.info("MCP bridge '%s' connected with tools: %s", self._name, self._tools)

    def stop(self) -> None:
        if self._agent:
            self._mesh.deregister_agent(self._agent.name)
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        logger.info("MCP bridge '%s' disconnected", self._name)

    def _next_id(self) -> int:
        # Must be called with self._lock held (only called from _send_jsonrpc).
        self._request_id += 1
        return self._request_id

    def _send_jsonrpc(self, method: str, params: dict | None = None) -> dict | None:
        if not self._process or not self._process.stdin or not self._process.stdout:
            return None

        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params:
            request["params"] = params

        with self._lock:
            try:
                body_bytes = json.dumps(request).encode("utf-8")
                header = f"Content-Length: {len(body_bytes)}\r\n\r\n"
                self._process.stdin.write(header.encode("utf-8") + body_bytes)
                self._process.stdin.flush()

                response_body = self._read_content_length_message()
                if not response_body:
                    return None
                return json.loads(response_body)
            except (BrokenPipeError, json.JSONDecodeError, OSError) as e:
                logger.warning("MCP JSON-RPC error: %s", e)
                return None

    def _read_content_length_message(self) -> str | None:
        """Read a Content-Length framed message from the MCP server's stdout."""
        stdout = self._process.stdout
        content_length = None

        # Read headers until empty line
        while True:
            line = stdout.readline()
            if not line:
                return None
            line_str = line.decode("utf-8").rstrip("\r\n")
            if line_str == "":
                break
            if line_str.lower().startswith("content-length:"):
                try:
                    content_length = int(line_str.split(":", 1)[1].strip())
                except ValueError:
                    return None

        if content_length is None:
            return None

        body = stdout.read(content_length)
        if len(body) < content_length:
            return None
        return body.decode("utf-8")

    def _send_initialize(self) -> None:
        self._send_jsonrpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "meshwork", "version": "0.1.0"},
        })

    def _discover_tools(self) -> list[str]:
        response = self._send_jsonrpc("tools/list")
        if not response or "result" not in response:
            return []
        tools = response["result"].get("tools", [])
        return [t["name"] for t in tools if "name" in t]

    def call_tool(self, tool_name: str, arguments: dict | None = None) -> Any:
        if not self._process or self._process.poll() is not None:
            return {"error": "MCP server process is not running"}
        response = self._send_jsonrpc("tools/call", {
            "name": tool_name,
            "arguments": arguments or {},
        })
        if not response:
            return {"error": "No response from MCP server"}
        if "error" in response:
            return {"error": response["error"]}
        return response.get("result")

    def _handle_message(self, message: Message) -> dict[str, Any]:
        tool_name = message.context.get("tool", "")
        arguments = message.context.get("arguments", {})

        if not tool_name:
            return {"error": "No tool specified in message context"}

        result = self.call_tool(tool_name, arguments)
        return {"tool": tool_name, "result": result}
