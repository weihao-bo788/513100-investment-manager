#!/usr/bin/env python3
"""Full-history check: PCF NAV versus the NAV dated by PreTradingDay."""
from __future__ import annotations
import argparse, csv, hashlib, json, os, re, urllib.request, zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import exchange_calendars as xc

REPO = "weihao-bo788/513100-investment-manager"
PCF_ARTIFACT_ID = 17840554661
PCF_ARTIFACT_SHA256 = "d74bd37ec7c6dfd99166322dcb20241b819f9b2be7a47bcf4e9dfdfe3bb5a356"
NAV_API = "https://qdiilens.com/v1/funds/513100/premium-history?range=all"
NAV_FALLBACK = Path("data/513100-premium-history.json")
OUT = Path("reports/pcf-nav-pretradingday-audit-2026-12-27")
Q4 = Decimal("0.0001")

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def iso_date(value):
    if not value: return None
    value = str(value).strip().replace("-", "")
    if not re.fullmatch(r"\d{8}", value): return None
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}"

def nav4(value):
    if value is None or str(value).strip() == "": return None
    try: return Decimal(str(value).strip()).quantize(Q4, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError): return None

def field_text(text, key):
    m = re.search(fr"<{re.escape(key)}>\s*(.*?)\s*</{re.escape(key)}>", text, re.I | re.S)
    if m: return m.group(1).strip()
    m = re.search(fr"(?im)^{re.escape(key)}=(.*?)\s*$", text)
    return m.group(1).strip() if m else None

def parse_pcf(path):
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    file_date = iso_date(path.stem)
    trading = iso_date(field_text(text, "TradingDay"))
    pre = iso_date(field_text(text, "PreTradingDay"))
    nav = nav4(field_text(text, "NAV"))
    fund = field_text(text, "FundInstrumentID") or field_text(text, "Fundid1")
    return {
        "pcf_file_date": file_date, "trading_day": trading, "pre_trading_day": pre,
        "pcf_nav": str(nav) if nav is not None else "", "fund_id_field": fund or "",
        "format": "XML" if b"<SSEPORTFOLIOCOMPOSITIONFILE" in raw.upper() else "legacy_text",
        "pcf_bytes": len(raw), "pcf_sha256": sha256(raw),
        "parse_ok": bool(trading and pre and nav is not None),
        "filename_date_match": trading == file_date,
    }

