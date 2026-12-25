#!/usr/bin/env python3
"""Read-only download and inspect the exact CSRC Taxonomy attachment href."""
import hashlib, json, re
from pathlib import Path
from datetime import datetime, timezone
import requests
from docx import Document

OUT=Path("csrc-taxonomy-attachment-audit")
OUT.mkdir(exist_ok=True)
URL="https://www.csrc.gov.cn/csrc/c101877/c1029640/1029640/files/%E3%80%8A%E8%AF%81%E5%88%B8%E6%8A%95%E8%B5%84%E5%9F%BA%E9%87%91%E4%BF%A1%E6%81%AF%E6%8A%AB%E9%9C%B2XBRL%E6%A0%87%E5%BC%95%E8%A7%84%E8%8C%83%EF%BC%88Taxonomy%EF%BC%89%E3%80%8B%E7%AE%80%E4%BB%8B.doc.docx"
rpt={"requested_url":URL,"checked_at_utc":datetime.now(timezone.utc).isoformat()}
try:
 r=requests.get(URL,headers={"User-Agent":"Mozilla/5.0","Accept":"application/vnd.openxmlformats-officedocument.wordprocessingml.document,*/*","Referer":"https://www.csrc.gov.cn/csrc/c101877/c1029640/content.shtml"},timeout=(15,45),allow_redirects=True)
 raw=r.content
 rpt.update({"status":r.status_code,"final_url":r.url,"bytes":len(raw),
  "headers":{k:r.headers.get(k) for k in ["Date","Last-Modified","ETag","Content-Type","Content-Disposition","Server"] if r.headers.get(k)},
  "sha256":hashlib.sha256(raw).hexdigest()})
 (OUT/"response-body.bin").write_bytes(raw)
 if r.status_code==200 and raw[:2]==b"PK":
  (OUT/"official-taxonomy-introduction.docx").write_bytes(raw)
  doc=Document(OUT/"official-taxonomy-introduction.docx")
  paras=[p.text for p in doc.paragraphs if p.text.strip()]
  tables=[]
  for ti,t in enumerate(doc.tables):
   tables.append({"table_index":ti,"rows":[[c.text for c in row.cells] for row in t.rows]})
  text="\\n".join(paras)
  (OUT/"extracted-text.txt").write_text(text,encoding="utf-8")
  rpt.update({"detected_format":"DOCX","docx_valid":True,"paragraph_count":len(paras),"table_count":len(tables),"paragraphs":paras,"tables":tables})
 elif r.status_code==200 and raw.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
  import subprocess
  (OUT/"official-taxonomy-introduction.doc").write_bytes(raw)
  p=subprocess.run(["antiword",str(OUT/"official-taxonomy-introduction.doc")],capture_output=True,text=True,timeout=60)
  text=p.stdout
  (OUT/"extracted-text.txt").write_text(text,encoding="utf-8")
  rpt.update({"detected_format":"legacy Word binary DOC (OLE)","docx_valid":False,"antiword_returncode":p.returncode,"extracted_characters":len(text),"extracted_text_preview":text[:30000],"extract_stderr":p.stderr[:2000]})
 else:
  rpt["detected_format"]="unknown or error response"
  rpt["docx_valid"]=False
  rpt["body_preview"]=raw[:1200].decode("utf-8","replace")
except Exception as e:
 rpt["error"]=repr(e)
(OUT/"report.json").write_text(json.dumps(rpt,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({k:v for k,v in rpt.items() if k not in ("paragraphs","tables")},ensure_ascii=False,indent=2))
