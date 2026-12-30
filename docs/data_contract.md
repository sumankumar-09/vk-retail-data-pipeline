# Orders data contract — version 1

## Record meaning

Each row represents a complete snapshot of one order.
All monetary values are in INR.

## File format

- UTF-8 CSV with a header.
- All seven columns are required.
- Column order may vary.
- Missing, repeated, or unexpected column names fail file validation.
- Structural CSV errors fail the file.
- Invalid field values reject the affected record.

## Fields

| Field | Type | Rules |
|---|---|---|
| order_id | String | Required; trim surrounding whitespace |
| customer_id | String | Required; trim surrounding whitespace |
| order_date | Date | Required; exact YYYY-MM-DD format; real calendar date |
| updated_at | Timestamp | Required; YYYY-MM-DDTHH:MM:SSZ format in UTC |
| quantity | Integer | Required; greater than zero |
| unit_price | Decimal | Required; nonnegative; at most two decimal places |
| status | String | Required; PLACED, SHIPPED, DELIVERED, or CANCELLED |

## Version handling

- order_id identifies an order.
- updated_at identifies the source version time.
- A newer version can replace an older current version.
- An older version must not overwrite a newer current version.
- Identical normalized records are exact duplicates.
- Same order_id and updated_at with different values are conflicts.

## Business handling

- CANCELLED is a valid status.
- Cancellation does not delete the order.
- Reporting rules determine whether an order contributes to sales.
- order_date must not be after the UTC date of updated_at.
- Missing orders from a later file do not imply deletion.

## Validation handling

- Preserve the original input file.
- Rejected records must include all applicable error reasons.
- File failures must be distinguished from record rejections.
- Validation and duplicate counts must be tracked separately.