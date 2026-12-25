# 513100 Cathay historical PCF binary-format and identifier cross-check

Audit basis: GitHub Actions run [51758447644](https://github.com/weihao-bo788/513100-investment-manager/actions/runs/51758447644), artifact `sse-etf-page-js-audit.zip` (artifact ID `17838326323`).

## Purpose

This is a narrow follow-up to validate the actual downloaded bytes, rather than relying on the historical API's JSON wrapper, suggested filename, or report labels. It checks the listed ETF identifier, internal API/download identifier, trading dates, NAV fields, file signatures, and duplicate content hashes.

## Directly observed samples

| Requested / downloaded date | Actual file content format | Internal identifier in content | Listed ETF ID in content | TradingDay | PreTradingDay | NAV | SHA-256 |
|---|---|---:|---:|---:|---:|---:|---|
| 2026-12-25 | XML | XML has FundInstrumentID=513100 | 513100 | 20261225 | 20261223 | 1.8610 | `d43bbbbd89149c04eee5b3013adb4c2afdaedc04066e4c585b1d332cd78c13f9` |
| 2026-12-24 | XML | XML has FundInstrumentID=513100 | 513100 | 20261224 | 20261222 | 1.8381 | `d05c0e8d9228a58edd6e84e7efc768acf5beaa4a295dddeccf53e06da10977bd` |
| 2025-12-25 | XML | XML has FundInstrumentID=513100 | 513100 | 20251225 | 20251223 | 1.8032 | `e13a931f35e7813353a9d3ca54f28fe4f0c3b8ad98c8b298215ea83d861d8fdd` |
| 2020-04-20 | Legacy INI-like .ETF text | Fundid1=513101 | Legacy file has no separate FundInstrumentID field | 20200420 | 20200416 | 3.1950 | `4aed0da282f5a09e5c6e4ea667bd0f601063e6a19327ada86ca76487142eeccb` |
| 2013-05-15 | Legacy INI-like .ETF text | Fundid1=513101 | Legacy file has no separate FundInstrumentID field | 20130515 | 20130513 | 1.0010 | `5019450efac07d42e2c18de0249e716a008f0a020089d158a5bf83e768712291` |

All byte lengths, hashes, and field values above were recalculated from the ZIP artifact's actual binary members.

## Findings and corrections

1. The historical samples stored in the audit ZIP with names `historical-20130515.xml` and `historical-20200420.xml` are **not XML**. Their bytes begin with `[ETF]\r\n` and contain legacy key/value rows such as `Fundid1`, `TradingDay`, `PreTradingDay`, `NAVperCU`, and `NAV`. The local sample filename suffix was assigned by the audit script and is misleading. A parser must identify format from file content/signature, not extension.
2. In the 2013 and 2020 legacy files, `Fundid1=513101` is the file's own identifier. The current XML format uses `FundInstrumentID=513100`. The page itself displays the listed ETF code 513100, while the endpoint/download path uses 513101. This is evidence of a format-/source-side identifier mapping, not permission to replace the listed security code globally.
3. The 2026-12-24 current download and date-query historical download are byte-identical: both are 42,770 bytes and SHA-256 `d05c0e8d9228a58edd6e84e7efc768acf5beaa4a295dddeccf53e06da10977bd`. This confirms consistency between these two retrieval paths for that one date; it does not establish historical first-publication time.
4. The historical 2013 file reports `NAV=1.0010`, `PreTradingDay=20130513`; the earlier NAV/PCF audit noted this was the one PCF in its 3,311-file set without a corresponding F10 NAV date match. This requires a separate reconciliation of the fund's initial trading / NAV history and must remain a flagged exception, not silently dropped or imputed.
5. These five samples prove that the current historical endpoint can return valid-looking files from multiple eras. They do not prove complete daily coverage, original publication timestamps, or that each response is the original file distributed on its historical date.

## Parser requirements for the next stage

- Dispatch parser by byte signature / content, not URL extension or saved filename.
- For XML: parse `FundInstrumentID`, `TradingDay`, `PreTradingDay`, `NAV`, `NAVperCU`, `CreationRedemptionUnit`.
- For legacy text: parse `Fundid1`, `TradingDay`, `PreTradingDay`, `NAV`, `NAVperCU`, `CreationRedemptionUnit`, and `Recordnum`.
- Preserve both `requested_date` and returned `TradingDay`; reject or flag any mismatch.
- Keep `513101` as a source-specific legacy identifier and map it to listed ETF 513100 only with corroborating metadata; never rewrite the raw source field.
- Store raw bytes, SHA-256, exact request parameters, HTTP status, response Date header, and parser version.
- Compare historical file NAV against the correct prior published NAV record, while keeping date-availability uncertainty separate from numerical equality.

## Status

This stage is a binary-level sample validation only. Daily coverage and historical availability-time audit remain open. Formal backtest remains blocked.
