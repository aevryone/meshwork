"""Context broker — versioned shared state across agents."""

from __future__ import annotations

import threading
import time
from typing import Any

from meshwork import metrics
from meshwork.models import ContextEntry
from meshwork.storage import StorageBase


class SchemaValidationError(ValueError):
    pass


class ContextBroker:
    """Versioned shared state broker across agents.

    Provides key-value context storage with automatic versioning, merge
    semantics for dict values, and optional schema validation. All state
    is persisted to the configured storage backend and can be recovered
    on restart via ``load_all()``.

    Lock ordering: ContextBroker._lock → StorageBase._lock.
    ConversationMemory._lock may be held by the caller — never acquire
    ConversationMemory._lock while holding this lock.
    """

    def __init__(self, storage: StorageBase):
        self._storage = storage
        self._current: dict[str, ContextEntry] = {}
        self._schemas: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def define_schema(self, name: str, schema: dict[str, Any]) -> None:
        self._schemas[name] = schema

    def update(self, key: str, data: dict[str, Any] | Any, updated_by: str = "") -> ContextEntry:
        with self._lock:
            existing = self._current.get(key)
            version = (existing.version + 1) if existing else 1

            if isinstance(data, dict) and existing and isinstance(existing.value, dict):
                merged = dict(existing.value)
                merged.update(data)
                value = merged
            else:
                value = data

            # Enforce schema validation if a matching schema exists
            self._validate(key, value)

            entry = ContextEntry(
                key=key,
                value=value,
                version=version,
                updated_by=updated_by,
                updated_at=time.time(),
            )
            self._current[key] = entry
            self._storage.save_context_entry(entry.to_dict())
        metrics.increment(metrics.CONTEXT_UPDATES)
        return entry

    def _validate(self, key: str, value: Any) -> None:
        """Validate value against any matching schema. Checks exact key match
        and prefix match (e.g., key 'issue_123' matches schema 'issue')."""
        schema = self._schemas.get(key)
        if schema is None:
            # Try prefix match: 'customer_issue_123' matches schema 'customer_issue'
            for schema_name, s in self._schemas.items():
                if key.startswith(schema_name) and key[len(schema_name):].startswith("_"):
                    schema = s
                    break
        if schema is None or not isinstance(value, dict):
            return

        for field_name, field_spec in schema.items():
            if not isinstance(field_spec, dict):
                continue

            # Check required fields
            if field_spec.get("required") and field_name not in value:
                raise SchemaValidationError(
                    f"Context '{key}': required field '{field_name}' is missing"
                )

            if field_name not in value:
                continue

            field_value = value[field_name]

            # Check type
            expected_type = field_spec.get("type")
            if expected_type:
                type_map = {
                    "string": str, "integer": int, "number": (int, float),
                    "boolean": bool, "array": list, "object": dict,
                }
                py_type = type_map.get(expected_type)
                if py_type and not isinstance(field_value, py_type):
                    raise SchemaValidationError(
                        f"Context '{key}': field '{field_name}' expected type '{expected_type}', "
                        f"got '{type(field_value).__name__}'"
                    )

            # Check enum
            allowed = field_spec.get("enum")
            if allowed and field_value not in allowed:
                raise SchemaValidationError(
                    f"Context '{key}': field '{field_name}' value '{field_value}' "
                    f"not in allowed values {allowed}"
                )

    def get(self, key: str) -> Any:
        with self._lock:
            entry = self._current.get(key)
        if entry is not None:
            return entry.value
        stored = self._storage.get_latest_context(key)
        if stored is not None:
            entry = ContextEntry.from_dict(stored)
            with self._lock:
                self._current[key] = entry
            return entry.value
        return None

    def get_entry(self, key: str) -> ContextEntry | None:
        with self._lock:
            entry = self._current.get(key)
        if entry is not None:
            return entry
        stored = self._storage.get_latest_context(key)
        if stored is None:
            return None
        entry = ContextEntry.from_dict(stored)
        with self._lock:
            self._current[key] = entry
        return entry

    def history(self, key: str, limit: int = 50) -> list[ContextEntry]:
        rows = self._storage.get_context_entries(key, limit)
        return [ContextEntry.from_dict(r) for r in rows]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {k: v.value for k, v in self._current.items()}

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._current.keys())

    def delete(self, key: str) -> None:
        with self._lock:
            self._current.pop(key, None)

    def load_all(self) -> None:
        """Bulk-load all latest context entries from storage into memory."""
        entries = self._storage.get_all_latest_context()
        with self._lock:
            for raw in entries:
                entry = ContextEntry.from_dict(raw)
                self._current[entry.key] = entry
