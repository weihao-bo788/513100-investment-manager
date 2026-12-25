#!/usr/bin/env python3
"""Inspect ZIP central directories via HTTP range requests; avoid downloading full daily PCF archives."""
import hashlib, json, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from remotezip import RemoteZip

OUT=Path("pcf-zip-entry-audit")
OUT.mkdir(parents=True, exist_ok=True)
API="https://api.github.com/repos/y1han/china_etf_pcf/releases"
s=requests.Session()
retry=Retry(total=10,connect=10,read=10,status=10,backoff_factor=2.0,status_forcelist=[429,500,502,503,504],allowed_methods=["GET","HEAD"],raise_on_status=True)
s.mount("https://",HTTPAdapter(max_retries=retry))
s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-zip-entry-audit/1.0"})
releases=[]
page=1
while True:
    r=s.get(API,params={"per_page":20,"page":page},timeout=(20,120))
    r.raise_for_status()
    batch=r.json()
    if not batch: break
    releases.extend(batch)
    if len(batch)<20: break
    page+=1
    time.sleep(1.0)

records=[]
for rel in releases:
    tag=str(rel.get("tag_name",""))
    try:
        datetime.strptime(tag,"%Y%m%d")
    except ValueError:
        continue
    asset=next((a for a in rel.get("assets",[]) if a.get("name")==tag+".zip"),None)
    row={"date":tag,"asset_found":bool(asset),"asset_size":asset.get("size") if asset else None,
         "asset_digest":asset.get("digest") if asset else None,"zip_entry_listing_ok":False,
         "pcf_513100_xml_found":False,"matching_entries":[],"error":None}
    if asset:
        try:
            # RemoteZip reads the ZIP central directory using HTTP Range requests.
            with RemoteZip(asset["browser_download_url"]) as zf:
                names=zf.namelist()
            matches=[n for n in names if n.replace("\\","/").upper().endswith("SH/513100.SH.XML")]
            if not matches:
                matches=[n for n in names if n.upper().endswith("513100.SH.XML")]
            row.update({"zip_entry_listing_ok":True,"zip_entry_count":len(names),
                        "pcf_513100_xml_found":bool(matches),"matching_entries":matches,
                        "zip_names_sha256":hashlib.sha256("\\n".join(names).encode()).hexdigest()})
        except Exception as e:
            row["error"]=f"{type(e).__name__}: {e}"[:1000]
    records.append(row)
    print(json.dumps(row,ensure_ascii=False))
    time.sleep(.15)

report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"read_only":True,
 "method":"HTTP Range requests to read ZIP central directories; does not download or parse full ZIP members",
 "release_records":len(records),"assets_found":sum(x["asset_found"] for x in records),
 "central_directory_read_success":sum(x["zip_entry_listing_ok"] for x in records),
 "pcf_513100_xml_found":sum(x["pcf_513100_xml_found"] for x in records),
 "central_directory_read_failed":[x["date"] for x in records if not x["zip_entry_listing_ok"]],
 "asset_missing":[x["date"] for x in records if not x["asset_found"]],
 "xml_missing":[x["date"] for x in records if x["zip_entry_listing_ok"] and not x["pcf_513100_xml_found"]],
 "records":records}
raw=json.dumps(report,ensure_ascii=False,indent=2).encode()
(OUT/"zip-entry-audit.json").write_bytes(raw)
(OUT/"zip-entry-audit.sha256").write_text(hashlib.sha256(raw).hexdigest()+"  zip-entry-audit.json\\n")
print("SUMMARY "+json.dumps({k:v for k,v in report.items() if k!="records"},ensure_ascii=False))

# Re-run full read-only ZIP central-directory coverage audit.
