"""Flask app factory for the meshwork dashboard with WebSocket support."""

from __future__ import annotations

import logging
import os
import sys

try:
    from flask import Flask
except ImportError:
    print("Dashboard requires flask: pip install meshwork[dashboard]", file=sys.stderr)
    sys.exit(1)

try:
    from flask_socketio import SocketIO
    HAS_SOCKETIO = True
except ImportError:
    HAS_SOCKETIO = False

logger = logging.getLogger("meshwork")

socketio = SocketIO() if HAS_SOCKETIO else None


def create_app(
    db_path: str = "meshwork.db",
    mesh: object = None,
    cors_origins: str | None = None,
) -> Flask:
    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "templates"),
        static_folder=os.path.join(os.path.dirname(__file__), "static"),
    )
    app.config["DB_PATH"] = db_path

    secret = os.environ.get("MESHWORK_SECRET_KEY", "")
    if not secret:
        logger.warning(
            "MESHWORK_SECRET_KEY not set — using insecure default. "
            "Set this environment variable in production."
        )
        secret = "meshwork-dev-insecure"
    app.config["SECRET_KEY"] = secret

    # Store a shared mesh reference if provided
    if mesh is not None:
        app.config["MESH"] = mesh

    from meshwork.dashboard.routes import register_routes
    register_routes(app)

    if HAS_SOCKETIO:
        from meshwork.dashboard.ws import register_ws_events
        origins = cors_origins or os.environ.get("MESHWORK_CORS_ORIGINS", "")
        if not origins:
            logger.warning(
                "MESHWORK_CORS_ORIGINS not set — defaulting to localhost only. "
                "Set this to allow other origins in production."
            )
            origins = "http://localhost:*"
        socketio.init_app(
            app,
            cors_allowed_origins=origins,
            async_mode="threading",
        )
        register_ws_events(socketio, app)

    return app
