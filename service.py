"""Item service. The transport supplies the authenticated identity, never a client role."""

import json
import logging
import time
from datetime import datetime, timezone
from threading import RLock
from typing import Any

audit = logging.getLogger("items.audit")
PERMISSIONS = {
    "viewer": {"read"},
    "editor": {"read", "create", "update"},
    "admin": {"read", "create", "update", "delete", "restore", "read_deleted"},
}


class VersionConflict(Exception):
    """The item changed after the caller read it."""


class ItemService:
    def __init__(self, roles=None, *, version="dev", clock=time.monotonic) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = RLock()
        self._events = []
        self._roles = dict(roles or {})
        self._clock = clock
        self._started = clock()
        self._version = version

    def health(self):
        return {
            "status": "ok",
            "version": self._version,
            "uptime_seconds": self._clock() - self._started,
        }

    def readiness(self):
        data = self.health()
        try:
            if self._items is None:
                raise ConnectionError("Store unavailable")
            len(self._items)
        except OSError:
            data["status"] = "not_ready"
        else:
            data["status"] = "ready"
        return data

    def _authorize(self, actor, action, target, request_id, metadata):
        if action not in PERMISSIONS.get(self._roles.get(actor), ()):
            self._record(actor, action, target, "denied", request_id, metadata)
            raise PermissionError("Forbidden")

    def _record(self, actor, action, target, outcome, request_id, metadata):
        event = dict(
            actor=actor,
            action=action,
            target=target,
            outcome=outcome,
            timestamp=datetime.now(timezone.utc).isoformat(),
            request_id=request_id,
            metadata=_redact(metadata or {}),
        )
        self._events.append(event)
        audit.info("item operation", extra=event)

    def export_audit_logs(self, format="json"):
        if format != "json":
            raise ValueError("Only JSON export is supported")
        return json.dumps(self._events, sort_keys=True)

    def create_item(self, item_id, name, *, actor, request_id=None, metadata=None):
        item_id = _clean(item_id)
        self._authorize(actor, "create", item_id, request_id, metadata)
        name = _clean(name)
        with self._lock:
            if item_id in self._items:
                raise KeyError("Duplicate item")
            self._items[item_id] = {"id": item_id, "name": name, "version": 1}
            self._record(actor, "create", item_id, "created", request_id, metadata)
            return dict(self._items[item_id])

    def get_item(self, item_id, *, actor, request_id=None, metadata=None):
        item_id = _clean(item_id)
        self._authorize(actor, "read", item_id, request_id, metadata)
        with self._lock:
            return dict(self._active_item(item_id))

    def _active_item(self, item_id):
        item = self._items[item_id]
        if "deleted_at" in item:
            raise KeyError(item_id)
        return item

    def list_items(
        self, *, actor, limit=None, cursor=None, prefix="", include_deleted=False,
        request_id=None, metadata=None
    ):
        self._authorize(actor, "read", "*", request_id, metadata)
        if not isinstance(include_deleted, bool):
            raise ValueError("Expected a boolean include_deleted")
        if include_deleted:
            self._authorize(actor, "read_deleted", "*", request_id, metadata)
        if limit is not None and (type(limit) is not int or limit <= 0):
            raise ValueError("Expected a positive integer limit")
        if cursor is not None:
            cursor = _clean(cursor)
        if not isinstance(prefix, str):
            raise ValueError("Expected a text prefix")
        folded = prefix.casefold()
        page = []
        with self._lock:
            for key in sorted(self._items):
                if cursor is not None and key <= cursor:
                    continue
                item = self._items[key]
                if not include_deleted and "deleted_at" in item:
                    continue
                if not item["name"].casefold().startswith(folded):
                    continue
                page.append(dict(item))
                if len(page) == limit:
                    break
        return page

    def update_item(
        self, item_id, name, *, actor, expected_version=None, request_id=None, metadata=None
    ):
        item_id = _clean(item_id)
        self._authorize(actor, "update", item_id, request_id, metadata)
        name = _clean(name)
        if expected_version is not None and type(expected_version) is not int:
            raise ValueError("Expected an integer version")
        with self._lock:
            current = self._active_item(item_id)
            if expected_version is not None and current["version"] != expected_version:
                self._record(actor, "update", item_id, "conflict", request_id, metadata)
                raise VersionConflict("Item version has changed")
            self._items[item_id] = dict(current, name=name, version=current["version"] + 1)
            self._record(actor, "update", item_id, "updated", request_id, metadata)
            return dict(self._items[item_id])

    def delete_item(self, item_id, *, actor, soft_delete=False, request_id=None, metadata=None):
        item_id = _clean(item_id)
        self._authorize(actor, "delete", item_id, request_id, metadata)
        if not isinstance(soft_delete, bool):
            raise ValueError("Expected a boolean soft_delete")
        with self._lock:
            if soft_delete:
                item = self._active_item(item_id)
                item["deleted_at"] = datetime.now(timezone.utc).isoformat()
                item["version"] += 1
                self._record(actor, "delete", item_id, "soft_deleted", request_id, metadata)
            else:
                del self._items[item_id]
                self._record(actor, "delete", item_id, "deleted", request_id, metadata)

    def restore_item(self, item_id, *, actor, request_id=None, metadata=None):
        item_id = _clean(item_id)
        self._authorize(actor, "restore", item_id, request_id, metadata)
        with self._lock:
            item = self._items[item_id]
            if "deleted_at" not in item:
                raise ValueError("Item is already active")
            del item["deleted_at"]
            item["version"] += 1
            self._record(actor, "restore", item_id, "restored", request_id, metadata)
            return dict(item)

    def handle(
        self, actor, method, item_id=None, name="", *,
        expected_version=None, request_id=None, metadata=None, soft_delete=False,
        limit=None, cursor=None, prefix="", include_deleted=False
    ):
        context = dict(actor=actor, request_id=request_id, metadata=metadata)
        try:
            if method == "POST":
                return 201, self.create_item(item_id, name, **context)
            if method == "GET":
                if item_id is None:
                    return 200, self.list_items(
                        limit=limit, cursor=cursor, prefix=prefix, include_deleted=include_deleted, **context
                    )
                return 200, self.get_item(item_id, **context)
            if method in ("PUT", "PATCH"):
                return 200, self.update_item(item_id, name, expected_version=expected_version, **context)
            if method == "DELETE":
                self.delete_item(item_id, soft_delete=soft_delete, **context)
                return 204, None
            return 405, {"error": "method_not_allowed"}
        except VersionConflict:
            return 409, {"error": "version_conflict"}
        except PermissionError:
            return 403, {"error": "forbidden"}
        except KeyError:
            return (
                (409, {"error": "duplicate"}) if method == "POST" else (404, {"error": "not_found"})
            )
        except ValueError:
            return 400, {"error": "invalid_item"}


def _clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty text")
    return value.strip()


def _redact(data):
    if isinstance(data, dict):
        private = ("password", "secret", "token", "apikey", "authorization", "cookie")
        result = {}
        for key, value in data.items():
            normalized = str(key).casefold().replace("_", "").replace("-", "")
            result[str(key)] = (
                "[REDACTED]" if any(k in normalized for k in private) else _redact(value)
            )
        return result
    if isinstance(data, (list, tuple)):
        return [_redact(item) for item in data]
    return data
