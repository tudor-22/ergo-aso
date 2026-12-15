import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.asc_api import AscError
from ergo_aso.asc_push import (
    apply_remote_metadata_plan,
    plan_remote_metadata_push,
    verify_remote_metadata_push,
)
from ergo_aso.cli import main


def snapshot():
    return {
        "app_id": "123",
        "app_info": {"id": "info-1", "state": "PRE_RELEASE"},
        "version": {"id": "ver-1", "version_string": "1.0", "platform": "IOS"},
        "locales": {
            "en-US": {
                "name": "Old Name",
                "subtitle": "Same Subtitle",
                "description": "Old description",
                "keywords": "old,keywords",
            },
            "de-DE": {"name": "Alter Name"},
        },
        "localization_ids": {
            "app_info": {"en-US": "ai-en", "de-DE": "ai-de"},
            "app_store_version": {"en-US": "vl-en", "de-DE": "vl-de"},
        },
    }


class FakePushClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.fail:
            raise AscError("patch failed")
        return {"data": {"id": (body or {}).get("data", {}).get("id")}}


class AscPushTests(unittest.TestCase):
    def write_local(self, root, locale, field, value):
        path = root / "fastlane" / "metadata" / locale / f"{field}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n", encoding="utf-8")

    def test_plan_diffs_only_present_local_nonempty_fields_and_existing_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_local(root, "en-US", "name", "New Name")
            self.write_local(root, "en-US", "subtitle", "Same Subtitle")
            self.write_local(root, "en-US", "description", "New description")
            self.write_local(root, "en-US", "keywords", "new,keywords")
            self.write_local(root, "es-ES", "name", "Nuevo")
            plan = plan_remote_metadata_push(snapshot(), root=root)
            changes = {(item["locale"], item["field"]) for item in plan["actions"]}
            self.assertEqual(
                changes,
                {
                    ("en-US", "name"),
                    ("en-US", "description"),
                    ("en-US", "keywords"),
                },
            )
            self.assertEqual(
                plan["skipped"],
                [
                    {
                        "locale": "es-ES",
                        "field": "name",
                        "reason": "locale is not present in the selected remote snapshot",
                    }
                ],
            )
            self.assertEqual(plan["summary"], {"changes": 3, "skipped": 1})

    def test_over_limit_local_field_is_rejected_before_any_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_local(root, "en-US", "name", "x" * 31)
            with self.assertRaises(AscError):
                plan_remote_metadata_push(snapshot(), root=root)

    def test_apply_builds_correct_patch_bodies_and_verification_detects_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_local(root, "en-US", "name", "New Name")
            self.write_local(root, "en-US", "description", "New description")
            plan = plan_remote_metadata_push(snapshot(), root=root)
            client = FakePushClient()
            execution = apply_remote_metadata_plan(client, plan)
            self.assertTrue(execution["ok"])
            self.assertEqual(len(client.calls), 2)
            info_call, version_call = client.calls
            self.assertEqual(info_call[1], "/v1/appInfoLocalizations/ai-en")
            self.assertEqual(info_call[2]["data"]["attributes"], {"name": "New Name"})
            self.assertEqual(version_call[1], "/v1/appStoreVersionLocalizations/vl-en")
            self.assertEqual(version_call[2]["data"]["attributes"], {"description": "New description"})
            fresh = snapshot()
            fresh["locales"]["en-US"]["name"] = "New Name"
            fresh["locales"]["en-US"]["description"] = "New description"
            with patch("ergo_aso.asc_push.fetch_remote_metadata", return_value=fresh):
                verified = verify_remote_metadata_push(client, plan)
            self.assertTrue(verified["verified"])
            fresh["locales"]["en-US"]["description"] = "Server rejected silently"
            with patch("ergo_aso.asc_push.fetch_remote_metadata", return_value=fresh):
                mismatch = verify_remote_metadata_push(client, plan)
            self.assertFalse(mismatch["verified"])
            self.assertEqual(mismatch["mismatches"][0]["field"], "description")

    def test_failed_patch_stops_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_local(root, "en-US", "name", "New Name")
            self.write_local(root, "en-US", "description", "New description")
            plan = plan_remote_metadata_push(snapshot(), root=root)
            execution = apply_remote_metadata_plan(FakePushClient(fail=True), plan)
            self.assertFalse(execution["ok"])
            self.assertEqual(execution["error"], "patch failed")
            self.assertEqual(execution["responses"], [])


class AscPushCLITests(unittest.TestCase):
    def test_cli_dry_run_sends_no_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "fastlane" / "metadata" / "en-US" / "name.txt"
            path.parent.mkdir(parents=True)
            path.write_text("New Name\n", encoding="utf-8")
            fake = FakePushClient()
            output = io.StringIO()
            with patch("ergo_aso.cli._asc_client", return_value=fake), patch(
                "ergo_aso.cli.fetch_remote_metadata", return_value=snapshot()
            ):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "asc", "push-metadata",
                            "--app-id", "123", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            self.assertEqual(fake.calls, [])
            result = json.loads(output.getvalue())
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["plan"]["summary"]["changes"], 1)


if __name__ == "__main__":
    unittest.main()

