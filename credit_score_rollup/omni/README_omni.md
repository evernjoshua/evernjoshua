# Can Organic Omni be made profitable?

## What we know going in

| | |
| --- | --- |
| Omni is a **product name** | sold into two acquisition segments, and only those two matter |
| **Organic Omni** | first vintage **March 2026**, still running - the one we care about |
| **Credit Karma Omni** | **August 2025 to July 2026**, stopped - same product, already run |

## The problem that creates, and the method that answers it

Organic Omni is months old. There is no month on book 24 and there will not be
for another year, so a lifetime profitability number cannot be read off it.
Anyone who hands you one has made it up.

**So the analysis has two legs, and they answer different questions.**

1. **Like for like at month on book 4.** Organic Omni's first four months against
   Credit Karma Omni's *own* first four months. Same product, same window.
   Answers *is it starting better or worse than the version we already ran?*
   **Nothing is assumed.**
2. **Read across to maturity.** Credit Karma Omni is finished, so its MOB 4 to
   MOB N development is an **observed curve, not a forecast**. Carry Organic Omni
   forward on it. Answers *if it develops like the last one, where does it land?*
   **This is an assumption**, and it is labelled as one everywhere it appears.

**Why MOB 4 alone would mislead you, in both directions at once.** The one-time
booking cost is fully in by month 4, but most of the losses have not arrived. A
MOB 4 P&L is therefore too harsh on acquisition cost and far too kind on credit.
Step 3 of the notebook *measures* that distortion off Credit Karma Omni rather
than asserting it - on the demo data only 20% of the provision that eventually
landed had landed by month 4, while the booking cost was already 100% in.

## The files

| file | what it is |
| --- | --- |
| `find_omni.sql` | **run first** - confirms Omni sits in two segments, and prints the launch and stop dates and the MOB depth available |
| `omni_pnl.sql` | the extract. The BAU VCR query with four changes, each marked |
| `omni_model.py` | the analysis. No model fitting, nothing to tune |
| `09_omni_profitability.ipynb` | the walkthrough, in the order you would present it |
| `test_omni_model.py` | 15 tests on numbers you can check by hand |
| `make_demo_extract.py` | fake data with the real launch dates, so it runs before you have the CSV |

```
# 1. run find_omni.sql, put your exact spellings in omni_pnl.sql
# 2. run omni_pnl.sql in Snowflake, download as omni_pnl.csv
# 3. open 09_omni_profitability.ipynb and run it

# or see it work on fake data first:
python3 make_demo_extract.py && python3 test_omni_model.py
```

## The best way to do this, and why

**Not a regression.** "Which attributes make it profitable" tempts you to fit
something. Don't. With one small product and nine vintages a model fits noise,
and nobody in the room could check it. Everything here is division.

**Per booked account, always.** Organic Omni is small. In raw dollars the answer
to every question is "it's small". Per account asks whether an account is worth
having, which is the decision in front of you.

**Two kinds of lever, kept apart.** This is the part that makes or breaks the
meeting.

| | **mix levers** | **rate levers** |
| --- | --- | --- |
| examples | retained / non-retained, vantage band, credit line, fee, network | cost of funds, provision, revenue yield, servicing, CPA |
| what we do | **re-weight** what those accounts actually earned | **flex** the number and see |
| assumption | that you could book more of them without the economics changing | the whole thing is an assumption |
| strength | observed - this already happened | only as good as the case for the number |

## What each function does

**`mob_cover()` / `deepest_mob()` - what the data can be asked.** Each `MOBn`
column is the share of a product's booked accounts whose vintage has lived that
long. A zero means the question cannot be asked of that product at all.
`deepest_mob` then trades depth against how much of the book is left, so the
read-across does not quietly become "the oldest vintage".

**`cumulative()` - one row per cohort.** Flows (charge-offs, revenue, expenses,
fees) are added up from month on book 1. Balances (receivables, active counts,
buckets) are taken *as at* the month. Adding a balance across months would be
meaningless - that is the one trap in the file, and a test guards it.

