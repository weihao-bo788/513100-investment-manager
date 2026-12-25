#!/usr/bin/env python3
"""Read-only headless-browser capture of the public SSE 513100 PCF download flow."""
import asyncio, hashlib, json, re, time
from pathlib import Path
from playwright.async_api import async_playwright

OUT=Path("sse-browser-network-audit"); OUT.mkdir(exist_ok=True)
URL="https://etf.sse.com.cn/fundlist/funddetail/index.shtml?code=513100"
SAFE_HEADERS={"accept","content-type","referer","origin","x-requested-with","user-agent"}
events={"requests":[],"responses":[],"downloads":[]}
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
    page.on("request",lambda req: asyncio.create_task(on_request(req)))
    page.on("response",lambda resp: asyncio.create_task(on_response(resp)))
    report={"url":URL,"captured_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"read_only":True,"actions":[],"notes":[]}
    try:
      await page.goto(URL,wait_until="domcontentloaded",timeout=60000)
      try: await page.wait_for_load_state("networkidle",timeout=25000)
      except Exception: pass
      await page.wait_for_timeout(2500)
      report["page_title"]=await page.title()
      report["final_url"]=page.url
      report["page_text_excerpt"]=(await page.locator("body").inner_text())[:6000]
      (OUT/"detail-page.html").write_text(await page.content(),encoding="utf-8")
      # Open the PCF disclosure tab using its visible label.
      tab=page.get_by_text(re.compile("公告申购赎回清单"))
      if await tab.count():
        await tab.first.click(timeout=10000)
        report["actions"].append({"action":"click_pcf_disclosure_tab","result":"clicked"})
        await page.wait_for_timeout(2500)
      else:
        report["actions"].append({"action":"click_pcf_disclosure_tab","result":"label_not_found"})
      # Inspect visible download controls; only click the control explicitly associated with the PCF list.
      candidates=await page.locator("a,button,[onclick]").evaluate_all("""els => els.filter(e => {
        const r=e.getBoundingClientRect(), s=getComputedStyle(e), t=(e.innerText||e.textContent||'').trim();
        const oc=e.getAttribute('onclick')||'';
        return r.width>0 && r.height>0 && s.visibility!=='hidden' && (t.includes('下载') || /sgDonload|downloadETF2Bulletin/i.test(oc));
      }).map((e,i)=>({i,tag:e.tagName,text:(e.innerText||e.textContent||'').trim().slice(0,180),onclick:e.getAttribute('onclick'),href:e.getAttribute('href'),id:e.id,cls:String(e.className).slice(0,180)}))""")
      report["download_candidates"]=candidates
      target=None
      for i,c in enumerate(candidates):
        if ("申购赎回清单" in c["text"] and "下载" in c["text"]) or "sgDonload" in (c.get("onclick") or ""):
          target=i; break
      if target is not None:
        # Rebuild the same visible candidate list and click only the identified PCF download control.
        await page.locator("a,button,[onclick]").evaluate_all("""els => {
          const visible = e => { const r=e.getBoundingClientRect(), s=getComputedStyle(e); return r.width>0 && r.height>0 && s.visibility!=='hidden'; };
          const e = els.find(e => visible(e) && (((e.innerText||e.textContent||'').includes('申购赎回清单') && (e.innerText||e.textContent||'').includes('下载')) || /sgDonload/i.test(e.getAttribute('onclick')||'')));
          if (e) e.setAttribute('data-sse-audit-pcf-download','1');
        }""")
        loc=page.locator('[data-sse-audit-pcf-download="1"]')
        if await loc.count():
          try:
            async with page.expect_download(timeout=20000) as info:
              await loc.first.click(timeout=10000)
            dl=await info.value
            path=body_dir/f"download-{len(events['downloads'])+1:02d}.bin"
            await dl.save_as(path)
            data=path.read_bytes()
            events["downloads"].append({"suggested_filename":dl.suggested_filename,"file":f"bodies/{path.name}","bytes":len(data),"sha256":digest(data),"failure":await dl.failure()})
            report["actions"].append({"action":"click_pcf_download","result":"download_event"})
          except Exception as e:
            report["actions"].append({"action":"click_pcf_download","result":"clicked_or_wait_failed","detail":str(e)[:500]})
        else:
          report["actions"].append({"action":"click_pcf_download","result":"candidate_found_but_safe_locator_not_resolved"})
      else:
        report["actions"].append({"action":"click_pcf_download","result":"no_unambiguous_pcf_download_control_found"})
      await page.wait_for_timeout(5000)
    except Exception as e:
      report["browser_error"]=f"{type(e).__name__}: {e}"
    report["requests"]=events["requests"]
    report["responses"]=events["responses"]
    report["downloads"]=events["downloads"]
    report["notes"]=["Captures real Chromium page requests and responses; sensitive Cookie/Authorization headers are deliberately excluded.","Only the visible PCF disclosure tab and an unambiguous PCF-list download control are eligible for clicking.","No login, POST request authored by this script, guessed historical parameters, or state-changing transaction is performed.","A successful file download or response Date is not by itself proof of historical first-publication time."]
    (OUT/"audit-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"page_title":report.get("page_title"),"actions":report.get("actions"),"download_candidates":candidates if "candidates" in locals() else [],"query_requests":[x for x in events["requests"] if "query.sse.com.cn" in x["url"]],"query_responses":[x for x in events["responses"] if "query.sse.com.cn" in x["url"]],"downloads":events["downloads"],"browser_error":report.get("browser_error")},ensure_ascii=False))
    await context.close(); await browser.close()

asyncio.run(main())
