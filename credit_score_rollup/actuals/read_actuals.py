"""Read the actuals extract and shape it for the segment heat map.

The extract carries these columns:

  ACQUISITIONSEGMENT            Sunoco, Experian, ... - joins to a tab
  VINTAGE, VINTAGEDATE          the cohort
  VANTAGERANGE                  <=600 / 601-639 / 640+
  FEE, ORIGINALCREDITLINE
  MONTHSONBOOKS                 only 12, 24 and 36 are kept = Yr 1, 2, 3
  NEWACCOUNTS                   boards, on the booking month
  ENDINGRECEIVABLE              end-of-period gross receivables
  NET_UNIT_CO                   unit charge-offs
  UNWINDCOUNT
  ACTIVEACCOUNTINDICATOR        active accounts
  NET_DOLLAR_CO_BEFORE_RECOV    dollar charge-offs, before recoveries
  NET_DOLLAR_CO_AFTER_RECOV     after recoveries
  GROSSREVENUE
  CF_PRETAXINCOME               pre-tax income after cost of funds

Several rows still share a cohort and MOB - they were the credit-score split
before that column was dropped - so they are summed together first.

Columns the earlier extract had and this one does not (ACCOUNT, SUBCHANNEL,
APPLICATIONCREDITSCORE, ANNUALFEEGROUP, ACTIVECREDITLINE, THIRTYPLUS_*,
BUCKET_AMOUNT) are still recognised if they come back, and simply absent
otherwise. ACTIVECREDITLINE is the one that costs a heat-map metric: without
it there is no Avg Credit Line.
"""

from __future__ import annotations

import re

import pandas as pd

# ------------------------------------------------------------- the schema --
# canonical name -> the spellings it may arrive under. Matching ignores case,
# spaces, underscores and punctuation.
ALIASES = {
    # Optional. Says whether a row is Credit Karma, Experian, Sunoco and so on.
    # Without it the whole file is treated as one campaign.
    "Campaign":    ["acquisition segment", "acquisitionsegment", "acq segment",
                    "acquisition", "acquisitions", "campaign", "brand",
                    "branding", "source", "partner"],
    "Vintage":     ["vintage"],
    "VintageDate": ["vintagedate", "vintage date"],
    "Subchannel":  ["subchannel", "sub channel"],
    "VantageRange": ["vantagerange", "vantage range", "vantage band"],
    "AnnualFee":   ["fee", "annualfee", "annual fee"],
    "CreditLine":  ["originalcreditline", "original credit line"],
    "MOB":         ["monthsonbooks", "months on books", "month on book", "mob"],
    "NewAccounts": ["newaccounts", "new accounts", "boards"],
    "Receivable":  ["endingreceivable", "ending receivable",
                    "gross receivables"],
    "UnitCO":      ["net_unit_co", "net unit co", "net unit charge off",
                    "netunitco"],
    "UnwindCount": ["unwindcount", "unwinds count", "unwind count", "unwinds"],
    "ActiveAccounts": ["activeaccountindicator", "active account indicator",
                       "active accounts"],
    "DollarCOBefore": ["net_dollar_co_before_recov",
                       "net dollar co before recov", "net dollar"],
    "DollarCOAfter":  ["net_dollar_co_after_recov",
                       "net dollar co after recov"],
    "ActiveCreditLine": ["activecreditline", "active credit line"],
    "ThirtyPlusUnit": ["thirtyplus_unit", "thirtyplus unit"],
    "ThirtyPlusBal":  ["thirtyplus_bal", "thirtyplus bal"],
    "BucketAmount":   ["bucket_amount", "bucket amount"],
    "GrossRevenue":   ["grossrevenue", "gross revenue"],
    "Pretax":      ["cf_pretaxincome", "cf pretaxincome", "cf pretax income",
                    "cf pretax minus cost of funds", "pretax income"],
}

# Named as not to be used. APPLICATIONCREDITSCORE is a row-level split that
# nothing downstream wants - VANTAGERANGE is the band that matters - so it is
# dropped on read and its rows are summed together in collapse_to_cohort.
IGNORE = ["account", "accountnumber", "account number", "annualfeegroup",
          "annual fee group", "applicationcreditscore",
          "application credit score"]

# Only these months on books are kept, and this is what each one means.
MOB_YEARS = {12: "Yr 1", 24: "Yr 2", 36: "Yr 3"}

