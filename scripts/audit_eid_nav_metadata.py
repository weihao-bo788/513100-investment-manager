#!/usr/bin/env python3
"""Read-only probe of CSRC EID NAV disclosure records and upload metadata."""
import json, time, hashlib
from datetime import datetime, timezone
from pathlib import Path
import requests

OUT=Path("eid-nav-metadata-audit")
OUT.mkdir(exist_ok=True)
API="https://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do"
HOME="https://eid.csrc.gov.cn/fund/disclose/index.html"
HEADERS={
 "Accept":"application/json, text/javascript, */*; q=0.01",
 "Accept-Language":"zh-CN,zh;q=0.9,en;q=0.8",
 "Referer":HOME,
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0",
 "X-Requested-With":"XMLHttpRequest",
}
def ao(start):
 return [
  {"name":"sEcho","value":"1"},{"name":"iColumns","value":"5"},
  {"name":"sColumns","value":""},{"name":"iDisplayStart","value":str(start)},
  {"name":"iDisplayLength","value":"300"},{"name":"mDataProp_0","value":"fund1"},
  {"name":"mDataProp_1","value":"fund1"},{"name":"mDataProp_2","value":"fund1"},
  {"name":"mDataProp_3","value":"fund1"},{"name":"mDataProp_4","value":"valuationDate"},
  {"name":"fundType","value":""},{"name":"fundCompanyShortName","value":""},
  {"name":"fundCode","value":"513100"},{"name":"fundName","value":""},
  {"name":"startDate","value":"2013-04-25"},{"name":"endDate","value":"2026-12-25"},
 ]
def walk(x,p="",out=None):
 if out is None: out=set()
 if isinstance(x,dict):
  for k,v in x.items():
   q=f"{p}.{k}" if p else str(k); out.add(q); walk(v,q,out)
 elif isinstance(x,list):
  for v in x[:3]: walk(v,p+"[]",out)
 return out
def main():
 s=requests.Session(); s.headers.update(HEADERS)
 report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"fund_code":"513100","read_only":True,
         "endpoint":API,"homepage":{},"pages":[],"records":[],"errors":[]}
 try:
  h=s.get(HOME,timeout=30,allow_redirects=True)
  report["homepage"]={"status":h.status_code,"final_url":h.url,"headers":{k:h.headers.get(k) for k in ["Date","Server","Content-Type"] if h.headers.get(k)},"bytes":len(h.content)}
 except Exception as e: report["homepage"]={"error":repr(e)}
 start=0; total=None
 while True:
  try:
   r=s.get(API,params={"aoData":json.dumps(ao(start),ensure_ascii=False)},headers={"Referer":HOME},timeout=45)
   raw=r.content
   row={"offset":start,"status":r.status_code,"url":r.url,"headers":{k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server"] if r.headers.get(k)},
        "bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
   if r.status_code!=200:
    row["body_preview"]=raw[:1000].decode("utf-8","replace"); report["pages"].append(row); report["errors"].append("non-200"); break
   try: body=r.json()
   except Exception as e:
    row["json_error"]=repr(e); row["body_preview"]=raw[:1000].decode("utf-8","replace"); report["pages"].append(row); break
   batch=body.get("aaData",[]) if isinstance(body,dict) else []
   if total is None: total=body.get("iTotalDisplayRecords") or body.get("iTotalRecords")
   row.update({"record_count":len(batch),"iTotalRecords":body.get("iTotalRecords"),"iTotalDisplayRecords":body.get("iTotalDisplayRecords")})
   report["pages"].append(row)
   (OUT/f"page-{start//300+1:02d}.json").write_bytes(raw)
   report["records"].extend(batch)
   print(f"EID offset={start} page_records={len(batch)} total={total}",flush=True)
   if not batch or (total and len(report["records"])>=int(total)) or len(batch)<300: break
   start+=300
   time.sleep(6)
  except Exception as e:
   report["errors"].append({"offset":start,"error":repr(e)}); break
 report["record_count"]=len(report["records"])
 report["field_paths"]=sorted(walk(report["records"]))
 report["sample_records"]=report["records"][:3]
 report["sample_upload_info_detail"]=next((x.get("uploadInfoDetail") for x in report["records"] if x.get("uploadInfoDetail") is not None),None)
 report["timestamp_like_fields"]=[p for p in report["field_paths"] if any(t in p.lower() for t in ["time","date","upload","publish","disclos","create","update","audit","submit"])]
 (OUT/"eid-report-full.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({k:report.get(k) for k in ["homepage","pages","record_count","field_paths","timestamp_like_fields","sample_records","sample_upload_info_detail","errors"]},ensure_ascii=False,indent=2),flush=True)
if __name__=="__main__": main()
