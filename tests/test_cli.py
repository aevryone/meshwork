"""Tests for the CLI."""

import pytest

try:
    from click.testing import CliRunner
    from meshwork.cli.main import main
    HAS_CLICK = True
except ImportError:
    HAS_CLICK = False


@pytest.mark.skipif(not HAS_CLICK, reason="click not installed")
class TestCLI:
    def setup_method(self):
        self.runner = CliRunner()

    def test_version(self):
        result = self.runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert "0.1.0" in result.output

    def test_status(self):
        result = self.runner.invoke(main, ["--db", ":memory:", "status"])
        assert result.exit_code == 0
        assert "meshwork" in result.output
        assert "Agents:" in result.output

    def test_agents_empty(self):
        result = self.runner.invoke(main, ["--db", ":memory:", "agents"])
        assert result.exit_code == 0
        assert "No agents" in result.output

    def test_channels_empty(self):
        result = self.runner.invoke(main, ["--db", ":memory:", "channels"])
        assert result.exit_code == 0
        assert "No channels" in result.output

    def test_context_nonexistent(self):
        result = self.runner.invoke(main, ["--db", ":memory:", "context", "nope"])
        assert result.exit_code == 0
        assert "No context" in result.output

    def test_logs_no_channel(self):
        result = self.runner.invoke(main, ["--db", ":memory:", "logs"])
        assert result.exit_code == 0
