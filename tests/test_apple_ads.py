import base64
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from unittest.mock import patch

from ergo_aso.apple_ads import (
    AppleAdsClient,
    AppleAdsConfig,
    AppleAdsConfigError,
    create_client_secret,
    default_insight_range,
    der_signature_to_jose,
    generate_keypair,
    load_apple_ads_config,
    save_apple_ads_config,
)
from ergo_aso.cli import main
from ergo_aso.store import Store
from ergo_aso.workspace import load_workspace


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
class AppleAdsAuthTests(unittest.TestCase):
    def test_keygen_jwt_signature_and_config_security(self):
        with tempfile.TemporaryDirectory() as directory:
            private, public, pem = generate_keypair(directory)
            self.assertIn("BEGIN PUBLIC KEY", pem)
            self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o600)
            config = AppleAdsConfig(
                client_id="SEARCHADS.client",
                team_id="SEARCHADS.team",
                key_id="key-id",
                private_key_path=private,
                ad_account_id="123456",
            )
            token = create_client_secret(config, issued_at=1_800_000_000, lifetime=3600)
            header_b64, payload_b64, signature_b64 = token.split(".")
            header = json.loads(b64decode(header_b64))
            payload = json.loads(b64decode(payload_b64))
            self.assertEqual(header, {"alg": "ES256", "kid": "key-id"})
            self.assertEqual(payload["iss"], "SEARCHADS.team")
            self.assertEqual(payload["sub"], "SEARCHADS.client")
            self.assertEqual(payload["exp"] - payload["iat"], 3600)
            raw_signature = b64decode(signature_b64)
            self.assertEqual(len(raw_signature), 64)
            signature_file = Path(directory) / "signature.der"
            signature_file.write_bytes(jose_to_der(raw_signature))
            verified = subprocess.run(
                [
                    "openssl", "dgst", "-sha256", "-verify", str(public),
                    "-signature", str(signature_file),
                ],
                input=f"{header_b64}.{payload_b64}".encode("ascii"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(verified.returncode, 0, verified.stderr.decode())
            private.chmod(0o644)
            with self.assertRaises(AppleAdsConfigError):
                create_client_secret(config, issued_at=1_800_000_000)
            private.chmod(0o600)

            config_path = Path(directory) / "config.json"
            config_path.write_text('{"asc":{"key_id":"keep-me"}}\n', encoding="utf-8")
            save_apple_ads_config(
                {
                    "client_id": "SEARCHADS.client",
                    "team_id": "SEARCHADS.team",
                    "key_id": "key-id",
                    "private_key_path": str(private),
                    "ad_account_id": "123456",
                },
                path=config_path,
            )
            self.assertEqual(stat.S_IMODE(config_path.stat().st_mode), 0o600)
            raw = json.loads(config_path.read_text())
            self.assertEqual(raw["asc"]["key_id"], "keep-me")
            loaded = load_apple_ads_config(path=config_path)
            self.assertEqual(loaded.ad_account_id, "123456")


class FakeTransportClient(AppleAdsClient):
    def __init__(self, config):
        super().__init__(config, sleep=lambda _: None, clock=lambda: 1_000_000)
        self.requests = []

    def _send_json(self, request: urllib.request.Request, *, retry_auth: bool = True):
        self.requests.append(request)
        if request.full_url == "https://appleid.apple.com/auth/oauth2/token":
            body = urllib.parse.parse_qs(request.data.decode())
            if body["grant_type"] != ["client_credentials"] or body["scope"] != ["searchadsorg"]:
                raise AssertionError(body)
            return {"access_token": "token-123", "expires_in": 3600, "token_type": "Bearer"}
        if request.headers.get("Authorization") != "Bearer token-123":
            raise AssertionError(request.headers)
        if request.full_url.endswith("/acls"):
            return {
                "result": {
                    "acls": [
                        {"adAccount": {"id": 123456, "name": "Demo", "orgId": 99}, "roles": ["Admin"]}
                    ]
                }
            }
        if request.full_url.endswith("/suggestions/keywords/query"):
            payload = json.loads(request.data)
            offset = payload["pagination"]["offset"]
            if offset == 0:
                return {
                    "result": [
                        {"text": "habit tracker", "popularity": 82},
                        {"text": "daily habit tracker", "popularity": 70},
                    ]
                }
            return {"result": [{"text": "routine planner", "popularity": 65}]}
        if request.full_url.endswith("/suggestions/phrases/query"):
            payload = json.loads(request.data)
            if "habit tracker" not in payload["filters"][1]["value"]:
                raise AssertionError(payload)
            return {"result": [{"phrase": "habit tracker", "popularity": 81}]}
        if request.full_url.endswith("/insights/apps/search-term-popularity/query"):
            payload = json.loads(request.data)
            offset = payload["pagination"]["offset"]
            if offset == 0:
                return {
                    "result": {
                        "rows": [
                            {
                                "month": "2026-11",
                                "countryOrRegion": "US",
                                "genre": "PRODUCTIVITY_UTILITIES",
                                "searchTerm": "habit tracker",
                                "rankInGenre": 1,
                                "searchPopularityInGenre": 94,
                                "searchPopularity1to100": 86,
                                "searchPopularity1to5": 5,
                            },
                            {
                                "month": "2026-11",
                                "countryOrRegion": "US",
                                "genre": "PRODUCTIVITY_UTILITIES",
                                "searchTerm": "routine planner",
                                "rankInGenre": 2,
                                "searchPopularityInGenre": 80,
                                "searchPopularity1to100": 71,
                                "searchPopularity1to5": 4,
                            },
                        ]
                    }
                }
            return {
                "result": {
                    "rows": [
                        {
                            "month": "2026-11",
                            "countryOrRegion": "US",
                            "genre": "PRODUCTIVITY_UTILITIES",
                            "searchTerm": "goal tracker",
                            "rankInGenre": 3,
                            "searchPopularityInGenre": 66,
                            "searchPopularity1to100": 60,
                            "searchPopularity1to5": 4,
                        }
                    ]
                }
            }
        raise AssertionError(request.full_url)


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL command line is required")
class AppleAdsClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        private, _, _ = generate_keypair(self.temp.name)
        self.config = AppleAdsConfig("SEARCHADS.client", "SEARCHADS.team", "kid", private, "123456")

    def tearDown(self):
        self.temp.cleanup()

    def test_country_scoped_suggestions_pagination_and_context_header(self):
        client = FakeTransportClient(self.config)
        rows = client.keyword_suggestions(
            "555",
            country="gb",
            terms=["habit tracker"],
            page_size=2,
            max_results=3,
        )
        self.assertEqual([row["keyword"] for row in rows], ["habit tracker", "daily habit tracker", "routine planner"])
        api_requests = [
            request for request in client.requests if request.full_url.startswith("https://api.ads.apple.com")
        ]
        self.assertTrue(api_requests)
        for request in api_requests:
            self.assertEqual(request.headers.get("X-ap-context"), "adAccountId=123456")
        payload = json.loads(api_requests[0].data)
        self.assertIn(
            {"field": "countriesOrRegions", "operator": "IN", "value": ["GB"]},
            payload["filters"],
        )

    def test_accounts_and_phrase_popularity(self):
        client = FakeTransportClient(self.config)
        self.assertEqual(client.accounts()[0]["adAccount"]["id"], 123456)
        rows = client.phrase_popularity(["habit tracker"])
        self.assertEqual(rows, [{"keyword": "habit tracker", "popularity": 81.0, "source": "apple-ads-phrase-popularity"}])

    def test_search_term_insights_request_and_pagination(self):
        client = FakeTransportClient(self.config)
        rows = client.search_term_popularity(
            country="us",
            genre="productivity_utilities",
            start="2026-11-01",
            end="2026-11-30",
            granularity="MONTHLY",
            page_size=2,
            max_results=3,
        )
        self.assertEqual([row["keyword"] for row in rows], ["habit tracker", "routine planner", "goal tracker"])
        self.assertEqual(rows[0]["popularity"], 86)
        self.assertEqual(rows[0]["rank_in_genre"], 1)
        insights_request = next(
            request for request in client.requests if "search-term-popularity" in request.full_url
        )
        payload = json.loads(insights_request.data)
        self.assertEqual(payload["timeRange"]["granularity"], "MONTHLY")
        self.assertIn("searchPopularity1to100", payload["fields"])
        self.assertEqual(payload["filters"][0]["value"], "US")
        self.assertEqual(payload["filters"][1]["value"], "PRODUCTIVITY_UTILITIES")

    def test_latest_complete_period_ranges(self):
        self.assertEqual(
            default_insight_range("week", today=date(2026, 12, 15)),
            ("2026-12-06", "2026-12-12", "WEEKLY_SUN_SAT"),
        )
        self.assertEqual(
            default_insight_range("month", today=date(2026, 12, 15)),
            ("2026-11-01", "2026-11-30", "MONTHLY"),
        )


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL command line is required")
class AppleAdsCLITests(unittest.TestCase):
    def test_suggest_creates_snapshot_imports_measured_popularity_and_marks_mixed(self):
        with tempfile.TemporaryDirectory() as directory:
            with tempfile.TemporaryDirectory() as config_dir:
                private, _, _ = generate_keypair(config_dir)
                config = AppleAdsConfig("SEARCHADS.client", "SEARCHADS.team", "kid", private, "123456")
                fake = FakeTransportClient(config)
                fake.keyword_suggestions = lambda *args, **kwargs: [
                    {"keyword": "habit tracker", "popularity": 82.0}
                ]
                output = io.StringIO()
                with patch("ergo_aso.cli._ads_client", return_value=fake):
                    with contextlib.redirect_stdout(output):
                        status = main(
                            [
                                "--dir", directory, "ads", "suggest", "--app-id", "555",
                                "--term", "habit tracker", "--country", "us", "--json",
                            ]
                        )
                self.assertEqual(status, 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result["imported"], 1)
                keyword = result["keywords"][0]
                self.assertEqual(keyword["demand"], 82.0)
                self.assertEqual(keyword["confidence"], "mixed")
                workspace = load_workspace(directory)
                with Store(workspace.db_path) as store:
                    run = store.latest_run("us")
                    self.assertEqual(run["app_id"], "555")

    def test_insights_creates_snapshot_and_imports_country_genre_popularity(self):
        with tempfile.TemporaryDirectory() as directory:
            with tempfile.TemporaryDirectory() as config_dir:
                private, _, _ = generate_keypair(config_dir)
                config = AppleAdsConfig("SEARCHADS.client", "SEARCHADS.team", "kid", private, "123456")
                fake = FakeTransportClient(config)
                seen = {}

                def insight_rows(**kwargs):
                    seen.update(kwargs)
                    return [{"keyword": "habit tracker", "popularity": 86.0}]

                fake.search_term_popularity = insight_rows
                output = io.StringIO()
                with patch("ergo_aso.cli._ads_client", return_value=fake):
                    with contextlib.redirect_stdout(output):
                        status = main(
                            [
                                "--dir", directory, "ads", "insights", "--country", "us",
                                "--genre", "PRODUCTIVITY_UTILITIES", "--start", "2026-11-01",
                                "--end", "2026-11-30", "--limit", "25", "--json",
                            ]
                        )
                self.assertEqual(status, 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result["imported"], 1)
                self.assertEqual(result["keywords"][0]["demand"], 86)
                self.assertEqual(result["keywords"][0]["confidence"], "mixed")
                self.assertEqual(seen["country"], "us")
                self.assertEqual(seen["genre"], "PRODUCTIVITY_UTILITIES")
                self.assertEqual(seen["granularity"], "MONTHLY")


if __name__ == "__main__":
    unittest.main()

