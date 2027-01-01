CREATE OR REPLACE TABLE
    `vk-retail-lab.retail_analytics.daily_sales`
PARTITION BY order_date
AS
SELECT
    order_date,
    COUNT(*) AS total_orders,
    COUNTIF(status = 'DELIVERED') AS delivered_orders,
    COUNTIF(status = 'CANCELLED') AS cancelled_orders,
    SUM(
        CASE
            WHEN status = 'DELIVERED'
                THEN quantity * unit_price
            ELSE NUMERIC '0'
        END
    ) AS delivered_sales_inr
FROM `vk-retail-lab.retail_analytics.orders_current`
GROUP BY order_date;