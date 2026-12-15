import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.asc_api import AscConfig
from ergo_aso.asc_metadata import fetch_remote_metadata, write_remote_metadata
from ergo_aso.cli import main


class FakeClient:
    def __init__(self):
        self.calls = []

    def get_all(self, path, max_pages=1000):
        self.calls.append(("GET_ALL", path))
        if path.endswith("/appInfos?limit=20"):
            return {
                "data": [
                    {"id": "info-live", "attributes": {"state": "READY_FOR_DISTRIBUTION"}},
                    {"id": "info-next", "attributes": {"state": "PRE_RELEASE"}},
                ]
            }
        if path == "/v1/appInfos/info-next/appInfoLocalizations?limit=200":
            return {
                "data": [
                    {
                        "id": "ai-en",
                        "attributes": {
                            "locale": "en-US",
                            "name": "Glow Up",
                            "subtitle": "Calorie Tracker",
                            "privacyPolicyUrl": "https://example.com/privacy",
                        },
                    },
                    {
                        "id": "ai-de",
                        "attributes": {
                            "locale": "de-DE",
                            "name": "Glow Up",
                            "subtitle": "Kalorienzähler",
                        },
                    },
                ]
            }
        if path.endswith("/appStoreVersions?limit=200"):
            return {
                "data": [
                    {
                        "id": "ver-old",
                        "attributes": {
                            "platform": "IOS",
                            "versionString": "1.9",
                            "createdDate": "2026-01-01T00:00:00Z",
                        },
                    },
                    {
                        "id": "ver-new",
                        "attributes": {
                            "platform": "IOS",
                            "versionString": "2.0",
                            "createdDate": "2026-12-01T00:00:00Z",
                            "appStoreState": "PREPARE_FOR_SUBMISSION",
                        },
                    },
                ]
            }
        if path == "/v1/appStoreVersions/ver-new/appStoreVersionLocalizations?limit=200":
            return {
                "data": [
                    {
                        "id": "vl-en",
                        "attributes": {
                            "locale": "en-US",
                            "description": "Track every calorie.",
                            "keywords": "calorie tracker,macro counter",
                            "promotionalText": "See your day.",
                            "supportUrl": "https://example.com/support",
                            "whatsNew": "Faster logging.",
                        },
                    },
                    {
                        "id": "vl-de",
                        "attributes": {
                            "locale": "de-DE",
                            "description": "Jede Kalorie erfassen.",
                            "keywords": "kalorienzähler,makro zähler",
                            "supportUrl": "https://example.com/support",
                        },
                    },
                ]
            }
        if path == "/v1/appStoreVersions/ver-explicit/appStoreVersionLocalizations?limit=200":
            return {"data": []}
        raise AssertionError(path)

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/v1/appStoreVersions/ver-explicit":
            return {
                "data": {
                    "id": "ver-explicit",
                    "attributes": {"platform": "IOS", "versionString": "3.0"},
                }
            }
        raise AssertionError(path)


class AscMetadataTests(unittest.TestCase):
    def test_fetch_merges_pre_release_app_info_and_latest_ios_version(self):
        client = FakeClient()
        snapshot = fetch_remote_metadata(client, app_id="123")
        self.assertEqual(snapshot["app_info"]["id"], "info-next")
        self.assertEqual(snapshot["version"]["id"], "ver-new")
        self.assertEqual(snapshot["version"]["version_string"], "2.0")
        self.assertEqual(snapshot["locales"]["en-US"]["name"], "Glow Up")
        self.assertEqual(snapshot["locales"]["en-US"]["description"], "Track every calorie.")
        self.assertEqual(snapshot["locales"]["en-US"]["privacy_url"], "https://example.com/privacy")
        self.assertEqual(snapshot["locales"]["en-US"]["release_notes"], "Faster logging.")
        self.assertEqual(snapshot["locales"]["de-DE"]["keywords"], "kalorienzähler,makro zähler")
        self.assertNotIn("privacy_url", snapshot["locales"]["de-DE"])

    def test_explicit_version_filters_and_missing_version_error(self):
        client = FakeClient()
        snapshot = fetch_remote_metadata(client, app_id="123", version_id="ver-explicit")
        self.assertEqual(snapshot["version"]["id"], "ver-explicit")
        with self.assertRaises(Exception):
            fetch_remote_metadata(client, app_id="123", version_string="9.9")

    def test_write_is_preview_by_default_and_creates_backup_with_force(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = fetch_remote_metadata(FakeClient(), app_id="123")
            preview = write_remote_metadata(snapshot, root=root)
            self.assertTrue(preview["dry_run"])
            self.assertFalse((root / "fastlane").exists())
            existing = root / "fastlane" / "metadata" / "en-US" / "name.txt"
            existing.parent.mkdir(parents=True)
            existing.write_text("Old Name\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_remote_metadata(snapshot, root=root, write=True)
            result = write_remote_metadata(snapshot, root=root, write=True, force=True)
            self.assertFalse(result["dry_run"])
            self.assertEqual(existing.read_text(encoding="utf-8").strip(), "Glow Up")
            self.assertTrue(Path(result["backup"], "fastlane/metadata/en-US/name.txt").exists())
            self.assertTrue((root / ".ergo-aso" / "remote" / "123-latest.json").exists())
            self.assertEqual(
                (root / "fastlane" / "metadata" / "de-DE" / "description.txt").read_text().strip(),
                "Jede Kalorie erfassen.",
            )


class AscMetadataCLITests(unittest.TestCase):
    def test_cli_pull_preview_and_write_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = FakeClient()
            output = io.StringIO()
            with patch("ergo_aso.cli._asc_client", return_value=fake):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "asc", "pull-metadata",
                            "--app-id", "123", "--write", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["snapshot"]["app_info"]["id"], "info-next")
            self.assertTrue((root / "fastlane" / "metadata" / "en-US" / "description.txt").exists())


if __name__ == "__main__":
    unittest.main()

