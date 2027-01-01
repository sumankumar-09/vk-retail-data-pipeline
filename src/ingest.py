import argparse
import csv
import json
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import bigquery, storage

from main import COLUMNS, validate_record


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_rows(client, project, table_name, rows, job_id):
    if not rows:
        return

    table_id = f"{project}.{table_name}"
    table = client.get_table(table_id)

    config = bigquery.LoadJobConfig(
        schema=table.schema,
        create_disposition=bigquery.CreateDisposition.CREATE_NEVER,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        ignore_unknown_values=False,
        max_bad_records=0,
    )

    job = client.load_table_from_json(
        rows,
        table_id,
        job_id=job_id,
        job_config=config,
    )
    job.result()

    print(f"Loaded {len(rows)} records into {table_name}")


def validate_file(path, metadata):
    accepted = []
    rejected = []
    seen = set()

    counts = {
        "input_records": 0,
        "validation_passed": 0,
        "rejected_records": 0,
        "exact_duplicates": 0,
        "unique_accepted_records": 0,
    }

    with path.open("r", encoding="utf-8", newline="") as handle:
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
            if len(values) != len(header):
                raise ValueError(
                    f"Record {record_number}: expected {len(header)} "
                    f"fields, found {len(values)}"
                )

            counts["input_records"] += 1
            raw = dict(zip(header, values))
            normalized, errors = validate_record(raw)

            record_metadata = {
                **metadata,
                "source_record_number": record_number,
            }

            if errors:
                rejected.append({
                    **record_metadata,
                    "raw_record": raw,
                    "errors": errors,
                    "rejected_at": utc_now(),
                })
                counts["rejected_records"] += 1
                continue

            counts["validation_passed"] += 1
            fingerprint = tuple(normalized[name] for name in COLUMNS)

            if fingerprint in seen:
                counts["exact_duplicates"] += 1
                continue

            seen.add(fingerprint)

            # Normalize the accepted date string for the typed destination.
            normalized["order_date"] = datetime.strptime(
                normalized["order_date"], "%Y-%m-%d"
            ).date().isoformat()

            normalized["quantity"] = int(normalized["quantity"])

            accepted.append({
                **normalized,
                **record_metadata,
                "ingested_at": utc_now(),
            })
            counts["unique_accepted_records"] += 1

    return accepted, rejected, counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument(
        "--object",
        default="landing/orders/orders_batch_001.csv",
    )
    parser.add_argument("--region", default="us-central1")
    args = parser.parse_args()

    run_id = uuid.uuid4().hex
    source_uri = f"gs://{args.bucket}/{args.object}"

    print(f"Run ID: {run_id}", flush=True)

    storage_client = storage.Client(project=args.project)
    bq_client = bigquery.Client(
        project=args.project,
        location=args.region,
    )

    # Resolve the object generation before starting the processing attempt.
    blob = storage_client.bucket(args.bucket).blob(args.object)
    blob.reload()

    metadata = {
        "run_id": run_id,
        "source_uri": source_uri,
        "source_generation": str(blob.generation),
    }

    audit = {
        **metadata,
        "started_at": utc_now(),
        "finished_at": None,
        "status": "FAILED",
        "input_records": None,
        "validation_passed": None,
        "rejected_records": None,
        "exact_duplicates": None,
        "unique_accepted_records": None,
        "error_message": None,
    }

    try:
        with tempfile.TemporaryDirectory() as temporary_dir:
            local_path = Path(temporary_dir) / "input.csv"

            blob.download_to_filename(
                str(local_path),
                if_generation_match=blob.generation,
            )

            accepted, rejected, counts = validate_file(
                local_path, metadata
            )

        audit.update(counts)

        load_rows(
            bq_client,
            args.project,
            "retail_raw.order_versions",
            accepted,
            f"retail_{run_id}_accepted",
        )

        load_rows(
            bq_client,
            args.project,
            "retail_ops.rejected_records",
            rejected,
            f"retail_{run_id}_rejected",
        )

        audit["status"] = "SUCCESS"

    except Exception as exc:
        audit["error_message"] = f"{type(exc).__name__}: {exc}"
        raise

    finally:
        audit["finished_at"] = utc_now()

        try:
            load_rows(
                bq_client,
                args.project,
                "retail_ops.pipeline_runs",
                [audit],
                f"retail_{run_id}_audit",
            )
        except Exception as audit_error:
            print(f"Audit write failed: {audit_error}")
            if audit["status"] == "SUCCESS":
                raise

        print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()