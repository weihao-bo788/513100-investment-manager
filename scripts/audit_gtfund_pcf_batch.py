#!/usr/bin/env python3
"""Read-only concurrent audit of Cathay's historical 513100 PCF download endpoint (page-confirmed primary-market code 513101).

This scan is intentionally limited to exchange-calendar sessions and records raw files and response metadata; it does not infer historical first-publication times.
"""
import concurrent.futures as cf
import hashlib, json, re, time
from datetime import datetime, timezone
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import exchange_calendars as xc

START = "2013-04-25"
END = datetime.now(timezone.utc).date().isoformat()
BASE = "https://m.gtfund.com/cochin/etf/download/513101/"
OUT = Path("gtfund-pcf-batch-audit")
RAW = OUT / "raw"
RAW.mkdir(parents=True, exist_ok=True)

def make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (compatible; read-only historical PCF availability audit)",
        "Accept": "application/xml,text/plain,*/*",
        "Referer": "https://e.gtfund.com/Etrade/Jijin/view/id/513100",
    })
    retry = Retry(total=1, connect=1, read=1, status=1,
                  backoff_factor=0.3, status_forcelist=[429,500,502,503,504],
                  allowed_methods=["GET"])
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8))
    return s

def parse_file(raw):
    txt = raw.decode("utf-8", errors="replace")
    out = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if b"<SSEPORTFOLIOCOMPOSITIONFILE" in raw.upper():
        out["format"] = "XML"
        for tag in ["FundInstrumentID","TradingDay","PreTradingDay","NAV","NAVperCU","RecordNum","RecordNumber"]:
            m = re.search(fr"<{tag}>(.*?)</{tag}>", txt, re.S | re.I)
            if m: out[tag] = m.group(1).strip()
    else:
        out["format"] = "legacy_text"
        for key in ["Fundid1","TradingDay","PreTradingDay","NAV","NAVperCU","Recordnum","RecordNum","Publish","CreationRedemption","CashComponent","EstimateCashComponent"]:
            m = re.search(fr"(?m)^{key}=(.*)$", txt)
            if m: out[key] = m.group(1).strip()
    return out

def fetch_one(ds):
    s = make_session()
    url = BASE + ds
    row = {"date": ds, "url": url}
    try:
        r = s.get(url, timeout=(8, 15), allow_redirects=True)
        row.update({
            "status": r.status_code, "final_url": r.url,
            "headers": {k:r.headers.get(k) for k in
                ["Date","Last-Modified","ETag","Age","Cache-Control","Expires",
                 "Content-Type","Content-Length","Server","Via","X-Cache"]
                if r.headers.get(k) is not None}
        })
        if r.status_code == 200 and r.content:
            row.update(parse_file(r.content))
            row["_raw"] = r.content
        else:
            row["body_preview"] = r.text[:250]
    except Exception as e:
        row["error"] = f"{type(e).__name__}: {e}"
    finally:
        s.close()
    return row

def main():
    cal = xc.get_calendar("XSHG")
    sessions = [x.strftime("%Y%m%d") for x in cal.sessions_in_range(START, END)]
    print(f"Trading sessions to audit: {len(sessions)}; {START} to {END}; workers=5", flush=True)
    rows = []
    started = time.time()
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(fetch_one, ds): ds for ds in sessions}
        done = 0
        for fut in cf.as_completed(futures):
            row = fut.result()
            raw = row.pop("_raw", None)
            if raw is not None:
                p = RAW / row["date"][:4] / f'{row["date"]}.pcf'
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw)
                row["raw_file"] = str(p)
                td = str(row.get("TradingDay","")).replace("-","")
                if td and td != row["date"]:
                    row["anomaly"] = "TradingDay_mismatch"
                if row.get("format") == "XML" and not row.get("FundInstrumentID"):
                    row["anomaly"] = "XML_missing_FundInstrumentID"
                if row.get("format") == "legacy_text" and not row.get("Fundid1"):
                    row["anomaly"] = "legacy_missing_Fundid1"
                if not row.get("PreTradingDay"):
                    row["anomaly"] = "missing_PreTradingDay"
                try:
                    float(row.get("NAV", ""))
                except (TypeError, ValueError):
                    row["anomaly"] = "missing_or_invalid_NAV"
            rows.append(row)
            done += 1
            if done % 100 == 0 or done == len(sessions):
                ok = sum(x.get("status") == 200 and x.get("bytes",0)>0 for x in rows)
                print(f"progress {done}/{len(sessions)}; HTTP200 files={ok}; elapsed={time.time()-started:.1f}s", flush=True)

    rows.sort(key=lambda x:x["date"])
    counts = {
        "sessions": len(sessions),
        "http_200_nonempty": sum(x.get("status")==200 and x.get("bytes",0)>0 for x in rows),
        "http_404": sum(x.get("status")==404 for x in rows),
        "other_http": sum(x.get("status") not in (200,404) for x in rows if "status" in x),
        "errors": sum("error" in x for x in rows),
        "trading_day_mismatch": sum(x.get("anomaly")=="TradingDay_mismatch" for x in rows),
        "format_parse_anomalies": sum(bool(x.get("anomaly")) and x.get("anomaly") != "TradingDay_mismatch" for x in rows),
        "xml": sum(x.get("format")=="XML" for x in rows),
        "legacy_text": sum(x.get("format")=="legacy_text" for x in rows),
    }
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "fund_code":"513100","read_only":True,"start_date":START,"end_date":END,
        "calendar":"exchange_calendars XSHG; reference calendar, not raw SSE publication log",
        "workers":5,"counts":counts,
        "http_404_dates":[x["date"] for x in rows if x.get("status")==404],
        "non_200_dates":[x for x in rows if x.get("status") not in (200,404) or "error" in x],
        "anomalies":[x for x in rows if x.get("anomaly")],
        "first_success_by_year":{},
        "last_success_by_year":{},
        "timestamp_evidence":"HTTP Date is retrieval time; Last-Modified/ETag are recorded if present but require separate semantic validation. This scan does not establish historical first-publication time."
    }
    for x in rows:
        if x.get("status")==200 and x.get("bytes",0)>0:
            y=x["date"][:4]
            report["first_success_by_year"].setdefault(y,x)
            report["last_success_by_year"][y]=x
    (OUT/"daily-index.jsonl").write_text("".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rows),encoding="utf-8")
    (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"counts":counts,"first_success_by_year":{y:v["date"] for y,v in report["first_success_by_year"].items()},
                      "last_success_by_year":{y:v["date"] for y,v in report["last_success_by_year"].items()},
                      "http_404_count":len(report["http_404_dates"]),
                      "anomaly_count":len(report["anomalies"]),
                      "elapsed_seconds":round(time.time()-started,1)},ensure_ascii=False,indent=2),flush=True)

if __name__ == "__main__":
    main()
