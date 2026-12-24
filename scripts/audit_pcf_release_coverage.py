#!/usr/bin/env python3
"""Read-only coverage audit of public china_etf_pcf daily Releases against XSHG sessions."""
import hashlib, json, time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
import requests
import exchange_calendars as xc

OUT=Path("pcf-release-coverage")
OUT.mkdir(parents=True,exist_ok=True)
OWNER_REPO="y1han/china_etf_pcf"
API=f"https://api.github.com/repos/{OWNER_REPO}/releases"
s=requests.Session()
s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-release-coverage-audit/1.0"})
releases=[]
page=1
while True:
    r=s.get(API,params={"per_page":100,"page":page},timeout=60)
    r.raise_for_status()
    batch=r.json()
    if not batch: break
    releases.extend(batch)
    if len(batch)<100: break
    page+=1
    time.sleep(.2)

records=[]
for rel in releases:
    tag=str(rel.get("tag_name",""))
    try:
        d=datetime.strptime(tag,"%Y%m%d").date()
        valid=True
    except ValueError:
        d=None; valid=False
    assets=rel.get("assets",[])
    zip_asset=next((a for a in assets if valid and a.get("name")==tag+".zip"),None)
    pub=rel.get("published_at")
    sh=None
    if pub:
        sh=datetime.fromisoformat(pub.replace("Z","+00:00")).astimezone(
            __import__("zoneinfo").ZoneInfo("Asia/Shanghai")).isoformat()
    records.append({
        "tag":tag,"valid_yyyymmdd":valid,"date":d.isoformat() if d else None,
        "published_at_utc":pub,"published_at_shanghai":sh,
        "zip_asset_found":bool(zip_asset),
        "zip_asset_size":zip_asset.get("size") if zip_asset else None,
        "zip_asset_digest":zip_asset.get("digest") if zip_asset else None,
        "release_url":rel.get("html_url")
    })

valid_dates=sorted({x["date"] for x in records if x["valid_yyyymmdd"]})
asset_dates=sorted({x["date"] for x in records if x["valid_yyyymmdd"] and x["zip_asset_found"]})
if not valid_dates:
    raise RuntimeError("No YYYYMMDD release tags found")
start=date.fromisoformat(min(valid_dates)); end=date.fromisoformat(max(valid_dates))
cal=xc.get_calendar("XSHG")
sessions={x.strftime("%Y-%m-%d") for x in cal.sessions_in_range(start.isoformat(),end.isoformat())}
session_dates=sorted(sessions)
release_set=set(valid_dates); asset_set=set(asset_dates)
missing_release=sorted(sessions-release_set)
missing_asset=sorted(sessions-asset_set)
non_session_releases=sorted(release_set-sessions)
times=[]
for x in records:
    if x["published_at_shanghai"]:
        times.append(x["published_at_shanghai"])
after_open=sum(1 for x in records if x["published_at_shanghai"] and x["published_at_shanghai"][11:19] >= "09:30:00")
before_830=sum(1 for x in records if x["published_at_shanghai"] and x["published_at_shanghai"][11:19] < "08:30:00")
months=Counter(x[:7] for x in asset_dates)
report={
 "generated_at_utc":datetime.now(timezone.utc).isoformat(),
 "read_only":True,"repository":OWNER_REPO,
 "release_count":len(records),"valid_yyyymmdd_release_count":len(valid_dates),
 "release_date_min":min(valid_dates),"release_date_max":max(valid_dates),
 "matching_daily_zip_asset_count":len(asset_dates),
 "xshg_calendar_reference":"exchange_calendars XSHG package; secondary reference calendar, not an exchange-published raw calendar",
 "calendar_session_count_in_release_date_span":len(sessions),
 "sessions_with_release":len(sessions & release_set),
 "sessions_with_matching_zip_asset":len(sessions & asset_set),
 "sessions_missing_release":missing_release,
 "sessions_missing_matching_zip_asset":missing_asset,
 "release_dates_outside_xshg_sessions":non_session_releases,
 "duplicate_date_tags":sorted(d for d,c in Counter(valid_dates).items() if c>1),
 "invalid_date_tags":[x["tag"] for x in records if not x["valid_yyyymmdd"]],
 "release_asset_month_counts":dict(sorted(months.items())),
 "published_after_0930_shanghai_count":after_open,
 "published_before_0830_shanghai_count":before_830,
 "timestamp_caveat":"GitHub Release published_at is third-party archive publication time only; it is not SSE PCF upload, generation, distribution, or market first-availability time.",
 "records":records
}
raw=json.dumps(report,ensure_ascii=False,indent=2).encode()
(OUT/"release-coverage-report.json").write_bytes(raw)
(OUT/"release-coverage-report.sha256").write_text(hashlib.sha256(raw).hexdigest()+"  release-coverage-report.json\n")
print(json.dumps({k:v for k,v in report.items() if k!="records"},ensure_ascii=False,indent=2))
