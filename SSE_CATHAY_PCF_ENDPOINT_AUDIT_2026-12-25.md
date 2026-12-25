# 513100 SSE / Cathay PCF browser and endpoint audit

- Audit run: GitHub Actions run [51758447644](https://github.com/weihao-bo788/513100-investment-manager/actions/runs/51758447644)
- Source commit: `76bc01b860746873e6b2e0d1c37d55808614b71c`
- Captured: 2026-12-25 08:53–08:54 UTC
- Mode: read-only; no login, state-changing transaction, guessed historical date parameter, or POST was used.
- Evidence artifact: `sse-etf-page-js-audit.zip`, artifact ID `17838326323`, SHA-256 `1459b1f589b0e356fee09eb16b3c015b111950789d006f842134a5b5730c3d0f` (GitHub artifact expires 2027-01-24).

## Results

### 1. SSE official page and live information endpoint

- Verified official 513100 detail page: https://www.sse.com.cn/disclosure/fund/etflist/detail.shtml?etfClass=33&fundid=513100
- Page loaded successfully. The live browser Network audit captured two same-origin query.sse.com.cn GET JSONP requests, both HTTP 200, returning the 513100 fund summary and constituent data.
- A separate read-only GET to the live PCF information query returned HTTP 200 and current fields: trading day 2026-12-25, previous trading day 2026-12-23, NAV 1.8610, NAV per creation unit 930491.35, ETF type 44, file ID 1547846.
- The tested SSE PCF download GET endpoint returned HTTP 200 but its body was an application error: `success=false`, `系统繁忙`. Three attempts returned the same 105-byte error body. This is not a successful PCF download.
- Browser selectors for the PCF disclosure tab/download control on the new official page were not found; this does not invalidate the independently captured live query responses.

### 2. Cathay Fund official page and exact customer-service URL

- Official ETF index page: https://www.gtfund.com/product/productlist/etf/index.html (HTTP 200).
- The page's visible 513100 PCF link points to https://www.gtfund.com/webapps/etf/etf!ksch?fundcode=513100; that legacy URL returned 404 in this run.
- Exact customer-service URL tested: https://e.gtfund.com/Etrade/Jijin/view/id/513100 (HTTP 200). Its visible PCF tab and page-owned download handler worked; a current PCF file was downloaded.
- The live PCF panel identifies fund 513100, but the download filename/API uses internal code 513101. Treat 513101 as a source-side PCF identifier only after validating returned FundInstrumentID / fund code; do not confuse it with the listed ETF code 513100.
- The detail page exposed a historical query API (`api=info.etf`) and date-specific historical PCF samples were fetched successfully for 2013-05-15, 2020-04-20, 2025-12-25, and 2026-12-24. Each returned constituent data and a downloadable historical PCF file. Sample files and SHA-256 hashes are retained in the artifact.
- In the samples, the 2013 and 2020 files use the legacy `.ETF` format; 2025/2026 use XML. This supports format-aware historical parsing and demonstrates current historical retrieval capability.

## Critical limitation: not a first-publication-time audit

This run proves that current pages and endpoints can return current or historical PCF content, and records the exact HTTP response timestamps observed during this audit. It does **not** prove when each historical daily PCF was first published or when it became publicly available on its original trading date. The historical API can serve backfilled records today; current response Date headers and file download times must not be treated as historical publication timestamps.

## Backtest readiness

- Useful progress: an official-source retrieval path for historical PCF content is now demonstrated across multiple format eras, including a 2013 sample.
- Still unverified: per-date original first-publication/availability timestamps; completeness and survivorship of the historical date series; whether the historical API's returned records exactly match the original files available at each historical decision time.
- SSE live PCF metadata endpoint is usable, but the tested SSE download endpoint was intermittently/application-erroring during this run.
- Formal backtest remains **blocked** until the historical availability-time/look-ahead audit and date-series completeness checks are resolved. Do not infer a pass from successful historical downloads.
