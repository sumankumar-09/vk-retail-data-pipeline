import argparse
import csv
import io

from google.cloud import bigquery, storage


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument(
        "--object",
        default="landing/orders/orders_batch_001.csv",
    )
    args = parser.parse_args()

    # Read metadata for the source object.
    storage_client = storage.Client(project=args.project)
    blob = storage_client.bucket(args.bucket).blob(args.object)
    blob.reload()

    # Read the specific generation discovered above.
    content = blob.download_as_text(
        encoding="utf-8",
        if_generation_match=blob.generation,
    )

    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    header = next(reader)
    record_count = sum(1 for _ in reader)

    print("Cloud Storage read: OK")
    print(f"Source: gs://{args.bucket}/{args.object}")
    print(f"Generation: {blob.generation}")
    print(f"Header: {header}")
    print(f"CSV records: {record_count}")

    # Fetch table metadata without executing SQL or loading records.
    bq_client = bigquery.Client(
        project=args.project,
        location="us-central1",
    )

    table_names = [
        "retail_raw.order_versions",
        "retail_ops.rejected_records",
        "retail_ops.pipeline_runs",
    ]

    for table_name in table_names:
        table = bq_client.get_table(f"{args.project}.{table_name}")

        if table.location.lower() != "us-central1":
            raise ValueError(
                f"{table_name} is in {table.location}; expected us-central1"
            )

        print(
            f"BigQuery table access: OK — {table_name} "
            f"({len(table.schema)} columns)"
        )


if __name__ == "__main__":
    main()