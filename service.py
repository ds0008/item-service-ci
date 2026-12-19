"""Item service. The transport supplies the authenticated identity, never a client role."""

import logging
import time
from datetime import datetime, timezone
from typing import Any

audit = logging.getLogger("items.audit")
PERMISSIONS = {
    "viewer": {"read"},
    "editor": {"read", "create"},
    "admin": {"read", "create", "delete"},
}


class ItemService:
    def __init__(self, roles=None, *, version="dev", clock=time.monotonic) -> None:
        self._items: dict[str, dict[str, Any]] = {}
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

    def _authorize(self, actor, action, target):
        role = self._roles.get(actor)
        if action not in PERMISSIONS.get(role, ()):
            self._record(actor, action, target, "denied")
            raise PermissionError("Forbidden")

    @staticmethod
    def _record(actor, action, target, outcome):
        audit.info(
            "item operation",
            extra={
                "actor": actor,
                "action": action,
                "target": target,
                "outcome": outcome,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )

    def create_item(self, item_id: str, name: str, *, actor: str) -> dict[str, Any]:
        clean_id = item_id.strip()
        self._authorize(actor, "create", clean_id)
        clean_name = name.strip()
        if not clean_id or not clean_name:
            raise ValueError("item_id and name must be non-empty")
        if clean_id in self._items:
            raise KeyError(f"item already exists: {clean_id}")
        record = {"id": clean_id, "name": clean_name}
        self._items[clean_id] = record
        self._record(actor, "create", clean_id, "created")
        return dict(record)

    def get_item(self, item_id: str, *, actor: str) -> dict[str, Any]:
        self._authorize(actor, "read", item_id)
        if item_id not in self._items:
            raise KeyError(f"item not found: {item_id}")
        return dict(self._items[item_id])

    def delete_item(self, item_id, *, actor):
        self._authorize(actor, "delete", item_id)
        del self._items[item_id]
        self._record(actor, "delete", item_id, "deleted")

    def handle(self, actor, method, item_id, name=""):
        """Return (HTTP status, JSON body) for an authenticated request."""
        try:
            if method == "POST":
                return 201, self.create_item(item_id, name, actor=actor)
            if method == "GET":
                return 200, self.get_item(item_id, actor=actor)
            if method == "DELETE":
                self.delete_item(item_id, actor=actor)
                return 204, None
            return 405, {"error": "method_not_allowed"}
        except PermissionError:
            return 403, {"error": "forbidden"}
        except KeyError:
            return (
                (409, {"error": "duplicate"}) if method == "POST" else (404, {"error": "not_found"})
            )
        except ValueError:
            return 400, {"error": "invalid_item"}
