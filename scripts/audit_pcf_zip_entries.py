#!/usr/bin/env python3
"""Inspect daily PCF archive ZIPs by full download, verify GitHub asset SHA-256, and list 513100 XML entries."""
import hashlib, io, json, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import zipfile

OUT=Path("pcf-zip-entry-audit")
OUT.mkdir(parents=True, exist_ok=True)
API="https://api.github.com/repos/y1han/china_etf_pcf/releases"
def session():
    s=requests.Session()
    retry=Retry(total=8,connect=8,read=8,status=8,backoff_factor=1.5,
      status_forcelist=[429,500,502,503,504],allowed_methods=["GET"],raise_on_status=True)
    s.mount("https://",HTTPAdapter(max_retries=retry))
    s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-zip-entry-audit/2.0"})
    return s

api=session()
releases=[]
page=1
while True:
    r=api.get(API,params={"per_page":20,"page":page},timeout=(20,120))
    r.raise_for_status()
    batch=r.json()
    if not batch: break
    releases.extend(batch)
    if len(batch)<20: break
    page+=1
    time.sleep(.5)

tasks=[]
for rel in releases:
    tag=str(rel.get("tag_name",""))
    try: datetime.strptime(tag,"%Y%m%d")
    except ValueError: continue
    asset=next((a for a in rel.get("assets",[]) if a.get("name")==tag+".zip"),None)
    tasks.append((tag,asset))

def inspect(item):
    tag,asset=item
    row={"date":tag,"asset_found":bool(asset),"asset_size":asset.get("size") if asset else None,
      "asset_digest":asset.get("digest") if asset else None,"zip_download_ok":False,
      "asset_digest_match":None,"zip_entry_listing_ok":False,"pcf_513100_xml_found":False,
      "matching_entries":[],"error":None}
    if not asset: return row
    try:
      s=session()
      r=s.get(asset["browser_download_url"],timeout=(30,180))
      r.raise_for_status()
      raw=r.content
      row.update({"zip_http_status":r.status_code,"zip_bytes":len(raw),"zip_download_ok":True})
      digest=hashlib.sha256(raw).hexdigest()
      expected=(asset.get("digest") or "").removeprefix("sha256:") or None
      row.update({"asset_sha256_actual":digest,"asset_digest_match":digest==expected if expected else None})
      if expected and digest!=expected: raise ValueError("Downloaded ZIP SHA-256 differs from GitHub asset digest")
      with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names=zf.namelist()
      normalized=[n.replace("\\","/") for n in names]
      matches=[n for n in normalized if n.upper().endswith(("SH/513100.SH.XML","SH/513100.XML"))]
      if not matches: matches=[n for n in normalized if n.upper().endswith(("/513100.SH.XML","/513100.XML"))]
      row.update({"zip_entry_listing_ok":True,"zip_entry_count":len(names),
        "pcf_513100_xml_found":bool(matches),"matching_entries":matches,
        "zip_names_sha256":hashlib.sha256("\n".join(names).encode()).hexdigest()})
    except Exception as e:
      row["error"]=f"{type(e).__name__}: {e}"[:1200]
    return row

records=[]
with ThreadPoolExecutor(max_workers=8) as pool:
    futs={pool.submit(inspect,x):x[0] for x in tasks}
    for fut in as_completed(futs):
      row=fut.result(); records.append(row)
      print(json.dumps(row,ensure_ascii=False),flush=True)
records.sort(key=lambda x:x["date"],reverse=True)
report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"read_only":True,
 "method":"Full ZIP download; verify SHA-256 against GitHub Release asset digest; inspect central directory locally. Eight concurrent downloads.",
 "release_records":len(records),"assets_found":sum(x["asset_found"] for x in records),
 "zip_download_success":sum(x["zip_download_ok"] for x in records),
 "asset_digest_match":sum(x["asset_digest_match"] is True for x in records),
 "central_directory_read_success":sum(x["zip_entry_listing_ok"] for x in records),
 "pcf_513100_xml_found":sum(x["pcf_513100_xml_found"] for x in records),
 "central_directory_read_failed":[x["date"] for x in records if not x["zip_entry_listing_ok"]],
 "asset_missing":[x["date"] for x in records if not x["asset_found"]],
 "xml_missing":[x["date"] for x in records if x["zip_entry_listing_ok"] and not x["pcf_513100_xml_found"]],
 "digest_mismatch":[x["date"] for x in records if x["asset_digest_match"] is False],
 "records":records}
raw=json.dumps(report,ensure_ascii=False,indent=2).encode()
(OUT/"zip-entry-audit.json").write_bytes(raw)
(OUT/"zip-entry-audit.sha256").write_text(hashlib.sha256(raw).hexdigest()+"  zip-entry-audit.json\n")
print("SUMMARY "+json.dumps({k:v for k,v in report.items() if k!="records"},ensure_ascii=False),flush=True)
