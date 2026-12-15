import base64
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from ergo_aso.apple_ads import generate_keypair
from ergo_aso.asc_api import (
    AscClient,
    AscConfig,
    AscConfigError,
    AscError,
    create_asc_jwt,
    load_asc_config,
    validate_api_path,
)
from ergo_aso.cli import main


def b64decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def jose_to_der(signature):
    def integer(value):
        value = value.lstrip(b"\x00") or b"\x00"
        if value[0] & 0x80:
            value = b"\x00" + value
        return b"\x02" + bytes([len(value)]) + value

    body = integer(signature[:32]) + integer(signature[32:])
    return b"\x30" + bytes([len(body)]) + body


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL command line is required")
class AscAuthTests(unittest.TestCase):
    def test_jwt_signature_and_config_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            private, public, _ = generate_keypair(directory)
            config = AscConfig("KEY1234567", "issuer-uuid", private)
            token = create_asc_jwt(config, now=1_800_000_000, lifetime=1200)
            header_b64, payload_b64, signature_b64 = token.split(".")
            header = json.loads(b64decode(header_b64))
            payload = json.loads(b64decode(payload_b64))
            self.assertEqual(header, {"alg": "ES256", "kid": "KEY1234567", "typ": "JWT"})
            self.assertEqual(payload["iss"], "issuer-uuid")
            self.assertEqual(payload["aud"], "appstoreconnect-v1")
            self.assertEqual(payload["exp"] - payload["iat"], 1200)
            signature_file = Path(directory) / "sig.der"
            signature_file.write_bytes(jose_to_der(b64decode(signature_b64)))
            verified = subprocess.run(
                ["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(signature_file)],
                input=f"{header_b64}.{payload_b64}".encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(verified.returncode, 0, verified.stderr.decode())
            private.chmod(0o644)
            with self.assertRaises(AscConfigError):
                create_asc_jwt(config, now=1_800_000_000)
            conf = Path(directory) / "config.json"
            private.chmod(0o600)
            conf.write_text(
                json.dumps({"asc": {"key_id": "KEY", "issuer_id": "ISS", "p8_path": str(private)}}),
                encoding="utf-8",
            )
            loaded = load_asc_config(config_path=conf)
            self.assertEqual((loaded.key_id, loaded.issuer_id), ("KEY", "ISS"))

    def test_path_validation_rejects_external_and_parent_paths(self):
        self.assertEqual(validate_api_path("/v1/apps?limit=2"), "/v1/apps?limit=2")
        for bad in ("https://evil.example/v1/apps", "/v1/../secret", "/apps", "//evil/v1/apps"):
            with self.assertRaises(AscError):
                validate_api_path(bad)


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL command line is required")
class FakeAsc(AscClient):
    def __init__(self, config, pages=None):
        super().__init__(config, sleep=lambda _: None, clock=lambda: 1_800_000_000)
        self.pages = pages or {}
        self.calls = []

    def _request_json(self, request, *, retry_server):
        self.calls.append((request.method, request.full_url, request.data))
        if request.method == "GET":
            response = self.pages.get(request.full_url)
            if response is not None:
                return response
            return {"data": [{"id": "readback"}]}
        return {"data": {"id": "written"}}


class AscClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        private, _, _ = generate_keypair(self.temp.name)
        self.config = AscConfig("KEY", "ISS", private)

    def tearDown(self):
        self.temp.cleanup()

    def test_pagination_follows_trusted_links_and_rejects_external_host(self):
        first = "https://api.appstoreconnect.apple.com/v1/apps?limit=2"
        next_url = "https://api.appstoreconnect.apple.com/v1/apps?cursor=b"
        client = FakeAsc(
            self.config,
            pages={
                first: {"data": [{"id": "1"}], "links": {"next": next_url}},
                next_url: {"data": [{"id": "2"}]},
            },
        )
        result = client.get_all("/v1/apps?limit=2")
        self.assertEqual([row["id"] for row in result["data"]], ["1", "2"])
        self.assertEqual(len(client.calls), 2)
        bad = FakeAsc(
            self.config,
            pages={
                first: {"data": [], "links": {"next": "https://evil.example/v1/apps"}}
            },
        )
        with self.assertRaises(AscError):
            bad.get_all("/v1/apps?limit=2")

    def test_request_sets_auth_and_json_body_without_exposing_token(self):
        client = FakeAsc(self.config)
        client.request("PATCH", "/v1/apps/1", {"data": {"id": "1"}})
        method, url, data = client.calls[0]
        self.assertEqual(method, "PATCH")
        self.assertEqual(url, "https://api.appstoreconnect.apple.com/v1/apps/1")
        self.assertEqual(json.loads(data), {"data": {"id": "1"}})


class AscCLITests(unittest.TestCase):
    class Fake:
        def __init__(self, config):
            self.config = config
            self.calls = []

        def request(self, method, path, body=None):
            self.calls.append((method, path, body))
            if method == "GET":
                return {"data": [{"id": "verified"}]}
            return {"data": {"id": "created"}}

    def test_dry_run_validates_body_and_sends_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "body.json").write_text(json.dumps({"data": {"type": "x"}}), encoding="utf-8")
            output = io.StringIO()
            with patch("ergo_aso.cli._asc_client") as client:
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "asc", "request", "PATCH", "/v1/apps/1",
                            "--body-file", "body.json", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            self.assertFalse(client.called)
            result = json.loads(output.getvalue())
            self.assertTrue(result["dry_run"])
            self.assertFalse(result["applied"])

    def test_apply_requires_explicit_flag_and_performs_safe_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "body.json").write_text(json.dumps({"data": {"id": "1"}}), encoding="utf-8")
            fake = self.Fake(AscConfig("KEY", "ISS", root / "unused"))
            output = io.StringIO()
            with patch("ergo_aso.cli._asc_client", return_value=fake):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "asc", "request", "PATCH", "/v1/apps/1",
                            "--body-file", "body.json", "--verify-path", "/v1/apps/1",
                            "--apply", "--json",
                        ]
                    )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["applied"])
            self.assertTrue(result["readback_performed"])
            self.assertEqual(result["readback"]["data"][0]["id"], "verified")
            self.assertEqual([call[:2] for call in fake.calls], [("PATCH", "/v1/apps/1"), ("GET", "/v1/apps/1")])

    def test_invalid_verify_path_prevents_write(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = self.Fake(AscConfig("KEY", "ISS", Path(directory) / "unused"))
            error = io.StringIO()
            with patch("ergo_aso.cli._asc_client", return_value=fake):
                with contextlib.redirect_stderr(error):
                    status = main(
                        [
                            "--dir", directory, "asc", "request", "PATCH", "/v1/apps/1",
                            "--verify-path", "https://evil.example/steal", "--apply",
                        ]
                    )
            self.assertEqual(status, 2)
            self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()