# The cohort. Anything else numeric is summed; anything else text is dropped.
DIMENSIONS = ["Campaign", "Vintage", "VintageDate", "Subchannel",
              "VantageRange", "AnnualFee", "CreditLine"]
MEASURES = ["NewAccounts", "Receivable", "UnitCO", "UnwindCount",
            "ActiveAccounts", "DollarCOBefore", "DollarCOAfter",
            "ActiveCreditLine", "ThirtyPlusUnit", "ThirtyPlusBal",
            "BucketAmount", "GrossRevenue", "Pretax",
            "CohortBoards", "CohortUnwinds"]

# What the unit charge-off rate divides by. The numerator is a CUMULATIVE
# count of accounts that have charged off, so the denominator has to be the
# population those came out of, or the rate can pass 100%.
#
#   "boards"   booked accounts less unwinds - fixed for the life of the
#              cohort. Cannot exceed 100%, and it is how a vintage unit
#              charge-off rate is normally quoted, so it matches the forecast
#              the heat map compares against.
#   "exposed"  active accounts PLUS the accounts already charged off - the
#              same population seen from the other end. Cannot exceed 100%.
#   "active"   active accounts at that MOB. This is a cumulative flow over a
#              SHRINKING stock: once more accounts have charged off than are
#              still active, it passes 100%. Kept because it was asked for.
UNIT_CO_DENOMINATOR = "boards"

# Which dollar charge-off column stands behind the $ C/O rate. The spec says
# "cumulative net charge off BEFORE recoveries"; "DollarCOAfter" is the other.
DOLLAR_CO = "DollarCOBefore"

# Are UnitCO / DollarCO* / Pretax already cumulative to that MOB, or one
# month's worth? "auto" works it out from the data and says which.
CUMULATIVE = "auto"

# Output names
AVG_REC    = "Avg Gross Receivables"
BOARDS     = "Booked Accounts"
UNIT_DEN   = "Unit C/O Denominator"
UNIT_RATE  = "Unit Charge-Off Rate"
DOLLAR_RATE = "Dollar Charge-Off Rate"
ROA        = "ROA"
AVG_LINE   = "Avg Credit Line"
YEAR       = "Year"
CUM = {c: f"Cumul. {c}" for c in ("UnitCO", "DollarCOBefore", "DollarCOAfter",
                                  "Pretax")}


class SchemaGap(Exception):
    """A column the heat map needs is not in the file."""


def _key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


_LOOKUP = {_key(a): canon for canon, al in ALIASES.items() for a in al}
_IGNORE = {_key(c) for c in IGNORE}


def read_any(path, sheet=None):
    """Read the extract, whether it is a CSV or a workbook."""
    if str(path).lower().endswith((".xlsx", ".xlsm", ".xls")):
        return pd.read_excel(path, sheet_name=sheet or 0)
    return pd.read_csv(path, low_memory=False)


def column_map(df):
    """Every column in the file beside the name it resolved to."""
    rows = []
    for col in df.columns:
        k = _key(col)
        used = ("- ignored" if k in _IGNORE
                else _LOOKUP.get(k, "- not used"))
        rows.append({"column in your file": col, "used as": used})
    found = {r["used as"] for r in rows}
    for canon in ALIASES:
        if canon not in found:
            rows.append({"column in your file": "- MISSING -", "used as": canon})
    return pd.DataFrame(rows)


def resolve_columns(df, *, report=None):
    """Rename to canonical names and drop the ignored columns."""
    notes = report if report is not None else []
    rename, ignored, unknown = {}, [], []
    for col in df.columns:
        k = _key(col)
        if k in _IGNORE:
            ignored.append(col)
        elif k in _LOOKUP:
            rename[col] = _LOOKUP[k]
        else:
            unknown.append(col)
    out = df.drop(columns=ignored).rename(columns=rename)
    dupes = [c for c in out.columns if list(out.columns).count(c) > 1]
    if dupes:
        raise SchemaGap(f"two columns resolved to the same name: {set(dupes)}")

    if ignored:
        notes.append("ignored as instructed: " + ", ".join(map(str, ignored)))
    if unknown:
        notes.append(f"{len(unknown)} columns not used: "
                     + ", ".join(map(str, unknown)))
    required = ["MOB", "UnitCO", "ActiveAccounts", "Receivable", "Pretax"]
    missing = [c for c in required if c not in out.columns]
    if missing:
        raise SchemaGap("required columns not found: " + ", ".join(missing))
    if "Campaign" not in out.columns:
        notes.append("no campaign column - the whole file is treated as one "
                     "campaign. Add its spelling to ALIASES['Campaign'] if "
                     "there is one.")
    return out


