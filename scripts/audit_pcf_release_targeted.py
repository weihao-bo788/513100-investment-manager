#!/usr/bin/env python3
"""Inspect two public china_etf_pcf release ZIPs and compare any 513100 PCF to Cathay's official mirror."""
import hashlib, io, json, time, zipfile
from datetime import datetime, timezone
from pathlib import Path
import requests
import xml.etree.ElementTree as ET
OUT=Path("pcf-release-targeted-audit"); OUT.mkdir(parents=True,exist_ok=True)
DATES=["20260112","20261225"]
API="https://api.github.com/repos/y1han/china_etf_pcf/releases/tags/{}"
GTFUND="https://m.gtfund.com/cochin/etf/download/513100/{}"
S=requests.Session(); S.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-targeted-release-audit/1.0"})
def sha(b): return hashlib.sha256(b).hexdigest()
def lname(tag): return tag.rsplit("}",1)[-1]
def fields(raw):
 root=ET.fromstring(raw); d={}
 for el in root.iter():
  k=lname(el.tag)
  if el.text and k not in d: d[k]=el.text.strip()
 return {"root":lname(root.tag),"fund_code":d.get("FundInstrumentID") or d.get("Fundid1"),"trading_day":d.get("TradingDay"),"pre_trading_day":d.get("PreTradingDay"),"nav":d.get("NAV"),"nav_per_cu":d.get("NAVperCU"),"record_num":d.get("RecordNum") or d.get("RecordNumber"),"component_count":sum(1 for x in root.iter() if lname(x.tag)=="Component")}
records=[]
for day in DATES:
 row={"date":day}
 try:
  mr=S.get(API.format(day),timeout=60); mr.raise_for_status(); rel=mr.json()
  row.update({"release_url":rel.get("html_url"),"release_published_at_utc":rel.get("published_at")})
  assets=[a for a in rel.get("assets",[]) if a.get("name")==day+".zip"]
  if len(assets)!=1: raise RuntimeError(f"Expected one {day}.zip asset, found {len(assets)}")
  asset=assets[0]; expected=(asset.get("digest") or "").removeprefix("sha256:") or None
  row.update({"asset_size_expected":asset.get("size"),"asset_sha256_expected":expected,"asset_created_at":asset.get("created_at"),"asset_url":asset.get("browser_download_url")})
  zr=S.get(asset["browser_download_url"],timeout=180); zr.raise_for_status(); zb=zr.content; actual=sha(zb)
  row.update({"zip_http_status":zr.status_code,"zip_bytes":len(zb),"asset_sha256_actual":actual,"asset_digest_match":actual==expected if expected else None})
  if expected and actual!=expected: raise RuntimeError("Release ZIP SHA-256 does not match GitHub asset digest")
  with zipfile.ZipFile(io.BytesIO(zb)) as z:
   names=z.namelist(); candidates=[n for n in names if "513100" in n.upper() and n.lower().endswith(".xml")]
   row["zip_entry_count"]=len(names); row["all_513100_xml_candidates"]=candidates
   preferred=[n for n in candidates if n.upper().endswith("513100.SH.XML")]
   chosen=preferred[0] if len(preferred)==1 else (candidates[0] if len(candidates)==1 else None)
   if chosen:
    raw=z.read(chosen); row.update({"archive_pcf_entry":chosen,"archive_pcf_bytes":len(raw),"archive_pcf_sha256":sha(raw),"archive_pcf_fields":fields(raw)})
    (OUT/f"{day}_archive_513100.xml").write_bytes(raw)
  if not chosen: row["archive_pcf_status"]="not_found_or_ambiguous"
  else:
   row["archive_pcf_status"]="found"
   try:
    gr=S.get(GTFUND.format(day),timeout=90); row["gtfund_http_status"]=gr.status_code; gr.raise_for_status(); mirror=gr.content
    row.update({"gtfund_bytes":len(mirror),"gtfund_sha256":sha(mirror),"xml_byte_identical_to_gtfund":sha(raw)==sha(mirror)})
    mf=fields(mirror); row["gtfund_fields"]=mf; af=row["archive_pcf_fields"]
    keys=["fund_code","trading_day","pre_trading_day","nav","nav_per_cu","record_num"]
    row["core_fields_match"]=all(str(af.get(k))==str(mf.get(k)) for k in keys)
    (OUT/f"{day}_gtfund_513100.xml").write_bytes(mirror)
   except Exception as e: row["gtfund_compare_error"]=f"{type(e).__name__}: {e}"[:800]
  row["timestamp_caveat"]="GitHub Release published_at proves only that this third-party archive copy was published by that time; it is not the original SSE PCF first-publication or first-availability time."
 except Exception as e: row["error"]=f"{type(e).__name__}: {e}"[:1200]
 records.append(row); print(json.dumps(row,ensure_ascii=False)); time.sleep(.3)
report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"read_only":True,"purpose":"Check whether daily public archive ZIPs contain 513100 XML and compare with Cathay official historical download","records":records}
raw=json.dumps(report,ensure_ascii=False,indent=2).encode(); (OUT/"targeted-release-audit.json").write_bytes(raw); (OUT/"targeted-release-audit.sha256").write_text(sha(raw)+"  targeted-release-audit.json\n")
print("SUMMARY "+json.dumps({"dates":DATES,"archive_files_found":sum(x.get("archive_pcf_status")=="found" for x in records),"byte_identical":sum(x.get("xml_byte_identical_to_gtfund") is True for x in records),"records_with_errors":sum("error" in x for x in records)},ensure_ascii=False))

# Triggered read-only GitHub Actions execution after workflow registration.
