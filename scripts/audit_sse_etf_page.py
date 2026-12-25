#!/usr/bin/env python3
"""Read-only capture of the public SSE ETF detail page and statically declared scripts."""
import hashlib, json, re, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests

PAGE = "https://etf.sse.com.cn/fundlist/funddetail/index.shtml"
OUT = Path("sse-etf-page-audit")
OUT.mkdir(exist_ok=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
KEYWORDS = re.compile(r"downloadETF2Bulletin|etfDownload|query\\.sse\\.com\\.cn|fundCode|FUNDID|申购赎回清单|PCF|history|历史公告|sgInfo|sgDonload|msciInfo", re.I)

class PageScripts(HTMLParser):
    def __init__(self):
        super().__init__(); self.src=[]; self.loadjs=False; self.loadjs_text=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag.lower()=="script" and a.get("src"): self.src.append(a["src"])
        if a.get("id")=="loadjs": self.loadjs=True
    def handle_endtag(self, tag):
        if tag.lower()=="div" and self.loadjs: self.loadjs=False
    def handle_data(self, data):
        if self.loadjs: self.loadjs_text.append(data)

s=requests.Session(); s.headers.update({"User-Agent":UA,"Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8","Accept-Language":"zh-CN,zh;q=0.9"})
report={"page_url":PAGE,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"scripts":[],"matches":[],"notes":[]}
r=s.get(PAGE,timeout=40); report["page_status"]=r.status_code; report["page_final_url"]=r.url; report["page_headers"]={k:v for k,v in r.headers.items() if k.lower() in ("date","last-modified","etag","content-type","cache-control")}; r.raise_for_status()
html=r.text; (OUT/"detail-page.html").write_text(html,encoding="utf-8"); report["page_bytes"]=len(r.content); report["page_sha256"]=hashlib.sha256(r.content).hexdigest()
p=PageScripts(); p.feed(html)
base=urlparse(r.url); urls=[]; sources={}
def add_url(raw, source):
    u=urljoin(r.url,raw.strip()); parsed=urlparse(u)
    if parsed.scheme in ("http","https") and parsed.netloc==base.netloc:
        if u not in urls: urls.append(u)
        sources.setdefault(u,[]).append(source)
for raw in p.src: add_url(raw,"html_script_src")
loadjs_raw="".join(p.loadjs_text)
loadjs_paths=[x.strip() for x in loadjs_raw.split(",") if x.strip()]
for raw in loadjs_paths: add_url(raw,"html_loadjs_dynamic_list")
report["html_script_src_count"]=len(p.src); report["loadjs_raw"]=loadjs_raw; report["loadjs_path_count"]=len(loadjs_paths); report["same_origin_script_count"]=len(urls)
for i,u in enumerate(urls[:60]):
    row={"url":u,"declared_by":sources.get(u,[])}
    try:
        x=s.get(u,headers={"Referer":r.url},timeout=40); row["http_status"]=x.status_code; x.raise_for_status()
        b=x.content
        if len(b)>5_000_000: row["skipped"]="over_5MB"; report["scripts"].append(row); continue
        name=f"script_{i:02d}_{hashlib.sha256(u.encode()).hexdigest()[:10]}.js"; (OUT/name).write_bytes(b)
        txt=x.text; row.update({"file":name,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest(),"headers":{k:v for k,v in x.headers.items() if k.lower() in ("date","last-modified","etag","content-type","cache-control")}})
        hits=[]
        for n,line in enumerate(txt.splitlines(),1):
            if KEYWORDS.search(line): hits.append({"line":n,"text":line[:1600]})
        row["keyword_hit_count"]=len(hits); report["matches"].append({"url":u,"file":name,"hits":hits[:300]})
    except Exception as e: row["error"]=f"{type(e).__name__}: {e}"[:500]
    report["scripts"].append(row)
report["notes"] += ["Fetched same-origin HTML script src files and the additional comma-separated paths declared in #loadjs; the latter are dynamically loaded by page code.","Static source presence or references do not prove a runtime request or establish historical availability timestamps.","No login, POST, guessed historical parameters, or state-changing requests were used."]
(OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"page_status":report["page_status"],"page_bytes":report["page_bytes"],"page_sha256":report["page_sha256"],"html_script_src_count":report["html_script_src_count"],"loadjs_path_count":report["loadjs_path_count"],"same_origin_script_count":len(urls),"downloaded_scripts":sum(bool(x.get("file")) for x in report["scripts"]),"failed_scripts":[{"url":x["url"],"error":x.get("error"),"status":x.get("http_status")} for x in report["scripts"] if not x.get("file")],"output":"sse-etf-page-audit/"},ensure_ascii=False))
