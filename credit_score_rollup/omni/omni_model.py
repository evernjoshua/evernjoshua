"""
omni_model.py - can Omni be made profitable, and what would it take?

The whole analysis is arithmetic on the VCR extract. There is no model fitting,
no regression and nothing to tune, so every number on every chart can be traced
back to a column in omni_pnl.sql. That is deliberate: the point of this file is
that you can explain it.

FOUR STEPS, four functions:

    1. cumulative()   one row per cohort, flows added up, balances taken as at
    2. pnl()          the sign-off P&L, in dollars per booked account
    3. breakeven()    what each line ALONE would have to become to reach zero
    4. grid()         every combination of levers, and which ones clear zero

THE ONE IDEA WORTH SAYING OUT LOUD
    Everything is expressed as DOLLARS PER BOOKED ACCOUNT. Omni is small, so raw
    dollars just say "small". Per account says whether each account is worth
    having, which is the actual question.

TWO KINDS OF LEVER, AND THEY ARE NOT THE SAME
    MIX levers   - retained vs non-retained, vantage band, credit line, fee.
                   These are OBSERVED. We do not assume anything: we re-weight
                   the economics those accounts actually delivered. Use mix().
    RATE levers  - cost of funds, charge-offs, annual fee, servicing, CPA.
                   These are ASSUMED. We move the number and see. Use grid().
    Keeping them apart is what makes the answer defensible. A mix result says
    "accounts like these already pay"; a rate result says "only if this changes".
"""

import itertools
import pandas as pd


# =========================================================================== #
#  THE P&L - the same lines as the sign-off P&L, each naming its VCR column    #
# =========================================================================== #

GROSS_REVENUE = "GrossRevenue"
PROVISION     = "ProvisionExpense"

# Expense lines: (what to call it, which column(s) to add up)
EXPENSE_LINES = [
    ("Customer Service",            ["CustomerServiceExpense"]),
    ("Collections (Pre-Call 5-30)", ["CollectionsExpensePreCalland530"]),
    ("Collections (60+)",           ["CollectionsExpense60Plus"]),
    ("Systems",                     ["SystemsExpense"]),
    ("Credit Protection Expense",   ["CreditProtectionExpense"]),
    ("Other Overhead",              ["OtherOverheadExpense"]),
    ("Cost of Funds",               ["CostofFundsExpense"]),
    ("One Time Booking Expense",    ["OneTimeBookingExpense"]),
    ("Recovery Expense",            ["RecoveryExpense"]),
    ("Fraud Loss",                  ["FraudGrossAmount88", "FraudNetAmount52"]),
]

# The VCR has no marketing cost in it. Set this per booked account and it is
# subtracted like any other expense; leave it at 0.0 and the P&L is pre-CPA.
CPA_PER_ACCOUNT = 0.0

BOARDS      = "NewAccounts"          # booked accounts - MOB 1, as agreed
RECEIVABLE  = "EndingReceivable"

# Balances. Everything else numeric is a thing that HAPPENS in a month, so it is
# added up from MOB 1; a balance is taken AS AT the MOB instead. Adding a
# balance across months would be meaningless, which is the one trap here.
STOCKS = {
    "EndingReceivable", "PrincipalReceivable", "ActiveCreditLine",
    "ActiveAccountIndicator", "InactiveAccountIndicator",
    "ReserveBalGrossAmount2", "ReserveBalGrossAmount4", "RequiredReserves",
    "ACE2Score", "ACE4Score", "Vantage3score",
    "ACE2ScoreIndicator", "ACE4ScoreIndicator", "Vantage3ScoreIndicator",
    "apr2",
} | {f"Bucket{b}{s}" for b in (0, 5, 30, 60, 90, 120, 150, 180)
                     for s in ("Count", "Amount", "PrincipalAmount")}

# The columns that describe a cohort rather than measure it.
DIMENSIONS = [
    "ProductGroup", "Retained", "Vintage", "VintageDate", "Branding",
    "Acquisitions", "Association", "AcqSource", "Subchannel",
    "AnnualFeeGroup", "Fee", "OriginalCreditLine", "VantageRange",
]
MOB = "MonthsOnBooks"


# =========================================================================== #
#  STEP 1 - one row per cohort, at the month on book you care about            #
# =========================================================================== #

