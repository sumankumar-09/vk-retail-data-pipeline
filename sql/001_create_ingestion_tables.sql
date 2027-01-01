-- Accepted incoming order snapshots.
CREATE TABLE IF NOT EXISTS `vk-retail-lab.retail_raw.order_versions`
(
    order_id STRING NOT NULL,
    customer_id STRING NOT NULL,
    order_date DATE NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    quantity INT64 NOT NULL,
    unit_price NUMERIC NOT NULL,
    status STRING NOT NULL,

    -- Pipeline metadata
    run_id STRING NOT NULL,
    source_uri STRING NOT NULL,
    source_generation STRING NOT NULL,
    source_record_number INT64 NOT NULL,
    ingested_at TIMESTAMP NOT NULL
)
PARTITION BY DATE(ingested_at)
CLUSTER BY order_id
OPTIONS (
    description = 'Accepted order versions with source and ingestion metadata'
);


-- Records that failed validation.
CREATE TABLE IF NOT EXISTS `vk-retail-lab.retail_ops.rejected_records`
(
    run_id STRING NOT NULL,
    source_uri STRING NOT NULL,
    source_generation STRING NOT NULL,
    source_record_number INT64 NOT NULL,

    raw_record JSON NOT NULL,
    errors ARRAY<STRING>,
    rejected_at TIMESTAMP NOT NULL
)
PARTITION BY DATE(rejected_at)
OPTIONS (
    description = 'Rejected input records and all applicable validation errors'
);


-- One row per processing attempt.
CREATE TABLE IF NOT EXISTS `vk-retail-lab.retail_ops.pipeline_runs`
(
    run_id STRING NOT NULL,
    source_uri STRING NOT NULL,
    source_generation STRING NOT NULL,

    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    status STRING NOT NULL,

    input_records INT64,
    validation_passed INT64,
    rejected_records INT64,
    exact_duplicates INT64,
    unique_accepted_records INT64,

    error_message STRING
)
PARTITION BY DATE(started_at)
CLUSTER BY status
OPTIONS (
    description = 'Pipeline processing attempts, outcomes, and reconciliation counts'
);