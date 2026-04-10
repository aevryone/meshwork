"""Tests for ack field persistence through SQLite round-trip."""

import time

from meshwork.models import Message
from meshwork.storage.sqlite import SQLiteStorage
from meshwork.types import MessageType


class TestAckFieldRoundTrip:
    def setup_method(self):
        self.storage = SQLiteStorage(db_path=":memory:")

    def teardown_method(self):
        self.storage.close()

    def test_ack_fields_persisted(self):
        """require_ack and ack_deadline survive save -> get round-trip."""
        msg = Message(
            type=MessageType.HANDOFF,
            sender="a",
            content="ack me",
            require_ack=True,
            ack_deadline=time.time() + 30.0,
        )
        self.storage.save_message("ch1", msg.to_dict())

        messages = self.storage.get_messages("ch1")
        assert len(messages) == 1
        assert messages[0]["require_ack"] is True
        assert messages[0]["ack_deadline"] > 0

    def test_no_ack_fields_default(self):
        """Messages without ack fields default to False/0.0."""
        msg = Message(
            type=MessageType.HANDOFF,
            sender="a",
            content="no ack",
        )
        self.storage.save_message("ch1", msg.to_dict())

        messages = self.storage.get_messages("ch1")
        assert len(messages) == 1
        assert messages[0]["require_ack"] is False
        assert messages[0]["ack_deadline"] == 0.0

    def test_ack_message_reconstructed(self):
        """Message.from_dict produces a correct Message with ack fields from storage."""
        msg = Message(
            type=MessageType.HANDOFF,
            sender="a",
            content="round trip",
            require_ack=True,
            ack_deadline=1000.0,
        )
        self.storage.save_message("ch1", msg.to_dict())

        raw = self.storage.get_messages("ch1")[0]
        restored = Message.from_dict(raw)
        assert restored.require_ack is True
        assert restored.ack_deadline == 1000.0
        assert restored.sender == "a"
