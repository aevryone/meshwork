"""Mesh — central coordinator wiring agents, channels, context, and routing."""

from __future__ import annotations

import logging
import signal
import threading
from typing import Any

from meshwork import metrics
from meshwork.auth import AuthError, validate_token
from meshwork.channel import Channel
from meshwork.context import ContextBroker
from meshwork.conversation import ConversationMemory
from meshwork.models import Agent, Message
from meshwork.providers import ProviderBase, get_provider
from meshwork.registry import CapabilityRegistry
from meshwork.storage import StorageBase, get_storage
from meshwork.transport import TransportBase, get_transport
from meshwork.types import AgentStatus

logger = logging.getLogger("meshwork")


class Mesh:
    """Central coordinator that wires agents, channels, context, and routing.

    Args:
        name: Mesh instance name (for logging).
        transport: Transport backend — "memory", "socket", or "redis".
        storage: Storage backend — "sqlite" or "redis".
        db_path: Path for SQLite database (ignored for Redis storage).
        auth_secret: HMAC secret for agent registration tokens. Empty string disables auth.
    """

    def __init__(
        self,
        name: str = "default",
        transport: str = "memory",
        storage: str = "sqlite",
        db_path: str = "meshwork.db",
        auth_secret: str = "",
        **kwargs: Any,
    ):
        self._name = name
        self._auth_secret = auth_secret
        self._transport: TransportBase = get_transport(transport, **kwargs)
        self._storage: StorageBase = get_storage(storage, db_path=db_path, **kwargs)
        self._registry = CapabilityRegistry()
        self._context = ContextBroker(self._storage)
        self._channels: dict[str, Channel] = {}
        self._providers: dict[str, ProviderBase] = {}
        self._lock = threading.Lock()
        self._running = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def registry(self) -> CapabilityRegistry:
        return self._registry

    @property
    def context(self) -> ContextBroker:
        return self._context

    @property
    def storage(self) -> StorageBase:
        return self._storage

    @property
    def transport(self) -> TransportBase:
        return self._transport

    @property
    def auth_enabled(self) -> bool:
        return bool(self._auth_secret)

    # --- Agent management ---

    def register_agent(
        self,
        name: str,
        capabilities: list[str] | None = None,
        provider: str = "",
        model: str = "",
        handler: Any = None,
        system_prompt: str = "",
        token: str = "",
        **kwargs: Any,
    ) -> Agent:
        caps = capabilities or []
        # Validate token if auth is enabled
        if self._auth_secret:
            if not token:
                raise AuthError(f"Auth enabled: token required to register agent '{name}'")
            if not validate_token(self._auth_secret, token, name, caps):
                raise AuthError(f"Invalid token for agent '{name}'")

        # Wire LLM provider as handler if provider is set and no explicit handler
        max_history = kwargs.pop("max_history", 50)
        if provider and not handler and provider in ("anthropic", "openai"):
            llm = self._get_or_create_provider(provider, model, **kwargs)
            prompt = system_prompt or f"You are {name}, an AI agent with capabilities: {', '.join(capabilities or [])}."
            handler = self._make_llm_handler(llm, prompt, name, max_history=max_history)
            # Remove provider kwargs that aren't Agent fields
            kwargs.pop("api_key", None)
            kwargs.pop("max_tokens", None)

        agent = Agent(
            name=name,
            capabilities=capabilities or [],
            provider=provider,
            model=model,
            handler=handler,
            **kwargs,
        )
        self._registry.register(agent)
        self._storage.save_agent(agent.to_dict())
        metrics.increment(metrics.AGENT_REGISTRATIONS)
        logger.info("Registered agent: %s (capabilities=%s)", name, agent.capabilities)
        return agent

    def _get_or_create_provider(
        self, provider: str, model: str, **kwargs: Any
    ) -> ProviderBase:
        cache_key = f"{provider}:{model}"
        if cache_key not in self._providers:
            try:
                self._providers[cache_key] = get_provider(
                    provider, model=model,
                    api_key=kwargs.get("api_key"),
                    max_tokens=kwargs.get("max_tokens", 1024),
                )
            except (ImportError, ValueError) as e:
                logger.warning("Could not create %s provider: %s", provider, e)
                raise
        return self._providers[cache_key]

    def _make_llm_handler(
        self,
        llm: ProviderBase,
        system_prompt: str,
        agent_name: str,
        max_history: int = 50,
    ):
        memory = ConversationMemory(self._context, agent_name, max_history=max_history)

        def handler(message: Message) -> dict:
            content = message.content if hasattr(message, "content") else str(message)
            ctx = message.context if hasattr(message, "context") else {}

            # Build message list: system + history + new user message
            messages: list[dict[str, str]] = [
                {"role": "system", "content": system_prompt},
            ]
            messages.extend(memory.get_history())

            user_content = content
            if ctx:
                user_content += f"\n\nContext: {ctx}"
            messages.append({"role": "user", "content": user_content})

            response = llm.complete(messages)

            # Store the turn
            memory.append_turn(user_content, response)

            return {"response": response}
        return handler

    def deregister_agent(self, name: str) -> Agent | None:
        agent = self._registry.deregister(name)
        if agent:
            self._storage.delete_agent(name)
            logger.info("Deregistered agent: %s", name)
        return agent

    def get_agent(self, name: str) -> Agent | None:
        return self._registry.get(name)

    def agents(self) -> list[Agent]:
        return self._registry.all_agents()

    # --- Channel management ---

    def create_channel(self, name: str) -> Channel:
        with self._lock:
            if name not in self._channels:
                self._channels[name] = Channel(
                    name, self._transport, self._storage,
                    registry=self._registry, auth_enabled=self.auth_enabled,
                )
            return self._channels[name]

    def get_channel(self, name: str) -> Channel | None:
        with self._lock:
            return self._channels.get(name)

    def channels(self) -> list[str]:
        with self._lock:
            return list(self._channels.keys())

    # --- Routing ---

    def find_agents(self, capability: str) -> list[Agent]:
        return self._registry.find_agents(capability)

    def route(
        self,
        message: str = "",
        required_capabilities: list[str] | None = None,
        context: dict[str, Any] | None = None,
    ) -> Agent | None:
        if not required_capabilities:
            return None
        return self._registry.route(required_capabilities)

    # --- Lifecycle ---

    def start(self, recover: bool = True, handle_signals: bool = False) -> None:
        self._transport.start()
        self._running = True
        if handle_signals:
            self._install_signal_handlers()
        if recover:
            self._recover_state()
        logger.info("Mesh '%s' started", self._name)

    def _install_signal_handlers(self) -> None:
        """Register SIGTERM/SIGINT handlers for graceful shutdown.

        The handler sets a flag instead of calling stop() directly —
        stop() acquires self._lock, and if the main thread already
        holds it when the signal fires, that would deadlock.  A
        short-lived watcher thread polls the flag and calls stop().
        """
        self._shutdown_requested = threading.Event()

        def _on_signal(signum: int, frame: Any) -> None:
            sig_name = signal.Signals(signum).name
            logger.info("Received %s — requesting shutdown of mesh '%s'", sig_name, self._name)
            self._shutdown_requested.set()

        def _watcher() -> None:
            self._shutdown_requested.wait()
            self.stop()

        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)
        threading.Thread(target=_watcher, daemon=True, name="mesh-shutdown-watcher").start()

    def _recover_state(self) -> None:
        """Reload persisted agents, context, and channels from storage."""
        # Recover agents (without handlers — those must be re-registered)
        stored_agents = self._storage.get_agents()
        for agent_data in stored_agents:
            if not self._registry.get(agent_data["name"]):
                agent = Agent.from_dict(agent_data)
                self._registry.register(agent)
                logger.debug("Recovered agent: %s", agent.name)

        # Recover context
        self._context.load_all()

        # Recover channels (create Channel objects for channels with message history)
        stored_channels = self._storage.get_channels()
        with self._lock:
            for ch_name in stored_channels:
                if ch_name not in self._channels:
                    self._channels[ch_name] = Channel(
                        ch_name, self._transport, self._storage,
                        registry=self._registry, auth_enabled=self.auth_enabled,
                    )
                    logger.debug("Recovered channel: %s", ch_name)

        logger.info(
            "State recovery: %d agents, %d context keys, %d channels",
            len(stored_agents), len(self._context.keys()), len(stored_channels),
        )

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            channels = list(self._channels.values())
        # Signal all channels to stop their ack checker threads before closing storage
        for ch in channels:
            ch.stop()
        self._transport.stop()
        self._storage.close()
        logger.info("Mesh '%s' stopped", self._name)

    @property
    def running(self) -> bool:
        return self._running

    def __enter__(self) -> Mesh:
        self.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.stop()
