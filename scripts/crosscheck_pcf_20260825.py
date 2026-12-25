import hashlib, io, json, zipfile, requests, xml.etree.ElementTree as ET
from pathlib import Path
def sha(b): return hashlib.sha256(b).hexdigest()
def local(tag): return tag.rsplit("}",1)[-1]
def parse(b):
 root=ET.fromstring(b); d={}
 for e in root.iter():
  k=local(e.tag)
  if e.text and k not in d: d[k]=e.text.strip()
 return {"root":local(root.tag),"FundInstrumentID":d.get("FundInstrumentID") or d.get("Fundid1"),
 "TradingDay":d.get("TradingDay"),"PreTradingDay":d.get("PreTradingDay"),
 "NAV":d.get("NAV"),"NAVperCU":d.get("NAVperCU"),"RecordNum":d.get("RecordNum") or d.get("RecordNumber"),
 "Component_count":sum(local(e.tag)=="Component" for e in root.iter())}
s=requests.Session(); s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-exception-crosscheck/1.0"})
rel=s.get("https://api.github.com/repos/y1han/china_etf_pcf/releases/tags/20260825",timeout=90); rel.raise_for_status(); rj=rel.json()
asset=next(a for a in rj["assets"] if a["name"]=="20260825.zip")
zb=s.get(asset["browser_download_url"],timeout=180); zb.raise_for_status(); zbytes=zb.content
zd=sha(zbytes); expected=(asset.get("digest") or "").removeprefix("sha256:")
if expected and zd!=expected: raise RuntimeError("Archive digest mismatch")
with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
 names=z.namelist()
 matches=[n for n in names if n.upper() in ("SH/513100.SH.XML","SH/513100.XML") or n.upper().endswith("/513100.XML")]
 if len(matches)!=1: raise RuntimeError(f"Expected unique 513100 XML; found {matches}")
 entry=matches[0]; archive_xml=z.read(entry)
gt=s.get("https://m.gtfund.com/cochin/etf/download/513100/20260825",timeout=120)
gt.raise_for_status(); official=gt.content
try: archive_fields=parse(archive_xml)
except Exception as e: archive_fields={"parse_error":str(e)}
try: official_fields=parse(official)
except Exception as e: official_fields={"parse_error":str(e)}
result={"date":"20260825","release_published_at":rj.get("published_at"),"release_body":rj.get("body"),
 "zip_bytes":len(zbytes),"zip_sha256":zd,"zip_asset_digest_match":zd==expected,
 "archive_entry":entry,"archive_xml_bytes":len(archive_xml),"archive_xml_sha256":sha(archive_xml),
 "archive_xml_fields":archive_fields,"gtfund_http_status":gt.status_code,
 "gtfund_content_type":gt.headers.get("Content-Type"),"gtfund_bytes":len(official),
 "gtfund_xml_sha256":sha(official),"xml_byte_identical_to_gtfund":sha(archive_xml)==sha(official),
 "gtfund_fields":official_fields}
Path("pcf-20260825-diagnostic").mkdir(exist_ok=True)
Path("pcf-20260825-diagnostic/crosscheck.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