def dimension_values(df, *, limit=12):
    """The distinct values of each cohort column, to check against the
    workbook's tab names."""
    rows = []
    for c in [d for d in DIMENSIONS if d in df.columns] + ["MOB"]:
        vals = df[c].dropna().unique()
        shown = ", ".join(map(str, sorted(map(str, vals))[:limit]))
        rows.append({"column": c, "distinct": len(vals),
                     "values": shown + (" ..." if len(vals) > limit else "")})
    return pd.DataFrame(rows)


def cohort_keys(df):
    """The grain the heat map wants: everything except the score point."""
    return [c for c in DIMENSIONS if c in df.columns]


def collapse_to_cohort(df, *, report=None):
    """Sum to one row per cohort x MOB, before anything walks across MOB.

    The extract is one row per credit-score point, so a cohort holds several
    interleaved month-on-month series. Summing them here leaves one clean
    series per cohort, which is what the running totals and the
    cumulative-or-monthly test need. Doing it the other way round - cumulating
    first - reads the interleaved rows as a zigzag.

    Summing flows and then cumulating gives the same answer as cumulating and
    then summing, so nothing is lost by doing it in this order.
    """
    notes = report if report is not None else []
    keys = cohort_keys(df)
    if not keys:
        raise SchemaGap("no cohort columns found")
    measures = [c for c in df.columns
                if c not in keys + ["MOB"]
                and pd.api.types.is_numeric_dtype(df[c])]
    dropped = [c for c in df.columns if c not in keys + ["MOB"] + measures]
    out = (df.groupby(keys + ["MOB"], dropna=False, observed=True)[measures]
             .sum().reset_index())
    if len(out) < len(df):
        notes.append(f"summed {len(df):,} rows to {len(out):,} cohort-months "
                     f"({len(df) / max(len(out), 1):,.1f} rows per "
                     f"cohort-month, the credit-score split)")
    else:
        notes.append(f"already one row per cohort x MOB ({len(df):,} rows)")
    if dropped:
        notes.append("dropped by the sum (not numeric): "
                     + ", ".join(map(str, dropped)))
    return out


# Charge-offs can only ever accumulate, so a cumulative charge-off column
# never falls as MOB rises. Pre-tax income is NOT like that - a cumulative
# pre-tax figure falls in any loss-making month - so it gets no vote and
# follows whatever the charge-off columns say. They come out of the same
# pipeline, so they are cumulative or monthly together.
VOTING_COLUMNS = ("UnitCO", "DollarCOBefore", "DollarCOAfter")


def detect_cumulative(df, *, report=None):
    """Are the flow columns cumulative to date, or one month's worth?"""
    notes = report if report is not None else []
    keys = cohort_keys(df)
    if not keys:
        raise SchemaGap("no cohort columns found")
    ordered = df.sort_values(keys + ["MOB"])
    grouper = [ordered[k] for k in keys]


    def falls(col):
        s = pd.to_numeric(ordered[col], errors="coerce")
        d = s.groupby(grouper, dropna=False).diff()
        return int((d < -1e-9).sum()), int(d.notna().sum())

    votes = {}
    for col in VOTING_COLUMNS:
        if col not in df.columns:
            continue
        down, total = falls(col)
        if total == 0:
            continue
        votes[col] = down == 0
        notes.append(f"{col}: falls on {down} of {total:,} month-on-month "
                     f"steps -> {'cumulative' if down == 0 else 'monthly'}")
    if "Pretax" in df.columns:
        down, total = falls("Pretax")
        notes.append(f"Pretax: falls on {down} of {total:,} steps - not used "
                     f"to decide, since cumulative pre-tax falls in a "
                     f"loss-making month")
    if not votes:
        raise SchemaGap("no charge-off column to judge cumulative-ness from")
    if len(set(votes.values())) > 1:
        notes.append(f"WARNING - the charge-off columns disagree: {votes}. "
                     f"Set CUMULATIVE to True or False by hand.")
    return votes


