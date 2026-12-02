"""Parse the segment names the actuals macro uses, and group them for the map.

The actuals workbook (LastMonth_Charge_Off_Macro, sheet "Digital") has a
Segment column naming every individual P&L. Four shapes appear:

    Credit Karma $75_$300 640+      brand, fee, credit line, band
    MoneyLion $75 601-6             brand, fee, band        (no credit line)
    Sunoco $0_$5000                 brand, fee, credit line (no band)
    TF 7599 DSP Rule                neither - taken whole

A family is brand + fee, which is the level the _ALL roll-up sits at, so the
individual P&Ls group under the roll-up row the heat map already had.
"""

from __future__ import annotations

import re

# Band spellings, longest first so "601-639" wins over "601-6".
BANDS = ["<=600", "601-639", "601-6", "630-6", "640+"]

# Annual fees that appear in a tab name. A name with ONE dollar figure is
# ambiguous - "MoneyLion $75 601-6" is a fee, "Organic Omni $10000 640+" is a
# credit line - so the figure is read as a fee when it is one of these (or
# under $100) and as a credit line otherwise.
FEES = {0, 39, 49, 75, 95, 99}

_FEE_LINE = re.compile(
    r"""^(?P<brand>.*?)                 # brand, non-greedy
         \s*\$(?P<fee>[\d,]+)           # $75
         (?:\s*_\s*\$?(?P<line>[\d,]+))?  # optional _$300
         \s*$""", re.X)


def _clean(text):
    return " ".join(str(text).split())


def squash(text):
    """Case, spaces, underscores and dollar signs all ignored."""
    return re.sub(r"[\s_$,]", "", str(text)).lower()


def split_band(text):
    """-> (everything before the band, the band) or (text, None)."""
    s = _clean(text)
    low = s.lower()
    for band in sorted(BANDS, key=len, reverse=True):
        if low.endswith(band.lower()):
            return s[:len(s) - len(band)].strip(), band
    return s, None


def parse(segment):
    """A segment name -> dict(segment, brand, fee, line, band, family).

    family is brand + fee, which is where the _ALL roll-up sits. A name that
    does not fit the pattern keeps its whole self as brand and family, so
    nothing is silently dropped.
    """
    raw = _clean(segment)
    head, band = split_band(raw)
    m = _FEE_LINE.match(head)
    if not m or not m.group("brand").strip():
        return dict(segment=raw, brand=head or raw, fee=None, line=None,
                    band=band, family=head or raw, parsed=False)
    brand = m.group("brand").strip()
    first = int(m.group("fee").replace(",", ""))
    second = m.group("line")
    if second is not None:                       # "$75_$300" - fee then line
        fee, line = first, int(second.replace(",", ""))
    elif first in FEES or first < 100:           # "$75 640+" - a fee
        fee, line = first, None
    else:                                        # "$10000 640+" - a line
        fee, line = None, first
    family = f"{brand} ${fee}" if fee is not None else brand
    return dict(segment=raw, brand=brand, fee=f"${fee}" if fee is not None
                else None, line=line, band=band, family=family, parsed=True)


def parse_all(segments):
    return [parse(s) for s in segments]


def families(parsed):
    """Family -> its rows, in the order the families first appear."""
    out = {}
    for row in parsed:
        out.setdefault(row["family"], []).append(row)
    return out


def rollup_candidates(family, suffix="_ALL"):
    """The tab names a family's roll-up might be spelled as."""
    brand_fee = _clean(family)
    brand = brand_fee.rsplit(" $", 1)[0] if " $" in brand_fee else brand_fee
    return [f"{brand_fee}{suffix}", f"{brand_fee} {suffix.lstrip('_')}",
            f"{brand}{suffix}", f"{brand} {suffix.lstrip('_')}", brand_fee]


def match_tabs(segments, tabs, *, aliases=None):
    """Match each segment to a workbook tab, ignoring case/spaces/_/$.

    Returns (matched, unmatched_segments, unused_tabs). `aliases` maps a
    segment name to the tab it should use, for the ones that cannot be
    matched by spelling.
    """
    aliases = aliases or {}
    index = {}
    for tab in tabs:
        index.setdefault(squash(tab), tab)

    matched, missing = {}, []
    for seg in segments:
        want = aliases.get(seg, seg)
        hit = index.get(squash(want))
        if hit is None:
            missing.append(seg)
        else:
            matched[seg] = hit
    used = set(matched.values())
    return matched, missing, [t for t in tabs if t not in used]