**`pnl()` - the sign-off P&L, per account.** The same lines as the sign-off P&L,
each naming its VCR column. Read it top to bottom and it adds to Pre-Tax Income.

**`development()` / `project()` - the read-across.** Two readings of the same
movement: `ratio` multiplies each line by how much it grew, `delta` adds the
dollars it gained. They disagree when the two products run at different scale,
and **the gap between them is the honest width of the answer**. A single number
there would be false precision. A test proves the arithmetic by projecting
Credit Karma Omni onto its own curve and checking it lands on itself to the cent.

**`breakeven()` - what each line alone would have to become.** One sentence:
*Pre-Tax Income is short by the gap, so an expense line has to fall by the gap,
or a revenue line has to rise by it - that line and nothing else.* The useful
column is `Feasible`: an expense line smaller than the gap cannot close it even
at zero. **That is a finding, not a failure** - it tells you which arguments are
not worth having.

**`grid()` - every combination.** `Levers moved` is the column to argue from: a
plan that needs one lever is a plan, a plan that needs four is a wish.

## Presenting it

**Give the two numbers separately and say which is which.** The month-4 figure is
observed; the projection is assumed. Someone will quote whichever helps their
case, so label them on the slide.

**Lead with steps 2 and 6, not step 7.** Step 2 is like-for-like against a
product we actually ran; step 6 is what the accounts already did. Both are
evidence. Step 7 is a hypothesis, and an audience that hears hypotheses first
will spend the meeting on them.

**Four things to say before anyone asks.**

1. **Organic Omni is four months old.** Nothing here is a lifetime number, and
   the read-across month is not lifetime either - neither product has run three
   years.
2. **The read-across assumes the organic channel develops like the Credit Karma
   channel.** Same product, different channel. That is the main thing that could
   be wrong, which is part of why step 4 gives a range rather than a point.
3. **CPA is excluded** unless you fill in `CPA_PER_ACCOUNT`. The VCR carries no
   marketing cost, so this is a best case.
4. **Provision is not a charge-off.** On a four-month-old book most of the credit
   story has not happened. The notebook prints the ratio.

**And one honest possibility.** If the projection straddles zero and the mix
levers are small, the correct answer may be *we cannot tell yet, and the next
decision point is month 12*. That is a legitimate finding - and Credit Karma Omni
being stopped in July 2026 means someone has made a call like it before.

## What this cannot tell you

It re-weights and flexes what already happened. It does not know whether a
cheaper funding rate is available, whether retained volume can be bought at all,
or how a higher annual fee would change who applies. Those are the arguments this
is meant to **frame**, not settle.

## The four changes to the BAU query

`omni_pnl.sql` is `../snowflake/vcr_base.sql` with these and nothing else, each
marked `CHANGE n of 4` in the file so anyone can diff it:

1. **The reporting window widens** from 2026-01-01..2026-09-30 to
   2023-01-01..2026-12-31. A cumulative figure needs every month from the
   account's first, so a nine-month window cannot produce one.
2. **Every account is labelled by product and segment** - Organic Omni, Credit
   Karma Omni, and the two non-Omni segments alongside as benchmarks. Anything
   Omni in a third segment comes back as a visible `Omni - other segment` row
   rather than a silent `ELSE`, because if that rule is wrong the analysis needs
   to know.
3. **`ProductGroup` and `Retained` become dimensions.** Retained was
   `SUM(acq.retained_flag)` in the BAU query, which cannot answer the
   retained-versus-non-retained question because it mixes them in one row.
   `AccountNumber` is dropped - it only holds 'First Account' or null.
4. **Those two join the GROUP BY.**

The cumulating, the P&L, the read-across and the levers are all in Python,
deliberately, so the query stays recognisable to anyone who knows the BAU one.
