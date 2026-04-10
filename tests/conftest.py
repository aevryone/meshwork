"""Shared test fixtures."""

import pytest

from meshwork.mesh import Mesh
from meshwork.models import Agent


@pytest.fixture
def mesh():
    """Fresh Mesh with in-memory transport and SQLite :memory: storage."""
    m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
    m.start()
    yield m
    m.stop()


@pytest.fixture
def mock_agents(mesh):
    """Three agents for workflow testing."""
    triage = mesh.register_agent(
        name="support",
        capabilities=["customer_lookup", "ticket_creation", "classify"],
        provider="anthropic",
        model="claude-sonnet",
    )
    specialist = mesh.register_agent(
        name="billing",
        capabilities=["invoice_lookup", "refund", "payment_processing"],
        provider="anthropic",
        model="claude-sonnet",
    )
    confirmer = mesh.register_agent(
        name="research",
        capabilities=["web_search", "document_analysis", "summarization"],
        provider="openai",
        model="gpt-4o",
    )
    return [triage, specialist, confirmer]
