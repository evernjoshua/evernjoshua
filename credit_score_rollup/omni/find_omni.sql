-- ---------------------------------------------------------------------------
-- find_omni.sql - RUN THIS FIRST.
--
-- "Omni" could be spelled in any of three columns, and I will not guess. This
-- prints every value in each that contains "omni", with how many accounts sit
-- behind it, so you can see which column actually carries the product and copy
-- the exact spelling into omni_pnl.sql.
-- ---------------------------------------------------------------------------

SELECT 'product_name'       AS column_name, product_name        AS value, COUNT(*) AS accounts
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01'
  AND product_name ILIKE '%omni%'
GROUP BY 1, 2

UNION ALL
SELECT 'acquisition_segment', acquisition_segment, COUNT(*)
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01'
  AND acquisition_segment ILIKE '%omni%'
GROUP BY 1, 2

UNION ALL
SELECT 'acquisition_targeting_type', acquisition_targeting_type, COUNT(*)
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01'
  AND acquisition_targeting_type ILIKE '%omni%'
GROUP BY 1, 2

ORDER BY column_name, accounts DESC;


-- And the Credit Karma side, so you can see how Omni sits next to the rest of
-- Credit Karma - that is the benchmark the analysis compares against.
SELECT
    product_name,
    acquisition_segment,
    COUNT(*)                                   AS accounts,
    MIN(account_open_month_end)                AS first_vintage,
    MAX(account_open_month_end)                AS last_vintage
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01'
  AND acquisition_channel = 'Digital'
  AND (product_name ILIKE '%omni%' OR acquisition_segment ILIKE '%credit karma%')
GROUP BY 1, 2
ORDER BY accounts DESC;
