#!/usr/bin/env python3
"""Read-only browser audit of Cathay Fund's official 513100 PCF page."""
import asyncio, hashlib, json, re, time
from pathlib import Path
from playwright.async_api import async_playwright

OUT=Path("gtfund-pcf-audit"); OUT.mkdir(exist_ok=True)
INDEX="https://www.gtfund.com/product/productlist/etf/index.html"
events={"requests":[],"responses":[],"downloads":[],"page_errors":[],"console_errors":[]}
pending=[]
bodies=OUT/"bodies"; bodies.mkdir(exist_ok=True)
def sha(b): return hashlib.sha256(b).hexdigest()

async def main():
  async with async_playwright() as p:
    browser=await p.chromium.launch(headless=True,args=["--no-sandbox"])
    context=await browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai",accept_downloads=True,viewport={"width":1440,"height":1000})
    page=await context.new_page()
    async def on_request(req):
      if req.resource_type in ("xhr","fetch","document","script") or "513100" in req.url:
        events["requests"].append({"url":req.url,"method":req.method,"resource_type":req.resource_type,"headers":{k:v for k,v in (await req.all_headers()).items() if k.lower() in ("accept","content-type","referer","origin","user-agent")}})
    async def on_response(resp):
      req=resp.request
      if req.resource_type in ("xhr","fetch","document","script") or "513100" in resp.url:
        row={"url":resp.url,"status":resp.status,"request_method":req.method,"resource_type":req.resource_type,"headers":{k:v for k,v in (await resp.all_headers()).items() if k.lower() in ("content-type","content-disposition","date","last-modified","etag","cache-control","content-length")}}
        try:
          b=await resp.body(); name=f"response-{len(events['responses'])+1:03d}.bin"; (bodies/name).write_bytes(b)
          row.update({"file":f"bodies/{name}","bytes":len(b),"sha256":sha(b),"prefix":b[:500].decode("utf8","replace")})
        except Exception as e: row["body_error"]=str(e)[:300]
        events["responses"].append(row)
    async def on_download(dl):
      path=bodies/f"download-{len(events['downloads'])+1:02d}.bin"
      try:
        await dl.save_as(path); b=path.read_bytes()
        events["downloads"].append({"suggested_filename":dl.suggested_filename,"file":f"bodies/{path.name}","bytes":len(b),"sha256":sha(b),"failure":await dl.failure()})
      except Exception as e: events["downloads"].append({"suggested_filename":dl.suggested_filename,"error":str(e)[:500]})
    page.on("request",lambda req: pending.append(asyncio.create_task(on_request(req))))
    page.on("response",lambda resp: pending.append(asyncio.create_task(on_response(resp))))
    page.on("pageerror",lambda e: events["page_errors"].append(str(e)[:1000]))
    page.on("console",lambda m: events["console_errors"].append(m.text[:1000]) if m.type=="error" else None)
    page.on("download",lambda d: pending.append(asyncio.create_task(on_download(d))))
    report={"index_url":INDEX,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"actions":[]}
    try:
      await page.goto(INDEX,wait_until="domcontentloaded",timeout=60000)
      try: await page.wait_for_load_state("networkidle",timeout=20000)
      except Exception: pass
      await page.wait_for_timeout(2000)
      report["index_title"]=await page.title()
      report["index_text"]=(await page.locator("body").inner_text())[:5000]
      links=await page.locator("a").evaluate_all("""els => els.map(a=>({text:(a.innerText||a.textContent||'').trim(),href:a.href,visible:(()=>{const r=a.getBoundingClientRect(),s=getComputedStyle(a);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'})()})).filter(x=>x.text.includes('纳指ETF')||x.href.includes('fundcode=513100'))""")
      report["pcf_links"]=links
      link=page.locator('a[href*="fundcode=513100"]').first
      if await link.count()==0:
        link=page.get_by_text(re.compile("纳指ETF申购赎回清单"))
      if await link.count():
        try:
          href=await link.first.get_attribute("href")
          from urllib.parse import urljoin
          detail_url=urljoin(INDEX,href)
          report["actions"].append({"action":"open_exact_cathay_513100_pcf_link","result":"navigating_to_dom_href","href":detail_url,"note":"The visible link's click is intercepted by the site's global mask overlay; use the exact href read from the official DOM, without constructing parameters."})
          await page.goto(detail_url,wait_until="domcontentloaded",timeout=60000)
          try: await page.wait_for_load_state("networkidle",timeout=20000)
          except Exception: pass
          await page.wait_for_timeout(4000)
          report["detail_url"]=page.url
          report["detail_title"]=await page.title()
          report["detail_text"]=(await page.locator("body").inner_text())[:12000]
          (OUT/"detail-page.html").write_text(await page.content(),encoding="utf8")
        except Exception as e: report["actions"].append({"action":"open_exact_cathay_513100_pcf_link","result":"navigation_failed","detail":str(e)[:500]})
      else:
        report["actions"].append({"action":"open_exact_cathay_513100_pcf_link","result":"link_not_found"})
      await page.wait_for_timeout(4000)
      if pending: await asyncio.gather(*pending,return_exceptions=True)
      (OUT/"index-page.html").write_text(await page.content(),encoding="utf8")
    except Exception as e:
      report["browser_error"]=f"{type(e).__name__}: {e}"
    report["requests"]=events["requests"]; report["responses"]=events["responses"]; report["downloads"]=events["downloads"]
    report["page_errors"]=events["page_errors"]; report["console_errors"]=events["console_errors"]
    report["notes"]=["Only the public Cathay Fund PCF list and its 513100 link were opened; no login or account action.","Network bodies and download files are preserved when available.","A current PCF page or response timestamp does not establish historical first-publication times."]
    (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({"actions":report["actions"],"pcf_links":report.get("pcf_links"),"detail_url":report.get("detail_url"),"detail_text":report.get("detail_text","")[:2500],"requests":events["requests"],"responses":events["responses"],"downloads":events["downloads"],"errors":events["page_errors"],"browser_error":report.get("browser_error")},ensure_ascii=False))
    await context.close(); await browser.close()
asyncio.run(main())
