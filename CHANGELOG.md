# Changelog

All notable changes to meshwork are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project
follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `meshwork.metrics` module with process-wide counters for messages sent,
  context updates, and agent registrations. Wired into `Channel.send`,
  `ContextBroker.update`, and `Mesh.register_agent`.
- `/metrics` dashboard endpoint returning Prometheus text-format output
  (gauges for agents/channels/context keys/uptime plus event counters).
- `/health` dashboard endpoint with storage probe and 503 on degraded state.
- SQLite automatic reconnection — `_reconnect_if_needed()` probes the
  connection with `SELECT 1` before each operation and reopens on failure.
- Signal handler watcher pattern: SIGTERM/SIGINT set a `threading.Event`
  and a daemon thread calls `Mesh.stop()` from a safe context, avoiding
  the deadlock risk of calling `stop()` directly from signal context.
- Lock ordering invariant documented in class docstrings of
  `ConversationMemory`, `ContextBroker`, and `SQLiteStorage`:
  `ConversationMemory._lock → ContextBroker._lock → StorageBase._lock`.
- `fakeredis`-backed Redis storage tests — Redis coverage now runs in CI
  without requiring a live Redis server.
- Expanded MCP mock server supporting `echo`, `add`, and `fail` tools for
  multi-tool integration tests.
- Multi-turn LLM handler integration tests (3+ turn accumulation, context
  metadata appending, truncation, concurrent handler calls).
- Parallel workflow stress tests (10-step fan-out, diamond DAG, deadline
  enforcement, mixed fast/slow steps).
- Ack hardening tests (concurrent ack, double-ack, post-expiry ack,
  broadcast ack, mixed ack/expire).
- Expanded auth tests (capability mismatches, subset/superset rejection,
  auth+channel+workflow integration, unicode agent names).
- Dashboard `/metrics` endpoint and shared `get_mesh` helper in
  `dashboard/__init__.py`.
- README with install, quick start, auth, MCP bridge, dashboard, logging,
  and architecture sections.
- `configure_logging(level, json_format)` in `meshwork.logging` for
  structured JSON output suitable for production log ingestion.

### Changed
- `Mesh.stop()` is now idempotent — guarded by `_running` flag to prevent
  double-close crashes on closed SQLite connections.
- Workflow retry routes through `_execute_step` with remaining-time
  enforcement and a single-attempt cap (`_retry` parameter) to prevent
  infinite retry loops between agents with overlapping capabilities.
- Orphaned daemon threads from timed-out workflow steps now log a warning.
- Ack checker loop moved `time.sleep(1.0)` from top to bottom of loop so
  the first check happens immediately — short timeouts no longer overshoot.
- `Channel._ensure_ack_checker` combined lock-acquire-and-thread-start into
  a single locked region for atomicity.
- Dashboard push thread tracks WebSocket client count and skips mesh
  queries when zero clients are connected.
- Dashboard CORS defaults to `http://localhost:*` instead of `None`
  (which Flask-SocketIO treats as "allow all").
- MCP bridge now raises `RuntimeError` on subprocess startup failure
  instead of silently registering a permanently-broken agent.
- `configure_logging()` now raises `ValueError` on unknown log level
  instead of silently falling back to INFO.
- Dashboard `_get_mesh` helper extracted to `dashboard/__init__.py` to
  prevent `routes.py` and `ws.py` from creating independent Mesh instances.
- Flask `SECRET_KEY` now loaded from `MESHWORK_SECRET_KEY` environment
  variable with a logged warning when unset.
- Agent UUIDs expanded from 12 hex chars to 24; Message IDs expanded from
  16 hex chars to full 32-char UUID.
- `ContextEntry.from_dict` now filters unknown fields for forward
  compatibility (matching `Message.from_dict` behavior).
- SQLite `messages` table schema now includes `require_ack` and
  `ack_deadline` columns with proper round-trip support.

### Fixed
- Double-stop crash: `Mesh.stop()` called twice (e.g. from a signal
  handler + explicit cleanup) no longer raises `sqlite3.ProgrammingError`.
- Infinite retry loop: workflow retries between two agents with matching
  capabilities could loop forever — capped at one retry per step.
- Dead MCP agents: failed subprocess startup previously registered an
  agent that would silently error on every invocation.
- Ack checker delay: messages with short `ack_timeout` could wait up to
  2x their deadline before being dead-lettered.
- Removed unused `time` import in `meshwork/logging.py`.

### Security
- HMAC-SHA256 token validation now uses constant-time comparison.
- CORS restricted from wide-open `None` fallback to `http://localhost:*`.
- Flask secret key loaded from environment, not hardcoded.
- MCP bridge failures surface instead of silently degrading.

## [0.1.0] - 2025-XX-XX

### Added
- Initial release: core Mesh coordinator, capability-based registry,
  typed channels with ack/dead-letter semantics, versioned ContextBroker
  with schema validation, decorator-based Workflow engine with parallel
  branches and failure recovery, MCP bridge, Flask dashboard, pluggable
  transport (in-memory/socket/Redis) and storage (SQLite/Redis) backends.
