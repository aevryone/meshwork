"""Tests for the post-9.0 hardening pass.

Covers: SIGTERM signal handler, SQLite reconnection on transient error,
metric counter wiring, and configure_logging strict mode.
"""

from __future__ import annotations

import logging
import os
import signal
import sqlite3
import threading
import time
from unittest.mock import patch

import pytest

from meshwork import metrics
from meshwork.logging import configure_logging
from meshwork.mesh import Mesh
from meshwork.storage.sqlite import SQLiteStorage


# ---------------------------------------------------------------------------
# Signal handler
# ---------------------------------------------------------------------------

class TestSignalHandler:
    """SIGTERM/SIGINT set a flag; a watcher thread calls stop() safely."""

    def test_sigterm_triggers_stop(self):
        """Sending SIGTERM to self triggers Mesh.stop() via the watcher thread."""
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False, handle_signals=True)
        assert m.running is True

        # Fire the signal — handler sets Event, watcher thread calls stop()
        os.kill(os.getpid(), signal.SIGTERM)

        # Watcher thread runs asynchronously — poll for stop within 3s
        deadline = time.time() + 3.0
        while m.running and time.time() < deadline:
            time.sleep(0.05)

        assert m.running is False

    def test_sigint_triggers_stop(self):
        """SIGINT also triggers graceful shutdown."""
        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False, handle_signals=True)

        os.kill(os.getpid(), signal.SIGINT)

        deadline = time.time() + 3.0
        while m.running and time.time() < deadline:
            time.sleep(0.05)

        assert m.running is False

    def test_signal_handler_not_installed_by_default(self):
        """Without handle_signals=True, no signal handler is installed."""
        prev_term = signal.getsignal(signal.SIGTERM)
        prev_int = signal.getsignal(signal.SIGINT)

        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False)
        try:
            assert signal.getsignal(signal.SIGTERM) == prev_term
            assert signal.getsignal(signal.SIGINT) == prev_int
        finally:
            m.stop()


# ---------------------------------------------------------------------------
# SQLite reconnect
# ---------------------------------------------------------------------------

class TestSQLiteReconnect:
    def test_reconnect_on_probe_failure(self, caplog, tmp_path):
        """If SELECT 1 probe raises, _reconnect_if_needed reopens the connection."""
        db_path = str(tmp_path / "probe_test.db")
        storage = SQLiteStorage(db_path=db_path)

        # Replace the connection with a wrapper whose execute() fails the
        # first time it sees 'SELECT 1', then delegates normally afterward.
        original_conn = storage._conn

        class FailingOnceWrapper:
            def __init__(self, real):
                self._real = real
                self._probe_calls = 0

            def execute(self, sql, *args, **kwargs):
                if sql == "SELECT 1":
                    self._probe_calls += 1
                    if self._probe_calls == 1:
                        raise sqlite3.OperationalError("disk I/O error")
                return self._real.execute(sql, *args, **kwargs)

            def commit(self):
                return self._real.commit()

            def close(self):
                return self._real.close()

            def executescript(self, *args, **kwargs):
                return self._real.executescript(*args, **kwargs)

            @property
            def row_factory(self):
                return self._real.row_factory

            @row_factory.setter
            def row_factory(self, value):
                self._real.row_factory = value

        storage._conn = FailingOnceWrapper(original_conn)

        with caplog.at_level(logging.WARNING, logger="meshwork"):
            # Triggers _reconnect_if_needed → probe fails → reconnect
            storage.get_agents()

        # Connection should have been replaced with a fresh sqlite3.Connection
        assert isinstance(storage._conn, sqlite3.Connection)
        assert any("reconnecting" in rec.getMessage().lower() for rec in caplog.records)
        storage.close()

    def test_close_blocks_further_operations(self):
        """After close(), operations raise ProgrammingError via the _closed flag."""
        storage = SQLiteStorage(db_path=":memory:")
        storage.close()
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            storage.get_agents()


# ---------------------------------------------------------------------------
# Metric counters wired to events
# ---------------------------------------------------------------------------

class TestMetricsWiring:
    def setup_method(self):
        metrics.reset()

    def test_agent_registration_increments_counter(self, mesh):
        before = metrics.snapshot()[metrics.AGENT_REGISTRATIONS]
        mesh.register_agent(name="counted", capabilities=["x"])
        after = metrics.snapshot()[metrics.AGENT_REGISTRATIONS]
        assert after == before + 1

    def test_channel_send_increments_counter(self, mesh):
        ch = mesh.create_channel("counted_ch")
        before = metrics.snapshot()[metrics.MESSAGES_SENT]
        ch.send(from_agent="sender", content="hi")
        ch.send(from_agent="sender", content="hi again")
        after = metrics.snapshot()[metrics.MESSAGES_SENT]
        assert after == before + 2

    def test_context_update_increments_counter(self, mesh):
        before = metrics.snapshot()[metrics.CONTEXT_UPDATES]
        mesh.context.update("some_key", {"field": 1}, updated_by="test")
        mesh.context.update("some_key", {"field": 2}, updated_by="test")
        after = metrics.snapshot()[metrics.CONTEXT_UPDATES]
        assert after == before + 2

    def test_reset_zeroes_counters(self):
        metrics.increment(metrics.MESSAGES_SENT, 5)
        metrics.reset()
        assert metrics.snapshot()[metrics.MESSAGES_SENT] == 0


# ---------------------------------------------------------------------------
# configure_logging strict mode
# ---------------------------------------------------------------------------

class TestConfigureLoggingStrict:
    def test_unknown_level_raises(self):
        with pytest.raises(ValueError, match="Unknown log level"):
            configure_logging(level="DEUBG")

    def test_case_insensitive(self):
        configure_logging(level="debug")
        configure_logging(level="Info")
        configure_logging(level="WARNING")

    def test_empty_string_raises(self):
        with pytest.raises(ValueError):
            configure_logging(level="")

    def test_valid_levels_all_accepted(self):
        for level in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            configure_logging(level=level)