def load(path):
    """Read the extract omni_pnl.sql wrote."""
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    return df


def cumulative(df, mob, by):
    """Collapse to one row per `by` group, as at month on book `mob`.

    Flows (charge-offs, revenue, expenses, fees) are ADDED UP from MOB 1 to
    `mob`, because they happen in a month. Balances (receivables, active counts,
    buckets) are taken AS AT `mob`. Booked accounts come from MOB 1.
    """
    numeric = [c for c in df.columns
               if c not in DIMENSIONS + [MOB] and pd.api.types.is_numeric_dtype(df[c])]
    flows  = [c for c in numeric if c not in STOCKS]
    stocks = [c for c in numeric if c in STOCKS]

    cum  = df[df[MOB] <= mob].groupby(by, dropna=False)[flows].sum()
    asat = df[df[MOB] == mob].groupby(by, dropna=False)[stocks].sum()

    # Booked accounts: MOB 1 only, so months 2..mob do not add to the count.
    boards = (df[df[MOB] == 1].groupby(by, dropna=False)[BOARDS].sum()
                .rename("BookedAccounts"))

    # Average receivable over the life so far - the denominator ROA needs.
    # Two steps, and the order matters: ADD the balance up across the rows of a
    # month first, THEN average over the months. Averaging the rows directly
    # would give the mean balance of a ROW, which is a different thing
    # entirely - with one row per vintage and band it comes out many times too
    # small and ROA reads in the hundreds of per cent.
    per_month = df[df[MOB] <= mob].groupby(by + [MOB], dropna=False)[RECEIVABLE].sum()
    avg_rec = per_month.groupby(level=list(range(len(by)))).mean().rename("AvgReceivable")

    out = cum.join(asat, how="left").join(boards, how="left").join(avg_rec, how="left")
    out["MOB"] = mob
    return out.reset_index()


# =========================================================================== #
#  STEP 2 - the P&L, in dollars per booked account                             #
# =========================================================================== #

def pnl(row, cpa_per_account=CPA_PER_ACCOUNT):
    """The P&L for one cohort row, per booked account.

    Returns a table of lines. Read it top to bottom and it adds to Pre-Tax
    Income, which is the number the whole analysis turns on.
    """
    n = float(row["BookedAccounts"])
    if not n:
        raise ValueError("no booked accounts in this cohort - nothing to divide by")

    def per_acct(cols):
        return sum(float(row.get(c, 0.0) or 0.0) for c in cols) / n

    lines = [("Total Gross Revenues", per_acct([GROSS_REVENUE]), "revenue")]
    lines.append(("(Provision for Loan Loss)", per_acct([PROVISION]), "expense"))
    for name, cols in EXPENSE_LINES:
        lines.append((f"({name})", per_acct(cols), "expense"))
    if cpa_per_account:
        lines.append(("(CPA / Marketing)", float(cpa_per_account), "expense"))

    out = pd.DataFrame(lines, columns=["Line", "PerAccount", "Kind"])

    # Pre-Tax Income = revenue less every expense line. One subtraction.
    revenue  = out.loc[out.Kind == "revenue", "PerAccount"].sum()
    expenses = out.loc[out.Kind == "expense", "PerAccount"].sum()
    out.attrs["pti_per_account"] = revenue - expenses
    out.attrs["booked_accounts"] = n
    out.attrs["avg_receivable_per_account"] = float(row.get("AvgReceivable", 0.0) or 0.0) / n
    out.attrs["mob"] = int(row.get("MOB", 0))
    return out


def pti(lines):
    """The bottom line of a pnl() table. Positive means it pays."""
    return lines.attrs["pti_per_account"]


def roa_annualised(lines):
    """Cumulative ROA, annualised - PTI over average receivable, per the spec."""
    rec, mob = lines.attrs["avg_receivable_per_account"], lines.attrs["mob"]
    if not rec or not mob:
        return float("nan")
    return (pti(lines) / rec) / mob * 12


def show(lines):
    """The P&L as you would paste it into a deck."""
    t = lines[["Line", "PerAccount"]].copy()
    t.loc[len(t)] = ["= PRE-TAX INCOME per account", pti(lines)]
    t["PerAccount"] = t["PerAccount"].map(lambda v: f"${v:,.2f}")
    return t


