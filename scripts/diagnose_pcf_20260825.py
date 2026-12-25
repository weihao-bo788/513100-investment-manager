import hashlib, io, json, zipfile, requests
from pathlib import Path
out=Path("pcf-20260825-diagnostic"); out.mkdir(exist_ok=True)
s=requests.Session(); s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-missing-date-diagnostic/1.0"})
r=s.get("https://api.github.com/repos/y1han/china_etf_pcf/releases/tags/20260825",timeout=90); r.raise_for_status(); rel=r.json()
assets=[a for a in rel.get("assets",[]) if a.get("name")=="20260825.zip"]
if len(assets)!=1: raise RuntimeError(f"Expected one ZIP, got {len(assets)}")
a=assets[0]; z=s.get(a["browser_download_url"],timeout=180); z.raise_for_status(); raw=z.content
digest=hashlib.sha256(raw).hexdigest(); expected=(a.get("digest") or "").removeprefix("sha256:")
if expected and digest!=expected: raise RuntimeError("SHA256 mismatch")
with zipfile.ZipFile(io.BytesIO(raw)) as f:
 names=f.namelist(); bad=f.testzip()
 result={"tag":rel.get("tag_name"),"published_at":rel.get("published_at"),"body":rel.get("body"),
 "asset_size":a.get("size"),"downloaded_bytes":len(raw),"asset_digest_expected":expected,"asset_digest_actual":digest,
 "zip_testzip_bad_member":bad,"entry_count":len(names),
 "names_containing_513100":[n for n in names if "513100" in n.upper()],
 "all_names":names}
(out/"diagnostic.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in result.items() if k!="all_names"},ensure_ascii=False))
