#!/usr/bin/env python3
"""Read-only capture of the public SSE ETF detail page and its referenced JavaScript."""
import hashlib, json, re, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests

PAGE = "https://etf.sse.com.cn/fundlist/funddetail/index.shtml"
OUT = Path("sse-etf-page-audit")
OUT.mkdir(exist_ok=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
KEYWORDS = re.compile(r"downloadETF2Bulletin|etfDownload|query\\.sse\\.com\\.cn|fundCode|FUNDID|申购赎回清单|PCF|history|历史公告", re.I)

class Scripts(HTMLParser):
    def __init__(self): super().__init__(); self.src=[]
    def handle_starttag(self, tag, attrs):
        if tag.lower()=="script":
            src=dict(attrs).get("src")
            if src: self.src.append(src)

s=requests.Session(); s.headers.update({"User-Agent":UA,"Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8","Accept-Language":"zh-CN,zh;q=0.9"})
report={"page_url":PAGE,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"scripts":[],"matches":[],"notes":[]}
r=s.get(PAGE,timeout=40); report["page_status"]=r.status_code; report["page_final_url"]=r.url; report["page_headers"]={k:v for k,v in r.headers.items() if k.lower() in ("date","last-modified","etag","content-type","cache-control")}; r.raise_for_status()
html=r.text; (OUT/"detail-page.html").write_text(html,encoding="utf-8"); report["page_bytes"]=len(r.content); report["page_sha256"]=hashlib.sha256(r.content).hexdigest()
p=Scripts(); p.feed(html)
base=urlparse(r.url); urls=[]
for raw in p.src:
    u=urljoin(r.url,raw); parsed=urlparse(u)
    if parsed.scheme in ("http","https") and parsed.netloc==base.netloc and u not in urls: urls.append(u)
report["script_src_count"]=len(p.src); report["same_origin_script_count"]=len(urls)
for i,u in enumerate(urls[:40]):
    row={"url":u}
    try:
        x=s.get(u,headers={"Referer":r.url},timeout=40); row["http_status"]=x.status_code; x.raise_for_status()
        b=x.content
        if len(b)>5_000_000: row["skipped"]="over_5MB"; report["scripts"].append(row); continue
        name=f"script_{i:02d}_{hashlib.sha256(u.encode()).hexdigest()[:10]}.js"; (OUT/name).write_bytes(b)
        txt=x.text; row.update({"file":name,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest(),"headers":{k:v for k,v in x.headers.items() if k.lower() in ("date","last-modified","etag","content-type","cache-control")}})
        hits=[]
        for n,line in enumerate(txt.splitlines(),1):
            if KEYWORDS.search(line): hits.append({"line":n,"text":line[:1200]})
        row["keyword_hit_count"]=len(hits); report["matches"].append({"url":u,"file":name,"hits":hits[:250]})
    except Exception as e: row["error"]=f"{type(e).__name__}: {e}"[:500]
    report["scripts"].append(row)
report["notes"] += ["Only same-origin script src references were fetched; no login, POST, guessed parameters, or state-changing requests were used.","A static string match does not prove an endpoint is called at runtime; browser Network capture may still be required."]
(OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"page_status":report["page_status"],"page_bytes":report["page_bytes"],"page_sha256":report["page_sha256"],"script_src_count":report["script_src_count"],"same_origin_script_count":report["same_origin_script_count"],"downloaded_scripts":sum(bool(x.get("file")) for x in report["scripts"]),"keyword_match_scripts":sum(bool(x.get("keyword_hit_count")) for x in report["scripts"]),"output":"sse-etf-page-audit/"},ensure_ascii=False))
