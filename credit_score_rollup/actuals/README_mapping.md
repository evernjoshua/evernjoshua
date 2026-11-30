# Mapping the actuals onto the heat map

`../07_actuals_mapping.ipynb` reads the segment names out of the actuals
macro, parses each one, and matches it to a tab in the forecast workbook.
`map_segments.py` is the same code as a module, with `test_map_segments.py`
running it over all 94 real segment names.

## Building the name

The actuals CSV carries no P&L name - it carries the parts, and the name is
those parts concatenated:

| ACQUISITIONSEGMENT | FEE | ORIGINALCREDITLINE | VANTAGERANGE | name |
| --- | --- | --- | --- | --- |
| Credit Karma | $39 | 500 | 640+ | `Credit Karma $39_$500 640+` |

Candidates are tried most specific first and the first real tab wins. When a
row matches something shorter than its own grain, its level-1 tab is missing
and it is being compared against the P&L one level up - the build lists those
separately rather than letting them pass as ordinary matches.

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

## The three levels

A P&L exists at three levels at once, each a roll-up of the one above:

| level | parts | example |
| --- | --- | --- |
| 1 `line` | segment, fee, credit line, band | `Credit Karma $75_$300 640+` |
| 2 `band` | segment, fee, band | `Credit Karma $75 640+` |
| 3 `all` | segment, fee, ALL | `Credit Karma $75_ALL` |

Level 2 sums the credit lines inside a band, level 3 sums the bands. The
default row order puts each roll-up directly under the rows it sums:

    line      Credit Karma $75_$300 640+
    line      Credit Karma $75_$400 640+
    line      Credit Karma $75_$500 640+
    band    Credit Karma $75 640+
    ...
    all   Credit Karma $75_ALL

Two rules keep it honest. A **band** row is written only where credit lines
sit under it - `MoneyLion $75 601-6` has none, so its level-1 name is already
the level-2 name and no second row is made. A **roll-up** row is written only
when the workbook really has that tab, so `TF 7599 DSP Rule` gets no `_ALL`
while `AMEX DCO $0` - a single P&L - keeps the one it has. The workbook
decides, not a rule about family size.

## Families

A family is **brand + fee**, which is where the `_ALL` roll-up sits. The 94
segments make 22 families.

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
