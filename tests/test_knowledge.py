import socket
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from kb import knowledge


class FetchTests(unittest.TestCase):
    def test_public_only(self):
        for url in (
            "http://100.64.1.1",
            "http://[::ffff:127.0.0.1]/",
            "http://user:password@8.8.8.8/",
            "https://8.8.8.8:99999",
            "http://8.8.8.8/\nline",
            "http://224.0.0.1/",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                knowledge.validate_public_url(url)

    def test_mixed_dns_is_rejected(self):
        resolved = [(2, 1, 6, "", (ip, 443)) for ip in ("8.8.8.8", "127.0.0.1")]
        with (
            patch.object(socket, "getaddrinfo", return_value=resolved),
            self.assertRaises(ValueError),
        ):
            knowledge.validate_public_url("https://docs.example/")

    def test_connects_to_validated_ip_with_original_tls_name_and_rechecks_redirects(
        self,
    ):
        resolved = [(2, 1, 6, "", ("8.8.8.8", 443))]
        with (
            patch.object(socket, "getaddrinfo", return_value=resolved) as dns,
            patch("urllib3.HTTPSConnectionPool") as pool,
            patch(
                "requests.Session.get", side_effect=AssertionError("Unpinned transport")
            ),
        ):
            connection = pool.return_value
            response = connection.urlopen.return_value
            response.status = 200
            response.headers = {"content-type": "text/plain"}
            response.read.return_value = "Hướng dẫn".encode()
            url = "https://docs.example/guide?q=1"
            self.assertEqual(
                knowledge.fetch_url_markdown(url), (url, "guide", "Hướng dẫn")
            )
            dns.assert_called_once()
            self.assertEqual(pool.call_args.args[0], "8.8.8.8")
            self.assertEqual(pool.call_args.kwargs["server_hostname"], "docs.example")
            options = connection.urlopen.call_args.kwargs
            self.assertEqual(options["headers"]["Host"], "docs.example")
            self.assertFalse(options["redirect"])
            response.status = 302
            response.headers = {"location": "http://127.0.0.1/"}
            with self.assertRaises(ValueError):
                knowledge.fetch_url_markdown(url)
            self.assertEqual(connection.urlopen.call_count, 2)
            self.assertEqual(response.close.call_count, 2)


class StoreTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(root)
        self.client = Mock()
        self.store = "fileSearchStores/demo"
        self.upload = self.client.file_search_stores.upload_to_file_search_store
        self.delete = self.client.file_search_stores.documents.delete
        self.sid = knowledge.add_custom_text("Notes", "First", data_root=self.root)[
            "id"
        ]
        self.old = self.store + "/documents/old"
        self.upload.return_value = self.operation(self.old)
        knowledge.sync_custom_source_to_store(
            self.sid, self.client, self.store, self.root
        )
        self.upload.reset_mock()

    @staticmethod
    def operation(name):
        return Obj(done=True, error=None, response=Obj(document_name=name))

    def test_edited_source_keeps_remote_references_until_replaced(self):
        updated = knowledge.add_custom_text("Notes", "Second", data_root=self.root)
        self.assertFalse(updated["synced_to_store"])
        self.assertIn(self.old, updated["store_doc_names"])
        self.upload.return_value = self.operation(self.store + "/documents/new")
        knowledge.sync_custom_source_to_store(
            self.sid, self.client, self.store, self.root
        )
        self.delete.assert_called_once_with(name=self.old, config={"force": True})

    def test_failed_cleanup_keeps_local_source_and_can_retry(self):
        self.delete.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            knowledge.delete_custom_source(self.sid, self.client, self.store, self.root)
        self.assertTrue(knowledge.read_custom_preview(self.sid, data_root=self.root))
        self.delete.side_effect = None
        self.assertTrue(
            knowledge.delete_custom_source(self.sid, self.client, self.store, self.root)
        )

    def test_no_or_wrong_store_cannot_drop_references(self):
        for client, store in [(None, ""), (self.client, "fileSearchStores/other")]:
            with self.subTest(store=store), self.assertRaises(ValueError):
                knowledge.delete_custom_source(self.sid, client, store, self.root)
        self.delete.assert_not_called()

    def test_partial_upload_reuses_finished_parts_on_retry(self):
        knowledge.add_custom_text("Notes", "x" * 4000, data_root=self.root)
        first = self.store + "/documents/p1"
        second = self.store + "/documents/p2"
        self.upload.side_effect = [
            self.operation(first),
            RuntimeError("offline"),
            self.operation(second),
        ]
        with self.assertRaises(RuntimeError):
            knowledge.sync_custom_source_to_store(
                self.sid, self.client, self.store, self.root
            )
        self.delete.assert_not_called()
        result = knowledge.sync_custom_source_to_store(
            self.sid, self.client, self.store, self.root
        )
        self.assertEqual(result["store_doc_names"], [first, second])
        self.delete.assert_called_once_with(name=self.old, config={"force": True})

    def test_broken_registry_never_silently_overwritten(self):
        registry = self.root / "custom_sources.json"
        registry.write_text("broken")
        with self.assertRaises(ValueError):
            knowledge.add_custom_text("Notes", "Replacement", data_root=self.root)
        self.assertEqual(registry.read_text(), "broken")
        self.assertIn("First", (self.root / "custom" / f"{self.sid}.md").read_text())
