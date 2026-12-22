-- ---------------------------------------------------------------------------
-- find_omni.sql - RUN THIS FIRST.
--
-- Omni is a PRODUCT NAME, sold into two acquisition segments - Organic and
-- Credit Karma - and only those two matter. These three queries confirm that
-- before the analysis assumes it, and give you the exact spellings to put in
-- omni_pnl.sql.
-- ---------------------------------------------------------------------------

-- 1. WHERE DOES THE WORD "OMNI" LIVE? It should be in product_name and not in
--    acquisition_segment. If rows come back for acquisition_segment too, the
--    CASE in omni_pnl.sql needs rethinking.
SELECT 'product_name'               AS column_name, product_name        AS value, COUNT(*) AS accounts
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01' AND product_name ILIKE '%omni%'
GROUP BY 1, 2
UNION ALL
SELECT 'acquisition_segment', acquisition_segment, COUNT(*)
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01' AND acquisition_segment ILIKE '%omni%'
GROUP BY 1, 2
ORDER BY column_name, accounts DESC;


-- 2. OMNI BY SEGMENT, WITH ITS LAUNCH AND STOP DATES.
--    Expected: Organic Omni from 2026-03 and still open, Credit Karma Omni from
--    2025-08 to 2026-07 and closed. Anything in a third segment is a surprise
--    worth chasing before you go further.
SELECT
    product_name,
    acquisition_segment,
    COUNT(*)                        AS accounts,
    MIN(account_open_month_end)     AS first_vintage,
    MAX(account_open_month_end)     AS last_vintage,
    DATEDIFF(month, MAX(account_open_month_end), CURRENT_DATE())
                                    AS months_since_last_booking,
    DATEDIFF(month, MIN(account_open_month_end), CURRENT_DATE())
                                    AS max_months_on_book_available
FROM cstone_biz.profit.pti_fact_acquisition
WHERE account_open_month_end >= '2023-01-01'
  AND acquisition_channel = 'Digital'
  AND product_name ILIKE '%omni%'
GROUP BY 1, 2
ORDER BY accounts DESC;


-- 3. HOW MANY ACCOUNTS SIT BEHIND EACH MONTH ON BOOK.
--    This is the one that decides what the analysis can say. Organic Omni
--    started in March 2026, so there is no MOB 24 and there will not be for
--    another year - the read-across from Credit Karma Omni exists because of
--    this table, not as a shortcut.
SELECT
    CASE
        WHEN product_name ILIKE '%omni%' AND acquisition_segment ILIKE '%organic%'      THEN 'Organic Omni'
        WHEN product_name ILIKE '%omni%' AND acquisition_segment ILIKE '%credit karma%' THEN 'Credit Karma Omni'
        WHEN product_name ILIKE '%omni%'                                                THEN 'Omni - other segment'
    END                                                       AS product_group,
    acq.account_open_month_end                                AS vintage,
    COUNT(*)                                                  AS accounts,
    DATEDIFF(month, acq.account_open_month_end, CURRENT_DATE()) AS months_on_book_available
FROM cstone_biz.profit.pti_fact_acquisition acq
WHERE account_open_month_end >= '2023-01-01'
  AND acquisition_channel = 'Digital'
  AND product_name ILIKE '%omni%'
GROUP BY 1, 2
ORDER BY 1, 2;
