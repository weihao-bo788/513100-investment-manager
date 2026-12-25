#!/usr/bin/env python3
"""Read-only headless-browser capture of the public SSE 513100 PCF download flow."""
import asyncio, hashlib, json, re, time
from pathlib import Path
from playwright.async_api import async_playwright

OUT=Path("sse-browser-network-audit"); OUT.mkdir(exist_ok=True)
URL="https://etf.sse.com.cn/fundlist/funddetail/index.shtml?code=513100&category=F130"
SAFE_HEADERS={"accept","content-type","referer","origin","x-requested-with","user-agent"}
events={"requests":[],"responses":[],"downloads":[],"page_errors":[],"console_errors":[]}
pending=[]
body_dir=OUT/"bodies"; body_dir.mkdir(exist_ok=True)

def digest(data): return hashlib.sha256(data).hexdigest()
def safe_headers(h): return {k:v for k,v in h.items() if k.lower() in SAFE_HEADERS}

async def main():
  async with async_playwright() as p:
    browser=await p.chromium.launch(headless=True,args=["--no-sandbox"])
    context=await browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai",accept_downloads=True,viewport={"width":1440,"height":1000})
    page=await context.new_page()
    async def on_request(req):
      if "query.sse.com.cn" in req.url or req.resource_type in ("xhr","fetch"):
        events["requests"].append({"url":req.url,"method":req.method,"resource_type":req.resource_type,"headers":safe_headers(await req.all_headers())})
    async def on_response(resp):
      req=resp.request
      if "query.sse.com.cn" in resp.url or req.resource_type in ("xhr","fetch"):
        row={"url":resp.url,"status":resp.status,"status_text":resp.status_text,"request_method":req.method,"resource_type":req.resource_type,"headers":{k:v for k,v in (await resp.all_headers()).items() if k.lower() in ("content-type","content-disposition","date","last-modified","etag","cache-control","content-length")}}
        try:
          data=await resp.body()
          name=f"response-{len(events['responses'])+1:02d}.bin"
          (body_dir/name).write_bytes(data)
          row.update({"body_file":f"bodies/{name}","bytes":len(data),"sha256":digest(data),"body_prefix":data[:600].decode("utf-8","replace")})
        except Exception as e: row["body_error"]=str(e)[:300]
        events["responses"].append(row)
    async def on_download(download):
      path=body_dir/f"download-{len(events['downloads'])+1:02d}.bin"
      try:
        await download.save_as(path)
        data=path.read_bytes()
        events["downloads"].append({"suggested_filename":download.suggested_filename,"file":f"bodies/{path.name}","bytes":len(data),"sha256":digest(data),"failure":await download.failure()})
      except Exception as e: events["downloads"].append({"suggested_filename":download.suggested_filename,"error":str(e)[:500]})
    page.on("request",lambda req: pending.append(asyncio.create_task(on_request(req))))
    page.on("response",lambda resp: pending.append(asyncio.create_task(on_response(resp))))
    page.on("pageerror",lambda err: events["page_errors"].append(str(err)[:1000]))
    page.on("console",lambda msg: events["console_errors"].append(msg.text[:1000]) if msg.type=="error" else None)
    report={"url":URL,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"actions":[],"notes":[]}
    try:
      await page.goto(URL,wait_until="domcontentloaded",timeout=60000)
      try: await page.wait_for_load_state("networkidle",timeout=25000)
      except Exception: pass
      await page.wait_for_timeout(2500)
      report["page_title"]=await page.title()
      report["final_url"]=page.url
      report["page_errors_before_click"]=list(events["page_errors"])
      report["page_text_excerpt"]=(await page.locator("body").inner_text())[:6000]
      (OUT/"detail-page.html").write_text(await page.content(),encoding="utf-8")
      # The audited DOM uses .info-tab[data="6"] for the PCF tab and .sg-download for its download control.
      tab=page.locator('.info-tab[data="6"]')
      report["tab_selector_count"]=await tab.count()
      if await tab.count():
        await tab.first.click(timeout=15000)
        report["actions"].append({"action":"click_pcf_disclosure_tab","selector":".info-tab[data='6']","result":"clicked"})
        try:
          await page.wait_for_function("""() => {
            const e=document.querySelector('#TRADING_DAY');
            return !!(e && e.textContent.trim());
          }""",timeout=20000)
          report["pcf_info_rendered"]=True
        except Exception as e:
          report["pcf_info_rendered"]=False
          report["pcf_info_wait_error"]=str(e)[:300]
      else:
        report["actions"].append({"action":"click_pcf_disclosure_tab","result":"selector_not_found"})
      report["trading_day_text"]=await page.locator("#TRADING_DAY").first.inner_text() if await page.locator("#TRADING_DAY").count() else None
      report["etf_type_page_state"]=await page.evaluate("typeof ETF_TYPE !== 'undefined' ? ETF_TYPE : null")
      candidates=await page.locator(".sg-download").evaluate_all("""els => els.map((e,i) => {
        const r=e.getBoundingClientRect(), s=getComputedStyle(e);
        return {i,visible:r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none',
          text:(e.innerText||e.textContent||'').trim(),className:String(e.className),
          parentText:(e.parentElement?.innerText||'').slice(0,160)};
      })""")
      report["download_candidates"]=candidates
      control=page.locator(".sg-download").first
      report["download_control_count"]=await page.locator(".sg-download").count()
      report["download_control_display"]=await control.evaluate("(e) => getComputedStyle(e).display") if await control.count() else None
      report["download_control_parent_text"]=await control.locator("xpath=..").inner_text() if await control.count() else None
      if await control.count():
        try:
          # The audited page JS unconditionally hides .sg-download in initData(),
          # but binds its official download handler to this exact span. Reveal only
          # that existing control in the isolated browser DOM, then click it normally.
          # No request URL or parameter is synthesized by the audit script.
          await control.evaluate("(e) => { e.style.display='inline-block'; e.style.visibility='visible'; }")
          async with page.expect_download(timeout=25000) as info:
            await control.click(timeout=10000)
          dl=await info.value
          path=body_dir/f"download-{len(events['downloads'])+1:02d}.bin"
          await dl.save_as(path)
          data=path.read_bytes()
          events["downloads"].append({"suggested_filename":dl.suggested_filename,"file":f"bodies/{path.name}","bytes":len(data),"sha256":digest(data),"failure":await dl.failure()})
          report["actions"].append({"action":"trigger_page_bound_pcf_download_handler","selector":".sg-download","result":"download_event","note":"Control is hidden by page JS; audit revealed the existing span in its isolated browser DOM and clicked its existing handler."})
        except Exception as e:
          report["actions"].append({"action":"trigger_page_bound_pcf_download_handler","selector":".sg-download","result":"click_or_download_wait_failed","detail":str(e)[:500]})
      else:
        report["actions"].append({"action":"trigger_page_bound_pcf_download_handler","result":"span_not_found"})
      await page.wait_for_timeout(5000)
      if pending: await asyncio.gather(*pending,return_exceptions=True)
    except Exception as e:
      report["browser_error"]=f"{type(e).__name__}: {e}"
    report["requests"]=events["requests"]
    report["responses"]=events["responses"]
    report["downloads"]=events["downloads"]
    report["page_errors"]=events["page_errors"]
    report["console_errors"]=events["console_errors"]
    report["notes"]=["Captures real Chromium page requests and responses; sensitive Cookie/Authorization headers are deliberately excluded.","The PCF disclosure tab is clicked normally. The page hides its own .sg-download span; the audit reveals that exact existing span in the isolated browser DOM, then clicks its existing handler without synthesizing a URL.","No login, POST request authored by this script, guessed historical parameters, or state-changing transaction is performed.","A successful file download or response Date is not by itself proof of historical first-publication time."]
    (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"page_title":report.get("page_title"),"actions":report.get("actions"),"download_candidates":candidates if "candidates" in locals() else [],"query_requests":[x for x in events["requests"] if "query.sse.com.cn" in x["url"]],"query_responses":[x for x in events["responses"] if "query.sse.com.cn" in x["url"]],"downloads":events["downloads"],"trading_day_text":report.get("trading_day_text"),"etf_type_page_state":report.get("etf_type_page_state"),"page_errors":events["page_errors"],"console_errors":events["console_errors"],"browser_error":report.get("browser_error")},ensure_ascii=False))
    await context.close(); await browser.close()

asyncio.run(main())
