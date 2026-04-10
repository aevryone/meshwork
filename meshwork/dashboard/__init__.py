"""meshwork web dashboard."""

from __future__ import annotations

from flask import Flask


def get_mesh(app: Flask):
    """Return the shared Mesh instance for this app, creating one if needed."""
    from meshwork.mesh import Mesh

    mesh = app.config.get("MESH")
    if mesh:
        return mesh
    mesh = Mesh(transport="memory", storage="sqlite", db_path=app.config["DB_PATH"])
    app.config["MESH"] = mesh
    return mesh
