#!/usr/bin/env python3
"""Pull a public company's filing index and key financials from SEC EDGAR.

Usage:  python3 edgar_financials.py <TICKER or CIK> [--out DIR]

Uses only data.sec.gov / www.sec.gov JSON endpoints. SEC requires a User-Agent
naming the requester with a contact email: set SEC_USER_AGENT, e.g.
  export SEC_USER_AGENT="Jane Doe jane@example.com"

Writes to DIR (default ./edgar_<ticker>):
  submissions.json, companyfacts.json   raw downloads
  summary.json                          company facts, recent filings, financial tables
and prints a Markdown summary.

Every figure is taken from the MOST RECENT 10-K (annual, up to 3 fiscal years)
or MOST RECENT 10-Q (latest quarter and year-to-date), so prior periods are on
the restated, current basis (e.g. after stock splits) and each number has an
accession number to cite.
"""
import json, os, sys, urllib.request

UA = os.environ.get("SEC_USER_AGENT", "company-profile-skill (contact: set SEC_USER_AGENT)")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def resolve_cik(arg):
    if arg.isdigit():
        return arg.zfill(10)
    try:
        tickers = get("https://www.sec.gov/files/company_tickers.json")
    except Exception as e:
        sys.exit(f"Could not look up ticker {arg} ({e}). Pass the CIK instead, or set SEC_USER_AGENT with a contact email.")
    for t in tickers.values():
        if t["ticker"].upper() == arg.upper():
            return str(t["cik_str"]).zfill(10)
    sys.exit(f"Ticker {arg} not found in SEC ticker list.")

# Each metric lists candidate XBRL concepts in preference order; the first one
# present in the filing is used.
FLOW = {  # duration items (income statement / cash flow)
    "Revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "Cost of revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "Operating income": ["OperatingIncomeLoss"],
    "Net income": ["NetIncomeLoss", "ProfitLoss"],
    "Diluted EPS": ["EarningsPerShareDiluted"],
    "Operating cash flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "Capital expenditures": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "Share repurchases": ["PaymentsForRepurchaseOfCommonStock"],
    "Dividends paid": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "R&D / technology": ["ResearchAndDevelopmentExpense"],
}
STOCK = {  # point-in-time items (balance sheet)
    "Cash and equivalents": ["CashAndCashEquivalentsAtCarryingValue"],
    "Short-term investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent"],
    "Total assets": ["Assets"],
    "Long-term debt (non-current)": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "Debt, current portion": ["LongTermDebtCurrent", "ShortTermBorrowings"],
    "Stockholders' equity": ["StockholdersEquity"],
}

def days(f):
    from datetime import date
    s, e = f.get("start"), f.get("end")
    if not s: return None
    return (date.fromisoformat(e) - date.fromisoformat(s)).days

def facts_in(gaap, concept, accn):
    if concept not in gaap: return []
    out = []
    for unit, rows in gaap[concept]["units"].items():
        for r in rows:
            if r.get("accn") == accn:
                out.append({**r, "unit": unit})
    return out

def table(gaap, accn, want_flow, want_stock, flow_filter):
    res = {}
    for name, concepts in want_flow.items():
        for c in concepts:
            rows = [r for r in facts_in(gaap, c, accn) if flow_filter(r)]
            if rows:
                res[name] = {"concept": c, "unit": rows[0]["unit"],
                             "values": {f'{r["start"]}..{r["end"]}': r["val"] for r in sorted(rows, key=lambda r: (r["end"], r["start"]))}}
                break
    for name, concepts in want_stock.items():
        for c in concepts:
            rows = [r for r in facts_in(gaap, c, accn) if "start" not in r]
            if rows:
                res[name] = {"concept": c, "unit": rows[0]["unit"],
                             "values": {r["end"]: r["val"] for r in sorted(rows, key=lambda r: r["end"])}}
                break
    return res

def fmt(v, unit):
    if unit.startswith("USD/"): return f"{v:,.2f}"
    if unit == "USD": return f"{v/1e6:,.0f}"
    return f"{v:,}"

