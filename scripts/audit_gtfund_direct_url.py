#!/usr/bin/env python3
"""Read-only Chromium inspection of the exact Cathay Fund URL supplied by customer service."""
import asyncio, hashlib, json, time
from pathlib import Path
from playwright.async_api import async_playwright

OUT=Path("gtfund-direct-url-audit")
OUT.mkdir(exist_ok=True)
URL="https://e.gtfund.com/Etrade/Jijin/view/id/513100"
events={"requests":[],"responses":[],"failed_requests":[],"page_errors":[],"console_errors":[]}
pending=[]
body_dir=OUT/"bodies"
body_dir.mkdir(exist_ok=True)

def sha(data):
    return hashlib.sha256(data).hexdigest()

async def main():
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True,args=["--no-sandbox"])
        context=await browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai",viewport={"width":1440,"height":1000})
        page=await context.new_page()

        async def on_request(req):
            if req.resource_type in ("document","script","xhr","fetch","stylesheet") or "513100" in req.url:
                events["requests"].append({
                    "url":req.url,"method":req.method,"resource_type":req.resource_type,
                    "headers":{k:v for k,v in (await req.all_headers()).items()
                               if k.lower() in ("accept","content-type","referer","origin","user-agent")}
                })

        async def on_response(resp):
            req=resp.request
            if req.resource_type in ("document","script","xhr","fetch","stylesheet") or "513100" in resp.url:
                row={"url":resp.url,"status":resp.status,"status_text":resp.status_text,
                     "resource_type":req.resource_type,
                     "headers":{k:v for k,v in (await resp.all_headers()).items()
                                if k.lower() in ("content-type","content-disposition","date","last-modified","etag","cache-control","content-length")}}
                try:
                    data=await resp.body()
                    name=f"response-{len(events['responses'])+1:03d}.bin"
                    (body_dir/name).write_bytes(data)
                    row.update({"file":f"bodies/{name}","bytes":len(data),"sha256":sha(data),
                                "body_prefix":data[:700].decode("utf-8","replace")})
                except Exception as e:
                    row["body_error"]=str(e)[:400]
                events["responses"].append(row)

        page.on("request",lambda req: pending.append(asyncio.create_task(on_request(req))))
        page.on("response",lambda resp: pending.append(asyncio.create_task(on_response(resp))))
        page.on("requestfailed",lambda req: events["failed_requests"].append({"url":req.url,"failure":req.failure}))
        page.on("pageerror",lambda err: events["page_errors"].append(str(err)[:1000]))
        page.on("console",lambda msg: events["console_errors"].append(msg.text[:1000]) if msg.type=="error" else None)

        report={"url_requested":URL,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
                "read_only":True,"notes":[
                    "Navigated directly to the exact URL supplied in the customer-service email.",
                    "No guessed endpoint, query parameter, login, form submission, or transaction was used.",
                    "Response Date/Last-Modified values describe this retrieval or resource metadata; they are not treated as historical first-publication timestamps."
                ]}
        try:
            response=await page.goto(URL,wait_until="domcontentloaded",timeout=60000)
            report["navigation_response"]={"status":response.status if response else None,
                "url":response.url if response else None,
                "headers":{k:v for k,v in (await response.all_headers()).items()
                           if k.lower() in ("content-type","date","last-modified","etag","cache-control","content-length")}
                if response else {}}
            try:
                await page.wait_for_load_state("networkidle",timeout=25000)
            except Exception:
                pass
            await page.wait_for_timeout(5000)
            report["final_url"]=page.url
            report["title"]=await page.title()
            report["body_text"]=(await page.locator("body").inner_text())[:20000]
            report["links"]=await page.locator("a").evaluate_all("""els=>els.map(a=>({text:(a.innerText||a.textContent||'').trim(),href:a.href})).filter(x=>x.text||x.href)""")
            report["forms"]=await page.locator("form").evaluate_all("""els=>els.map(f=>({action:f.action,method:f.method,html:f.outerHTML.slice(0,4000)}))""")
            report["inputs"]=await page.locator("input,select,button").evaluate_all("""els=>els.map(e=>({tag:e.tagName,type:e.type||'',name:e.name||'',id:e.id||'',value:e.value||'',text:(e.innerText||e.textContent||'').trim().slice(0,200)}))""")
            report["script_sources"]=await page.locator("script[src]").evaluate_all("""els=>els.map(e=>e.src)""")
            (OUT/"page.html").write_text(await page.content(),encoding="utf-8")
        except Exception as e:
            report["browser_error"]=f"{type(e).__name__}: {e}"
        await page.wait_for_timeout(2000)
        if pending:
            await asyncio.gather(*pending,return_exceptions=True)
        report["requests"]=events["requests"]
        report["responses"]=events["responses"]
        report["failed_requests"]=events["failed_requests"]
        report["page_errors"]=events["page_errors"]
        report["console_errors"]=events["console_errors"]
        (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({
            "navigation_response":report.get("navigation_response"),
            "final_url":report.get("final_url"),"title":report.get("title"),
            "body_text":report.get("body_text","")[:5000],
            "inputs":report.get("inputs"),"forms":report.get("forms"),
            "requests":events["requests"],"responses":events["responses"],
            "failed_requests":events["failed_requests"],"page_errors":events["page_errors"],
            "browser_error":report.get("browser_error")
        },ensure_ascii=False))
        await context.close()
        await browser.close()

asyncio.run(main())
