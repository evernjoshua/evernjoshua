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
| Avg Credit Line | `ACTIVECREDITLINE` / `ACTIVEACCOUNTINDICATOR` |
| Booked Accounts | `NEWACCOUNTS` |

Only MOB 12, 24 and 36 are kept, as Yr 1, Yr 2 and Yr 3. `ACCOUNT` and
`ANNUALFEEGROUP` are ignored. Names are matched ignoring case, spaces,
underscores and punctuation.

## The extract's grain, and the credit score

The file is **one row per score point**: several rows share a vintage, band,
fee and credit line and differ only by `APPLICATIONCREDITSCORE`. Summing them
is what produces a band-level figure, which is the grain the heat map works
at.

Two consequences:

- A score cannot be summed, so it is carried as an **account-weighted
  average** (`Avg Application Credit Score`) rather than being dropped. Put
  `AppScore` in `by=` to keep score points as separate rows instead.
- Anything that walks across MOB - a running total, a running mean, the
  cumulative-or-monthly test - groups by **score point**, not by cohort.
  Grouping by cohort interleaves several rising series and reads them as a
  zigzag, which made a cumulative file look monthly.

`aggregate` reports every column the grouping collapses, so nothing leaves
quietly.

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
