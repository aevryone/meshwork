"""Dashboard routes — API + pages."""

from __future__ import annotations

import time

from flask import Flask, Response, jsonify, render_template

from meshwork import metrics as meshwork_metrics
from meshwork.dashboard import get_mesh

_metrics_start_time = time.time()


def register_routes(app: Flask) -> None:

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/api/agents")
    def api_agents():
        mesh = get_mesh(app)
        return jsonify([a.to_dict() for a in mesh.agents()])

    @app.route("/api/channels")
    def api_channels():
        mesh = get_mesh(app)
        return jsonify(mesh.channels())

    @app.route("/api/context")
    def api_context():
        mesh = get_mesh(app)
        return jsonify(mesh.context.snapshot())

    @app.route("/api/context/<key>")
    def api_context_key(key: str):
        mesh = get_mesh(app)
        value = mesh.context.get(key)
        history = [e.to_dict() for e in mesh.context.history(key)]
        return jsonify({"value": value, "history": history})

    @app.route("/api/messages/<channel>")
    def api_messages(channel: str):
        mesh = get_mesh(app)
        ch = mesh.get_channel(channel)
        messages = [m.to_dict() for m in ch.history()] if ch else []
        return jsonify(messages)

    @app.route("/health")
    def health():
        mesh = get_mesh(app)
        storage_ok = True
        try:
            mesh.storage.get_agents()
        except Exception:
            storage_ok = False
        return jsonify({
            "status": "healthy" if storage_ok else "degraded",
            "running": mesh.running,
            "agents": len(mesh.agents()),
            "channels": len(mesh.channels()),
            "storage": "ok" if storage_ok else "error",
        }), 200 if storage_ok else 503

    @app.route("/metrics")
    def metrics_endpoint():
        mesh = get_mesh(app)
        lines = [
            "# HELP meshwork_agents_registered Current number of registered agents.",
            "# TYPE meshwork_agents_registered gauge",
            f"meshwork_agents_registered {len(mesh.agents())}",
            "# HELP meshwork_channels_active Current number of active channels.",
            "# TYPE meshwork_channels_active gauge",
            f"meshwork_channels_active {len(mesh.channels())}",
            "# HELP meshwork_context_keys Current number of context keys.",
            "# TYPE meshwork_context_keys gauge",
            f"meshwork_context_keys {len(mesh.context.keys())}",
            "# HELP meshwork_uptime_seconds Seconds since the dashboard started.",
            "# TYPE meshwork_uptime_seconds gauge",
            f"meshwork_uptime_seconds {time.time() - _metrics_start_time:.1f}",
        ]
        for name, value in meshwork_metrics.snapshot().items():
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {value}")
        return Response("\n".join(lines) + "\n", mimetype="text/plain; charset=utf-8")
