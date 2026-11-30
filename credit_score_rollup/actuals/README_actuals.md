# Actuals for the segment heat map

`../05_actuals.ipynb` is self-contained - open it where the extract is and run
the cells in order. `read_actuals.py` is the same code as a module, with
`test_read_actuals.py` exercising it.

## The measures

| measure | how |
| --- | --- |
| Unit Charge-Off Rate | cumulative `NET_UNIT_CO` / booked accounts less unwinds |
| Dollar Charge-Off Rate | cumulative `NET_DOLLAR_CO_BEFORE_RECOV` / average `ENDINGRECEIVABLE` |
| ROA | (cumulative `CF_PRETAXINCOME` / average receivables) / MOB x 12 |
| Booked Accounts | `NEWACCOUNTS` |

Only MOB 12, 24 and 36 are kept, as Yr 1, Yr 2 and Yr 3.

**Avg. Credit Line is not available.** It needs `ACTIVECREDITLINE`, which the
trimmed extract no longer carries. `coverage()` says so on every run, and the
heat map will have to leave that column's Actual blank. Names are matched ignoring case, spaces,
underscores and punctuation.

## The extract's grain

The cohort is `VINTAGE x VINTAGEDATE x VANTAGERANGE x FEE x
ORIGINALCREDITLINE`, which is the heat map's join key.

Several rows still share a cohort and MOB - they were the credit-score split
before that column was dropped - and `collapse_to_cohort` sums them **before**
anything walks across MOB. That leaves one clean month-on-month series per
cohort, which the running totals and the cumulative-or-monthly test need.

The order matters. Cumulating first reads the interleaved score-point rows as
a zigzag, which made a cumulative file look monthly and cumulate twice.
Summing flows and then cumulating gives the same answer as cumulating and
then summing, so nothing is lost by doing it this way round.

## The unit charge-off denominator

The numerator is a **cumulative** count of accounts that have charged off, so
the denominator has to be the population they came out of. `UNIT_CO_DENOMINATOR`:

| value | denominator | ceiling |
| --- | --- | --- |
| `boards` (default) | booked accounts less unwinds, fixed for the cohort's life | 100% |
| `exposed` | active accounts plus those already charged off | 100% |
| `active` | active accounts at that MOB | **none - passes 100%** |

`active` divides a running total by a shrinking stock: once more accounts have
charged off than are still active, the rate exceeds 100%. On a test cohort
with a 2.5% monthly hazard it reached **151%**, where `boards` gave 61%.
`boards` is also how a vintage unit charge-off rate is normally quoted, so it
matches the forecast the heat map compares against.

`add_rates` warns on any rate over 100%, and the notebook has a cell that
lists the offending rows. A **dollar** rate over 100% is not necessarily
wrong - cumulative dollars charged off can exceed the average balance over
three years on a revolving book - so that one is reported, not flagged.

## Cumulative or monthly

The extract may carry the flow columns either way, so `detect_cumulative`
works it out instead of assuming. Charge-offs can only accumulate, so a
cumulative charge-off column never falls as MOB rises - that is the test.

**Pre-tax income gets no vote.** A cumulative pre-tax figure falls in any
loss-making month, so monotonicity proves nothing about it; it follows
whatever the charge-off columns say, since they come out of the same pipeline.
Set `CUMULATIVE = True` or `False` to override.

## Average gross receivables

An average **to date**, so it needs months 1-11 to produce the Yr 1 figure.
The running mean is taken before the 12 / 24 / 36 rows are selected.

## No campaign column

The extract has no acquisition-segment column, so the whole file is one
campaign. If one appears, add its spelling to `ALIASES["Campaign"]` (or
`EXTRA_ALIASES` in the notebook) and it becomes a cohort key, which is what
the heat map would match a workbook tab on.

## Joining to the heat map

The output is one row per cohort per year, keyed on vantage range, annual fee
and credit line - the same three things the heat map's rows are split by.
