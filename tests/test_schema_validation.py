"""Tests for context schema validation enforcement."""

import pytest

from meshwork.context import ContextBroker, SchemaValidationError
from meshwork.storage.sqlite import SQLiteStorage


@pytest.fixture
def broker():
    storage = SQLiteStorage(db_path=":memory:")
    b = ContextBroker(storage)
    b.define_schema("customer_issue", {
        "customer_id": {"type": "string", "required": True},
        "issue_type": {"type": "string", "enum": ["billing", "technical", "account"]},
        "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
        "verified": {"type": "boolean"},
        "data": {"type": "object"},
    })
    return b


class TestSchemaValidation:
    def test_valid_update(self, broker):
        entry = broker.update("customer_issue_123", {
            "customer_id": "c_789",
            "issue_type": "billing",
            "priority": "high",
            "verified": True,
        })
        assert entry.version == 1

    def test_missing_required_field(self, broker):
        with pytest.raises(SchemaValidationError, match="required field 'customer_id'"):
            broker.update("customer_issue_456", {
                "issue_type": "billing",
            })

    def test_invalid_type(self, broker):
        with pytest.raises(SchemaValidationError, match="expected type 'string'"):
            broker.update("customer_issue_789", {
                "customer_id": 123,  # should be string
                "issue_type": "billing",
            })

    def test_invalid_enum(self, broker):
        with pytest.raises(SchemaValidationError, match="not in allowed values"):
            broker.update("customer_issue_abc", {
                "customer_id": "c_1",
                "issue_type": "shipping",  # not in enum
            })

    def test_no_schema_no_validation(self, broker):
        # Keys that don't match any schema pass without validation
        entry = broker.update("random_key", {"anything": "goes"})
        assert entry.version == 1

    def test_schema_prefix_matching(self, broker):
        """customer_issue_123 matches schema 'customer_issue'."""
        with pytest.raises(SchemaValidationError):
            broker.update("customer_issue_999", {
                "customer_id": 999,  # wrong type
            })

    def test_merge_preserves_required(self, broker):
        """After merge, required fields from prior update should still be present."""
        broker.update("customer_issue_merge", {
            "customer_id": "c_1",
            "issue_type": "billing",
        })
        # Second update merges — customer_id still present from v1
        entry = broker.update("customer_issue_merge", {
            "priority": "high",
        })
        assert entry.value["customer_id"] == "c_1"
        assert entry.value["priority"] == "high"

    def test_boolean_type_check(self, broker):
        with pytest.raises(SchemaValidationError, match="expected type 'boolean'"):
            broker.update("customer_issue_bool", {
                "customer_id": "c_1",
                "verified": "yes",  # should be bool
            })

    def test_object_type_check(self, broker):
        with pytest.raises(SchemaValidationError, match="expected type 'object'"):
            broker.update("customer_issue_obj", {
                "customer_id": "c_1",
                "data": "not a dict",  # should be dict
            })
