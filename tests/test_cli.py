import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.cli import main


class CLITests(unittest.TestCase):
    def test_reinitializing_merges_instead_of_erasing_project_values(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(
                        [
                            "--dir", directory, "init", "--app-id", "123",
                            "--brand", "Original", "--concept", "calorie tracker",
                            "--country", "gb", "--seed", "food diary",
                        ]
                    ),
                    0,
                )
                self.assertEqual(
                    main(["--dir", directory, "init", "--brand", "Renamed"]),
                    0,
                )
            project = json.loads(
                (Path(directory) / ".ergo-aso" / "project.json").read_text(encoding="utf-8")
            )
            self.assertEqual(project["brand"], "Renamed")
            self.assertEqual(project["app_id"], "123")
            self.assertEqual(project["country"], "gb")
            self.assertEqual(project["seeds"], ["food diary"])

    def test_research_without_seeds_has_a_useful_error(self):
        with tempfile.TemporaryDirectory() as directory:
            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                status = main(["--dir", directory, "research"])
            self.assertEqual(status, 2)
            self.assertIn("--seed", error.getvalue())

    def test_research_can_batch_storefronts_and_normalizes_uk(self):
        seen = []

        def fake_research(options, store):
            seen.append(options.country)
            return {"run_id": len(seen), "keywords": []}

        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            with patch("ergo_aso.cli.run_research", side_effect=fake_research):
                with contextlib.redirect_stdout(output):
                    status = main(
                        [
                            "--dir", directory, "research", "--seed", "habit tracker",
                            "--countries", "us,uk", "--max-candidates", "2",
                        ]
                    )
        self.assertEqual(status, 0)
        self.assertEqual(seen, ["us", "gb"])
        self.assertIn("US Storefront", output.getvalue())
        self.assertIn("GB Storefront", output.getvalue())
        self.assertIn("Batch complete", output.getvalue())


if __name__ == "__main__":
    unittest.main()

