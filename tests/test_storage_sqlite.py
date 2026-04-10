"""Tests for SQLiteStorage."""

import time

from meshwork.storage.sqlite import SQLiteStorage


class TestSQLiteStorage:
    def setup_method(self):
        self.storage = SQLiteStorage(db_path=":memory:")

    def teardown_method(self):
        self.storage.close()

    def test_save_and_get_message(self):
        msg = {
            "id": "msg1",
            "type": "handoff",
            "sender": "a",
            "recipient": "b",
            "content": "hello",
            "context": {"key": "val"},
            "timestamp": time.time(),
            "reply_to": "",
        }
        self.storage.save_message("ch1", msg)
        messages = self.storage.get_messages("ch1")
        assert len(messages) == 1
        assert messages[0]["sender"] == "a"
        assert messages[0]["context"] == {"key": "val"}

    def test_get_messages_ordered(self):
        for i in range(3):
            self.storage.save_message("ch1", {
                "id": f"msg{i}",
                "type": "request",
                "sender": "a",
                "content": f"msg{i}",
                "timestamp": time.time() + i,
            })

        messages = self.storage.get_messages("ch1")
        assert len(messages) == 3
        assert messages[0]["content"] == "msg0"
        assert messages[2]["content"] == "msg2"

    def test_save_and_get_context(self):
        entry = {
            "key": "issue_1",
            "value": {"status": "open"},
            "version": 1,
            "updated_by": "support",
            "updated_at": time.time(),
        }
        self.storage.save_context_entry(entry)

        latest = self.storage.get_latest_context("issue_1")
        assert latest is not None
        assert latest["value"] == {"status": "open"}

    def test_context_history(self):
        for v in range(1, 4):
            self.storage.save_context_entry({
                "key": "k",
                "value": f"v{v}",
                "version": v,
                "updated_by": "test",
                "updated_at": time.time(),
            })

        history = self.storage.get_context_entries("k")
        assert len(history) == 3
        assert history[0]["version"] == 1
        assert history[2]["version"] == 3

    def test_workflow_state(self):
        self.storage.save_workflow_state("wf1", {"step": "triage", "status": "running"})
        state = self.storage.get_workflow_state("wf1")
        assert state == {"step": "triage", "status": "running"}

    def test_workflow_state_upsert(self):
        self.storage.save_workflow_state("wf1", {"step": "a"})
        self.storage.save_workflow_state("wf1", {"step": "b"})
        state = self.storage.get_workflow_state("wf1")
        assert state["step"] == "b"

    def test_get_nonexistent_workflow(self):
        assert self.storage.get_workflow_state("nope") is None

    def test_get_nonexistent_context(self):
        assert self.storage.get_latest_context("nope") is None

    def test_separate_channels(self):
        self.storage.save_message("ch1", {
            "id": "m1", "type": "handoff", "sender": "a",
            "content": "for ch1", "timestamp": time.time(),
        })
        self.storage.save_message("ch2", {
            "id": "m2", "type": "handoff", "sender": "b",
            "content": "for ch2", "timestamp": time.time(),
        })
        assert len(self.storage.get_messages("ch1")) == 1
        assert len(self.storage.get_messages("ch2")) == 1
