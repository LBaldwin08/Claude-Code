---
name: company-profile
description: Build a sourced company profile of a public company as a document, starting from its investor relations (IR) site URL, ticker or name. Pulls the filing index and financials from SEC EDGAR, reads the 10-K, latest 10-Q, proxy and recent 8-Ks, and writes a structured profile with every fact cited. Use when the user says "company profile", "profile [company]", "tear sheet", "company overview", or gives an IR site and asks what the company is about.
---

# Company profile

Produce a factual, sourced profile of a public company as a **document** (use the
docs skill / Claude Docs connector; fall back to the docx skill only if the user
asks for Word). The user usually gives an investor relations URL; a ticker or
name is enough.

## 1. Identify the company

- From the IR URL, get the company name and ticker (the URL itself, the page
  title, or the user's message). Confirm the ticker if it is ambiguous.
- US filers: everything authoritative is on SEC EDGAR. Non-US companies that
  file 20-F/40-F are also on EDGAR; others (no SEC filings) rely on the IR
  site's annual report PDF — say so in the profile.

## 2. Pull EDGAR data (primary source)

Run the bundled script (needs network access to `data.sec.gov`, and to
`www.sec.gov` for ticker lookup and documents):

```bash
export SEC_USER_AGENT="Name contact@email"   # SEC requires a declared contact; ask the user, never invent one
python3 -I .claude/skills/company-profile/scripts/edgar_financials.py <TICKER or CIK> --out <scratch dir>
```

It prints and saves (`summary.json`) company identifiers, recent 10-K / 10-Q /
DEF 14A / 8-K links, and financial tables (3 fiscal years, latest quarter, YTD).
**Every number comes from the most recent 10-K or 10-Q**, so prior years are on
the restated basis (stock splits, reclassifications). Never mix values from
older filings into the same table — that is how split-unadjusted EPS sneaks in.

If `SEC_USER_AGENT` is not set, `data.sec.gov` usually still works when you pass
the CIK, but `www.sec.gov` (documents, ticker list) returns "Undeclared
Automated Tool". Ask the user for a contact email; do not use one they haven't
approved, and do not disguise the request as a browser.

## 3. Read the filings

Fetch the document URLs from the script output and extract:

| From | Extract |
|---|---|
| 10-K Item 1 (Business) | What the company does, products/segments, customers, geography, employees, competition |
| 10-K Item 1A (Risk factors) | The 5–8 most company-specific risks (skip boilerplate) |
| 10-K Item 7 (MD&A) | Revenue drivers, segment/region mix, key operating metrics, outlook language |
| 10-K Item 5 / notes | Buyback authorization, dividends, debt maturities |
| Latest 10-Q MD&A | What changed this year |
| DEF 14A | CEO/CFO/chair, board composition, CEO pay, top holders (5% owners) |
| 8-Ks (by item code) | 1.01/1.02 material agreements, 2.01 acquisitions, 2.02 earnings, 5.02 leadership changes, 5.07 vote results, 8.01 other events |
| Earnings 8-K exhibit 99.1 / shareholder letter | Latest guidance and management commentary |

Then use the IR site for what EDGAR lacks: latest investor presentation, events
calendar, and segment KPIs. Many IR sites (Q4, Notified, Cloudflare-protected)
block automated fetching — if so, note it and move on; do not try to evade it.

## 4. Write the document

Title: `<Company> (<TICKER>) — Company Profile`, dated, with "Prepared from SEC
filings through <latest filing date>". Sections, in order:

1. **Snapshot** — table: legal name, ticker/exchange, CIK, HQ, incorporation,
   fiscal year end, shares outstanding (date), public float (date), employees,
   CEO, website.
2. **Business overview** — 2–3 paragraphs: what it sells, to whom, how it makes money.
3. **Segments and revenue mix** — table by segment and/or region with % of total.
4. **Financial summary** — one table: the last 3 fiscal years plus a
   **trailing twelve months (TTM)** column to the latest 10-Q (from the
   script's `ttm` output; omit it when the latest filing is the 10-K). Rows:
   revenue, growth % (TTM vs the prior TTM), operating income and margin, net
   income, diluted EPS (TTM EPS is a sum of periods — mark approximate),
   operating cash flow, capex, free cash flow (OCF − capex, labeled as a
   calculation). Do not use year-to-date columns. State units ($M) and the TTM
   formula (FY + current YTD − prior-year YTD) under the table. A quarterly
   revenue/margin chart is optional; it must not repeat the table's numbers.
5. **Strategy and outlook** — management's stated priorities and guidance, quoted or closely paraphrased.
6. **Recent developments** — dated list of the last ~12 months of material events (from 8-Ks).
7. **Leadership and governance** — executives, board chair, board size/independence, CEO pay.
8. **Key risks** — 5–8 bullets, company-specific.
9. **Competitive landscape** — competitors named in the 10-K, plus positioning.
10. **Capital allocation** — buybacks and dividends (fiscal years + TTM), M&A, cash, debt and net debt at the latest balance sheet date.
11. **Sources** — every filing used, with form, date and link.

## Rules

- Cite the filing (form + date, linked) for every figure and claim. Computed
  values (growth %, margins, FCF) are labeled as calculations.
- Prefer the company's own words over adjectives. No investment recommendation,
  no price target, no valuation opinion unless the user asks.
- If something could not be verified from a source you read, either leave it out
  or mark it clearly **[unverified — from background knowledge]**. Never fill a
  gap with a confident guess.
- Note the data cut-off: anything after the latest filing is not covered.
- Finish with a short chat message: the doc link and any gaps (blocked sources,
  missing data).
