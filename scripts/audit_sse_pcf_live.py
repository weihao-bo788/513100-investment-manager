#!/usr/bin/env python3
"""Read-only live verification of the SSE 513100 PCF GET endpoints."""
import hashlib, json, re, time
from pathlib import Path
import requests

OUT=Path("sse-pcf-live-audit"); OUT.mkdir(exist_ok=True)
PAGE="https://etf.sse.com.cn/fundlist/funddetail/index.shtml?code=513100"
INFO="https://query.sse.com.cn/commonQuery.do"
DOWNLOAD="https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do"
SQL="COMMON_SSE_CP_JJLB_ETFJJGK_GGSGSHQD_JBXX_C"
s=requests.Session()
s.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","Referer":PAGE,"Origin":"https://etf.sse.com.cn","Accept":"*/*"})
report={"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"fund_code":"513100","requests":[]}
try:
    r=s.get(INFO,params={"isPagination":"false","sqlId":SQL,"FUNDID2":"513100","jsonCallBack":"sseAuditCallback"},timeout=35)
    body=r.content
    (OUT/"pcf-info-response.txt").write_bytes(body)
    row={"kind":"pcf_info","url":r.url,"status":r.status_code,"content_type":r.headers.get("Content-Type"),"date":r.headers.get("Date"),"last_modified":r.headers.get("Last-Modified"),"etag":r.headers.get("ETag"),"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"body_prefix":r.text[:1200]}
    report["requests"].append(row); r.raise_for_status()
    prefix="sseAuditCallback("
    if r.text.startswith(prefix) and r.text.rstrip().endswith(")"):
        payload=json.loads(r.text[r.text.find("(")+1:r.text.rfind(")")])
    else:
        payload=json.loads(r.text)
    report["info_payload"]=payload
    results=payload.get("result") if isinstance(payload,dict) else None
    if isinstance(results,list) and results:
        result=results[0]; etf_type=result.get("ETF_TYPE")
        report["returned_fields"]=sorted(result.keys())
        report["trading_day"]=result.get("TRADING_DAY"); report["pre_trading_day"]=result.get("PRE_TRADING_DAY")
        report["nav"]=result.get("NAV"); report["nav_per_cu"]=result.get("NAVPERCU"); report["etf_type"]=etf_type
        if etf_type:
            attempts=[]
            for attempt in range(1,4):
                d=s.get(DOWNLOAD,params={"etfType":etf_type},timeout=45,headers={"Referer":PAGE})
                data=d.content
                item={"attempt":attempt,"kind":"pcf_download","url":d.url,"status":d.status_code,"content_type":d.headers.get("Content-Type"),"content_disposition":d.headers.get("Content-Disposition"),"date":d.headers.get("Date"),"last_modified":d.headers.get("Last-Modified"),"etag":d.headers.get("ETag"),"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"prefix_hex":data[:80].hex(),"prefix_text":data[:300].decode("utf-8","replace")}
                attempts.append(item)
                (OUT/f"pcf-download-attempt-{attempt}.bin").write_bytes(data)
                if d.status_code == 200 and ("SSEPortfolioCompositionFile" in d.text or d.content[:5] in (b"<?xml",b"PK\\x03\\x04")):
                    break
                if attempt < 3:
                    time.sleep(5)
            report["download_attempts"]=attempts
            (OUT/"pcf-download-response.bin").write_bytes((OUT/f"pcf-download-attempt-{attempts[-1]['attempt']}.bin").read_bytes())
            report["requests"].append(attempts[-1])
        else: report["download_skipped"]="ETF_TYPE missing in actual response"
    else: report["response_note"]="No result[0] object returned; download skipped"
except Exception as e:
    report["error"]=f"{type(e).__name__}: {e}"
(OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"requests":report["requests"],"download_attempts":report.get("download_attempts"),"trading_day":report.get("trading_day"),"pre_trading_day":report.get("pre_trading_day"),"etf_type":report.get("etf_type"),"error":report.get("error"),"output":str(OUT)},ensure_ascii=False))
