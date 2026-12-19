import unittest

from service import ItemService


class TestItemServiceIntegration(unittest.TestCase):
    def test_happy_path_create_and_fetch(self):
        svc = ItemService({"tester": "editor"})
        self.assertEqual(svc.health()["status"], "ok")
        created = svc.create_item("item-1", "Widget", actor="tester")
        self.assertEqual(created, {"id": "item-1", "name": "Widget"})
        self.assertEqual(svc.get_item("item-1", actor="tester"), created)

    def test_duplicate_and_missing_item_errors(self):
        svc = ItemService({"tester": "editor"})
        svc.create_item("item-1", "Widget", actor="tester")
        with self.assertRaises(KeyError):
            svc.create_item("item-1", "Duplicate", actor="tester")
        with self.assertRaises(KeyError):
            svc.get_item("does-not-exist", actor="tester")
        with self.assertRaises(ValueError):
            svc.create_item("", "Empty ID", actor="tester")


if __name__ == "__main__":
    unittest.main()
