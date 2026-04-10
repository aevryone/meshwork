"""meshwork — AI interoperability middleware."""

from meshwork._version import __version__
from meshwork.mesh import Mesh
from meshwork.models import Agent, Message, ContextEntry
from meshwork.channel import Channel
from meshwork.auth import AuthError
from meshwork.context import ContextBroker, SchemaValidationError
from meshwork.conversation import ConversationMemory
from meshwork.workflow import Workflow
from meshwork.bridge.mcp import MCPBridge
from meshwork.registry import CapabilityRegistry
from meshwork.logging import configure_logging
from meshwork.types import MessageType, AgentStatus, StepStatus

__all__ = [
    "__version__",
    "Mesh",
    "Agent",
    "Message",
    "ContextEntry",
    "Channel",
    "AuthError",
    "ContextBroker",
    "SchemaValidationError",
    "ConversationMemory",
    "Workflow",
    "MCPBridge",
    "CapabilityRegistry",
    "configure_logging",
    "MessageType",
    "AgentStatus",
    "StepStatus",
]