# =========================================================================== #
#  STEP 3 - break-even: what each line ALONE would have to become              #
# =========================================================================== #

def breakeven(lines):
    """For every line, the value that would put Pre-Tax Income at exactly zero.

    THE ARITHMETIC, in one sentence: Pre-Tax Income is short by `gap` dollars an
    account, so an expense line has to fall by `gap`, or a revenue line has to
    rise by `gap` - that line and nothing else.

    The useful column is `Feasible`. An expense line smaller than the gap cannot
    close it even if it went to zero, so the answer there is "not on its own",
    and that is the finding, not a failure of the method.
    """
    gap = -pti(lines)                       # dollars an account we are short
    rows = []
    for _, r in lines.iterrows():
        cur = r.PerAccount
        if r.Kind == "expense":
            needed, direction = cur - gap, "cut"
        else:
            needed, direction = cur + gap, "grow"
        change = needed - cur
        rows.append(dict(
            Line=r.Line, Kind=r.Kind, Direction=direction,
            Now=cur, Needed=needed, Change=change,
            PctChange=(change / cur * 100) if cur else float("nan"),
            Feasible=("already there" if gap <= 0 else
                      "yes" if (r.Kind == "revenue" or needed >= 0) else
                      "not on its own - too small"),
        ))
    out = pd.DataFrame(rows)
    out.attrs["gap"] = gap
    return out.sort_values("PctChange", key=abs)


# =========================================================================== #
#  STEP 4 - levers, and every combination of them                              #
# =========================================================================== #

def apply_levers(lines, changes):
    """Move one or more lines by a fraction and return the new Pre-Tax Income.

    `changes` reads the way you would say it: {"Cost of Funds": -0.25} means
    cost of funds is a quarter cheaper. +0.10 on a revenue line means ten per
    cent more of it. A name matches if it appears in the line, so "Cost of
    Funds" finds "(Cost of Funds)".
    """
    total = 0.0
    for _, r in lines.iterrows():
        factor = 1.0
        for name, pct in changes.items():
            if name.lower() in r.Line.lower():
                factor += pct
        value = r.PerAccount * factor
        total += value if r.Kind == "revenue" else -value
    return total


def grid(lines, levers):
    """Every combination of the lever settings, with the Pre-Tax Income it gives.

    `levers` is {line name: [fractions to try]}, e.g.
        {"Cost of Funds": [0, -0.25, -0.50], "Provision": [0, -0.20]}
    Six rows out, one per combination, sorted best first. `ClearsZero` is the
    column the meeting is about.
    """
    names = list(levers)
    rows = []
    for combo in itertools.product(*(levers[n] for n in names)):
        changes = dict(zip(names, combo))
        p = apply_levers(lines, changes)
        row = {n: f"{changes[n]:+.0%}" for n in names}
        row["Levers moved"] = sum(1 for v in combo if v)
        row["PTI per account"] = p
        row["ClearsZero"] = p >= 0
        rows.append(row)
    return (pd.DataFrame(rows)
              .sort_values(["ClearsZero", "Levers moved", "PTI per account"],
                           ascending=[False, True, False])
              .reset_index(drop=True))


def smallest_wins(grid_table, n=5):
    """The cheapest ways to get to profitable: fewest levers moved, then least."""
    won = grid_table[grid_table.ClearsZero]
    return won.head(n)


def tornado(lines, pct=0.10):
    """Move every line by the same amount and rank what it does to the bottom
    line. This is the 'what matters most' chart - the biggest bars are the only
    levers worth arguing about."""
    base = pti(lines)
    rows = []
    for _, r in lines.iterrows():
        rows.append(dict(
            Line=r.Line, Now=r.PerAccount,
            Better=apply_levers(lines, {r.Line: -pct if r.Kind == "expense" else pct}) - base,
            Worse=apply_levers(lines, {r.Line: pct if r.Kind == "expense" else -pct}) - base,
        ))
    out = pd.DataFrame(rows)
    out["Swing"] = out.Better.abs() + out.Worse.abs()
    return out.sort_values("Swing", ascending=False).reset_index(drop=True)


# =========================================================================== #
#  MIX - the levers you do not have to assume anything about                    #
# =========================================================================== #

