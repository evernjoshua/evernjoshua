# Actuals for the segment heat map

`../05_actuals.ipynb` is self-contained - open it where the extract is and run
the cells in order. `read_actuals.py` is the same code as a module, with
`test_read_actuals.py` exercising it.

## The measures

| measure | how |
| --- | --- |
| Unit Charge-Off Rate | cumulative `NET_UNIT_CO` / `ACTIVEACCOUNTINDICATOR` |
| Dollar Charge-Off Rate | cumulative `NET_DOLLAR_CO_BEFORE_RECOV` / average `ENDINGRECEIVABLE` |
| ROA | (cumulative `CF_PRETAXINCOME` / average receivables) / MOB x 12 |
| Avg Credit Line | `ACTIVECREDITLINE` / `ACTIVEACCOUNTINDICATOR` |
| Booked Accounts | `NEWACCOUNTS` |

Only MOB 12, 24 and 36 are kept, as Yr 1, Yr 2 and Yr 3. `ACCOUNT` and
`ANNUALFEEGROUP` are ignored. Names are matched ignoring case, spaces,
underscores and punctuation.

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
