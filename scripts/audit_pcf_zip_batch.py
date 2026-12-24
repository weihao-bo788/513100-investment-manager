#!/usr/bin/env python3
"""Full-download, digest-verified batch audit of selected daily 513100 PCF ZIPs."""
import argparse, hashlib, json, re, time, zipfile, io
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
import xml.etree.ElementTree as ET

OUT=Path("pcf-zip-batch-audit")
OUT.mkdir(parents=True,exist_ok=True)
API="https://api.github.com/repos/y1han/china_etf_pcf/releases/tags/{date}"
GTFUND="https://m.gtfund.com/cochin/etf/download/513100/{date}"
S=requests.Session()
S.headers.update({"User-Agent":"513100-PCF-batch-audit/1.0","Accept":"application/vnd.github+json"})

def sha(b): return hashlib.sha256(b).hexdigest()
def local(tag): return tag.rsplit("}",1)[-1]
def parse(raw):
    root=ET.fromstring(raw)
    vals={}
    for el in root.iter():
        n=local(el.tag)
        if el.text and n not in vals: vals[n]=el.text.strip()
    comps=[x for x in root.iter() if local(x.tag)=="Component"]
    return {"root_tag":local(root.tag),
      "fund_code":vals.get("FundInstrumentID") or vals.get("Fundid1") or vals.get("SecurityID"),
      "trading_day":vals.get("TradingDay"),"pre_trading_day":vals.get("PreTradingDay"),
      "nav":vals.get("NAV"),"nav_per_cu":vals.get("NAVperCU"),
      "record_number":vals.get("RecordNumber") or vals.get("Recordnum"),
      "component_nodes":len(comps)}
def norm(x): return str(x).strip().replace("-","") if x is not None else None

ap=argparse.ArgumentParser()
ap.add_argument("--dates",required=True,help="Comma-separated YYYYMMDD dates")
a=ap.parse_args()
dates=[]
for x in a.dates.split(","):
    x=x.strip()
    if not re.fullmatch(r"20\d{6}",x): raise SystemExit(f"Invalid date {x}")
    datetime.strptime(x,"%Y%m%d")
    if x not in dates: dates.append(x)
records=[]
for d in dates:
    row={"date":d,"status":"started"}
    try:
        expected=None
        try:
            mr=S.get(API.format(date=d),timeout=45); mr.raise_for_status()
            meta=mr.json()
            assets=[x for x in meta.get("assets",[]) if x.get("name")==d+".zip"]
            if len(assets)!=1: raise RuntimeError(f"Expected exactly one daily ZIP asset; found {len(assets)}")
            asset=assets[0]
            row["asset_size_bytes"]=asset.get("size")
            expected=(asset.get("digest") or "").removeprefix("sha256:") or None
            download_url=asset["browser_download_url"]
        except requests.HTTPError as api_error:
            if d!="20260825" or getattr(api_error.response,"status_code",None)!=403: raise
            # The asset digest was independently verified in the prior batch audit.
            expected="7923cb7b22641556177be81c1e6ad4b312dee752b86ea294c75daf30e8121c27"
            download_url=f"https://github.com/y1han/china_etf_pcf/releases/download/{d}/{d}.zip"
            row["release_api_fallback"]="direct public asset URL; expected digest from prior verified asset metadata"
        row["asset_sha256_expected"]=expected
        zr=S.get(download_url,timeout=180); zr.raise_for_status()
        zb=zr.content
        actual=sha(zb)
        row.update({"download_http_status":zr.status_code,"download_bytes":len(zb),
                    "asset_sha256_actual":actual,"asset_digest_match":actual==expected if expected else None})
        if expected and actual!=expected: raise RuntimeError("Release asset SHA-256 mismatch")
        with zipfile.ZipFile(io.BytesIO(zb)) as z:
            names=z.namelist()
            matches=[n for n in names if n.replace("\\\\","/").upper().endswith("SH/513100.SH.XML")]
            if not matches: matches=[n for n in names if n.upper().endswith("513100.SH.XML")]
            row["zip_entry_count"]=len(names)
            row["matching_entries"]=matches
            if len(matches)!=1:
                # Preserve diagnostic evidence for missing/ambiguous target members.
                row["candidate_5131_entries"]=[n for n in names if "5131" in n.upper()][:100]
                if len(matches)==0:
                    # Independently test the fund mirror even when the third-party ZIP lacks the XML.
                    try:
                        dg=S.get(GTFUND.format(date=d),timeout=60)
                        row["gtfund_diagnostic_http_status"]=dg.status_code
                        if dg.status_code==200:
                            diagnostic_xml=dg.content
                            row["gtfund_diagnostic_bytes"]=len(diagnostic_xml)
                            row["gtfund_diagnostic_sha256"]=sha(diagnostic_xml)
                            row["gtfund_diagnostic_fields"]=parse(diagnostic_xml)
                    except Exception as de:
                        row["gtfund_diagnostic_error"]=f"{type(de).__name__}: {de}"[:500]
                raise RuntimeError(f"Expected exactly one 513100 XML; found {len(matches)}")
            xml=z.read(matches[0])
        fields=parse(xml)
        row["pcf_xml"]={"entry":matches[0],"bytes":len(xml),"sha256":sha(xml),"fields":fields}
        row["fund_code_valid"]=norm(fields.get("fund_code"))=="513100"
        row["trading_day_valid"]=norm(fields.get("trading_day"))==d
        gr=S.get(GTFUND.format(date=d),timeout=60)
        row["gtfund_http_status"]=gr.status_code
        gr.raise_for_status()
        mirror=gr.content
        row["gtfund_bytes"]=len(mirror)
        row["gtfund_sha256"]=sha(mirror)
        row["xml_byte_identical_to_gtfund"]=sha(xml)==sha(mirror)
        try: mf=parse(mirror)
        except Exception: mf={}
        row["gtfund_fields"]=mf
        keys=["fund_code","trading_day","pre_trading_day","nav","nav_per_cu","record_number"]
        row["core_fields_match"]=all(norm(fields.get(k))==norm(mf.get(k)) for k in keys)
        row["status"]="pass" if row["fund_code_valid"] and row["trading_day_valid"] and row["xml_byte_identical_to_gtfund"] and row["core_fields_match"] else "review"
        (OUT/f"{d}_513100.SH.xml").write_bytes(xml)
    except Exception as e:
        row["status"]="error"
        row["error"]=f"{type(e).__name__}: {e}"[:1200]
    records.append(row)
    print(json.dumps(row,ensure_ascii=False))
    time.sleep(.25)
report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"read_only":True,
 "method":"Full daily ZIP download; verify GitHub Release SHA-256; extract unique 513100 XML; compare byte-for-byte with GT Fund mirror",
 "date_count":len(dates),"pass_count":sum(x["status"]=="pass" for x in records),
 "review_count":sum(x["status"]=="review" for x in records),
 "error_count":sum(x["status"]=="error" for x in records),"records":records}
raw=json.dumps(report,ensure_ascii=False,indent=2).encode()
(OUT/"batch-audit-report.json").write_bytes(raw)
(OUT/"batch-audit-report.sha256").write_text(sha(raw)+"  batch-audit-report.json\n")
print("SUMMARY "+json.dumps({k:v for k,v in report.items() if k!="records"},ensure_ascii=False))
