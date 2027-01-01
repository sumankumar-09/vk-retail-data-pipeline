CREATE TABLE IF NOT EXISTS `vk-retail-lab.retail_ops.publish_guard`
(
    guard_id INT64 NOT NULL,
    touched_at TIMESTAMP NOT NULL
);

MERGE `vk-retail-lab.retail_ops.publish_guard` AS target
USING (SELECT 1 AS guard_id) AS source
ON target.guard_id = source.guard_id
WHEN NOT MATCHED THEN
    INSERT (guard_id, touched_at)
    VALUES (1, CURRENT_TIMESTAMP());