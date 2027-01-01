CREATE TABLE IF NOT EXISTS `vk-retail-lab.retail_ops.processed_files`
(
    file_id STRING NOT NULL,
    source_uri STRING NOT NULL,
    source_generation STRING NOT NULL,

    processing_version STRING NOT NULL,
    committed_run_id STRING NOT NULL,
    committed_at TIMESTAMP NOT NULL,

    input_records INT64 NOT NULL,
    rejected_records INT64 NOT NULL,
    exact_duplicates INT64 NOT NULL,
    unique_accepted_records INT64 NOT NULL
)
CLUSTER BY file_id
OPTIONS (
    description = 'Successfully committed source file versions'
);