import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ergo_aso.cli import main
from ergo_aso.pricing import (
    PricingError,
    build_price_plan,
    load_factor_table,
    load_price_points,
    normalize_price_points,
    write_price_plan,
)


def points():
    return [
        {"territory": "US", "product": "monthly", "currency": "USD", "equalized_price": 4.99, "price_point_id": "us3", "customer_price": 3.99},
        {"territory": "US", "product": "monthly", "currency": "USD", "equalized_price": 4.99, "price_point_id": "us4", "customer_price": 4.99},
        {"territory": "US", "product": "monthly", "currency": "USD", "equalized_price": 4.99, "price_point_id": "us6", "customer_price": 6.99},
        {"territory": "DE", "product": "monthly", "currency": "EUR", "equalized_price": 4.99, "price_point_id": "de3", "customer_price": 3.99},
        {"territory": "DE", "product": "monthly", "currency": "EUR", "equalized_price": 4.99, "price_point_id": "de4", "customer_price": 4.99},
        {"territory": "DE", "product": "monthly", "currency": "EUR", "equalized_price": 4.99, "price_point_id": "de6", "customer_price": 6.49},
        {"territory": "IN", "product": "monthly", "currency": "INR", "equalized_price": 399, "price_point_id": "in129", "customer_price": 129},
        {"territory": "IN", "product": "monthly", "currency": "INR", "equalized_price": 399, "price_point_id": "in199", "customer_price": 199},
        {"territory": "IN", "product": "monthly", "currency": "INR", "equalized_price": 399, "price_point_id": "in299", "customer_price": 299},
        {"territory": "IN", "product": "monthly", "currency": "INR", "equalized_price": 399, "price_point_id": "in399", "customer_price": 399},
        {"territory": "MX", "product": "monthly", "currency": "MXN", "equalized_price": 99, "price_point_id": "mx69", "customer_price": 69},
    ]


class PricingTests(unittest.TestCase):
    def test_uniform_model_selects_equalized_local_point(self):
        plan = build_price_plan(price_points=points(), model="uniform")
        self.assertEqual(plan["summary"]["planned"], 4)
        by_territory = {row["territory"]: row for row in plan["planned"]}
        for territory in ("US", "DE", "IN"):
            self.assertEqual(
                by_territory[territory]["selected_price"],
                by_territory[territory]["equalized_price"],
            )
        self.assertEqual(by_territory["MX"]["selected_price"], 69)
        self.assertEqual(plan["planned"][0]["territory"], "DE")

    def test_gni_bands_select_nearest_discrete_points_and_report_skips(self):
        plan = build_price_plan(
            price_points=points(),
            model="gni",
            gni_rows={"US": 75_000, "DE": 45_000, "IN": 2_500},
        )
        by_territory = {row["territory"]: row for row in plan["planned"]}
        self.assertEqual(by_territory["US"]["selected_price"], 4.99)
        self.assertEqual(by_territory["DE"]["classification"], "band_1")
        self.assertEqual(by_territory["IN"]["classification"], "band_3")
        self.assertEqual(by_territory["IN"]["target_price"], 119.7)
        self.assertEqual(by_territory["IN"]["selected_price"], 129)
        self.assertEqual(plan["skipped"][0]["territory"], "MX")
        self.assertEqual(plan["skipped"][0]["reason"], "missing_gni")

    def test_max_deviation_can_skip_territory_instead_of_forcing_bad_price(self):
        plan = build_price_plan(
            price_points=points(),
            model="gni",
            gni_rows={"US": 75_000, "DE": 45_000, "IN": 2_500},
            max_deviation_pct=5,
        )
        self.assertNotIn("IN", {row["territory"] for row in plan["planned"]})
        skipped = next(row for row in plan["skipped"] if row["territory"] == "IN")
        self.assertIn("nearest available point deviates", skipped["reason"])

    def test_bigmac_and_netflix_models_use_supplied_ratio_table(self):
        for model in ("bigmac", "netflix"):
            plan = build_price_plan(
                price_points=points(),
                model=model,
                ratio_rows={"US": 1.0, "DE": 1.0, "IN": 0.3, "MX": 0.6},
            )
            by_territory = {row["territory"]: row for row in plan["planned"]}
            self.assertEqual(by_territory["IN"]["selected_price"], 129)
            self.assertEqual(plan["summary"]["skipped"], 0)

    def test_input_validation_and_factor_csv(self):
        normalized = normalize_price_points(points())
        self.assertEqual(normalized[0]["territory"], "US")
        broken = [dict(points()[0]), dict(points()[1])]
        broken[1]["currency"] = "EUR"
        with self.assertRaises(PricingError):
            build_price_plan(price_points=broken)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gni.csv"
            path.write_text("territory,gni_per_capita_usd\nus,75000\nde,45000\n", encoding="utf-8")
            self.assertEqual(
                load_factor_table(path, value_field="gni_per_capita_usd"),
                {"US": 75000.0, "DE": 45000.0},
            )

    def test_writer_creates_json_and_csv_review_plan(self):
        plan = build_price_plan(price_points=points(), model="uniform")
        with tempfile.TemporaryDirectory() as directory:
            json_path, csv_path = write_price_plan(plan, directory)
            self.assertTrue(json_path.exists())
            self.assertTrue(csv_path.exists())
            self.assertEqual(json.loads(json_path.read_text())["model"], "uniform")
            self.assertIn("price_point_id", csv_path.read_text())


class PricingCLITests(unittest.TestCase):
    def test_cli_reads_csv_gni_and_writes_review_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            points_path = root / "points.csv"
            with points_path.open("w", encoding="utf-8") as handle:
                handle.write("territory,product,currency,equalized_price,price_point_id,customer_price\n")
                for row in points():
                    handle.write(
                        ",".join(
                            str(row[key])
                            for key in ("territory", "product", "currency", "equalized_price", "price_point_id", "customer_price")
                        )
                        + "\n"
                    )
            (root / "gni.csv").write_text(
                "territory,gni_per_capita_usd\nUS,75000\nDE,45000\nIN,2500\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(
                    [
                        "--dir", directory, "pricing", "plan",
                        "--price-points", "points.csv", "--model", "gni",
                        "--gni", "gni.csv", "--write", "--json",
                    ]
                )
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["summary"]["planned"], 3)
            self.assertEqual(result["summary"]["skipped"], 1)
            self.assertTrue(Path(result["files"]["json"]).exists())
            self.assertTrue(Path(result["files"]["csv"]).exists())


if __name__ == "__main__":
    unittest.main()

