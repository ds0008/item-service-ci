import json
import unittest
from datetime import datetime

from service import ItemService, VersionConflict


class ListingTests(unittest.TestCase):
    def setUp(self):
        self.svc = ItemService({"a": "admin", "v": "viewer", "e": "editor"})
        for key, name in (("d", "Strasse"), ("a", "Street"), ("c", "Straße"), ("b", "STRASSE 2")):
            self.svc.create_item(key, name, actor="e")

    def test_visibility_and_prefix_before_limit(self):
        svc = self.svc
        self.assertEqual([i["id"] for i in svc.list_items(actor="v")], list("abcd"))
        self.assertEqual(svc.handle("a", "DELETE", "b", soft_delete=True)[0], 204)
        options = dict(prefix="STRASSE", limit=1)
        status, page = svc.handle("v", "GET", **options)
        self.assertEqual(status, 200)
        self.assertEqual([i["id"] for i in page], ["c"])
        page[0]["name"] = "changed"
        self.assertEqual(svc.get_item("c", actor="v")["name"], "Straße")
        svc.delete_item("c", actor="a")
        following = svc.list_items(actor="v", cursor="c", **options)
        self.assertEqual([i["id"] for i in following], ["d"])
        self.assertEqual(svc.list_items(actor="v", cursor="d"), [])
        self.assertEqual(svc.list_items(actor="v", prefix="absent"), [])

    def test_restore_permissions_audit_and_versions(self):
        svc = self.svc
        self.assertEqual(svc.handle("e", "DELETE", "b", soft_delete=True)[0], 403)
        svc.delete_item("b", actor="a", soft_delete=True, request_id="del")
        self.assertEqual(svc.handle("a", "GET", "b")[0], 404)
        self.assertEqual(svc.handle("e", "PATCH", "b", "new")[0], 404)
        self.assertEqual(svc.handle("e", "POST", "b", "new")[0], 409)
        for actor in ("v", "e"):
            self.assertEqual(svc.handle(actor, "GET", include_deleted=True)[0], 403)
            with self.assertRaises(PermissionError):
                svc.restore_item("b", actor=actor)
        deleted = svc.list_items(actor="a", include_deleted=True, cursor="a", limit=1)[0]
        self.assertEqual(deleted["version"], 2)
        self.assertIsNotNone(datetime.fromisoformat(deleted["deleted_at"]).tzinfo)
        restored = svc.restore_item("b", actor="a", request_id="undo")
        self.assertEqual(restored, {"id": "b", "name": "STRASSE 2", "version": 3})
        self.assertEqual(svc.get_item("b", actor="v"), restored)
        with self.assertRaises(VersionConflict):
            svc.update_item("b", "stale", actor="e", expected_version=1)
        events = json.loads(svc.export_audit_logs())
        self.assertEqual(
            [(e["request_id"], e["outcome"]) for e in events if e["request_id"]],
            [("del", "soft_deleted"), ("undo", "restored")],
        )

    def test_invalid_options_and_permanent_removal(self):
        svc = self.svc
        for options in ({"limit": 0}, {"limit": True}, {"limit": -1}, {"cursor": " "},
                        {"prefix": None}, {"include_deleted": "false"}):
            with self.subTest(options=options):
                self.assertEqual(svc.handle("v", "GET", **options)[0], 400)
        self.assertEqual(svc.handle("unknown", "GET", limit=0)[0], 403)
        self.assertEqual(svc.handle("a", "DELETE", "b", soft_delete="false")[0], 400)
        with self.assertRaises(ValueError):
            svc.restore_item("b", actor="a")
        svc.delete_item("b", actor="a", soft_delete=True)
        svc.delete_item("b", actor="a")
        with self.assertRaises(KeyError):
            svc.restore_item("b", actor="a")
