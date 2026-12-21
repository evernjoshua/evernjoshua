# Can Omni be made profitable?

Five files. The SQL is the BAU VCR query with four marked changes, and the
Python is arithmetic you can read out loud.

| file | what it is |
| --- | --- |
| `find_omni.sql` | **run first** - what "Omni" is actually spelled as in your data |
| `omni_pnl.sql` | the extract. The BAU VCR query with four changes, each marked |
| `omni_model.py` | the analysis. Four functions, no model fitting, nothing to tune |
| `09_omni_profitability.ipynb` | the walkthrough, in the order you would present it |
| `test_omni_model.py` | the arithmetic, checked against numbers you can do by hand |
| `make_demo_extract.py` | fake data, so the notebook runs before you have the CSV |

```
# 1. find the real spelling, and put it in omni_pnl.sql
# 2. run omni_pnl.sql in Snowflake, download as omni_pnl.csv
# 3. open 09_omni_profitability.ipynb and run it

# or, to see it work on fake data first:
python3 make_demo_extract.py && python3 test_omni_model.py
```

## The best way to do this, and why

**Not a regression.** The temptation with "which attributes make it profitable"
is to fit something. Don't. With one small product and a handful of cohorts a
model would fit noise, and more to the point nobody in the room could check it.
Everything here is division.

**Per booked account, always.** Omni is small. In raw dollars the answer to
every question is "it's small". Dollars per booked account asks whether an
account is worth having, which is the decision actually in front of you.

**Two kinds of lever, kept apart.** This is the part that makes or breaks the
meeting.

| | **mix levers** | **rate levers** |
| --- | --- | --- |
| examples | retained / non-retained, vantage band, credit line, annual fee, network | cost of funds, provision, revenue yield, servicing, CPA |
| what we do | **re-weight** what those accounts actually earned | **flex** the number and see |
| assumption | that you could book more of them without the economics changing | the whole thing is an assumption |
| strength | observed - this already happened | only as good as the case for the number |

A mix finding says *accounts like these already pay*. A rate finding says *only
if this changes*. Lead with the first one. An audience that hears assumptions
first will spend the whole meeting on them.

## The four steps

**1. `cumulative()` - one row per cohort.** Flows (charge-offs, revenue,
expenses, fees) are added up from month on book 1. Balances (receivables,
active counts, buckets) are taken *as at* the month. Adding a balance across
months would be meaningless - that is the one trap in this file, and it is
guarded by a test.

**2. `pnl()` - the sign-off P&L, per account.** The same lines as the sign-off
P&L, each naming its VCR column. Read it top to bottom and it adds to Pre-Tax
Income.

**3. `breakeven()` - what each line alone would have to become.** One sentence
of arithmetic: *Pre-Tax Income is short by the gap, so an expense line has to
fall by the gap, or a revenue line has to rise by it - that line and nothing
else.*

The useful column is `Feasible`. An expense line smaller than the gap cannot
close it even if it went to zero. **That is a finding, not a failure.** It tells
you which arguments are not worth having.

**4. `grid()` - every combination.** Pick the two or three lines at the top of
the tornado, give each a few settings, look at all of them. `Levers moved` is
the column to argue from: a plan that needs one lever is a plan, a plan that
needs four is a wish.

## Three things to say before anyone asks

1. **Seasoning.** A figure cumulative to month 24 needs all 24 months. Only
   vintages that got there are in the P&L; the notebook prints how many that
   leaves. If it is a small part of Omni then the honest answer is *too early to
   tell*, and that is a finding too. Judging a nine-month-old cohort at MOB 24
   gives it a full year of revenue against a partial year of losses, which
   flatters it - this is the most common way an analysis like this goes wrong.

2. **CPA.** The VCR carries no marketing cost. With `CPA_PER_ACCOUNT = 0` this
   is a **pre-marketing P&L**, so it is a best case. Put the real acquisition
   cost in before anyone signs anything.

3. **Provision is not a charge-off.** Pre-Tax Income uses provision, an estimate
   of losses still to come. The notebook prints it next to the charge-offs
   actually taken. Running well above them means part of the loss is a forecast,
   and a forecast can be argued with.

## What this cannot tell you

It re-weights and flexes what already happened. It does not know whether a
cheaper funding rate is available, whether retained volume can be bought at all,
or how a higher annual fee would change who applies. Those are the arguments
this is meant to **frame**, not settle.

## The four changes to the BAU query

`omni_pnl.sql` is `../snowflake/vcr_base.sql` with these and nothing else, each
marked `CHANGE n of 4` in the file so anyone can diff it:

1. **The reporting window widens** from 2026-01-01..2026-09-30 to
   2023-01-01..2026-12-31. A cumulative figure needs every month from the
   account's first, so a nine-month window cannot produce one.
2. **Every account is labelled** Omni / Credit Karma (non-Omni) / Other Digital.
   A loss only means something next to a comparable that makes money.
3. **`ProductGroup` and `Retained` become dimensions.** Retained was
   `SUM(acq.retained_flag)` in the BAU query, which cannot answer the
   retained-versus-non-retained question because it mixes them in one row.
   `AccountNumber` is dropped - it only holds 'First Account' or null.
4. **Those two join the GROUP BY.**

The cumulating, the P&L and the levers are all in Python, deliberately, so this
file stays recognisable to anyone who knows the BAU query.