def report(parsed, matched=None, missing=None):
    """A readable table of what each segment became."""
    lines = [f"{'segment':<34} {'family':<22} {'line':>6}  {'band':<8} tab"]
    for row in parsed:
        tab = (matched or {}).get(row["segment"], "")
        flag = "" if row["parsed"] else "  (not parsed)"
        if row["segment"] in (missing or []):
            tab = "- NO TAB -"
        lines.append(f"{row['segment']:<34} {row['family']:<22} "
                     f"{str(row['line'] or ''):>6}  {str(row['band'] or ''):<8} "
                     f"{tab}{flag}")
    return "\n".join(lines)


# --------------------------------------------------------- metric columns --
# Headers in the macro look like "Last Month YR1 Unit C/O". Three parts: which
# version it is, which year, and which measure.
_YEAR = re.compile(r"\byr\.?\s*([123])\b", re.I)
_WHICH = [("last month", "Prior"), ("prior", "Prior"),
          ("new month", "Curr"), ("current", "Curr"), ("this month", "Curr"),
          ("actual", "Act")]
_MEASURE = [("unit c/o", "Unit C/O"), ("unit co", "Unit C/O"),
            ("unit charge", "Unit C/O"),
            ("$ c/o", "$ C/O"), ("dollar c/o", "$ C/O"),
            ("$ charge", "$ C/O"), ("dollar charge", "$ C/O"),
            ("roa", "ROA"), ("pti", "PTI"),
            ("cpa", "CPA"), ("credit line", "Avg. Credit Line"),
            ("booked", "Booked Accts"), ("boards", "Booked Accts")]


def parse_metric_header(header):
    """"Last Month YR1 Unit C/O" -> dict(which="Prior", year=1,
    measure="Unit C/O"). Any part it cannot read comes back None."""
    text = _clean(header)
    low = text.lower()
    which = next((v for k, v in _WHICH if k in low), None)
    m = _YEAR.search(low)
    year = int(m.group(1)) if m else None
    measure = next((v for k, v in _MEASURE if k in low), None)
    return dict(header=text, which=which, year=year, measure=measure,
                parsed=bool(which and measure))


def metric_columns(headers):
    """Every header that reads as a metric, and the ones that do not."""
    read, skipped = [], []
    for h in headers:
        got = parse_metric_header(h)
        (read if got["parsed"] else skipped).append(got if got["parsed"] else h)
    return read, skipped


# ----------------------------------------------- building the P&L key -----
# The actuals CSV does not carry a P&L name - it carries the PARTS. The name
# a tab is spelled with is those parts concatenated:
#
#   ACQUISITIONSEGMENT  FEE   ORIGINALCREDITLINE  VANTAGERANGE
#   Credit Karma        $39   500                 640+
#       ->  "Credit Karma $39_$500 640+"
#
# Not every P&L carries every part - "MoneyLion $75 601-6" has no credit line,
# "Sunoco $0_$5000" has no band - so candidates are tried most specific
# first and the first one that is a real tab wins.
KEY_COLUMNS = dict(brand="ACQUISITIONSEGMENT", fee="FEE",
                   line="ORIGINALCREDITLINE", band="VANTAGERANGE")


def _money(value):
    """75 -> "$75";  "$75" -> "$75";  "" or None -> None."""
    if value is None:
        return None
    text = _clean(value)
    if not text or text.lower() in ("nan", "none", "all"):
        return None
    text = text.replace("$", "").replace(",", "")
    if not text:
        return None
    try:
        text = str(int(float(text)))
    except ValueError:
        pass
    return "$" + text


def candidate_keys(brand, fee, line, band):
    """Every spelling the parts could make, most specific first."""
    brand = _clean(brand) if brand else ""
    fee = _money(fee)
    line = _money(line)
    band = _clean(band) if band else ""
    if band.lower() in ("nan", "none", "all"):
        band = ""

    out = []
    if brand and fee and line and band:
        out.append(f"{brand} {fee}_{line} {band}")
    if brand and fee and band:
        out.append(f"{brand} {fee} {band}")
    if brand and fee and line:
        out.append(f"{brand} {fee}_{line}")
    if brand and line and band:          # Organic Omni $10000 640+
        out.append(f"{brand} {line} {band}")
    if brand and fee:
        out.append(f"{brand} {fee}")
    if brand and band:
        out.append(f"{brand} {band}")
    if brand:
        out.append(brand)
    seen, uniq = set(), []
    for name in out:
        if name not in seen:
            seen.add(name)
            uniq.append(name)
    return uniq


def key_for(row, index, *, columns=None):
    """The tab this actuals row belongs to, or None.

    `index` maps a squashed tab name to the tab. Returns
    (tab, key_used, candidates_tried).
    """
    cols = columns or KEY_COLUMNS
    cands = candidate_keys(*(row.get(cols[p]) for p in
                             ("brand", "fee", "line", "band")))
    for name in cands:
        hit = index.get(squash(name))
        if hit is not None:
            return hit, name, cands
    return None, (cands[0] if cands else None), cands


