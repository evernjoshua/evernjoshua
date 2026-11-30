# Mapping the actuals onto the heat map

`../07_actuals_mapping.ipynb` reads the segment names out of the actuals
macro, parses each one, and matches it to a tab in the forecast workbook.
`map_segments.py` is the same code as a module, with `test_map_segments.py`
running it over all 94 real segment names.

## The naming convention

| segment | brand | fee | line | band |
| --- | --- | --- | --- | --- |
| `Credit Karma $75_$300 640+` | Credit Karma | $75 | 300 | 640+ |
| `MoneyLion $75 601-6` | MoneyLion | $75 | - | 601-6 |
| `Sunoco $0_$5000` | Sunoco | $0 | 5000 | - |
| `Organic Omni $10000 640+` | Organic Omni | - | 10000 | 640+ |
| `TF 7599 DSP Rule` | taken whole | - | - | - |

A name with **two** dollar figures is fee then credit line. With **one** it is
ambiguous, so the figure is read as a fee when it is one of `FEES`
(0, 39, 49, 75, 95, 99) or under $100, and as a credit line otherwise - which
is what keeps `MoneyLion $75` a fee and `Organic Omni $10000` a line.

Matching ignores case, spaces, underscores and dollar signs, so
`CREDIT  karma $39_$300  640+` finds `Credit Karma $39_$300 640+`.

## Families

A family is **brand + fee**, which is where the `_ALL` roll-up sits. The 94
segments make 22 families, and each becomes one group in the heat map: its
individual P&Ls, then the roll-up row below them.

Brands that differ only by a suffix stay apart - `Credit Karma` /
`CK Frontier`, `MoneyLion` / `MoneyLion DCO`, `AMEX DCO $75` / `AMEX DCO $0`.

## Metric columns

Headers like `Last Month YR1 Unit C/O` are read into three parts: which
version (`Last Month` to Prior, `New Month` to Curr, `Actual` to Act), which
year, and which measure. Anything unreadable is listed rather than guessed.

## Output

`segment_mapping.csv` - one row per P&L plus a roll-up row per family, with
the tab each matched to. Blank tabs are the ones to fix, by hand or through
`TAB_ALIASES`.
