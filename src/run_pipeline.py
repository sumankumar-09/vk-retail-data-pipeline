import argparse
import subprocess
import sys
from pathlib import Path

from google.cloud import bigquery, storage


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", default="us-central1")
    parser.add_argument("--prefix", default="landing/orders/")
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent

    storage_client = storage.Client(project=args.project)
    bigquery_client = bigquery.Client(
        project=args.project,
        location=args.region,
    )

    # Discover CSV files. Existing ingestion logic skips completed versions.
    object_names = sorted(
        blob.name
        for blob in storage_client.list_blobs(
            args.bucket,
            prefix=args.prefix,
        )
        if blob.name.lower().endswith(".csv")
    )

    for object_name in object_names:
        print(f"Checking input: {object_name}", flush=True)

        subprocess.run(
            [
                sys.executable,
                str(project_root / "src" / "ingest_idempotent.py"),
                "--project",
                args.project,
                "--bucket",
                args.bucket,
                "--region",
                args.region,
                "--object",
                object_name,
            ],
            check=True,
        )

    # Run transformations only after all ingestion commands succeed.
    sql_files = [
        "004_merge_current_orders.sql",
        "005_refresh_daily_sales.sql",
    ]

    for filename in sql_files:
        print(f"Running transformation: {filename}", flush=True)

        sql = (project_root / "sql" / filename).read_text(
            encoding="utf-8"
        )

        # Allow the saved lab SQL to target the selected project.
        sql = sql.replace(
            "`vk-retail-lab.",
            f"`{args.project}.",
        )

        bigquery_client.query(sql).result()

        print(f"Completed: {filename}", flush=True)

    print("Pipeline completed successfully", flush=True)


if __name__ == "__main__":
    main()