def build_keys(df, tabs, *, columns=None, aliases=None):
    """Add a Segment column to the actuals, built from its own parts.

    Returns (frame with Segment and MatchedTab, report dict).
    """
    aliases = aliases or {}
    index = {}
    for tab in tabs:
        index.setdefault(squash(tab), tab)
    for seg, tab in aliases.items():
        index.setdefault(squash(seg), tab)

    out = df.copy()
    keys, matched = [], []
    for _i, row in out.iterrows():
        tab, used, _cands = key_for(row, index, columns=columns)
        keys.append(used)
        matched.append(tab)
    out["Segment"] = keys
    out["MatchedTab"] = matched

    hit = out["MatchedTab"].notna()
    used_tabs = set(out.loc[hit, "MatchedTab"])
    return out, dict(
        rows=len(out), matched=int(hit.sum()), unmatched=int((~hit).sum()),
        missing=sorted({k for k in out.loc[~hit, "Segment"] if k}),
        unused=[t for t in tabs if t not in used_tabs])


# -------------------------------------------------------- the three levels --
# A P&L exists at three levels at once, each a roll-up of the one above it:
#
#   1  line   segment, fee, credit line, band   "Credit Karma $75_$300 640+"
#   2  band   segment, fee, band                "Credit Karma $75 640+"
#   3  all    segment, fee, ALL                 "Credit Karma $75_ALL"
#
# They are not alternative spellings of one row - all three are rows, and
# level 2 sums the credit lines inside a band while level 3 sums the bands.
LEVELS = ("line", "band", "all")
ALL_SUFFIX = "_ALL"


def level_names(brand, fee, line, band):
    """The name this P&L has at each level it exists at."""
    brand = _clean(brand) if brand else ""
    fee = _money(fee)
    line_s = _money(line)
    band = _clean(band) if band else ""
    if band.lower() in ("nan", "none", "all"):
        band = ""

    out = {}
    stem = f"{brand} {fee}" if fee else brand
    if brand and line_s and band:
        out["line"] = f"{stem} {line_s} {band}" if not fee \
            else f"{brand} {fee}_{line_s} {band}"
    elif brand and line_s:
        out["line"] = f"{brand} {fee}_{line_s}" if fee else f"{brand} {line_s}"
    if brand and band:
        out["band"] = f"{stem} {band}"
    if stem:
        out["all"] = f"{stem}{ALL_SUFFIX}"
    return out


def heatmap_rows(parsed, *, order="band", tabs=None):
    """Every row the heat map shows, in order, for each family.

    order="band"  each band's credit lines, then that band's roll-up, then
                  the family _ALL at the end - so every roll-up sits directly
                  under the rows it sums.
    order="line"  the credit lines grouped as the macro lists them, then all
                  the band roll-ups, then the family _ALL.

    Pass `tabs` and a roll-up row is kept only when the workbook really has
    that tab. A one-off P&L like "TF 7599 DSP Rule" has no _ALL and should
    not get a row for one, but "AMEX DCO $0" is a single P&L that does - so
    the workbook decides rather than a rule about how many members a family
    has. Every level-1 row is kept either way; the match report lists the
    ones with no tab.
    """
    index = {squash(t) for t in (tabs or ())}

    def exists(name):
        return tabs is None or squash(name) in index

    rows = []
    for family, members in families(parsed).items():
        bands = [b for b in BANDS if b in {m["band"] for m in members}]
        bands += [b for b in {m["band"] for m in members}
                  if b and b not in bands]
        no_band = [m for m in members if not m["band"]]

        def line_row(m, level="line"):
            names = level_names(m["brand"], m["fee"], m["line"], m["band"])
            return dict(family=family, level=level, segment=m["segment"],
                        name=names.get(level, m["segment"]), brand=m["brand"],
                        fee=m["fee"], line=m["line"], band=m["band"])

        def band_row(band):
            # Only a real roll-up when credit lines sit under it. Without
            # them the level-1 name IS the level-2 name - "MoneyLion $75
            # 601-6" is one tab, not two - so no extra row is written.
            inside = [m for m in members if m["band"] == band]
            if not any(m["line"] for m in inside):
                return None
            first = inside[0]
            return dict(family=family, level="band", segment=None,
                        name=level_names(first["brand"], first["fee"], None,
                                         band).get("band"),
                        brand=first["brand"], fee=first["fee"], line=None,
                        band=band)

        if order == "band":
            for band in bands:
                inside = [m for m in members if m["band"] == band]
                for m in sorted(inside, key=lambda r: (r["line"] or 0)):
                    rows.append(line_row(m))
                roll = band_row(band)
                if roll and exists(roll["name"]):
                    rows.append(roll)
        else:
            for m in sorted(members, key=lambda r: (r["line"] or 0,
                                                    BANDS.index(r["band"])
                                                    if r["band"] in BANDS
                                                    else 99)):
                rows.append(line_row(m))
            for band in bands:
                roll = band_row(band)
                if roll and exists(roll["name"]):
                    rows.append(roll)
        for m in sorted(no_band, key=lambda r: (r["line"] or 0)):
            rows.append(line_row(m))

        first = members[0]
        all_name = level_names(first["brand"], first["fee"], None,
                               None).get("all")
        if all_name and exists(all_name):
            rows.append(dict(
                family=family, level="all", segment=None, name=all_name,
                brand=first["brand"], fee=first["fee"], line=None, band=None))
    return rows


