import json
import re
import tempfile
import unittest
from pathlib import Path

from ergo_aso import __version__
from ergo_aso.cli import build_parser
from ergo_aso.mcp_server import TOOLS


ROOT = Path(__file__).resolve().parent.parent


class DocumentationReleaseTests(unittest.TestCase):
    def test_versions_are_synchronized(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        plugin = json.loads(
            (ROOT / "plugins/ergo-aso/.codex-plugin/plugin.json").read_text(encoding="utf-8")
        )
        self.assertIn(f'version = "{__version__}"', pyproject)
        self.assertEqual(plugin["version"], __version__)

    def test_readme_mentions_every_top_level_cli_command(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        parser = build_parser()
        subparsers = next(
            action for action in parser._actions if getattr(action, "choices", None)
        )
        commands = set(subparsers.choices)
        for command in commands:
            self.assertIn(f"ergo-aso {command}", readme, f"README omits command: {command}")

    def test_local_markdown_links_in_readme_and_docs_resolve(self):
        markdown = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
        missing = []
        for path in markdown:
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                clean = target.split("#", 1)[0]
                if not clean or clean.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (path.parent / clean).resolve()
                if not resolved.exists():
                    missing.append(f"{path.relative_to(ROOT)} -> {clean}")
        self.assertEqual(missing, [])

    def test_site_counts_match_mcp_surface_and_remains_self_contained(self):
        html = (ROOT / "site/index.html").read_text(encoding="utf-8")
        self.assertIn(f"{len(TOOLS)} MCP tools", html)
        self.assertIn(f">{len(TOOLS)}</strong><span>local MCP tools", html)
        self.assertNotRegex(html, r"<script[^>]+src=")
        self.assertNotRegex(html, r"<link[^>]+href=[\"']https?://")


if __name__ == "__main__":
    unittest.main()

