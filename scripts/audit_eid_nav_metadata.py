#!/usr/bin/env python3
"""Read-only audit of CSRC EID NAV disclosure endpoint and metadata schema."""
import json, re, time, hashlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
import requests

OUT=Path("eid-nav-metadata-audit"); OUT.mkdir(exist_ok=True)
HOME="https://eid.csrc.gov.cn/fund/disclose/index.html"
API_HTTP="http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do"
API_HTTPS="https://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do"
HEADERS={
 "Accept":"application/json, text/javascript, */*; q=0.01",
 "Accept-Language":"zh-CN,zh;q=0.9,en;q=0.8",
 "Referer":"http://eid.csrc.gov.cn/fund/disclose/index.html",
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0",
 "X-Requested-With":"XMLHttpRequest",
}
def probe_portal_routes(session, report):
 """Probe only independently documented EID/legacy portal entry points; do not guess API routes."""
 routes = [
  "https://eid.csrc.gov.cn/",
  "https://eid.csrc.gov.cn/fund/",
  "https://eid.csrc.gov.cn/fund/disclose/index.html",
  "https://eid.csrc.gov.cn/fund/subpage/public_net_value_subpage.html",
  "http://eid.csrc.gov.cn/fund/disclose/index.html",
  "https://fund.csrc.gov.cn/",
  "https://eid.csrc.gov.cn/fund/subpage/public_net_value_subpage.js?ver=1.0",
 ]
 report["portal_routes"] = []
 for i, url in enumerate(routes, 1):
  row = {"requested_url": url}
  try:
   r = session.get(url, timeout=(8, 15), allow_redirects=True)
   raw = r.content
   html = raw.decode("utf-8", "replace")
   (OUT / f"portal-route-{i:02d}.html").write_bytes(raw)
   title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
   scripts = re.findall(r"""<script[^>]+src=["']([^"']+)""", html, re.I)
   links = re.findall(r"""<a[^>]+href=["']([^"']+)""", html, re.I)
   row.update({
    "status": r.status_code, "final_url": r.url, "bytes": len(raw),
    "headers": {k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server","Location"] if r.headers.get(k)},
    "title": re.sub(r"\\s+", " ", title.group(1)).strip()[:200] if title else None,
    "script_srcs": scripts[:30],
    "relevant_links": [x for x in links if re.search(r"fund|disclose|nav|净值|公告|xbrl", x, re.I)][:50],
    "sha256": hashlib.sha256(raw).hexdigest(),
   })
  except Exception as e:
   row["error"] = repr(e)
  report["portal_routes"].append(row)
  print(f"EID portal route {i}/{len(routes)}: {row.get('status', row.get('error'))}", flush=True)

def probe_net_value_subpage(session, report):
 """Fetch the official net-value subpage discovered in the portal's own index.js."""
 base = "https://eid.csrc.gov.cn"
 url = base + "/fund/subpage/public_net_value_subpage.html"
 result = {"url": url}
 try:
  r = session.get(url, headers={"Referer": HOME}, timeout=(10, 20))
  raw = r.content
  html = raw.decode("utf-8", "replace")
  (OUT / "public_net_value_subpage.html").write_bytes(raw)
  result.update({
   "status": r.status_code, "final_url": r.url, "bytes": len(raw),
   "headers": {k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server"] if r.headers.get(k)},
   "sha256": hashlib.sha256(raw).hexdigest(),
   "form_tags": re.findall(r"<form\\b[^>]*>", html, re.I)[:20],
   "input_tags": re.findall(r"<input\\b[^>]*>", html, re.I)[:100],
   "select_tags": re.findall(r"<select\\b[^>]*>", html, re.I)[:30],
   "script_srcs": re.findall(r"""<script[^>]+src=["']([^"']+)""", html, re.I)[:30],
   "endpoint_literals": sorted(set(re.findall(r"""["']([^"']+/(?:[^"']+\\.do|[^"']+\\.json)(?:\\?[^"']*)?)["']""", html, re.I)))[:100],
   "has_datatables": "DataTable" in html or "dataTable" in html,
  })
  (OUT / "public_net_value_subpage.html.txt").write_text(html, encoding="utf-8")
  # Inspect inline scripts and fetch external scripts referenced by the official subpage.
  inline_scripts = re.findall(r"<script\\b[^>]*>(.*?)</script>", html, re.I | re.S)
  (OUT / "public_net_value_inline_scripts.txt").write_text("\\n\\n/* INLINE SCRIPT */\\n".join(inline_scripts), encoding="utf-8")
  external_scripts = re.findall(r"""<script[^>]+src=["']([^"']+)""", html, re.I)
  result["inline_script_count"] = len(inline_scripts)
  result["external_scripts"] = []
  combined = html + "\\n" + "\\n".join(inline_scripts)
  for i, src in enumerate(external_scripts[:20], 1):
   script_url = urljoin(url, src)
   variants = [
    script_url,
    script_url + ("&" if "?" in script_url else "?") + "t=20261225083000",
    urljoin("http://eid.csrc.gov.cn", src),
   ]
   script_row = {"url": script_url, "attempts": []}
   script_text = ""
   browser_script_headers = {
    "Referer": url,
    "Origin": base,
    "Accept": "*/*",
    "Sec-Fetch-Dest": "script",
    "Sec-Fetch-Mode": "no-cors",
    "Sec-Fetch-Site": "same-origin",
    "Cache-Control": "no-cache",
   }
   for candidate in variants:
    try:
     sr = session.get(candidate, headers=browser_script_headers, timeout=(10, 20))
     script_raw = sr.content
     attempt = {"url": candidate, "status": sr.status_code, "bytes": len(script_raw),
      "content_type": sr.headers.get("Content-Type")}
     script_row["attempts"].append(attempt)
     if sr.status_code == 200 and len(script_raw) > 1000:
      script_text = script_raw.decode("utf-8", "replace")
      (OUT / f"nav-subpage-script-{i:02d}.js").write_bytes(script_raw)
      script_row.update({"status": sr.status_code, "bytes": len(script_raw),
       "sha256": hashlib.sha256(script_raw).hexdigest(), "successful_url": candidate})
      break
    except Exception as script_error:
     script_row["attempts"].append({"url": candidate, "error": repr(script_error)})
   if script_text:
    combined += "\\n" + script_text
   result["external_scripts"].append(script_row)
  # Use conservative literal extraction; retain full source artifacts for manual review.
  endpoints = set(re.findall(r"""["']([^"']+\\.do(?:\\?[^"']*)?)["']""", combined, re.I))
  endpoints.update(re.findall(r"""url\\s*:\\s*["']([^"']+)["']""", combined, re.I))
  result["endpoint_literals"] = sorted(endpoints)[:100]
  result["request_method_hits"] = [combined[max(0,m.start()-250):m.start()+650]
   for m in list(re.finditer(r"""(?:type|method)\\s*:\\s*["'](?:get|post)["']""", combined, re.I))[:20]]
  result["date_and_fund_parameter_hits"] = [combined[max(0,m.start()-180):m.start()+420]
   for m in list(re.finditer(r"fundCode|fundcode|startDate|endDate|valuationDate|fundType|publicNetValueFundType", combined, re.I))[:30]]
 except Exception as e:
  result["error"] = repr(e)
 report["net_value_subpage"] = result
 print(f"EID NAV subpage: {result.get('status', result.get('error'))}", flush=True)

def probe_homepage_nav_json(session, report):
 """Probe the homepage NAV JSON endpoint explicitly referenced by the official index.js."""
 url = "https://eid.csrc.gov.cn/fund/disclose/indexDailyReportData.json"
 row = {"url": url}
 try:
  headers = {
   "Accept": "application/json, text/javascript, */*; q=0.01",
   "Referer": HOME,
   "X-Requested-With": "XMLHttpRequest",
  }
  r = session.get(url, headers=headers, timeout=(10, 20))
  raw = r.content
  (OUT / "indexDailyReportData.json").write_bytes(raw)
  row.update({
   "status": r.status_code, "final_url": r.url, "bytes": len(raw),
   "headers": {k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server"] if r.headers.get(k)},
   "sha256": hashlib.sha256(raw).hexdigest(),
   "body_preview": raw[:1600].decode("utf-8", "replace"),
  })
  if r.status_code == 200:
   try:
    data = r.json()
    row["top_level_keys"] = sorted(data.keys()) if isinstance(data, dict) else []
    row["tabnum"] = data.get("tabnum") if isinstance(data, dict) else None
    row["contains_513100"] = "513100" in json.dumps(data, ensure_ascii=False)
    row["data_keys"] = sorted(k for k in data if k.startswith("data")) if isinstance(data, dict) else []
   except Exception as e:
    row["json_parse_error"] = repr(e)
 except Exception as e:
  row["error"] = repr(e)
 report["homepage_nav_json"] = row
 print(f"EID homepage NAV JSON: {row.get('status', row.get('error'))}", flush=True)

def probe_eid_guide(session, report):
 """Download the official disclosure-operator guide using the exact route in index.js."""
 url = "https://eid.csrc.gov.cn/fund/disclose/download_guide_file.do"
 row = {"url": url}
 try:
  headers = {
   "Referer": HOME,
   "Accept": "*/*",
   "X-Requested-With": "XMLHttpRequest",
  }
  r = session.get(url, headers=headers, timeout=(10, 30))
  raw = r.content
  row.update({
   "status": r.status_code, "final_url": r.url, "bytes": len(raw),
   "headers": {k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Content-Disposition","Server"] if r.headers.get(k)},
   "sha256": hashlib.sha256(raw).hexdigest(),
   "body_preview": raw[:400].decode("utf-8", "replace") if len(raw) < 5000 else None,
  })
  if r.status_code == 200 and len(raw) > 1000:
   suffix = ".bin"
   ct = (r.headers.get("Content-Type") or "").lower()
   if "pdf" in ct: suffix = ".pdf"
   elif "zip" in ct or "officedocument" in ct: suffix = ".zip"
   elif "html" in ct: suffix = ".html"
   (OUT / ("eid-disclosure-guide" + suffix)).write_bytes(raw)
 except Exception as e:
  row["error"] = repr(e)
 report["disclosure_guide"] = row
 print(f"EID disclosure guide: {row.get('status', row.get('error'))}", flush=True)

def probe_latest_fund_disclosures(session, report):
 """Probe the exact latest-public-fund-disclosure JSON route referenced by the official EID portal homepage."""
 url = "https://eid.csrc.gov.cn/fund/disclose/getNewReportGM.do"
 row = {"url": url, "source": "official portal homepage JavaScript"}
 try:
  headers = {
   "Accept": "application/json, text/javascript, */*; q=0.01",
   "Referer": "https://eid.csrc.gov.cn/",
   "X-Requested-With": "XMLHttpRequest",
   "Sec-Fetch-Dest": "empty",
   "Sec-Fetch-Mode": "cors",
   "Sec-Fetch-Site": "same-origin",
  }
  r = session.get(url, headers=headers, timeout=(10, 30))
  raw = r.content
  (OUT / "getNewReportGM.json").write_bytes(raw)
  row.update({
   "status": r.status_code, "final_url": r.url, "bytes": len(raw),
   "headers": {k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server"] if r.headers.get(k)},
   "sha256": hashlib.sha256(raw).hexdigest(),
   "body_preview": raw[:1200].decode("utf-8", "replace"),
  })
  if r.status_code == 200:
   data = r.json()
   items = data.get("newReportGMList", []) if isinstance(data, dict) else []
   row["top_level_keys"] = sorted(data.keys()) if isinstance(data, dict) else []
   row["record_count"] = len(items) if isinstance(items, list) else None
   row["field_paths"] = sorted(walk(items))
   row["timestamp_like_fields"] = [p for p in row["field_paths"] if any(t in p.lower() for t in ["time","date","upload","publish","disclos","create","update","audit","submit"])]
   row["513100_matches"] = [x for x in items if "513100" in json.dumps(x, ensure_ascii=False) or "纳斯达克" in json.dumps(x, ensure_ascii=False)][:30]
   row["nav_related_samples"] = [x for x in items if "净值日报" in json.dumps(x, ensure_ascii=False) or "净值" in json.dumps(x, ensure_ascii=False)][:10]
   (OUT / "getNewReportGM-parsed.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
 except Exception as e:
  row["error"] = repr(e)
 report["latest_fund_disclosures"] = row
 print(f"EID latest fund disclosures: {row.get('status', row.get('error'))}", flush=True)

def ao(start):
 return [
  {"name":"sEcho","value":"1"},{"name":"iColumns","value":"5"},{"name":"sColumns","value":""},
  {"name":"iDisplayStart","value":str(start)},{"name":"iDisplayLength","value":"300"},
  {"name":"mDataProp_0","value":"fund1"},{"name":"mDataProp_1","value":"fund1"},
  {"name":"mDataProp_2","value":"fund1"},{"name":"mDataProp_3","value":"fund1"},
  {"name":"mDataProp_4","value":"valuationDate"},{"name":"fundType","value":""},
  {"name":"fundCompanyShortName","value":""},{"name":"fundCode","value":"513100"},
  {"name":"fundName","value":""},{"name":"startDate","value":"2026-12-01"},
  {"name":"endDate","value":"2026-12-25"},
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
         "homepage":{},"scripts":[],"attempts":[],"pages":[],"records":[],"errors":[]}
 probe_portal_routes(s, report)
 probe_net_value_subpage(s, report)
 probe_homepage_nav_json(s, report)
 probe_eid_guide(s, report)
 probe_latest_fund_disclosures(s, report)
 try:
  h=s.get(HOME,timeout=(12,30))
  raw=h.content; (OUT/"homepage.html").write_bytes(raw)
  report["homepage"]={"status":h.status_code,"final_url":h.url,"bytes":len(raw),
   "headers":{k:h.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server"] if h.headers.get(k)},
   "sha256":hashlib.sha256(raw).hexdigest()}
  html=raw.decode("utf-8","replace")
  srcs=re.findall(r'<script[^>]+src=["\']([^"\']+)',html,re.I)
  for i,src in enumerate(srcs[:20]):
   url=urljoin(HOME,src)
   try:
    sr=s.get(url,timeout=(10,20)); text=sr.text
    (OUT/f"script-{i+1:02d}.js").write_text(text,encoding="utf-8")
    hits=[]
    for token in ["getPublicFundJZInfoMore","aoData","ajaxSetup"]:
     pos=text.find(token)
     if pos>=0: hits.append({"token":token,"snippet":text[max(0,pos-700):pos+1200]})
    report["scripts"].append({"url":url,"status":sr.status_code,"bytes":len(sr.content),"sha256":hashlib.sha256(sr.content).hexdigest(),"hits":hits})
   except Exception as e: report["scripts"].append({"url":url,"error":repr(e)})
 except Exception as e: report["homepage"]={"error":repr(e)}
 params={"aoData":json.dumps(ao(0),ensure_ascii=False)}
 # Bounded protocol matrix based on the publicly documented GET crawler pattern:
 # test HTTP/HTTPS and GET/POST-form once each; do not paginate until a valid aaData response is inspected.
 browser_headers={
  "Origin":"http://eid.csrc.gov.cn",
  "Referer":"http://eid.csrc.gov.cn/fund/disclose/index.html",
  "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0",
  "Accept":"application/json, text/javascript, */*; q=0.01",
  "X-Requested-With":"XMLHttpRequest",
  "Sec-Fetch-Dest":"empty",
  "Sec-Fetch-Mode":"cors",
  "Sec-Fetch-Site":"same-origin",
 }
 attempts=[
  ("GET_HTTP","GET",API_HTTP,{"params":params}),
  ("GET_HTTPS","GET",API_HTTPS,{"params":params}),
  ("POST_FORM_HTTP","POST",API_HTTP,{"data":params}),
  ("POST_FORM_HTTPS","POST",API_HTTPS,{"data":params}),
 ]
 working=None
 for name,method,url,kwargs in attempts:
  try:
   r=s.request(method,url,headers=browser_headers,timeout=(12,30),**kwargs)
   raw=r.content
   row={"name":name,"method":r.request.method,"status":r.status_code,"url":r.url,
    "headers":{k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Server","Allow"] if r.headers.get(k)},
    "bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"body_preview":raw[:1200].decode("utf-8","replace")}
   try:
    body=r.json()
    row["json_keys"]=sorted(body.keys()) if isinstance(body,dict) else []
    if isinstance(body,dict) and "aaData" in body and r.status_code==200:
     working=(name,method,url,body); row["record_count"]=len(body.get("aaData",[]))
   except Exception: pass
   report["attempts"].append(row)
   if working: break
  except Exception as e: report["attempts"].append({"name":name,"error":repr(e)})
 if working:
  method_name,method,working_url,first=working; start=0; total=None
  while True:
   if start==0: body=first; r=None
   else:
    try:
     page_params={"aoData":json.dumps(ao(start),ensure_ascii=False)}
     kw={"params":page_params} if method=="GET" else {"data":page_params}
     r=s.request(method,working_url,headers=browser_headers,timeout=(12,45),**kw)
     if r.status_code!=200: report["errors"].append({"offset":start,"status":r.status_code,"preview":r.text[:1000]}); break
     body=r.json()
    except Exception as e: report["errors"].append({"offset":start,"error":repr(e)}); break
   batch=body.get("aaData",[])
   if total is None: total=body.get("iTotalDisplayRecords") or body.get("iTotalRecords")
   report["pages"].append({"offset":start,"record_count":len(batch),"iTotalRecords":body.get("iTotalRecords"),"iTotalDisplayRecords":body.get("iTotalDisplayRecords")})
   (OUT/f"page-{start//300+1:02d}.json").write_text(json.dumps(body,ensure_ascii=False,indent=2),encoding="utf-8")
   report["records"].extend(batch)
   print(f"EID {method_name} offset={start} records={len(batch)} total={total}",flush=True)
   if not batch or (total and len(report["records"])>=int(total)) or len(batch)<300: break
   start+=300; time.sleep(6)
  report["working_method"]=method_name
  report["working_url"]=working_url
 else:
  report["errors"].append("No tested HTTP/HTTPS GET/POST-form method returned expected JSON aaData; endpoint/schema remains unresolved.")
 report["record_count"]=len(report["records"])
 report["field_paths"]=sorted(walk(report["records"]))
 report["sample_records"]=report["records"][:3]
 report["sample_upload_info_detail"]=next((x.get("uploadInfoDetail") for x in report["records"] if x.get("uploadInfoDetail") is not None),None)
 report["timestamp_like_fields"]=[p for p in report["field_paths"] if any(t in p.lower() for t in ["time","date","upload","publish","disclos","create","update","audit","submit"])]
 (OUT/"eid-report-full.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({k:report.get(k) for k in ["homepage","scripts","attempts","working_method","pages","record_count","field_paths","timestamp_like_fields","sample_upload_info_detail","errors"]},ensure_ascii=False,indent=2),flush=True)
if __name__=="__main__": main()