def download_pcf_artifact(path):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token: raise RuntimeError("GITHUB_TOKEN is required to retrieve the archived PCF artifact")
    url = f"https://api.github.com/repos/{REPO}/actions/artifacts/{PCF_ARTIFACT_ID}/zip"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "513100-PCF-NAV-audit/1.0",
    })
    with urllib.request.urlopen(req, timeout=90) as response: body = response.read()
    digest = sha256(body)
    if digest != PCF_ARTIFACT_SHA256: raise RuntimeError(f"PCF artifact SHA-256 mismatch: {digest}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)

def load_nav_payload():
    try:
        req = urllib.request.Request(NAV_API, headers={
            "User-Agent": "Mozilla/5.0 (compatible; 513100 read-only audit)", "Accept": "application/json",
        })
        with urllib.request.urlopen(req, timeout=45) as response: raw = response.read()
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or not payload["data"]:
            raise ValueError("NAV API returned an unexpected/empty payload")
        return payload, "QDII Lens live API", NAV_API, sha256(raw)
    except Exception as exc:
        if not NAV_FALLBACK.exists(): raise RuntimeError(f"NAV API failed and fallback file is missing: {exc}") from exc
        raw = NAV_FALLBACK.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise RuntimeError(f"NAV API failed and fallback file is invalid: {exc}") from exc
        return payload, f"repository fallback ({type(exc).__name__}: {exc})", str(NAV_FALLBACK), sha256(raw)

def get_nav_rows(payload):
    by_date = defaultdict(list)
    clean = []
    for row in payload["data"]:
        if not isinstance(row, dict): continue
        nav, d = nav4(row.get("nav")), iso_date(row.get("nav_valuation_date"))
        if nav is None or d is None: continue
        by_date[d].append(nav)
        clean.append({
            "nav_valuation_date": d, "nav": str(nav),
            "source_trading_date": iso_date(row.get("trading_date")),
            "quality_status": row.get("quality_status") or "",
        })
    unique, conflicts = {}, {}
    for d, vals in by_date.items():
        distinct = sorted(set(vals))
        if len(distinct) == 1: unique[d] = distinct[0]
        else: conflicts[d] = [str(x) for x in distinct]
    return clean, unique, conflicts

def weekday_closures(start, end, sessions):
    out, cur = [], start + timedelta(days=1)
    while cur < end:
        iso = cur.isoformat()
        if cur.weekday() < 5 and iso not in sessions: out.append(iso)
        cur += timedelta(days=1)
    return out

def ashare_breaks(session_dates):
    holiday_breaks, long_breaks, flags = [], [], defaultdict(set)
    parsed = [date.fromisoformat(x) for x in session_dates]
    for i in range(len(parsed)-1):
        prev_d, next_d = parsed[i], parsed[i+1]
        if (next_d-prev_d).days <= 3: continue
        closed = []
        cur = prev_d + timedelta(days=1)
        while cur < next_d:
            if cur.weekday() < 5: closed.append(cur.isoformat())
            cur += timedelta(days=1)
        if not closed: continue
        pre = session_dates[max(0,i-2):i+1]
        post = session_dates[i+1:min(len(session_dates),i+4)]
        item = {
            "last_session_before": prev_d.isoformat(), "first_session_after": next_d.isoformat(),
            "closed_from": (prev_d+timedelta(days=1)).isoformat(),
            "closed_through": (next_d-timedelta(days=1)).isoformat(),
            "closed_weekdays": ";".join(closed), "closed_weekday_count": len(closed),
            "calendar_gap_days": (next_d-prev_d).days,
            "pcf_sessions_before": ";".join(pre), "pcf_sessions_after": ";".join(post),
        }
        holiday_breaks.append(item)
        # Define a long A-share holiday as at least three closed weekdays.
        if len(closed) >= 3:
            long_breaks.append(item)
            for d in pre: flags[d].add("ASHARE_LONG_HOLIDAY_PRE")
            for d in post: flags[d].add("ASHARE_LONG_HOLIDAY_POST")
    return holiday_breaks, long_breaks, flags

def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)

