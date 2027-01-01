-- One current business snapshot per order.
CREATE TABLE IF NOT EXISTS
    `vk-retail-lab.retail_analytics.orders_current`
(
    order_id STRING NOT NULL,
    customer_id STRING NOT NULL,
    order_date DATE NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    quantity INT64 NOT NULL,
    unit_price NUMERIC NOT NULL,
    status STRING NOT NULL
)
CLUSTER BY order_id;


-- Find the newest source timestamp for every order.
-- Keep ties temporarily so we can detect conflicting versions.
CREATE TEMP TABLE latest_candidates AS
SELECT *
FROM `vk-retail-lab.retail_raw.order_versions`
QUALIFY DENSE_RANK() OVER (
    PARTITION BY order_id
    ORDER BY updated_at DESC
) = 1;


-- Do not choose arbitrarily if the latest timestamp has
-- different business values for the same order.
ASSERT (
    NOT EXISTS (
        SELECT order_id
        FROM latest_candidates
        GROUP BY order_id
        HAVING COUNT(
            DISTINCT TO_JSON_STRING(
                STRUCT(
                    customer_id,
                    order_date,
                    quantity,
                    unit_price,
                    status
                )
            )
        ) > 1
    )
) AS 'Conflicting latest order versions: investigate before publishing';


-- Collapse identical business versions to one source row per order.
CREATE TEMP TABLE merge_source AS
SELECT
    order_id,
    customer_id,
    order_date,
    updated_at,
    quantity,
    unit_price,
    status
FROM latest_candidates
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY order_id
    ORDER BY
        ingested_at DESC,
        run_id DESC,
        source_record_number ASC
) = 1;


MERGE `vk-retail-lab.retail_analytics.orders_current` AS target
USING merge_source AS source
ON target.order_id = source.order_id

-- Existing order: apply only a newer source version.
WHEN MATCHED
    AND source.updated_at > target.updated_at
THEN UPDATE SET
    customer_id = source.customer_id,
    order_date = source.order_date,
    updated_at = source.updated_at,
    quantity = source.quantity,
    unit_price = source.unit_price,
    status = source.status

-- New order: insert it.
WHEN NOT MATCHED THEN
INSERT (
    order_id,
    customer_id,
    order_date,
    updated_at,
    quantity,
    unit_price,
    status
)
VALUES (
    source.order_id,
    source.customer_id,
    source.order_date,
    source.updated_at,
    source.quantity,
    source.unit_price,
    source.status
);