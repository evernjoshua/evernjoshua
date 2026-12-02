"""Parse every segment name from the actuals macro's Digital sheet."""
import map_segments as ms

# Read off LastMonth_Charge_Off_Macro, sheet "Digital", column B.
SEGMENTS = """
Sunoco $75_$500 <=600|Sunoco $75_$400 <=600|Sunoco $75_$300 <=600
Sunoco $75_$300 601-639|Sunoco $75_$300 640+
MoneyLion $75 601-6|MoneyLion $75 <=600|MoneyLion DCO $75 <=600
Creditcards.com $75 640+|Creditcards.com $75 601-6|Creditcards.com $75 <=600
Organic $75_$300 640+|Organic $75_$300 601-6|Organic $75_$300 <=600
Organic $75_$400 640+|Organic $75_$400 601-6|Organic $75_$400 <=600
Google $75_$300 640+|Google $75_$300 601-6|Google $75_$300 <=600
Google $75_$400 640+|Google $75_$400 601-6|Google $75_$400 <=600
CSOX $75_$300 640+|CSOX $75_$300 601-6|CSOX $75_$300 <=600
CSOX $75_$400 640+|CSOX $75_$400 601-6|CSOX $75_$400 <=600
BrightMoney $75_$300 <=600
AMEX DCO $75_$300 640+|AMEX DCO $75_$300 601-6|AMEX DCO $75_$300 <=600
AMEX DCO $75_$400 640+|AMEX DCO $75_$400 601-6|AMEX DCO $75_$400 <=600
Experian $75_$300 640+|Experian $75_$300 601-6|Experian $75_$300 <=600
Experian $75_$400 640+|Experian $75_$400 601-6|Experian $75_$500 <=600
Credit Karma $75_$300 640+|Credit Karma $75_$300 601-6|Credit Karma $75_$300 <=600
CK Frontier $75_$300 <=600
Credit Karma $75_$400 640+|Credit Karma $75_$400 601-6|Credit Karma $75_$400 <=600
Credit Karma $75_$500 640+|Credit Karma $75_$500 601-6|Credit Karma $75_$500 <=600
TF 7599 DSP Rule
Experian DSP $75 Rule 640+|Experian DSP $75 Rule 601-639|Experian DSP $75 Rule <=600
AMEX DCO $0 640+|Organic $0 640+
Sunoco $0_$5000|Sunoco $0_$2000|Sunoco $0_$1000
Experian $0_$2000 640+|Experian $0_$1000 640+
Credit Karma $0_$2000 640+|Credit Karma $0_$1000 640+
Organic Omni $10000 640+|Organic Omni $8000 640+|Organic Omni $5000 640+
Credit Karma $39_$300 640+|Credit Karma $39_$300 601-6|Credit Karma $39_$300 <=600
Credit Karma $39_$500 640+|Credit Karma $39_$500 601-6|Credit Karma $39_$500 <=600
Credit Karma $39_$600 640+|Credit Karma $39_$600 601-6|Credit Karma $39_$600 <=600
Credit Karma $39_$1000 640+|Credit Karma $39_$1000 601-6|Credit Karma $39_$1000 <=600
Credit Karma $39_$2000 640+|Credit Karma $39_$2000 601-6|Credit Karma $39_$2000 <=600
Experian $39_$500 640+|Experian $39_$500 601-6|Experian $39_$500 <=600
Experian $39_$600 640+|Experian $39_$600 601-6|Experian $39_$600 <=600
Experian $39_$1000 640+|Experian $39_$1000 601-6|Experian $39_$1000 <=600
Experian $39_$2000 640+|Experian $39_$2000 601-6
""".replace("\n", "|").strip("|")
SEGMENTS = [s.strip() for s in SEGMENTS.split("|") if s.strip()]