def by_attribute(cum, attribute, cpa_per_account=CPA_PER_ACCOUNT):
    """Pre-Tax Income per account for each value of one attribute.

    This is the retained-versus-non-retained question, and the vantage band and
    credit line questions, answered from what those accounts actually did. No
    assumption is involved, which is why it is the strongest evidence here.
    """
    rows = []
    for value, part in cum.groupby(attribute, dropna=False):
        one = part.sum(numeric_only=True)
        if not one.get("BookedAccounts"):
            continue
        one["MOB"] = part["MOB"].iloc[0]
        p = pnl(one, cpa_per_account)
        rows.append(dict(**{attribute: value},
                         BookedAccounts=int(one["BookedAccounts"]),
                         Share=0.0,
                         PTIPerAccount=pti(p),
                         ROAAnnualised=roa_annualised(p)))
    out = pd.DataFrame(rows)
    out["Share"] = out.BookedAccounts / out.BookedAccounts.sum()
    out["PTIContribution"] = out.Share * out.PTIPerAccount
    return out.sort_values("PTIPerAccount", ascending=False).reset_index(drop=True)


def mix(table, attribute, target_shares):
    """Re-weight the actual per-account economics onto a different mix.

    "What if it were all retained" is target_shares={"Retained": 1.0}. The
    result is the blend: sum of each group's own Pre-Tax Income per account,
    weighted by the share you asked for.

    THE ASSUMPTION, state it when you present this: that you could book more of
    these accounts without their economics changing. A group that is small
    today is small for a reason, and volume often brings a worse version of it.
    """
    shares = pd.Series(target_shares, dtype=float)
    shares = shares / shares.sum()
    per = table.set_index(attribute).PTIPerAccount
    missing = [k for k in shares.index if k not in per.index]
    if missing:
        raise KeyError(f"no actuals for {missing} - cannot re-weight onto a group "
                       f"that booked nothing. Available: {list(per.index)}")
    return float((shares * per.reindex(shares.index)).sum())


# =========================================================================== #
#  SEASONING - what the data can and cannot be asked                           #
# =========================================================================== #

def mob_cover(df, by="ProductGroup", checkpoints=(4, 6, 12, 18, 24, 36)):
    """How deep each product can actually be judged.

    A cohort can only be read at month on book 24 if it has LIVED 24 months.
    Organic Omni opened in March 2026, so it has not, and no amount of method
    gets round that. Each MOBn column is the share of booked accounts whose
    vintage reaches that month - read it before anything else, because it sets
    what the analysis is allowed to claim.
    """
    v = df.groupby([by, "Vintage"]).agg(MaxMOB=(MOB, "max")).reset_index()
    b = (df[df[MOB] == 1].groupby([by, "Vintage"])[BOARDS].sum()
           .rename("Boards").reset_index())
    v = v.merge(b, on=[by, "Vintage"], how="left").fillna({"Boards": 0})

    rows = []
    for group, part in v.groupby(by):
        total = part.Boards.sum()
        row = {by: group, "Vintages": len(part), "BookedAccounts": total,
               "FirstVintage": part.Vintage.min(), "LastVintage": part.Vintage.max(),
               "DeepestMOB": int(part.MaxMOB.max())}
        for m in checkpoints:
            row[f"MOB{m}"] = (part.loc[part.MaxMOB >= m, "Boards"].sum() / total
                              if total else 0.0)
        rows.append(row)
    return pd.DataFrame(rows).sort_values("BookedAccounts", ascending=False)


def deepest_mob(df, group, by="ProductGroup", min_share=0.5):
    """The deepest month on book at which at least `min_share` of a product's
    booked accounts can still be seen. Going deeper than this reads a handful of
    the oldest vintages and calls it the product."""
    part = df[df[by] == group]
    if part.empty:
        return 0
    v = part.groupby("Vintage").agg(MaxMOB=(MOB, "max"))
    b = part[part[MOB] == 1].groupby("Vintage")[BOARDS].sum().rename("Boards")
    v = v.join(b).fillna({"Boards": 0})
    total = v.Boards.sum()
    if not total:
        return 0
    ok = [m for m in range(1, int(v.MaxMOB.max()) + 1)
          if v.loc[v.MaxMOB >= m, "Boards"].sum() / total >= min_share]
    return max(ok) if ok else 0


# =========================================================================== #
#  READ-ACROSS - borrowing seasoning from a product that already ran           #
# =========================================================================== #

