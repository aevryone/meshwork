"""CLI entry point for meshwork."""

from __future__ import annotations

import json
import sys

try:
    import click
except ImportError:
    print("meshwork CLI requires click: pip install meshwork[cli]", file=sys.stderr)
    sys.exit(1)

from meshwork._version import __version__
from meshwork.mesh import Mesh


def _get_mesh(db_path: str = "meshwork.db") -> Mesh:
    mesh = Mesh(transport="memory", storage="sqlite", db_path=db_path)
    return mesh


@click.group()
@click.version_option(__version__, prog_name="meshwork")
@click.option("--db", default="meshwork.db", help="SQLite database path")
@click.pass_context
def main(ctx: click.Context, db: str) -> None:
    """meshwork — AI interoperability middleware."""
    ctx.ensure_object(dict)
    ctx.obj["db"] = db


@main.command()
@click.pass_context
def status(ctx: click.Context) -> None:
    """Show mesh status."""
    mesh = _get_mesh(ctx.obj["db"])
    agents = mesh.agents()
    channels = mesh.channels()
    click.echo(f"meshwork v{__version__}")
    click.echo(f"Agents:   {len(agents)}")
    click.echo(f"Channels: {len(channels)}")
    click.echo(f"Storage:  sqlite ({ctx.obj['db']})")
    mesh.stop()


@main.command()
@click.pass_context
def agents(ctx: click.Context) -> None:
    """List registered agents."""
    mesh = _get_mesh(ctx.obj["db"])
    agent_list = mesh.agents()
    if not agent_list:
        click.echo("No agents registered.")
    else:
        for a in agent_list:
            caps = ", ".join(a.capabilities) if a.capabilities else "none"
            click.echo(f"  {a.name} [{a.status.value}] — capabilities: {caps}")
    mesh.stop()


@main.command("channels")
@click.option("--active", is_flag=True, help="Only show active channels")
@click.pass_context
def list_channels(ctx: click.Context, active: bool) -> None:
    """List channels."""
    mesh = _get_mesh(ctx.obj["db"])
    channel_list = mesh.channels()
    if not channel_list:
        click.echo("No channels.")
    else:
        for name in channel_list:
            click.echo(f"  {name}")
    mesh.stop()


@main.command()
@click.argument("key")
@click.pass_context
def context(ctx: click.Context, key: str) -> None:
    """Inspect context for a key."""
    mesh = _get_mesh(ctx.obj["db"])
    value = mesh.context.get(key)
    if value is None:
        click.echo(f"No context for key: {key}")
    else:
        click.echo(json.dumps(value, indent=2, default=str))

    history = mesh.context.history(key)
    if history:
        click.echo(f"\nHistory ({len(history)} versions):")
        for entry in history[-5:]:
            click.echo(f"  v{entry.version} by {entry.updated_by or 'unknown'}")
    mesh.stop()


@main.command()
@click.argument("name")
@click.option("--run", "run_data", default=None, help="JSON input data to run the workflow")
@click.pass_context
def workflow(ctx: click.Context, name: str, run_data: str | None) -> None:
    """Inspect or run a workflow."""
    if run_data:
        try:
            data = json.loads(run_data)
        except json.JSONDecodeError as e:
            click.echo(f"Invalid JSON: {e}", err=True)
            sys.exit(1)
        click.echo(f"Running workflow '{name}' with input data...")
        click.echo(json.dumps(data, indent=2))
    else:
        click.echo(f"Workflow: {name}")
        click.echo("Use --run '{...}' to execute")


@main.command()
@click.option("--agent", default=None, help="Filter by agent name")
@click.option("--channel", "channel_name", default=None, help="Filter by channel")
@click.option("--range", "time_range", default="1h", help="Time range (e.g., 1h, 24h)")
@click.pass_context
def logs(ctx: click.Context, agent: str | None, channel_name: str | None, time_range: str) -> None:
    """View message logs."""
    mesh = _get_mesh(ctx.obj["db"])
    if channel_name:
        ch = mesh.get_channel(channel_name)
        if ch:
            messages = ch.history(limit=50)
            for msg in messages:
                click.echo(f"  [{msg.type.value}] {msg.sender} → {msg.recipient or '*'}: {msg.content[:80]}")
        else:
            click.echo(f"Channel '{channel_name}' not found.")
    else:
        click.echo(f"Logs (range={time_range}, agent={agent or 'all'}):")
        click.echo("  Use --channel to filter by channel.")
    mesh.stop()


@main.command()
@click.option("--port", default=7740, help="Dashboard port")
@click.pass_context
def dashboard(ctx: click.Context, port: int) -> None:
    """Launch the web dashboard."""
    try:
        from meshwork.dashboard.app import create_app
    except ImportError:
        click.echo("Dashboard requires flask: pip install meshwork[dashboard]", err=True)
        sys.exit(1)

    app = create_app(db_path=ctx.obj["db"])
    click.echo(f"meshwork dashboard: http://localhost:{port}")

    try:
        from meshwork.dashboard.app import socketio
        if socketio is not None:
            click.echo("  WebSocket support: enabled")
            socketio.run(app, host="127.0.0.1", port=port, debug=False, allow_unsafe_werkzeug=True)
        else:
            app.run(host="127.0.0.1", port=port, debug=False)
    except ImportError:
        app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
