import argparse
import csv
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


COLUMNS = [
    "order_id",
    "customer_id",
    "order_date",
    "updated_at",
    "quantity",
    "unit_price",
    "status",
]

ALLOWED_STATUSES = {"PLACED", "SHIPPED", "DELIVERED", "CANCELLED"}


def validate_record(raw):
    record = {name: raw[name].strip() for name in COLUMNS}
    errors = []

    for name in COLUMNS:
        if not record[name]:
            errors.append(f"{name}: required")

    order_date = None
    updated_at = None

    if record["order_date"]:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", record["order_date"]):
                raise ValueError
            order_date = datetime.strptime(
                record["order_date"], "%Y-%m-%d"
            ).date()
        except ValueError:
            errors.append("order_date: must be a valid YYYY-MM-DD date")

    if record["updated_at"]:
        try:
            if not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",
                record["updated_at"],
            ):
                raise ValueError
            updated_at = datetime.strptime(
                record["updated_at"], "%Y-%m-%dT%H:%M:%SZ"
            )
        except ValueError:
            errors.append("updated_at: must be a valid YYYY-MM-DDTHH:MM:SSZ timestamp")

    if order_date and updated_at and order_date > updated_at.date():
        errors.append("order_date: cannot be after updated_at UTC date")

    if record["quantity"]:
        if not re.fullmatch(r"[+-]?[0-9]+", record["quantity"]):
            errors.append("quantity: must be an integer")
        else:
            quantity = int(record["quantity"])
            if quantity <= 0:
                errors.append("quantity: must be greater than zero")
            else:
                record["quantity"] = str(quantity)

    if record["unit_price"]:
        try:
            price = Decimal(record["unit_price"])
            if not price.is_finite():
                errors.append("unit_price: must be a finite decimal")
            elif price < 0:
                errors.append("unit_price: must be nonnegative")
            elif not re.fullmatch(
                r"[+]?[0-9]+(?:\.[0-9]{1,2})?", record["unit_price"]
            ):
                errors.append(
                    "unit_price: use decimal notation with at most two decimal places"
                )
            else:
                record["unit_price"] = format(price, ".2f")
        except InvalidOperation:
            errors.append("unit_price: must be a decimal")

    if record["status"] and record["status"] not in ALLOWED_STATUSES:
        errors.append(
            "status: must be PLACED, SHIPPED, DELIVERED, or CANCELLED"
        )

    return record, errors


def process_file(input_path, output_dir):
    accepted = []
    rejected = []
    seen = set()
    input_count = 0
    valid_count = 0
    duplicate_count = 0

    # Parse the entire file before writing results. A structural failure
    # prevents partially accepted output for this file.
    with input_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = next(reader, None)

        if (
            header is None
            or len(header) != len(COLUMNS)
            or set(header) != set(COLUMNS)
        ):
            raise ValueError(
                f"Header must contain each column exactly once: {COLUMNS}"
            )

        for record_number, values in enumerate(reader, start=1):
            # csv.reader returns [] for an empty physical line.
            if not values:
                raise ValueError(
                    f"Empty CSV record ending at physical line {reader.line_num}"
                )

            if len(values) != len(header):
                raise ValueError(
                    f"CSV record {record_number}: expected {len(header)} "
                    f"fields, found {len(values)}"
                )

            input_count += 1
            raw = dict(zip(header, values))
            normalized, errors = validate_record(raw)

            if errors:
                rejected.append({
                    "source_file": input_path.name,
                    "source_record_number": record_number,
                    "raw_record": raw,
                    "errors": errors,
                })
                continue

            valid_count += 1
            fingerprint = tuple(normalized[name] for name in COLUMNS)

            if fingerprint in seen:
                duplicate_count += 1
                continue

            seen.add(fingerprint)
            accepted.append(normalized)

    summary = {
        "source_file": input_path.name,
        "input_records": input_count,
        "validation_passed": valid_count,
        "rejected_records": len(rejected),
        "exact_duplicates": duplicate_count,
        "unique_accepted_records": len(accepted),
    }

    output_dir.mkdir(parents=True, exist_ok=True)

    with (output_dir / "accepted.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(accepted)

    with (output_dir / "rejected.jsonl").open(
        "w", encoding="utf-8"
    ) as handle:
        for record in rejected:
            handle.write(json.dumps(record) + "\n")

    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )

    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    try:
        summary = process_file(args.input, args.output_dir)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        parser.exit(status=1, message=f"File processing failed: {exc}\n")

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()