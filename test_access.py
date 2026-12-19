import json
import unittest
from datetime import datetime

from service import ItemService


class AccessTests(unittest.TestCase):
    def test_permissions_and_audit(self):
        svc = ItemService({"a": "admin", "v": "viewer", "e": "editor"})
        with self.assertLogs("items.audit", level="INFO") as logs:
            self.assertEqual(svc.handle("v", "POST", "1", "x")[0], 403)
            self.assertEqual(svc.handle("e", "POST", "1", "x")[0], 201)
            self.assertEqual(svc.handle("e", "DELETE", "1")[0], 403)
            self.assertEqual(svc.handle("v", "GET", "1")[1]["name"], "x")
            self.assertEqual(svc.handle("a", "DELETE", "1")[0], 204)
        self.assertEqual(
            [r.outcome for r in logs.records], ["denied", "created", "denied", "deleted"]
        )
        record = logs.records[-1]
        self.assertEqual((record.actor, record.action, record.target), ("a", "delete", "1"))
        self.assertIsNotNone(datetime.fromisoformat(record.timestamp).tzinfo)
        self.assertEqual(svc.handle("unknown", "GET", "1")[0], 403)
        self.assertEqual(svc.handle("v", "GET", "1")[0], 404)

    def test_probes(self):
        now = 5
        svc = ItemService(clock=lambda: now, version="1.2")
        now += 7
        self.assertEqual(
            svc.readiness(), {"status": "ready", "version": "1.2", "uptime_seconds": 7}
        )
        svc._items = None
        self.assertEqual(svc.health()["status"], "ok")
        self.assertEqual(json.loads(json.dumps(svc.readiness()))["status"], "not_ready")
