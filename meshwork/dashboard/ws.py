"""WebSocket event handlers for the meshwork dashboard."""

from __future__ import annotations

import logging
import threading
from typing import Any

from meshwork.dashboard import get_mesh

logger = logging.getLogger("meshwork")

_push_lock = threading.Lock()


def register_ws_events(socketio: Any, app: Any) -> None:
    _push_thread = {"ref": None, "running": False, "stop": False, "clients": 0}
    app.config["_PUSH_THREAD_STATE"] = _push_thread

    @socketio.on("connect")
    def on_connect():
        socketio.emit("status", {"connected": True})
        with _push_lock:
            _push_thread["clients"] = _push_thread.get("clients", 0) + 1
            if not _push_thread["running"]:
                _push_thread["running"] = True
                _push_thread["stop"] = False
                _push_thread["ref"] = socketio.start_background_task(
                    _push_updates, socketio, app, _push_thread,
                )

    @socketio.on("disconnect")
    def on_disconnect():
        with _push_lock:
            _push_thread["clients"] = max(0, _push_thread.get("clients", 1) - 1)

    @socketio.on("subscribe_channel")
    def on_subscribe_channel(data):
        channel_name = data.get("channel", "")
        if channel_name:
            mesh = get_mesh(app)
            ch = mesh.get_channel(channel_name)
            if ch:
                messages = [m.to_dict() for m in ch.history(limit=50)]
                socketio.emit("channel_messages", {
                    "channel": channel_name,
                    "messages": messages,
                })

    @socketio.on("request_refresh")
    def on_request_refresh():
        _emit_full_state(socketio, app)


def _push_updates(socketio: Any, app: Any, state: dict) -> None:
    """Background thread that pushes state updates every 2 seconds.

    Skips emission when no WebSocket clients are connected to avoid
    unnecessary mesh queries and storage I/O.
    """
    while not state.get("stop"):
        socketio.sleep(2)
        with _push_lock:
            clients = state.get("clients", 0)
        if clients <= 0:
            continue
        try:
            _emit_full_state(socketio, app)
        except Exception as e:
            logger.warning("Dashboard push error: %s", e)
    with _push_lock:
        state["running"] = False


def _emit_full_state(socketio: Any, app: Any) -> None:
    mesh = get_mesh(app)
    socketio.emit("agents_update", [a.to_dict() for a in mesh.agents()])
    socketio.emit("channels_update", mesh.channels())
    socketio.emit("context_update", mesh.context.snapshot())


def stop_push_updates(app: Any) -> None:
    """Signal the push thread to stop. Called during app/mesh shutdown."""
    state = app.config.get("_PUSH_THREAD_STATE")
    if state:
        state["stop"] = True