def add_cumulative(df, *, cumulative=None, report=None):
    """Make running totals of the flow columns, whichever way they arrive."""
    notes = report if report is not None else []
    keys = cohort_keys(df)
    out = df.sort_values(keys + ["MOB"]).copy()

    if cumulative is None:
        cumulative = CUMULATIVE
    if cumulative == "auto":
        found = detect_cumulative(out, report=notes)
        already = all(found.values())
        notes.append(f"treating the flow columns as "
                     f"{'already cumulative' if already else 'monthly'}")
    else:
        already = bool(cumulative)

    g = [out[k] for k in keys]
    for col in ("UnitCO", "DollarCOBefore", "DollarCOAfter", "Pretax"):
        if col not in out.columns:
            continue
        s = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
        out[CUM[col]] = s if already else s.groupby(g).cumsum()

    # Boards land on the booking month only, so they are carried forward to
    # every MOB of the series; unwinds accumulate the same way as a flow.
    mob = pd.to_numeric(out["MOB"], errors="coerce")
    if "NewAccounts" in out.columns:
        boards = pd.to_numeric(out["NewAccounts"], errors="coerce").fillna(0.0)
        first = mob.groupby(g).transform("min")
        out["CohortBoards"] = (boards.where(mob == first, 0.0)
                               .groupby(g).transform("sum"))
    if "UnwindCount" in out.columns:
        unwind = pd.to_numeric(out["UnwindCount"], errors="coerce").fillna(0.0)
        out["CohortUnwinds"] = unwind.groupby(g).cumsum()

    # average end-of-period gross receivables, to date
    rec = pd.to_numeric(out["Receivable"], errors="coerce").fillna(0.0)
    out[AVG_REC] = (rec.groupby(g).expanding().mean()
                       .reset_index(level=list(range(len(keys))), drop=True))
    notes.append(f"{AVG_REC}: running mean of Receivable across every month "
                 f"on books, read at 12 / 24 / 36")
    notes.append("running totals and means taken per "
                 + " x ".join(keys))
    return out


def keep_year_mobs(df, *, report=None):
    """Keep only MOB 12, 24 and 36, and label each Yr 1 / Yr 2 / Yr 3."""
    notes = report if report is not None else []
    mob = pd.to_numeric(df["MOB"], errors="coerce")
    out = df[mob.isin(MOB_YEARS)].copy()
    out["MOB"] = pd.to_numeric(out["MOB"]).astype(int)
    out[YEAR] = out["MOB"].map(MOB_YEARS)
    notes.append(f"kept {len(out):,} of {len(df):,} rows at MOB "
                 f"{', '.join(map(str, MOB_YEARS))}")
    return out


def aggregate(df, *, by=None, report=None):
    """Sum to one row per cohort x year."""
    notes = report if report is not None else []
    dims = [c for c in (by or cohort_keys(df)) if c in df.columns]
    keys = dims + ["MOB", YEAR]
    measures = [c for c in MEASURES + list(CUM.values()) + [AVG_REC]
                if c in df.columns]
    out = (df.groupby(keys, dropna=False, observed=True)[measures]
             .sum().reset_index())
    notes.append(f"grouped on {', '.join(dims)} x MOB: {len(df):,} rows -> "
                 f"{len(out):,} ({len(df) / max(len(out), 1):,.1f} per group)")
    lost = [c for c in df.columns
            if c not in keys and c not in measures and c != YEAR]
    if lost:
        notes.append("collapsed by the grouping, not in the output: "
                     + ", ".join(map(str, lost)))
    return out


