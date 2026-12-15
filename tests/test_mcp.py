import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ergo_aso.mcp_server import TOOLS, handle_message, serve
from ergo_aso.store import Store
from ergo_aso.workspace import create_workspace, effective_db_path


class MCPServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = create_workspace(
            self.temp.name,
            app_id="123",
            brand="Habit Loop",
            concept="habit tracker",
            country="uk",
            seeds=["habit tracker"],
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_initialize_and_tool_list_follow_mcp_stdio_shape(self):
        initialized = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test"}},
            },
        )
        self.assertEqual(initialized["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", initialized["result"]["capabilities"])
        listed = handle_message(self.workspace, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {tool["name"] for tool in listed["result"]["tools"]}
        self.assertEqual(names, {tool["name"] for tool in TOOLS})
        self.assertIn("research_keywords", names)
        self.assertIn("plan_metadata", names)

    def test_research_tool_uses_project_defaults_and_returns_structured_content(self):
        captured = {}

        def fake_runner(options, store):
            captured["options"] = options
            captured["db"] = store.path
            return {"run_id": 7, "keywords": [{"keyword": "habit tracker", "confidence": "public-signals"}]}

        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "research_keywords", "arguments": {"seeds": ["habit tracker"], "max_candidates": 3}},
            },
            research_runner=fake_runner,
        )
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["run_id"], 7)
        self.assertEqual(captured["options"].country, "gb")
        self.assertEqual(captured["options"].max_candidates, 3)
        self.assertEqual(captured["db"], effective_db_path(self.workspace))

    def test_research_tool_batches_multiple_storefronts(self):
        seen = []

        def fake_runner(options, store):
            seen.append(options.country)
            return {"run_id": len(seen), "keywords": []}

        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 30,
                "method": "tools/call",
                "params": {
                    "name": "research_keywords",
                    "arguments": {"seeds": ["habit tracker"], "countries": ["us", "uk"]},
                },
            },
            research_runner=fake_runner,
        )
        runs = response["result"]["structuredContent"]["runs"]
        self.assertEqual(seen, ["us", "gb"])
        self.assertEqual([run["country"] for run in runs], ["us", "gb"])

    def test_apple_ads_tool_imports_country_scoped_popularity(self):
        class FakeAds:
            def keyword_suggestions(self, app_id, **kwargs):
                self.call = (app_id, kwargs)
                return [{"keyword": "habit tracker", "popularity": 84}]

        fake = FakeAds()
        with patch("ergo_aso.mcp_server.AppleAdsClient", return_value=fake), patch(
            "ergo_aso.mcp_server.load_apple_ads_config", return_value=object()
        ):
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 31,
                    "method": "tools/call",
                    "params": {
                        "name": "import_apple_ads_suggestions",
                        "arguments": {"terms": ["habit tracker"], "country": "us"},
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["keywords"][0]["demand"], 84)
        self.assertEqual(result["keywords"][0]["confidence"], "mixed")
        self.assertEqual(fake.call[0], "123")
        self.assertEqual(fake.call[1]["country"], "us")

    def test_apple_ads_insights_tool_creates_seedless_snapshot(self):
        class FakeAds:
            def search_term_popularity(self, **kwargs):
                self.call = kwargs
                return [{"keyword": "task manager", "popularity": 88}]

        fake = FakeAds()
        with patch("ergo_aso.mcp_server.AppleAdsClient", return_value=fake), patch(
            "ergo_aso.mcp_server.load_apple_ads_config", return_value=object()
        ):
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 32,
                    "method": "tools/call",
                    "params": {
                        "name": "import_apple_ads_insights",
                        "arguments": {
                            "genre": "PRODUCTIVITY_UTILITIES",
                            "start": "2026-11-01",
                            "end": "2026-11-30",
                        },
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["keywords"][0]["demand"], 88)
        self.assertEqual(result["keywords"][0]["confidence"], "mixed")
        self.assertEqual(fake.call["country"], "gb")
        self.assertEqual(fake.call["granularity"], "MONTHLY")

    def test_plan_tool_can_compare_current_listing_without_writing(self):
        with Store(effective_db_path(self.workspace)) as store:
            store.save_research(
                country="gb",
                seeds=["habit tracker"],
                concept="habit tracker, routine planner",
                app_id="123",
                params={},
                records=[
                    {
                        "keyword": "routine planner",
                        "hint_rank": 0,
                        "search_count": 2,
                        "own_rank": 5,
                        "saturation": 30,
                        "incumbent_strength": 20,
                        "rating_counts": [100],
                        "results": [],
                        "auto_demand": 90,
                        "auto_winnability": 80,
                        "auto_fit": 90,
                    }
                ],
            )
        metadata = Path(self.temp.name) / "fastlane" / "metadata" / "en-GB"
        metadata.mkdir(parents=True)
        (metadata / "name.txt").write_text("Habit Loop\n", encoding="utf-8")
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 33,
                "method": "tools/call",
                "params": {
                    "name": "plan_metadata",
                    "arguments": {"compare_current": True, "write": False},
                },
            },
        )
        plan = response["result"]["structuredContent"]
        self.assertIn("current_listing", plan)
        self.assertIn("name", plan["current_listing"]["changed_fields"])
        self.assertEqual(plan["written"], [])

    def test_translate_tool_previews_without_writing_or_exposing_config(self):
        metadata = Path(self.temp.name) / "fastlane" / "metadata" / "en-US"
        metadata.mkdir(parents=True)
        (metadata / "name.txt").write_text("Habit Loop\n", encoding="utf-8")
        (metadata / "description.txt").write_text("Track habits.\n", encoding="utf-8")

        class FakeTranslator:
            def translate(self, *, locale, source_fields, brand=None, glossary=None):
                return {"name": "Gewohnheiten Schleife", "description": "Gewohnheiten verfolgen."}

        with patch(
            "ergo_aso.mcp_server.load_provider_config",
            return_value=SimpleNamespace(provider="openai", model="test-model"),
        ), patch(
            "ergo_aso.mcp_server._translation_translator", return_value=FakeTranslator()
        ):
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 34,
                    "method": "tools/call",
                    "params": {
                        "name": "translate_metadata",
                        "arguments": {"locales": ["de-DE"], "write": False},
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["locales"]["de-DE"]["fields"]["name"], "Gewohnheiten Schleife")
        self.assertNotIn("written", result)
        self.assertFalse((Path(self.temp.name) / "fastlane" / "metadata" / "de-DE").exists())

    def test_xcstrings_tool_previews_missing_translation_without_writing(self):
        catalog = Path(self.temp.name) / "MyApp" / "Localizable.xcstrings"
        catalog.parent.mkdir(parents=True)
        original = {
            "sourceLanguage": "en",
            "version": "1.0",
            "strings": {
                "Hello": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Hello"}}
                    }
                }
            },
        }
        catalog.write_text(json.dumps(original), encoding="utf-8")
        before = catalog.read_bytes()

        class FakeTranslator:
            def translate(
                self, *, locale, entries, source_language, glossary=None, brand=None, existing_examples=None
            ):
                return {entry_id: "Hallo" for entry_id in entries}

        with patch("ergo_aso.mcp_server.load_provider_config", return_value=object()), patch(
            "ergo_aso.mcp_server._xcstrings_translator", return_value=FakeTranslator()
        ):
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 35,
                    "method": "tools/call",
                    "params": {
                        "name": "localize_xcstrings",
                        "arguments": {"locales": ["de"], "write": False},
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["catalogs"][0]["locales"]["de"]["translations"]["s000000"], "Hallo")
        self.assertEqual(catalog.read_bytes(), before)

    def test_headings_tool_previews_without_writing(self):
        path = Path(self.temp.name) / "headings.json"
        path.write_text(json.dumps({"en-US": ["Track habits"]}), encoding="utf-8")
        before = path.read_bytes()

        class FakeTranslator:
            def translate(self, *, locale, source_locale, headings, brand=None, glossary=None):
                return ["Gewohnheiten verfolgen"]

        with patch(
            "ergo_aso.mcp_server.load_provider_config",
            return_value=SimpleNamespace(provider="openai", model="test"),
        ), patch("ergo_aso.mcp_server._headings_translator", return_value=FakeTranslator()):
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 36,
                    "method": "tools/call",
                    "params": {
                        "name": "localize_screenshot_headings",
                        "arguments": {"locales": ["de-DE"], "write": False},
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["locales"]["de-DE"]["headings"], ["Gewohnheiten verfolgen"])
        self.assertNotIn("write", result)
        self.assertEqual(path.read_bytes(), before)

    def test_preflight_tool_is_read_only_and_returns_manual_steps(self):
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 37,
                "method": "tools/call",
                "params": {
                    "name": "run_preflight",
                    "arguments": {"locales": ["en-US"]},
                },
            },
        )
        result = response["result"]["structuredContent"]
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(result["manual_steps"])
        self.assertFalse((Path(self.temp.name) / "fastlane" / "metadata").exists())

    def test_pricing_tool_builds_local_plan_without_changing_external_state(self):
        path = Path(self.temp.name) / "prices.csv"
        path.write_text(
            "territory,product,currency,equalized_price,price_point_id,customer_price\n"
            "US,monthly,USD,4.99,us4,4.99\n"
            "US,monthly,USD,4.99,us6,6.99\n",
            encoding="utf-8",
        )
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 38,
                "method": "tools/call",
                "params": {
                    "name": "plan_worldwide_pricing",
                    "arguments": {"price_points_path": "prices.csv", "model": "uniform"},
                },
            },
        )
        result = response["result"]["structuredContent"]
        self.assertEqual(result["summary"]["planned"], 1)
        self.assertEqual(result["planned"][0]["price_point_id"], "us4")
        self.assertNotIn("files", result)

    def test_render_tool_returns_structured_fit_result(self):
        fake = {"ok": True, "fit": [{"locale": "en-US"}], "shrunk": [], "warnings": []}
        with patch("ergo_aso.mcp_server.run_screenshot_render", return_value=fake) as runner:
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 39,
                    "method": "tools/call",
                    "params": {
                        "name": "render_screenshots",
                        "arguments": {"device": "iphone", "locale": "en-US"},
                    },
                },
            )
        self.assertTrue(response["result"]["structuredContent"]["ok"])
        self.assertEqual(runner.call_args.kwargs["device"], "iphone")

    def test_demo_tool_resolves_destination_inside_workspace(self):
        with patch(
            "ergo_aso.mcp_server.create_demo",
            return_value={"root": "/tmp/demo", "run_id": 1},
        ) as create:
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 40,
                    "method": "tools/call",
                    "params": {
                        "name": "create_demo_workspace",
                        "arguments": {"destination": "sample"},
                    },
                },
            )
        self.assertEqual(response["result"]["structuredContent"]["run_id"], 1)
        self.assertEqual(
            Path(create.call_args.args[0]).resolve(),
            (Path(self.temp.name) / "sample").resolve(),
        )

    def test_asc_pull_tool_previews_remote_snapshot_without_writing(self):
        snapshot = {
            "app_id": "123",
            "app_info": {"id": "i"},
            "version": {"id": "v"},
            "locales": {"en-US": {"name": "Habit Loop"}},
        }
        with patch("ergo_aso.mcp_server.load_asc_config", return_value=object()), patch(
            "ergo_aso.mcp_server.AscClient", return_value=object()
        ), patch("ergo_aso.mcp_server.fetch_remote_metadata", return_value=snapshot), patch(
            "ergo_aso.mcp_server.write_remote_metadata",
            return_value={"dry_run": True, "would_change": []},
        ) as write:
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 41,
                    "method": "tools/call",
                    "params": {
                        "name": "asc_pull_metadata",
                        "arguments": {},
                    },
                },
            )
        result = response["result"]["structuredContent"]
        self.assertTrue(result["write"]["dry_run"])
        self.assertFalse(write.call_args.kwargs["write"])

    def test_asc_push_tool_is_dry_run_without_explicit_apply(self):
        snapshot = {"app_id": "123", "app_info": {}, "version": {}, "locales": {}}
        plan = {"actions": [], "skipped": [], "summary": {"changes": 0, "skipped": 0}}
        with patch("ergo_aso.mcp_server.load_asc_config", return_value=object()), patch(
            "ergo_aso.mcp_server.AscClient", return_value=object()
        ), patch("ergo_aso.mcp_server.fetch_remote_metadata", return_value=snapshot), patch(
            "ergo_aso.mcp_server.plan_remote_metadata_push", return_value=plan
        ), patch("ergo_aso.mcp_server.apply_remote_metadata_plan") as apply:
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 42,
                    "method": "tools/call",
                    "params": {"name": "asc_push_metadata", "arguments": {}},
                },
            )
        result = response["result"]["structuredContent"]
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["applied"])
        self.assertFalse(apply.called)

    def test_audit_xcstrings_tool_is_read_only_and_finds_placeholder_drift(self):
        path = Path(self.temp.name) / "Localizable.xcstrings"
        path.write_text(
            json.dumps(
                {
                    "sourceLanguage": "en",
                    "version": "1.0",
                    "strings": {
                        "Hello %@": {
                            "localizations": {
                                "en": {"stringUnit": {"state": "translated", "value": "Hello %@"}},
                                "de": {"stringUnit": {"state": "translated", "value": "Hallo"}},
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        before = path.read_bytes()
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 43,
                "method": "tools/call",
                "params": {"name": "audit_xcstrings", "arguments": {}},
            },
        )
        result = response["result"]["structuredContent"]
        self.assertFalse(result["ok"])
        self.assertEqual(result["catalogs"][0]["summary"]["errors"], 1)
        self.assertEqual(path.read_bytes(), before)

    def test_track_tool_carries_options_and_returns_history_result(self):
        with Store(effective_db_path(self.workspace)) as store:
            store.save_research(
                country="gb",
                seeds=["habit tracker"],
                concept="habit tracker",
                app_id="123",
                params={},
                records=[],
            )
        with patch(
            "ergo_aso.mcp_server.track_snapshot",
            return_value={"run_id": 2, "tracked": 1, "changes": []},
        ) as tracker:
            response = handle_message(
                self.workspace,
                {
                    "jsonrpc": "2.0",
                    "id": 44,
                    "method": "tools/call",
                    "params": {
                        "name": "track_keyword_rankings",
                        "arguments": {"max_keywords": 5, "request_delay": 0},
                    },
                },
            )
        self.assertEqual(response["result"]["structuredContent"]["run_id"], 2)
        options = tracker.call_args.args[0]
        self.assertEqual(options.run_id, 1)
        self.assertEqual(options.max_keywords, 5)

    def test_swift_scan_tool_is_read_only_and_returns_findings(self):
        path = Path(self.temp.name) / "ContentView.swift"
        path.write_text('let view = Text("Settings")\n', encoding="utf-8")
        before = path.read_bytes()
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 45,
                "method": "tools/call",
                "params": {"name": "scan_swift_literals", "arguments": {}},
            },
        )
        result = response["result"]["structuredContent"]
        self.assertEqual(result["summary"]["findings"], 1)
        self.assertEqual(result["findings"][0]["text"], "Settings")
        self.assertEqual(path.read_bytes(), before)

    def test_opportunities_tool_reads_a_snapshot_without_network(self):
        with Store(effective_db_path(self.workspace)) as store:
            store.save_research(
                country="gb",
                seeds=["habit tracker"],
                concept="habit tracker",
                app_id="123",
                params={},
                records=[
                    {
                        "keyword": "habit tracker",
                        "hint_rank": 0,
                        "search_count": 3,
                        "own_rank": 1,
                        "saturation": 75,
                        "incumbent_strength": 40,
                        "rating_counts": [1000],
                        "results": [{"trackName": "Habit Tracker"}],
                        "auto_demand": 100,
                        "auto_winnability": 100,
                        "auto_fit": 95,
                    }
                ],
            )
        response = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "get_keyword_opportunities", "arguments": {"country": "uk"}},
            },
        )
        value = response["result"]["structuredContent"]
        self.assertEqual(value["country"], "gb")
        self.assertEqual(value["keywords"][0]["keyword"], "habit tracker")
        self.assertEqual(value["keywords"][0]["confidence"], "public-signals")

    def test_errors_are_tool_results_and_unknown_methods_are_jsonrpc_errors(self):
        missing = handle_message(
            self.workspace,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "get_keyword_opportunities", "arguments": {}},
            },
        )
        self.assertTrue(missing["result"]["isError"])
        unknown = handle_message(self.workspace, {"jsonrpc": "2.0", "id": 6, "method": "bogus"})
        self.assertEqual(unknown["error"]["code"], -32601)

    def test_stdio_serve_ignores_notifications_and_emits_json_lines(self):
        stdin = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
            + "\n"
        )
        stdout = io.StringIO()
        self.assertEqual(serve(self.workspace, stdin=stdin, stdout=stdout), 0)
        lines = stdout.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["result"], {})


if __name__ == "__main__":
    unittest.main()

