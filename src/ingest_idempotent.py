"""Replay-safe single-file lab ingestion; reuses ingest.py and main.py."""
import argparse
import hashlib
import json
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.cloud import bigquery, storage
from ingest import load_rows, utc_now, validate_file


PROJECT = None
BUCKET = None
REGION = None
VERSION = "v1"


def parameter(name, value):
    kind = "INT64" if isinstance(value, int) else "STRING"
    return bigquery.ScalarQueryParameter(name, kind, value)


def committed(client, file_id):
    sql = f"SELECT COUNT(*) AS n FROM `{PROJECT}.retail_ops.processed_files` WHERE file_id=@file_id"
    config = bigquery.QueryJobConfig(query_parameters=[parameter("file_id", file_id)])
    return next(iter(client.query(sql, job_config=config).result())).n > 0


def process(client, blob):
    uri = f"gs://{BUCKET}/{blob.name}"
    generation = str(blob.generation)
    identity = json.dumps([BUCKET, blob.name, generation, VERSION], separators=(",", ":"))
    file_id = hashlib.sha256(identity.encode()).hexdigest()
    if committed(client, file_id):
        print(json.dumps({"event": "SKIPPED", "source": uri, "generation": generation}), flush=True)
        return

    run_id = uuid.uuid4().hex
    metadata = {"run_id": run_id, "source_uri": uri, "source_generation": generation}
    audit = {**metadata, "started_at": utc_now(), "finished_at": None,
             "status": "FAILED", "input_records": None, "validation_passed": None,
             "rejected_records": None, "exact_duplicates": None,
             "unique_accepted_records": None, "error_message": None}
    stages = []
    commit_started = False
    print(json.dumps({"event": "STARTED", **metadata}), flush=True)

    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.csv"
            blob.download_to_filename(str(path), if_generation_match=int(generation))
            accepted, rejected, counts = validate_file(path, metadata)
        audit.update(counts)
        audit.update(status="SUCCESS", finished_at=utc_now())

        # Each attempt owns separate staging tables. Stale stages expire in a day.
        for label, destination, rows in [
            ("accepted", "retail_raw.order_versions", accepted),
            ("rejected", "retail_ops.rejected_records", rejected),
            ("audit", "retail_ops.pipeline_runs", [audit]),
        ]:
            schema = client.get_table(f"{PROJECT}.{destination}").schema
            table_id = f"{PROJECT}.retail_ops.stage_{run_id}_{label}"
            table = bigquery.Table(table_id, schema=schema)
            table.expires = datetime.now(timezone.utc) + timedelta(days=1)
            client.create_table(table)
            stages.append(table_id)
            load_rows(client, PROJECT, f"retail_ops.stage_{run_id}_{label}", rows,
                      f"stage_{run_id}_{label}")

        # The pre-existing singleton row creates a write conflict for overlapping
        # publishers. A cancelled transaction is retried by a later job execution.
        sql = f"""
        BEGIN TRANSACTION;
        UPDATE `{PROJECT}.retail_ops.publish_guard`
        SET touched_at=CURRENT_TIMESTAMP() WHERE guard_id=1;
        ASSERT @@row_count=1 AS 'publish_guard must contain exactly one guard row';

        IF NOT EXISTS (
          SELECT 1 FROM `{PROJECT}.retail_ops.processed_files` WHERE file_id=@file_id
        ) THEN
          -- Adopt the earlier manual load: replace this exact source version.
          DELETE FROM `{PROJECT}.retail_raw.order_versions`
          WHERE source_uri=@source_uri AND source_generation=@generation;
          DELETE FROM `{PROJECT}.retail_ops.rejected_records`
          WHERE source_uri=@source_uri AND source_generation=@generation;

          INSERT INTO `{PROJECT}.retail_raw.order_versions`
          SELECT * FROM `{PROJECT}.retail_ops.stage_{run_id}_accepted`;
          INSERT INTO `{PROJECT}.retail_ops.rejected_records`
          SELECT * FROM `{PROJECT}.retail_ops.stage_{run_id}_rejected`;
          INSERT INTO `{PROJECT}.retail_ops.pipeline_runs`
          SELECT * FROM `{PROJECT}.retail_ops.stage_{run_id}_audit`;
          INSERT INTO `{PROJECT}.retail_ops.processed_files`
          (file_id, source_uri, source_generation, processing_version,
           committed_run_id, committed_at, input_records, rejected_records,
           exact_duplicates, unique_accepted_records)
          VALUES (@file_id, @source_uri, @generation, @version, @run_id,
            CURRENT_TIMESTAMP(), @input_records, @rejected_records,
            @exact_duplicates, @unique_accepted_records);
        ELSE
          INSERT INTO `{PROJECT}.retail_ops.pipeline_runs`
          SELECT * REPLACE ('SKIPPED' AS status)
          FROM `{PROJECT}.retail_ops.stage_{run_id}_audit`;
        END IF;
        COMMIT TRANSACTION;
        """
        values = {"file_id": file_id, "source_uri": uri, "generation": generation,
                  "version": VERSION, "run_id": run_id,
                  **{key: counts[key] for key in ["input_records", "rejected_records",
                      "exact_duplicates", "unique_accepted_records"]}}
        config = bigquery.QueryJobConfig(
            query_parameters=[parameter(key, value) for key, value in values.items()])
        commit_started = True
        client.query(
        sql,
        job_config=config,
        job_id=f"publish_{run_id}",
        job_retry=None,
).result()
        print(json.dumps({"event": "PUBLISH_COMPLETED", "run_id": run_id,
                          "source": uri, **counts}), flush=True)
    except Exception as exc:
        # A transport error after submit can leave the commit outcome unknown.
        # The next execution checks the successful-file register before publishing.
        audit.update(status="COMMIT_UNCONFIRMED" if commit_started else "FAILED",
                     finished_at=utc_now(), error_message=f"{type(exc).__name__}: {exc}")
        print(json.dumps(audit), flush=True)
        try:
            load_rows(client, PROJECT, "retail_ops.pipeline_runs", [audit],
                      f"failure_{run_id}")
        except Exception as audit_error:
            print(f"Audit unavailable: {audit_error}", flush=True)
        raise
    finally:
        # If the commit request outcome is uncertain, do not delete its inputs.
        # They expire automatically. Avoid a cleanup race with a running query.
        if not commit_started:
            for table_id in stages:
                try:
                    client.delete_table(table_id, not_found_ok=True)
                except Exception:
                    pass


def main():
    global PROJECT, BUCKET, REGION
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--object", default="landing/orders/orders_batch_001.csv")
    parser.add_argument("--region", default="us-central1")
    args = parser.parse_args()
    PROJECT, BUCKET, REGION = args.project, args.bucket, args.region
    client = bigquery.Client(project=PROJECT, location=REGION)
    storage_client = storage.Client(project=PROJECT)
    blob = storage_client.bucket(BUCKET).blob(args.object)
    blob.reload()
    process(client, blob)


if __name__ == "__main__":
    main()