def add_rates(df, *, dollar_co=None, unit_denominator=None, report=None):
    """The measures the heat map reads."""
    notes = report if report is not None else []
    out = df.copy()
    dollar_co = dollar_co or DOLLAR_CO

    active = _num(out, "ActiveAccounts")
    cum_unit = _num(out, CUM["UnitCO"])
    out[BOARDS] = (_num(out, "CohortBoards") if "CohortBoards" in out.columns
                   else _num(out, "NewAccounts"))

    mode = unit_denominator or UNIT_CO_DENOMINATOR
    if mode == "boards":
        out[UNIT_DEN] = out[BOARDS] - (_num(out, "CohortUnwinds")
                                       if "CohortUnwinds" in out.columns else 0)
        how = "booked accounts less unwinds"
    elif mode == "exposed":
        out[UNIT_DEN] = active + cum_unit
        how = "active accounts plus those already charged off"
    elif mode == "active":
        out[UNIT_DEN] = active
        how = "active accounts at that MOB - CAN EXCEED 100%"
    else:
        raise SchemaGap(f"UNIT_CO_DENOMINATOR={mode!r} - use boards, "
                        f"exposed or active")
    out[UNIT_RATE] = _div(cum_unit, out[UNIT_DEN])
    notes.append(f"{UNIT_RATE} = cumulative UnitCO / {how}")

    out[DOLLAR_RATE] = _div(_num(out, CUM[dollar_co]), _num(out, AVG_REC))
    notes.append(f"{DOLLAR_RATE} = cumulative {dollar_co} / {AVG_REC}")

    mob = pd.to_numeric(out["MOB"], errors="coerce")
    out[ROA] = _div(_num(out, CUM["Pretax"]), _num(out, AVG_REC)) \
        / mob.where(mob > 0) * 12
    notes.append(f"{ROA} = (cumulative Pretax / {AVG_REC}) / MOB x 12")

    if "ActiveCreditLine" in out.columns:
        out[AVG_LINE] = _div(_num(out, "ActiveCreditLine"), active)
        notes.append(f"{AVG_LINE} = ActiveCreditLine / ActiveAccounts")
    over = out[out[UNIT_RATE] > 1]
    if len(over):
        notes.append(f"WARNING - {len(over)} rows have a unit charge-off rate "
                     f"over 100% (worst {over[UNIT_RATE].max():.1%}). The "
                     f"numerator is cumulative and the denominator is not, so "
                     f"they measure different populations. Use "
                     f"UNIT_CO_DENOMINATOR = \"boards\" or \"exposed\".")
    return out


def _num(df, name):
    if name not in df.columns:
        raise SchemaGap(f"{name} is not in the frame")
    return pd.to_numeric(df[name], errors="coerce").fillna(0.0)


def _div(num, den):
    den = pd.to_numeric(den, errors="coerce")
    return num / den.where(den.notna() & (den != 0))


OUTPUT_ORDER = [BOARDS, UNIT_DEN, AVG_REC, UNIT_RATE, DOLLAR_RATE, ROA,
                AVG_LINE]

# What the heat map wants an actual for, and the column each one needs.
HEATMAP_METRICS = {
    "Booked Accts":   ("NewAccounts", BOARDS),
    "Yr n Unit C/O":  ("UnitCO", UNIT_RATE),
    "Yr n $ C/O":     ("DollarCOBefore", DOLLAR_RATE),
    "Yr n ROA":       ("Pretax", ROA),
    "Avg. Credit Line": ("ActiveCreditLine", AVG_LINE),
}


def coverage(df, *, report=None):
    """Which heat-map metrics this file can supply, and which it cannot."""
    notes = report if report is not None else []
    if "Campaign" in df.columns:
        names = sorted(map(str, df["Campaign"].dropna().unique()))
        notes.append(f"campaign join key: {len(names)} acquisition segment(s) "
                     f"- " + ", ".join(names[:12])
                     + (" ..." if len(names) > 12 else ""))
        notes.append("these have to match the workbook's tab names for the "
                     "heat map to join - check them against cell 2")
    have, lack = [], []
    for metric, (needs, _col) in HEATMAP_METRICS.items():
        (have if needs in df.columns else lack).append((metric, needs))
    notes.append("heat-map metrics available: "
                 + ", ".join(m for m, _ in have))
    for metric, needs in lack:
        notes.append(f"NOT AVAILABLE - {metric}: the file has no {needs}")
    return dict(have=[m for m, _ in have], lack=[m for m, _ in lack])


def build(path, *, sheet=None, by=None, cumulative=None, dollar_co=None,
          unit_denominator=None, report=None):
    """Read the extract and return one row per cohort per year."""
    notes = report if report is not None else []
    df = read_any(path, sheet)
    notes.append(f"{len(df):,} rows, {len(df.columns)} columns from {path}")
    df = resolve_columns(df, report=notes)
    coverage(df, report=notes)
    df = collapse_to_cohort(df, report=notes)
    df = add_cumulative(df, cumulative=cumulative, report=notes)
    df = keep_year_mobs(df, report=notes)
    df = aggregate(df, by=by, report=notes)
    df = add_rates(df, dollar_co=dollar_co, unit_denominator=unit_denominator,
                   report=notes)
    cols = ([c for c in DIMENSIONS if c in df.columns] + ["MOB", YEAR]
            + [c for c in OUTPUT_ORDER if c in df.columns]
            + [c for c in CUM.values() if c in df.columns]
            + [c for c in MEASURES if c in df.columns])
    return df[list(dict.fromkeys(cols))]