def development(early, mature):
    """How an older product's P&L moved between two months on book.

    Credit Karma Omni ran from August 2025 to July 2026, so its accounts have
    the seasoning Organic Omni cannot have yet. This measures, line by line,
    what happened to it between the early month and the mature one - and that
    is an OBSERVED curve, not a forecast, because that product is finished.

    Two readings of the same movement, and they are both here on purpose:
        Ratio - the line multiplied by this much
        Delta - the line gained this many dollars an account
    They disagree when the two products run at different scale, and the gap
    between them is the honest width of the answer. Do not pick one quietly.
    """
    e = early.set_index("Line").PerAccount
    m = mature.set_index("Line").PerAccount
    t = pd.DataFrame({"Early": e, "Mature": m.reindex(e.index)}).fillna(0.0)
    t["Delta"] = t.Mature - t.Early
    # A ratio off a line that is near zero early on is meaningless, so it is
    # left blank and that line falls back to the delta.
    t["Ratio"] = t.Mature / t.Early.where(t.Early.abs() > 0.005)
    out = t.reset_index()
    out.attrs["from_mob"]  = early.attrs["mob"]
    out.attrs["to_mob"]    = mature.attrs["mob"]
    out.attrs["early_pti"] = early.attrs["pti_per_account"]
    out.attrs["mature_pti"] = mature.attrs["pti_per_account"]
    er, mr = (early.attrs["avg_receivable_per_account"],
              mature.attrs["avg_receivable_per_account"])
    out.attrs["receivable_ratio"] = (mr / er) if er else 1.0
    return out


def project(lines, dev, how="ratio"):
    """Carry a young product forward on an older one's development.

    THE ASSUMPTION, and it is the whole thing: that Organic Omni will develop
    from here the way Credit Karma Omni developed. Say it out loud. The two
    share a product but not a channel, and the organic channel is exactly the
    kind of difference that could break it.

    Run it both ways - how="ratio" and how="delta" - and present the pair as a
    range. A single number here would be false precision.
    """
    if how not in ("ratio", "delta"):
        raise ValueError('how must be "ratio" or "delta"')
    d = dev.set_index("Line")
    out = lines.copy()
    out.attrs = dict(lines.attrs)

    values = []
    for _, r in lines.iterrows():
        if r.Line not in d.index:
            values.append(r.PerAccount)
            continue
        row = d.loc[r.Line]
        if how == "ratio" and pd.notna(row.Ratio):
            values.append(r.PerAccount * row.Ratio)
        else:
            values.append(r.PerAccount + row.Delta)
    out["PerAccount"] = values

    revenue  = out.loc[out.Kind == "revenue", "PerAccount"].sum()
    expenses = out.loc[out.Kind == "expense", "PerAccount"].sum()
    out.attrs["pti_per_account"] = revenue - expenses
    out.attrs["mob"] = dev.attrs["to_mob"]
    out.attrs["avg_receivable_per_account"] = (
        lines.attrs["avg_receivable_per_account"] * dev.attrs["receivable_ratio"])
    out.attrs["projected"] = how
    return out


# =========================================================================== #
#  CROSS-CHECK - the accrual P&L against the cash flow                         #
# =========================================================================== #

def reconcile(row):
    """Pre-Tax Income uses PROVISION - an estimate of future losses. Net cash
    flow uses money that actually moved. They will not agree, and the direction
    of the gap tells you something: provision far above real charge-offs means
    the loss is partly a forecast, not yet a fact.
    """
    n = float(row["BookedAccounts"])
    g = lambda c: float(row.get(c, 0.0) or 0.0) / n
    return pd.DataFrame([
        ("Provision for loan loss", g(PROVISION)),
        ("Charge-offs actually taken", g("ChargeOffPrincipalAmount")),
        ("  ... less recoveries", -g("RecoveriesAmount")),
        ("Net cash flow per account", g("NetCashFlow")),
        ("Cost of funds inside that", g("CostofFundsExpense")),
    ], columns=["Line", "PerAccount"])


def matches(lines, name):
    """Which P&L lines a lever name would move. Print this before you trust a
    lever: "Collections" hits both collections lines, which may or may not be
    what you meant."""
    return [l for l in lines.Line if name.lower() in l.lower()]