# ------------------------------------------------------------- exclusions --
# P&Ls the heat map leaves out. Every drop is reported with its reason, so a
# rule that catches more than it should is visible rather than silent.

# Dropped if the name contains any of these (case, spaces and underscores
# ignored, so "MoneyLion_DCO" and "MoneyLion DCO" both go).
EXCLUDE_CONTAINS = [
    "tf 7599",        # the TF 7599 rules
    "dsp",            # every DSP rule
    "secured",        # secured card
    "moneylion dco",
    "brightmoney",
]

# A tab named only after a vantage band - the campaign totals.
EXCLUDE_BARE_BAND = True

# A roll-up with no number in its name: Visa_ALL, Amex_ALL, Association_ALL,
# Digital_ALL, Omni_ALL. A real family roll-up carries its fee, as in
# "Credit Karma $75_ALL", so the number is what tells them apart.
EXCLUDE_ALL_WITHOUT_NUMBER = True

# Names for the same brand. The key is replaced by the value before anything
# is compared, so the two files can spell it either way.
BRAND_SYNONYMS = {"credit sesame": "CSOX"}

# Names kept whatever the rules say. The no-number rule is written as asked,
# and it also catches roll-ups like CREDITCARDS.COM_ALL and
# Credit Karma WANDER_ALL, which are the only roll-up a real family has. Put
# one here to keep it; orphaned_families() lists the families that lost
# theirs so the choice is made on sight, not by accident.
ALWAYS_KEEP = []


def apply_synonyms(name):
    """Rewrite a brand that goes by two names into one of them."""
    out = _clean(name)
    for alias, canon in BRAND_SYNONYMS.items():
        out = re.sub(re.escape(alias), canon, out, flags=re.I)
    return out


def exclude_reason(name):
    """Why this P&L is left out, or None to keep it."""
    text = _clean(name)
    if any(squash(text) == squash(k) for k in ALWAYS_KEEP):
        return None
    flat = re.sub(r"[\s_]+", " ", text).strip().lower()

    for needle in EXCLUDE_CONTAINS:
        if needle.lower() in flat:
            return f"contains {needle!r}"

    if EXCLUDE_BARE_BAND:
        for band in BANDS:
            if flat == band.lower():
                return f"a vantage band on its own ({band})"

    if EXCLUDE_ALL_WITHOUT_NUMBER and _ALL_TAIL.search(text):
        if not re.search(r"\d", _ALL_TAIL.sub("", text)):
            return "a roll-up with no number in its name"
    return None


_ALL_TAIL = re.compile(r"(?:[\s_\-]+all|\ball)\s*$", re.I)


def partition(names):
    """(kept, [(name, reason), ...])."""
    kept, dropped = [], []
    for n in names:
        why = exclude_reason(n)
        (dropped.append((n, why)) if why else kept.append(n))
    return kept, dropped


def orphaned_families(kept, dropped):
    """Families that keep their P&Ls but lost their roll-up to a rule.

    The no-number rule cannot tell CREDITCARDS.COM_ALL - a family's only
    roll-up - from Visa_ALL, which is not one. This names the families that
    came out with rows but nothing to total them, so they can be put in
    ALWAYS_KEEP if that is wrong.
    """
    live = {parse(n)["family"] for n in kept if not _ALL_TAIL.search(n)}
    out = []
    for name, why in dropped:
        if not _ALL_TAIL.search(name):
            continue
        fam = parse(_ALL_TAIL.sub("", name))["family"]
        hit = [f for f in live if squash(f).startswith(squash(fam))
               or squash(fam).startswith(squash(f))]
        if hit:
            out.append((name, sorted(hit), why))
    return out
