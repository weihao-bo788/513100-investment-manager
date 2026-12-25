#!/usr/bin/env python3
"""Read-only Chromium inspection of Cathay's official 513100 PCF tab and download flow."""
import asyncio, hashlib, json, time
from pathlib import Path
from playwright.async_api import async_playwright
OUT=Path("gtfund-direct-url-audit"); OUT.mkdir(exist_ok=True)
URL="https://e.gtfund.com/Etrade/Jijin/view/id/513100"
events={"requests":[],"responses":[],"failed_requests":[],"page_errors":[],"console_errors":[],"downloads":[]}
pending=[]; body_dir=OUT/"bodies"; body_dir.mkdir(exist_ok=True)
def sha(data): return hashlib.sha256(data).hexdigest()
async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True,args=["--no-sandbox"])
  context=await browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai",accept_downloads=True,viewport={"width":1440,"height":1000})
  page=await context.new_page()
  async def on_request(req):
   if req.resource_type in ("document","script","xhr","fetch","stylesheet") or "513100" in req.url:
    events["requests"].append({"url":req.url,"method":req.method,"resource_type":req.resource_type,
      "headers":{k:v for k,v in (await req.all_headers()).items() if k.lower() in ("accept","content-type","referer","origin","user-agent")},
      "post_data":req.post_data})
  async def on_response(resp):
   req=resp.request
   if req.resource_type in ("document","script","xhr","fetch","stylesheet") or "513100" in resp.url:
    row={"url":resp.url,"status":resp.status,"status_text":resp.status_text,"resource_type":req.resource_type,
      "headers":{k:v for k,v in (await resp.all_headers()).items() if k.lower() in ("content-type","content-disposition","date","last-modified","etag","cache-control","content-length")}}
    try:
     data=await resp.body(); name=f"response-{len(events['responses'])+1:03d}.bin"; (body_dir/name).write_bytes(data)
     row.update({"file":f"bodies/{name}","bytes":len(data),"sha256":sha(data),"body_prefix":data[:1000].decode("utf-8","replace")})
    except Exception as e: row["body_error"]=str(e)[:400]
    events["responses"].append(row)
  async def on_download(dl):
   path=body_dir/f"download-{len(events['downloads'])+1:02d}.bin"
   try:
    await dl.save_as(path); data=path.read_bytes()
    events["downloads"].append({"suggested_filename":dl.suggested_filename,"file":f"bodies/{path.name}","bytes":len(data),"sha256":sha(data),"failure":await dl.failure()})
   except Exception as e: events["downloads"].append({"suggested_filename":dl.suggested_filename,"error":str(e)[:500]})
  page.on("request",lambda req: pending.append(asyncio.create_task(on_request(req))))
  page.on("response",lambda resp: pending.append(asyncio.create_task(on_response(resp))))
  page.on("download",lambda dl: pending.append(asyncio.create_task(on_download(dl))))
  page.on("requestfailed",lambda req: events["failed_requests"].append({"url":req.url,"failure":req.failure}))
  page.on("pageerror",lambda err: events["page_errors"].append(str(err)[:1000]))
  page.on("console",lambda msg: events["console_errors"].append(msg.text[:1000]) if msg.type=="error" else None)
  report={"url_requested":URL,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True}
  try:
   response=await page.goto(URL,wait_until="domcontentloaded",timeout=60000)
   report["navigation_response"]={"status":response.status if response else None,"url":response.url if response else None,
    "headers":{k:v for k,v in (await response.all_headers()).items() if k.lower() in ("content-type","date","last-modified","etag","cache-control","content-length")} if response else {}}
   try: await page.wait_for_load_state("networkidle",timeout=25000)
   except Exception: pass
   await page.wait_for_timeout(3500)
   report["final_url"]=page.url; report["title"]=await page.title(); report["body_text"]=(await page.locator("body").inner_text())[:20000]
   report["pcf_tab_count"]=await page.locator("#etf-list").count()
   (OUT/"page-before-pcf.html").write_text(await page.content(),encoding="utf-8")
   if report["pcf_tab_count"]:
    await page.locator("#etf-list").click(timeout=15000)
    report["actions"]=[{"action":"click_visible_pcf_tab","selector":"#etf-list","result":"clicked"}]
    try:
     await page.wait_for_function("""() => {const e=document.querySelector('.J_etf_base');return !!e && e.innerText.trim().length>0 && !e.innerText.includes('loading')}""",timeout=25000)
    except Exception as e: report["pcf_render_wait_error"]=str(e)[:400]
    await page.wait_for_timeout(2000)
    report["pcf_panel_text"]=(await page.locator(".J_etf_base").inner_text())[:18000] if await page.locator(".J_etf_base").count() else None
    report["pcf_date_value"]=await page.locator("#enddate").input_value() if await page.locator("#enddate").count() else None
    report["pcf_fundcode"]=await page.locator(".J_etf_fundcode").input_value() if await page.locator(".J_etf_fundcode").count() else None
    control=page.locator(".J_etf_download").first
    if await control.count():
     try:
      async with page.expect_download(timeout=30000) as info: await control.click(timeout=10000)
      dl=await info.value
      report["actions"].append({"action":"click_visible_pcf_download","result":"download_event","suggested_filename":dl.suggested_filename})
     except Exception as e: report["actions"].append({"action":"click_visible_pcf_download","result":"failed_or_navigation","detail":str(e)[:500]})
    await page.wait_for_timeout(3000)
    report["after_pcf_url"]=page.url
    if page.url!=URL: report["download_landing_text"]=(await page.locator("body").inner_text())[:4000]
    # Query a small, explicit sample across eras through the visible date field and query/download controls.
    report["historical_samples"]=[]
    for sample_date in ["2026-12-24","2025-12-25","2020-04-20","2013-05-15"]:
     sample={"requested_date":sample_date}
     try:
      field=page.locator("#enddate")
      await field.evaluate("(el,d)=>{el.setAttribute('value',d);el.value=d;el.dispatchEvent(new Event('change',{bubbles:true}));}",sample_date)
      async with page.expect_response(lambda r: r.url.endswith("/info.etf") and r.request.method=="POST",timeout=30000) as info_wait:
       await page.locator(".J_etf_search").click(timeout=10000)
      info_resp=await info_wait.value
      sample["query_status"]=info_resp.status
      sample["query_request_body"]=info_resp.request.post_data
      try:
       payload=await info_resp.json()
       sample["returned_trading_day"]=next((v for k,v,_ in payload.get("info",[]) if k=="交易日"),None)
       sample["returned_fund_code"]=next((v for k,v,_ in payload.get("info",[]) if k=="基金代码"),None)
       sample["has_constituents"]=bool(payload.get("securities"))
       sample["top_level_keys"]=list(payload.keys())
      except Exception as e: sample["query_parse_error"]=str(e)[:300]
      try:
       await page.wait_for_function("() => {const e=document.querySelector('.J_etf_base');return !!e && e.innerText.trim().length>0 && !e.innerText.includes('loading')}",timeout=20000)
       sample["panel_text"]=(await page.locator(".J_etf_base").inner_text())[:1800]
      except Exception as e: sample["panel_wait_error"]=str(e)[:300]
      async with page.expect_download(timeout=30000) as dl_wait:
       await page.locator(".J_etf_download").first.click(timeout=10000)
      dl=await dl_wait.value
      target=body_dir/f"historical-{sample_date.replace('-','')}.xml"
      await dl.save_as(target)
      raw=target.read_bytes()
      sample.update({"download_filename":dl.suggested_filename,"download_bytes":len(raw),"download_sha256":sha(raw),"download_file":f"bodies/{target.name}","download_failure":await dl.failure(),"download_prefix":raw[:300].decode("utf-8","replace")})
     except Exception as e:
      sample["error"]=f"{type(e).__name__}: {e}"[:600]
     report["historical_samples"].append(sample)
     await page.wait_for_timeout(500)
    (OUT/"page-after-pcf.html").write_text(await page.content(),encoding="utf-8")
  except Exception as e: report["browser_error"]=f"{type(e).__name__}: {e}"
  await page.wait_for_timeout(1500)
  if pending: await asyncio.gather(*pending,return_exceptions=True)
  report["requests"]=events["requests"]; report["responses"]=events["responses"]; report["downloads"]=events["downloads"]
  report["failed_requests"]=events["failed_requests"]; report["page_errors"]=events["page_errors"]; report["console_errors"]=events["console_errors"]
  report["notes"]=["Navigated to exact URL supplied by Cathay customer service.","PCF tab and download were activated using visible controls and the page's own handlers.","No login, guessed endpoint, guessed historical parameter, or state-changing transaction was used.","A current response timestamp is not historical first-publication evidence."]
  (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
  print(json.dumps({"navigation_response":report.get("navigation_response"),"title":report.get("title"),"pcf_tab_count":report.get("pcf_tab_count"),
   "pcf_date_value":report.get("pcf_date_value"),"pcf_fundcode":report.get("pcf_fundcode"),"pcf_panel_text":report.get("pcf_panel_text"),
   "actions":report.get("actions"),"requests":events["requests"],"responses":events["responses"],"downloads":events["downloads"],
   "failed_requests":events["failed_requests"],"page_errors":events["page_errors"],"browser_error":report.get("browser_error")},ensure_ascii=False))
  await context.close(); await browser.close()
asyncio.run(main())
