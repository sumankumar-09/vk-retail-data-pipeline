import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from main import process_file, validate_record


class ValidationTests(unittest.TestCase):

    def test_first_batch_results(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "results"

            summary = process_file(
                ROOT / "data" / "orders_batch_001.csv",
                output,
            )

            self.assertEqual(summary["input_records"], 12)
            self.assertEqual(summary["validation_passed"], 4)
            self.assertEqual(summary["rejected_records"], 8)
            self.assertEqual(summary["exact_duplicates"], 1)
            self.assertEqual(summary["unique_accepted_records"], 3)

            with (output / "accepted.csv").open(
                encoding="utf-8", newline=""
            ) as handle:
                accepted = list(csv.DictReader(handle))

            self.assertEqual(
                {row["order_id"] for row in accepted},
                {"1001", "1002", "1008"},
            )

            rejected = [
                json.loads(line)
                for line in (output / "rejected.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]

            self.assertEqual(len(rejected), 8)
            self.assertTrue(all(row["errors"] for row in rejected))

    def test_collects_multiple_errors(self):
        record = {
            "order_id": "2001",
            "customer_id": "",
            "order_date": "2026-12-28",
            "updated_at": "2026-12-28T10:00:00Z",
            "quantity": "-2",
            "unit_price": "-500.00",
            "status": "UNKNOWN",
        }

        _, errors = validate_record(record)

        self.assertIn("customer_id: required", errors)
        self.assertIn("quantity: must be greater than zero", errors)
        self.assertIn("unit_price: must be nonnegative", errors)
        self.assertTrue(
            any(error.startswith("status:") for error in errors)
        )

    def test_invalid_header_fails_without_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "invalid.csv"
            output = Path(directory) / "results"

            source.write_text(
                "order_id\n1001\n",
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                process_file(source, output)

            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()