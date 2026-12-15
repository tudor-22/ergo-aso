import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ergo_aso.cli import main
from ergo_aso.swift_scan import scan_swift_file, scan_swift_tree


SWIFT = r'''
import SwiftUI
struct Example: View {
    @State var email = ""
    @State var on = false
    var body: some View {
        VStack {
            Text("Settings")
            Button("Save") { save() }
            Label("Home", systemImage: "house")
            TextField("Email", text: $email)
            Toggle("Notifications", isOn: $on)
            Image("clock.fill")
            Text(verbatim: "Raw")
            LocalizedStringKey("Welcome")
            Text("Hello \(name)")
            Text("Line\nBreak")
        }
        .navigationBarTitle("Profile")
        .alert("Delete?", isPresented: $show) { }
        // Text("Comment only")
        /* Text("Block comment") */
    }
}
'''


class SwiftScanTests(unittest.TestCase):
    def test_scanner_finds_common_ui_literals_and_skips_resource_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Example.swift"
            path.write_text(SWIFT, encoding="utf-8")
            findings = scan_swift_file(path)
            texts = [item["text"] for item in findings]
            self.assertEqual(
                texts,
                [
                    "Settings",
                    "Save",
                    "Home",
                    "Email",
                    "Notifications",
                    "Welcome",
                    "Hello \\(name)",
                    "Line\nBreak",
                    "Profile",
                    "Delete?",
                ],
            )
            self.assertEqual(findings[0]["line"], 8)
            self.assertTrue(next(item for item in findings if item["api"] == "Text" and "Hello" in item["text"])["interpolated"])
            self.assertNotIn("clock.fill", texts)
            self.assertNotIn("Comment only", texts)
            self.assertNotIn("Block comment", texts)

    def test_tree_scan_summary_unique_values_and_excluded_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Views").mkdir()
            (root / "Views" / "Example.swift").write_text(SWIFT, encoding="utf-8")
            (root / "Views" / "Duplicate.swift").write_text('let view = Text("Settings")\n', encoding="utf-8")
            (root / "Pods").mkdir()
            (root / "Pods" / "Ignored.swift").write_text('let view = Text("Dependency")\n', encoding="utf-8")
            report = scan_swift_tree(root)
            self.assertEqual(report["summary"]["swift_files"], 2)
            self.assertEqual(report["summary"]["findings"], 11)
            self.assertEqual(report["summary"]["translatable_literals"], 10)
            self.assertEqual(report["summary"]["interpolated_manual"], 1)
            self.assertIn("Settings", report["unique_literals"])
            self.assertNotIn("Dependency", report["unique_literals"])

    def test_cli_json_and_output_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Example.swift").write_text('Text("Settings")\n', encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(
                    [
                        "--dir", directory, "localize", "scan-swift",
                        "Example.swift", "--output", "scan.json", "--json",
                    ]
                )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["summary"]["findings"], 1)
            self.assertTrue((root / "scan.json").exists())


if __name__ == "__main__":
    unittest.main()