def main():
    args = sys.argv[1:]
    if not args: sys.exit(__doc__)
    out = None
    if "--out" in args:
        i = args.index("--out"); out = args[i+1]; del args[i:i+2]
    cik = resolve_cik(args[0])
    out = out or f"edgar_{args[0].lower()}"
    os.makedirs(out, exist_ok=True)

    subs = get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    facts = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
    json.dump(subs, open(f"{out}/submissions.json", "w"))
    json.dump(facts, open(f"{out}/companyfacts.json", "w"))

    r = subs["filings"]["recent"]
    cik_int = int(cik)
    def url(i):
        return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{r['accessionNumber'][i].replace('-', '')}/{r['primaryDocument'][i]}"
    filings, latest, counts = [], {}, {}
    limits = {"10-K": 1, "10-Q": 1, "DEF 14A": 1, "8-K": 10, "20-F": 1, "40-F": 1, "6-K": 5, "S-1": 1}
    for i, form in enumerate(r["form"]):
        if form in limits and counts.get(form, 0) < limits[form]:
            counts[form] = counts.get(form, 0) + 1
            f = {"form": form, "filed": r["filingDate"][i], "period": r["reportDate"][i],
                 "accession": r["accessionNumber"][i], "items": r["items"][i], "url": url(i)}
            filings.append(f); latest.setdefault(form, f)

    gaap = facts["facts"].get("us-gaap", {})
    dei = facts["facts"].get("dei", {})
    summary = {
        "name": subs["name"], "cik": cik, "tickers": subs.get("tickers"), "exchanges": subs.get("exchanges"),
        "sic": subs.get("sicDescription"), "state_of_incorporation": subs.get("stateOfIncorporation"),
        "fiscal_year_end": subs.get("fiscalYearEnd"), "business_address": subs.get("addresses", {}).get("business"),
        "website": subs.get("website"), "former_names": subs.get("formerNames"),
        "filings": filings,
    }
    for k, concept in [("shares_outstanding", "EntityCommonStockSharesOutstanding"), ("public_float_usd", "EntityPublicFloat")]:
        rows = [x for u in dei.get(concept, {}).get("units", {}).values() for x in u]
        if rows:
            x = max(rows, key=lambda x: x["end"]); summary[k] = {"value": x["val"], "as_of": x["end"], "accession": x["accn"]}

    if not gaap:
        summary["note"] = "No us-gaap XBRL facts (foreign filer using IFRS?). Check facts['ifrs-full'] or read the annual report."
    if "10-K" in latest and gaap:
        a = latest["10-K"]
        summary["annual"] = {"source": a, "data": table(gaap, a["accession"], FLOW, STOCK, lambda x: (days(x) or 0) > 350)}
    if "10-Q" in latest and gaap:
        q = latest["10-Q"]
        summary["quarter"] = {"source": q, "data": table(gaap, q["accession"], FLOW, STOCK, lambda x: 80 < (days(x) or 0) < 100)}
        summary["ytd"] = {"source": q, "data": table(gaap, q["accession"], FLOW, {}, lambda x: (days(x) or 0) > 170)}
    json.dump(summary, open(f"{out}/summary.json", "w"), indent=2)

    # Markdown printout
    print(f"# {summary['name']} (CIK {cik}) {summary['tickers']} {summary['exchanges']}")
    print(f"SIC: {summary['sic']} | Inc: {summary['state_of_incorporation']} | FYE: {summary['fiscal_year_end']}")
    for k in ("shares_outstanding", "public_float_usd"):
        if k in summary: print(f"{k}: {summary[k]['value']:,} as of {summary[k]['as_of']}")
    print("\n## Recent filings")
    for f in filings: print(f"- {f['form']} filed {f['filed']} (period {f['period']}) {f['items'] or ''} {f['url']}")
    for key in ("annual", "quarter", "ytd"):
        if key not in summary: continue
        s = summary[key]
        print(f"\n## {key} — from {s['source']['form']} {s['source']['accession']} (USD millions except per share)")
        for name, d in s["data"].items():
            vals = " | ".join(f"{p}: {fmt(v, d['unit'])}" for p, v in d["values"].items())
            print(f"- {name} [{d['concept']}]: {vals}")
    print(f"\nWrote {out}/summary.json")

if __name__ == "__main__":
    main()