def main():
    parsed = ms.parse_all(SEGMENTS)
    print(f"{len(SEGMENTS)} segments\n")

    # the only names without a fee are the ones that genuinely have none
    no_fee = [p["segment"] for p in parsed if p["fee"] is None]
    assert set(no_fee) == {
        "TF 7599 DSP Rule",
        "Experian DSP $75 Rule 640+", "Experian DSP $75 Rule 601-639",
        "Experian DSP $75 Rule <=600",
        "Organic Omni $10000 640+", "Organic Omni $8000 640+",
        "Organic Omni $5000 640+"}, no_fee

    # Organic Omni's figure is a credit line, not a fee
    omni = [p for p in parsed if p["brand"] == "Organic Omni"]
    assert [p["line"] for p in omni] == [10000, 8000, 5000], omni
    assert all(p["fee"] is None for p in omni)

    # a band is found wherever one is written
    banded = [p for p in parsed if p["band"]]
    assert len(banded) == len(SEGMENTS) - 4, len(banded)   # the 3 Sunoco $0 + TF
    assert {p["band"] for p in parsed if p["band"]} <= set(ms.BANDS)

    fam = ms.families(parsed)
    print(f"{len(fam)} families:")
    for name, rows in fam.items():
        lines = sorted({r["line"] for r in rows if r["line"]})
        bands = [b for b in ms.BANDS if b in {r["band"] for r in rows}]
        print(f"  {name:<24} {len(rows):>2} P&Ls"
              f"   lines {lines if lines else '-'}"
              f"   bands {bands if bands else '-'}")

    # brands that differ only by a suffix stay apart
    assert "Credit Karma $75" in fam and "CK Frontier $75" in fam
    assert "MoneyLion $75" in fam and "MoneyLion DCO $75" in fam
    assert "AMEX DCO $75" in fam and "AMEX DCO $0" in fam
    # the two Credit Karma fees are separate families
    assert "Credit Karma $39" in fam and "Credit Karma $75" in fam
    assert len(fam["Credit Karma $39"]) == 15, len(fam["Credit Karma $39"])

    # ---- matching to workbook tabs --------------------------------------
    tabs = ([s for s in SEGMENTS if "Google" not in s]        # Google absent
            + ["Credit Karma $75_ALL", "Experian $39_ALL"]
            + ["CREDIT  karma $39_$300  640+"])               # messy spelling
    matched, missing, unused = ms.match_tabs(SEGMENTS, tabs)
    print(f"\nmatched {len(matched)} of {len(SEGMENTS)}; "
          f"{len(missing)} with no tab; {len(unused)} tabs unused")
    assert all("Google" in s for s in missing), missing
    # case, spaces and underscores do not stop a match
    assert matched["Credit Karma $39_$300 640+"] in (
        "Credit Karma $39_$300 640+", "CREDIT  karma $39_$300  640+")
    # the _ALL tabs are left over, which is what the roll-up rows will use
    assert any("_ALL" in t for t in unused), unused
    print("  no tab for:", ", ".join(missing[:6]),
          "..." if len(missing) > 6 else "")
    print("  unused tabs:", ", ".join(unused))

    # ---- the three levels ------------------------------------------------
    # every level-2 and level-3 tab the workbook would really have
    tabs2 = list(SEGMENTS)
    for name, members in fam.items():
        for band in {m["band"] for m in members if m["band"]}:
            if any(m["line"] for m in members if m["band"] == band):
                tabs2.append(ms.level_names(members[0]["brand"],
                                            members[0]["fee"], None,
                                            band)["band"])
        if len(members) > 1 or any(m["line"] for m in members):
            tabs2.append(ms.level_names(members[0]["brand"],
                                        members[0]["fee"], None, None)["all"])

    rows = ms.heatmap_rows(parsed, tabs=tabs2)
    by_level = {lv: [r for r in rows if r["level"] == lv] for lv in ms.LEVELS}
    print(f"\n{len(rows)} heat-map rows = "
          + " + ".join(f"{len(v)} {k}" for k, v in by_level.items()))

    # every level-1 P&L survives, and nothing is written twice
    assert len(by_level["line"]) == len(SEGMENTS)
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names)), \
        sorted(n for n in names if names.count(n) > 1)

    # a band roll-up only where credit lines sit under it
    ck = [r for r in rows if r["family"] == "Credit Karma $75"]
    assert [r["name"] for r in ck if r["level"] == "band"] == [
        "Credit Karma $75 <=600", "Credit Karma $75 601-6",
        "Credit Karma $75 640+"], ck
    ml = [r for r in rows if r["family"] == "MoneyLion $75"]
    assert not [r for r in ml if r["level"] == "band"], ml

    # each roll-up sits directly under the rows it sums
    order = [r["level"] for r in ck]
    assert order[-1] == "all"
    for i, lv in enumerate(order[:-1]):
        if lv == "band":
            assert order[i - 1] == "line", order

    # a one-off with no _ALL tab gets no roll-up row
    tf = [r for r in ms.heatmap_rows(parsed, tabs=SEGMENTS)
          if r["family"] == "TF 7599 DSP Rule"]
    assert [r["level"] for r in tf] == ["line"], tf

    print("\nCredit Karma $75, as the heat map will show it:")
    for r in ck:
        pad = {"line": "    ", "band": "  ", "all": ""}[r["level"]]
        print(f"  {r['level']:<5} {pad}{r['name']}")

    print("\nall assertions passed")