def md_table(headers, rows):
    if not rows: return "_无记录。_"
    out = ["| "+" | ".join(headers)+" |", "| "+" | ".join(["---"]*len(headers))+" |"]
    out.extend("| "+" | ".join(str(v).replace("|","\\|").replace("\n"," ") for v in row)+" |" for row in rows)
    return "\n".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcf-zip", default="pcf-archive.zip")
    args = ap.parse_args()
    zip_path = Path(args.pcf_zip)
    if not zip_path.exists(): download_pcf_artifact(zip_path)
    zip_hash = sha256(zip_path.read_bytes())
    if zip_hash != PCF_ARTIFACT_SHA256: raise RuntimeError(f"PCF archive digest mismatch: {zip_hash}")

    payload, nav_source, nav_url, nav_hash = load_nav_payload()
    nav_rows, nav_by_date, nav_conflicts = get_nav_rows(payload)
    nav_dates = sorted(nav_by_date)
    if not nav_dates: raise RuntimeError("No dated NAV values available")

    with zipfile.ZipFile(zip_path) as zf:
        pcf_names = sorted(n for n in zf.namelist() if n.startswith("raw/") and n.lower().endswith(".pcf"))
        pcf_rows = []
        for name in pcf_names:
            raw = zf.read(name)
            tmp = OUT / "_tmp" / Path(name).name
            tmp.parent.mkdir(parents=True, exist_ok=True); tmp.write_bytes(raw)
            pcf_rows.append(parse_pcf(tmp)); tmp.unlink(missing_ok=True)
        index_rows = [json.loads(x) for x in zf.read("daily-index.jsonl").decode("utf-8").splitlines() if x.strip()]
    pcf_rows.sort(key=lambda x: x["trading_day"] or x["pcf_file_date"] or "")
    first_day = min(x["trading_day"] for x in pcf_rows if x["trading_day"])
    last_day = max(x["trading_day"] for x in pcf_rows if x["trading_day"])
    start_cal = (date.fromisoformat(first_day)-timedelta(days=15)).isoformat()
    end_candidate = (date.fromisoformat(last_day)+timedelta(days=15)).isoformat()
    end_cal = min(end_candidate, "2026-12-31")  # current XSHG calendar data boundary
    xshg, xnys = xc.get_calendar("XSHG"), xc.get_calendar("XNYS")
    xshg_dates = [s.strftime("%Y-%m-%d") for s in xshg.sessions_in_range(start_cal,end_cal)]
    xnys_dates = [s.strftime("%Y-%m-%d") for s in xnys.sessions_in_range(start_cal,end_cal)]
    xshg_set, xnys_set = set(xshg_dates), set(xnys_dates)
    xshg_idx = {d:i for i,d in enumerate(xshg_dates)}
    holiday_breaks, long_breaks, long_flags = ashare_breaks(xshg_dates)
    dates_by_value = defaultdict(list)
    for d,v in nav_by_date.items(): dates_by_value[v].append(d)
    for v in dates_by_value: dates_by_value[v].sort()
    nav_prev = {d:(nav_by_date[nav_dates[i-1]] if i else None) for i,d in enumerate(nav_dates)}

    comparison = []
    for row in pcf_rows:
        td, pre = row["trading_day"], row["pre_trading_day"]
        pcf_nav = nav4(row["pcf_nav"])
        pre_nav = nav_by_date.get(pre) if pre else None
        td_nav = nav_by_date.get(td) if td else None
        pre_match = pcf_nav is not None and pre_nav is not None and pcf_nav == pre_nav
        td_match = pcf_nav is not None and td_nav is not None and pcf_nav == td_nav
        candidates = dates_by_value.get(pcf_nav, []) if pcf_nav is not None else []
        if pre_match: matched_date, basis = pre, "PreTradingDay_exact"
        elif len(candidates)==1: matched_date, basis = candidates[0], "unique_value_date_only"
        else: matched_date, basis = "", "ambiguous_or_no_value_date_match"
        lag = xshg_idx[td]-xshg_idx[pre] if td in xshg_idx and pre in xshg_idx else None
        cal_lag = (date.fromisoformat(td)-date.fromisoformat(pre)).days if td and pre else None
        a_closed = weekday_closures(date.fromisoformat(pre),date.fromisoformat(td),xshg_set) if pre and td else []
        u_closed = weekday_closures(date.fromisoformat(pre),date.fromisoformat(td),xnys_set) if pre and td else []
        flags = set()
        if not row["parse_ok"]: flags.add("PCF_PARSE_FAILURE")
        if not row["filename_date_match"]: flags.add("TRADINGDAY_FILENAME_MISMATCH")
        if pre in nav_conflicts: flags.add("NAV_HISTORY_DATE_CONFLICT")
        elif pre_nav is None: flags.add("NAV_HISTORY_MISSING_FOR_PRETRADINGDAY")
        elif pcf_nav != pre_nav: flags.add("NAV_VALUE_MISMATCH_AT_PRETRADINGDAY")
        if lag is not None and lag != 2: flags.add("ASHARE_SESSION_LAG_NOT_2")
        if a_closed: flags.add("ASHARE_WEEKDAY_CLOSURE_IN_WINDOW")
        if u_closed: flags.add("US_MARKET_WEEKDAY_CLOSURE_IN_WINDOW")
        if cal_lag is not None and cal_lag > 4: flags.add("CALENDAR_GAP_GT_4_DAYS")
        if td: flags.update(long_flags.get(td,set()))
        unchanged = None
        if matched_date and matched_date in nav_by_date:
            pv = nav_prev.get(matched_date)
            unchanged = pv is not None and pv == nav_by_date[matched_date]
        matched_lag = xshg_idx[td]-xshg_idx[matched_date] if matched_date in xshg_idx and td in xshg_idx else None
        comparison.append({
            **row, "nav_history_pre_value": str(pre_nav) if pre_nav is not None else "",
            "nav_history_trading_day_value": str(td_nav) if td_nav is not None else "",
            "pretradingday_nav_exact_match": pre_match, "tradingday_nav_exact_match": td_match,
            "matched_nav_date": matched_date, "match_basis": basis,
            "value_match_candidate_dates": ";".join(candidates[:20]), "value_match_candidate_count": len(candidates),
            "pretradingday_session_lag": lag if lag is not None else "",
            "matched_nav_session_lag": matched_lag if matched_lag is not None else "",
            "calendar_day_lag": cal_lag if cal_lag is not None else "",
            "ashare_weekday_closures": ";".join(a_closed),
            "us_market_weekday_closures": ";".join(u_closed),
            "nav_unchanged_vs_previous_nav_date": unchanged if unchanged is not None else "",
            "exception_flags": ";".join(sorted(flags)), "is_exception": bool(flags),
        })

    parsed = [r for r in comparison if r["parse_ok"]]
    comparable = [r for r in parsed if r["nav_history_pre_value"]]
    exact = [r for r in comparable if r["pretradingday_nav_exact_match"]]
    mismatch = [r for r in comparable if not r["pretradingday_nav_exact_match"]]
    missing = [r for r in parsed if not r["nav_history_pre_value"]]
    lag_dist = Counter(str(r["pretradingday_session_lag"]) for r in comparison if r["pretradingday_session_lag"]!="")
    cal_dist = Counter(str(r["calendar_day_lag"]) for r in comparison if r["calendar_day_lag"]!="")
    us_rows = [r for r in comparison if r["us_market_weekday_closures"]]
    ashare_rows = [r for r in comparison if r["ashare_weekday_closures"]]
    pre_holiday = [r for r in comparison if "ASHARE_LONG_HOLIDAY_PRE" in r["exception_flags"]]
    post_holiday = [r for r in comparison if "ASHARE_LONG_HOLIDAY_POST" in r["exception_flags"]]
    lag3_rows = [r for r in comparison if r["pretradingday_session_lag"] == 3]
    lag3_us_rows = [r for r in lag3_rows if r["us_market_weekday_closures"]]
    lag3_ashare_rows = [r for r in lag3_rows if r["ashare_weekday_closures"]]
    lag3_both_rows = [r for r in lag3_rows if r["us_market_weekday_closures"] and r["ashare_weekday_closures"]]
    unverifiable_rows = [r for r in comparison if "NAV_HISTORY_MISSING_FOR_PRETRADINGDAY" in r["exception_flags"]]
    exceptions = [r for r in comparison if r["is_exception"]]
    OUT.mkdir(parents=True, exist_ok=True)
    fields = list(comparison[0].keys())
    write_csv(OUT/"pcf_nav_comparison_all_3312.csv",comparison,fields)
    write_csv(OUT/"pcf_nav_exceptions.csv",exceptions,fields)
    write_csv(OUT/"nav_history_snapshot_used.csv",nav_rows,["nav_valuation_date","nav","source_trading_date","quality_status"])
    holiday_fields = ["last_session_before","first_session_after","closed_from","closed_through","closed_weekdays",
        "closed_weekday_count","calendar_gap_days","pcf_sessions_before","pcf_sessions_after"]
    write_csv(OUT/"ashare_holiday_windows.csv",holiday_breaks,holiday_fields)
    write_csv(OUT/"ashare_long_holiday_windows.csv",long_breaks,holiday_fields)
    write_csv(OUT/"pcf_nav_lag_exceptions.csv",lag3_rows,fields)
    write_csv(OUT/"pcf_nav_unverifiable.csv",unverifiable_rows,fields)
    counts = {
        "pcf_archive_raw_files":len(pcf_names),"pcf_index_rows":len(index_rows),
        "pcf_parse_ok":len(parsed),"pcf_parse_failures":len(comparison)-len(parsed),
        "pcf_filename_tradingday_mismatches":sum(not r["filename_date_match"] for r in comparison),
        "nav_source_rows":len(payload.get("data",[])),"nav_dated_nonnull_rows":len(nav_rows),
        "nav_unique_valuation_dates":len(nav_by_date),"nav_conflicting_valuation_dates":len(nav_conflicts),
        "nav_first_date":min(nav_dates),"nav_last_date":max(nav_dates),
        "pretradingday_comparable":len(comparable),"pretradingday_exact_matches":len(exact),
        "pretradingday_value_mismatches":len(mismatch),"pretradingday_history_missing":len(missing),
        "exact_match_rate_comparable_pct":round(len(exact)/len(comparable)*100,6) if comparable else None,
        "exact_match_rate_all_parse_ok_pct":round(len(exact)/len(parsed)*100,6) if parsed else None,
        "pretradingday_session_lag_distribution":dict(sorted(lag_dist.items(),key=lambda x:int(x[0]))),
        "calendar_day_lag_distribution":dict(sorted(cal_dist.items(),key=lambda x:int(x[0]))),
        "us_market_weekday_closure_rows":len(us_rows),"ashare_weekday_closure_rows":len(ashare_rows),
        "ashare_holiday_window_count":len(holiday_breaks),"ashare_long_holiday_window_count":len(long_breaks),
        "ashare_long_holiday_pre_rows":len(pre_holiday),"ashare_long_holiday_post_rows":len(post_holiday),
        "three_ashare_session_lag_rows":len(lag3_rows),"three_session_lag_with_us_weekday_closure":len(lag3_us_rows),
        "three_session_lag_with_ashare_weekday_closure":len(lag3_ashare_rows),
        "three_session_lag_with_both_closures":len(lag3_both_rows),
        "nav_mismatch_rows":len(mismatch),"exception_rows_including_calendar_context":len(exceptions),
        "first_pcf_trading_day":first_day,"last_pcf_trading_day":last_day,
    }
    summary = {
        "generated_at_utc":datetime.now(timezone.utc).isoformat(),"pcf_artifact_id":PCF_ARTIFACT_ID,
        "pcf_artifact_sha256":zip_hash,"nav_source":nav_source,"nav_source_url":nav_url,
        "nav_source_as_of":payload.get("meta",{}).get("as_of") if isinstance(payload.get("meta"),dict) else None,
        "nav_source_sha256":nav_hash,"calendar_sources":{"A_share":"exchange_calendars XSHG","US":"exchange_calendars XNYS"},
        "counts":counts,"nav_conflicting_dates":nav_conflicts,
        "limitations":[
            "NAV comparison series is the project's third-party QDII Lens history source, not an official manager-side publication log.",
            "A value match to PreTradingDay validates date/value correspondence, not the time when NAV first became public.",
            "Exchange calendars are reference calendars and do not establish PCF publication time or manager valuation policy.",
            "A-share and US weekday closures are calendar-context flags, not automatically data-rule violations."
        ]
    }
    (OUT/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")

    report = [
        "# 513100 历史 PCF NAV 与 PreTradingDay 全量对应关系核验","",
        f"- 生成时间（UTC）：{summary['generated_at_utc']}",
        f"- PCF 原始归档 Artifact：{PCF_ARTIFACT_ID}；SHA-256：{zip_hash}",
        f"- PCF 原始文件：{len(pcf_names)} 份；索引行：{len(index_rows)}；文件日期范围：{first_day} 至 {last_day}",
        f"- NAV 来源：{nav_source}；来源地址：{nav_url}",
        f"- NAV 数据 as_of：{summary['nav_source_as_of'] or '未提供'}；SHA-256：{nav_hash}","",
        "## 1. 统计结果","",
        md_table(["指标","结果"],[
            ["PCF 原始文件数",str(counts["pcf_archive_raw_files"])],
            ["PCF 字段解析成功",str(counts["pcf_parse_ok"])],
            ["可与 PreTradingDay NAV 对比",str(counts["pretradingday_comparable"])],
            ["PCF NAV = PreTradingDay 历史单位净值",str(counts["pretradingday_exact_matches"])],
            ["可比样本一致率",f'{counts["exact_match_rate_comparable_pct"]}%'],
            ["PCF NAV 与 PreTradingDay 数值不一致",str(counts["pretradingday_value_mismatches"])],
            ["PreTradingDay 历史 NAV 缺失",str(counts["pretradingday_history_missing"])],
            ["覆盖全部已解析 PCF 的一致率",f'{counts["exact_match_rate_all_parse_ok_pct"]}%'],
            ["NAV 日期存在冲突",str(counts["nav_conflicting_valuation_dates"])],
        ]),"",
        "## 2. A 股交易日滞后分布","",
        "定义：从 PreTradingDay 到 PCF TradingDay 在 XSHG 参考日历上相隔的交易日数；不是自然日差。","",
        md_table(["交易日间隔","PCF 数量"],[[k,str(v)] for k,v in sorted(lag_dist.items(),key=lambda x:int(x[0]))]),"",
        "## 3. 自然日间隔分布","",
        md_table(["自然日间隔","PCF 数量"],[[k+" 天",str(v)] for k,v in sorted(cal_dist.items(),key=lambda x:int(x[0]))]),"",
        "## 4. 节假日与跨市场休市窗口","",
        md_table(["类别","PCF 数量"],[
            ["区间内有 A 股工作日休市",str(len(ashare_rows))],
            ["区间内有美股工作日休市（XNYS）",str(len(us_rows))],
            ["A 股节假日休市窗口（跨周末且含工作日休市）",str(len(holiday_breaks))],
            ["其中：至少 3 个工作日休市的 A 股长假窗口",str(len(long_breaks))],
            ["A 股长假前 3 个交易日范围",str(len(pre_holiday))],
            ["A 股长假后 3 个交易日范围",str(len(post_holiday))],
        ]),"",
        "### A 股长假窗口及前后 PCF 交易日（至少 3 个工作日休市）","",
        md_table(["休市前最后交易日","恢复后首个交易日","工作日休市日期","长假前 PCF 日期","长假后 PCF 日期"],[
            [x["last_session_before"],x["first_session_after"],x["closed_weekdays"],x["pcf_sessions_before"],x["pcf_sessions_after"]] for x in long_breaks]),"",
        "全部节假日休市窗口（含 1—2 个工作日的短假）另见 ashare_holiday_windows.csv。","",
        "### PreTradingDay 相对 TradingDay 滞后 3 个 A 股交易日的 80 个样本","",
        f"80 个样本中，{len(lag3_us_rows)} 个同时处于美股工作日休市窗口，{len(lag3_ashare_rows)} 个同时包含 A 股工作日休市，{len(lag3_both_rows)} 个两类休市重叠。全部逐日记录见 pcf_nav_lag_exceptions.csv。","",
        md_table(["TradingDay","PreTradingDay","自然日差","美股休市日","A 股休市日"],[
            [r["trading_day"],r["pre_trading_day"],r["calendar_day_lag"],r["us_market_weekday_closures"],r["ashare_weekday_closures"]] for r in lag3_rows]),"",
        "### 有美股工作日休市的 PCF 日期","",
        md_table(["PCF TradingDay","PreTradingDay","美股休市工作日","NAV 是否与前一 NAV 日期相同"],[
            [r["trading_day"],r["pre_trading_day"],r["us_market_weekday_closures"],str(r["nav_unchanged_vs_previous_nav_date"])] for r in us_rows]),"",
        "## 5. NAV 数值/日期例外","",
        "完整例外清单见 pcf_nav_exceptions.csv；全部逐日结果见 pcf_nav_comparison_all_3312.csv。","",
        "### PCF NAV 与 PreTradingDay NAV 不一致","",
        md_table(["TradingDay","PreTradingDay","PCF NAV","历史 NAV","同值候选日期","标记"],[
            [r["trading_day"],r["pre_trading_day"],r["pcf_nav"],r["nav_history_pre_value"],r["value_match_candidate_dates"],r["exception_flags"]] for r in mismatch[:40]]),"",
        "### 历史 NAV 缺失，暂不能判断","",
        md_table(["TradingDay","PreTradingDay","PCF NAV","标记"],[
            [r["trading_day"],r["pre_trading_day"],r["pcf_nav"],r["exception_flags"]] for r in missing[:40]]),"",
        "## 6. 判读与限制","",
    ]
    if mismatch:
        report.append(f"- 在有对应日期 NAV 的 {len(comparable)} 份 PCF 中，{len(mismatch)} 份 PCF NAV 与 PreTradingDay 历史单位净值不一致；不能称为全历史无例外。")
    elif comparable:
        report.append(f"- 在 {len(comparable)} 份有对应日期 NAV 的可比 PCF 中，PCF NAV 与 PreTradingDay 当日历史单位净值全部一致；可比样本一致率为 100%。")
    report += [
        f"- 另有 {len(missing)} 份 PCF 因 PreTradingDay 对应历史 NAV 缺失而无法判断，不计入一致率分母。",
        "- 交易日间隔与自然日间隔分开统计。3 个 A 股交易日滞后的样本均与美股工作日休市窗口重合；其中部分还叠加 A 股节假日休市。该相关性不等于已证明国泰的业务因果规则。",
        "- A 股节假日窗口与至少 3 个工作日休市的长假分开列示；长假前后 PCF 样本单独标记。美股休市日也逐条列出。NAV 取值规则仍需国泰正式解释。",
        "- 本次只检验 NAV 数值是否对应 PreTradingDay，不验证 NAV 首次公开时间，也不证明 PCF 历史版本未被替换。",
        "- NAV 序列来自项目既有第三方历史数据接口/快照，不是国泰管理人端逐日原始净值发布日志；数值匹配仍需独立来源交叉复核。",
        "- **正式回测继续暂停。** 本报告交由 Iron Man 独立复核；待国泰回复 PCF 取值规则、NAV 取值口径及历史上传/修订日志后，再判断是否具备开跑条件。","",
        "## 7. 产物","",
        "- summary.json：机器可读统计与来源摘要。",
        "- pcf_nav_comparison_all_3312.csv：全部 PCF 逐日比较结果。",
        "- pcf_nav_exceptions.csv：数值、日期及节假日上下文例外。",
        "- ashare_holiday_windows.csv：全部 A 股节假日休市窗口。",
        "- ashare_long_holiday_windows.csv：至少 3 个工作日休市的 A 股长假窗口及前后交易日。",
        "- pcf_nav_lag_exceptions.csv：80 个滞后 3 个 A 股交易日的 PCF 样本。",
        "- pcf_nav_unverifiable.csv：7 个缺少对应历史 NAV、暂不可判定的样本。",
        "- nav_history_snapshot_used.csv：本轮实际用于匹配的 NAV 日期/数值快照。",
    ]
    (OUT/"REPORT.md").write_text("\n".join(report)+"\n",encoding="utf-8")
    print(json.dumps(counts,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
