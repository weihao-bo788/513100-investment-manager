import json, time, requests
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from pathlib import Path
from collections import Counter
API="https://api.github.com/repos/y1han/china_etf_pcf/releases"
s=requests.Session(); s.headers.update({"Accept":"application/vnd.github+json","User-Agent":"513100-PCF-release-time-audit/1.0"})
releases=[]; page=1
while True:
 r=s.get(API,params={"per_page":20,"page":page},timeout=(20,120)); r.raise_for_status(); batch=r.json()
 if not batch: break
 releases.extend(batch)
 if len(batch)<20: break
 page+=1; time.sleep(.4)
bj=ZoneInfo("Asia/Shanghai"); rows=[]
for x in releases:
 tag=x.get("tag_name","")
 try: td=datetime.strptime(tag,"%Y%m%d").date()
 except ValueError: continue
 pub=datetime.fromisoformat(x["published_at"].replace("Z","+00:00")).astimezone(bj)
 lag=(pub.date()-td).days
 if lag<0: bucket="published_before_tag_date"
 elif lag>0: bucket="published_after_tag_date"
 else:
  t=pub.time()
  if t.hour<9 or (t.hour==9 and t.minute<15): bucket="same_day_before_09:15"
  elif t.hour<9 or (t.hour==9 and t.minute<30): bucket="same_day_09:15_to_09:30"
  elif (t.hour,t.minute)<(15,0): bucket="same_day_09:30_to_15:00"
  else: bucket="same_day_after_15:00"
 rows.append({"tag_date":tag,"published_at_utc":x["published_at"],"published_at_beijing":pub.isoformat(),"calendar_day_lag":lag,"bucket":bucket,"release_url":x.get("html_url")})
rows.sort(key=lambda r:r["tag_date"])
counts=Counter(x["bucket"] for x in rows); lags=Counter(str(x["calendar_day_lag"]) for x in rows)
result={"timezone":"Asia/Shanghai","release_count":len(rows),"bucket_counts":dict(counts),"calendar_day_lag_counts":dict(lags),
 "published_before_tag_date":[x for x in rows if x["calendar_day_lag"]<0],
 "published_after_tag_date":[x for x in rows if x["calendar_day_lag"]>0],
 "same_day_not_before_open":[x for x in rows if x["bucket"] in ("same_day_09:15_to_09:30","same_day_09:30_to_15:00","same_day_after_15:00")],
 "records":rows}
Path("pcf-release-time-audit").mkdir(exist_ok=True)
Path("pcf-release-time-audit/release-times.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in result.items() if k not in ("records","published_after_tag_date","same_day_not_before_open")}|{"delayed_samples":result["published_after_tag_date"][:20],"same_day_not_before_open_samples":result["same_day_not_before_open"][:10]},ensure_ascii=False))