def test_exclusions():
    """The P&Ls the heat map leaves out, and the ones it must not."""
    drop = ["TF 7599 DSP Rule", "Experian DSP $75 Rule 640+",
            "Experian DSP $75 Rule <=600", "Secured Card<=600",
            "MoneyLion DCO $75 <=600", "MoneyLion DCO $39 640+",
            "BrightMoney $75_$300 <=600",
            "Visa_ALL", "Amex_ALL", "Association_ALL", "Digital_ALL",
            "Omni_ALL", "<=600", "601-639", "640+"]
    keep = ["Credit Karma $75_$300 640+", "Credit Karma $75 640+",
            "Credit Karma $75_ALL", "MoneyLion $75 601-6",
            "Sunoco $0_$5000", "Organic Omni $10000 640+",
            "AMEX DCO $0 640+", "Experian $39_$2000 601-6",
            "CSOX $75_$400 <=600", "Credit Sesame $75_$400 <=600"]

    kept, dropped = ms.partition(drop + keep)
    assert sorted(kept) == sorted(keep), \
        ("wrongly kept", sorted(set(kept) - set(keep)),
         "wrongly dropped", sorted(set(keep) - set(kept)))
    print(f"\n{len(dropped)} excluded, {len(kept)} kept")
    for name, why in dropped:
        print(f"  {name:<32} {why}")

    # MoneyLion survives while MoneyLion DCO goes
    assert "MoneyLion $75 601-6" in kept
    assert all("DCO $75 <=600" not in k for k in kept)
    # AMEX DCO is not MoneyLion DCO and stays
    assert "AMEX DCO $0 640+" in kept

    # a rule that orphans a live family says so
    names = ["Creditcards.com $75 640+", "CREDITCARDS.COM_ALL"]
    k2, d2 = ms.partition(names)
    orphans = ms.orphaned_families(k2, d2)
    assert orphans and orphans[0][0] == "CREDITCARDS.COM_ALL", orphans
    print(f"\norphan warning: {orphans[0][0]} is the only roll-up for "
          f"{orphans[0][1]}")

    # ALWAYS_KEEP overrides the rules
    ms.ALWAYS_KEEP.append("CREDITCARDS.COM_ALL")
    try:
        k3, _d3 = ms.partition(names)
        assert "CREDITCARDS.COM_ALL" in k3
    finally:
        ms.ALWAYS_KEEP.remove("CREDITCARDS.COM_ALL")
    print("ALWAYS_KEEP brings one back")

    # CSOX and Credit Sesame resolve to the same thing
    assert ms.squash(ms.apply_synonyms("Credit Sesame $75 640+")) \
        == ms.squash("CSOX $75 640+")
    assert ms.parse(ms.apply_synonyms("Credit Sesame $75_$300 640+"))["family"] \
        == ms.parse("CSOX $75_$300 640+")["family"]
    print("Credit Sesame and CSOX are one family")


if __name__ == "__main__":
    main()
    test_exclusions()
