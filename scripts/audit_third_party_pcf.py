#!/usr/bin/env python3
"""Read-only cross-check of a third-party daily SSE PCF archive for 513100."""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

import requests

API = "https://api.github.com/repos/y1han/china_etf_pcf/releases/tags/{date}"
RELEASE = "https://github.com/y1han/china_etf_pcf/releases/download/{date}/{date}.zip"
GTFUND = "https://m.gtfund.com/cochin/etf/download/513100/{date}"
OUT = Path(os.environ.get("PCF_AUDIT_OUT", "third-party-pcf-audit"))
OUT.mkdir(parents=True, exist_ok=True)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def xml_fields(raw):
    root = ET.fromstring(raw)
    wanted = {"SSEPortfolioCompositionFile", "ETFDefinition", "ETFConfirmation"}
    payload = root if local_name(root.tag) in wanted else next(
        (x for x in root.iter() if local_name(x.tag) in wanted), root
    )
    vals = {}
    for el in payload.iter():
        name = local_name(el.tag)
        if el.text and name not in vals:
            vals[name] = el.text.strip()
    comps = [x for x in payload.iter() if local_name(x.tag) == "Component"]
    return {
        "format": "xml",
        "fund_code": vals.get("FundInstrumentID") or vals.get("Fundid1") or vals.get("SecurityID"),
        "trading_day": vals.get("TradingDay"),
        "pre_trading_day": vals.get("PreTradingDay"),
        "nav": vals.get("NAV"),
        "nav_per_cu": vals.get("NAVperCU"),
        "record_number": vals.get("RecordNumber") or vals.get("Recordnum"),
        "component_nodes": len(comps),
        "root_tag": local_name(root.tag),
    }


def extract_fields(raw):
    try:
        return xml_fields(raw)
    except Exception:
        text = raw.decode("utf-8-sig", errors="replace")
        vals = {}
        for key in ["Fundid1", "FundInstrumentID", "SecurityID", "TradingDay",
                    "PreTradingDay", "NAV", "NAVperCU", "Recordnum", "RecordNumber"]:
            m = re.search(r"(?m)^" + re.escape(key) + r"=(.*)$", text)
            if m:
                vals[key] = m.group(1).strip()
        return {
            "format": "legacy_text",
            "fund_code": vals.get("FundInstrumentID") or vals.get("Fundid1") or vals.get("SecurityID"),
            "trading_day": vals.get("TradingDay"),
            "pre_trading_day": vals.get("PreTradingDay"),
            "nav": vals.get("NAV"),
            "nav_per_cu": vals.get("NAVperCU"),
            "record_number": vals.get("RecordNumber") or vals.get("Recordnum"),
        }


def norm(v):
    if v is None:
        return None
    return str(v).strip().replace("-", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="Trading date YYYYMMDD")
    args = ap.parse_args()
    if not re.fullmatch(r"20\d{6}", args.date):
        raise SystemExit("date must be YYYYMMDD")
    date = args.date
    session = requests.Session()
    session.headers.update({"User-Agent": "513100-PCF-readonly-audit/1.0"})

    report = {
        "fund_code": "513100",
        "trade_date_requested": date,
        "read_only": True,
        "sources": {},
        "field_comparison": {},
        "timestamp_interpretation": {
            "github_release_published_at_is_exchange_pcf_publish_time": False,
            "github_release_published_at_is_market_first_available_time": False,
            "meaning": "Third-party archive publication timestamp only; not an SSE upload, generation, distribution, or first-availability timestamp."
        }
    }

    meta_url = API.format(date=date)
    meta_r = session.get(meta_url, timeout=45)
    meta_r.raise_for_status()
    meta = meta_r.json()
    asset = next((x for x in meta.get("assets", []) if x.get("name") == date + ".zip"), None)
    if not asset:
        raise RuntimeError(f"Release {date} exists but {date}.zip asset was not found")
    release_time = meta.get("published_at")
    release_sh = None
    if release_time:
        dt = datetime.fromisoformat(release_time.replace("Z", "+00:00"))
        release_sh = dt.astimezone(ZoneInfo("Asia/Shanghai")).isoformat()
    report["sources"]["github_release"] = {
        "release_url": meta.get("html_url"),
        "tag": meta.get("tag_name"),
        "published_at_utc": release_time,
        "published_at_shanghai": release_sh,
        "asset_name": asset.get("name"),
        "asset_size_bytes": asset.get("size"),
        "asset_sha256_expected": (asset.get("digest") or "").removeprefix("sha256:") or None,
        "asset_created_at": asset.get("created_at"),
        "asset_updated_at": asset.get("updated_at"),
        "asset_download_url": asset.get("browser_download_url"),
    }

    zip_r = session.get(asset["browser_download_url"], timeout=120)
    zip_r.raise_for_status()
    zip_bytes = zip_r.content
    actual_zip_sha = sha256(zip_bytes)
    expected_zip_sha = report["sources"]["github_release"]["asset_sha256_expected"]
    report["sources"]["github_release"].update({
        "download_http_status": zip_r.status_code,
        "download_bytes": len(zip_bytes),
        "asset_sha256_actual": actual_zip_sha,
        "asset_digest_match": (actual_zip_sha == expected_zip_sha) if expected_zip_sha else None,
        "download_final_url": zip_r.url,
    })
    (OUT / f"{date}.zip").write_bytes(zip_bytes)

    with zipfile.ZipFile(OUT / f"{date}.zip") as zf:
        names = zf.namelist()
        matches = [n for n in names if n.replace("\\", "/").endswith("SH/513100.SH.xml")]
        if not matches:
            matches = [n for n in names if n.upper().endswith("513100.SH.XML")]
        report["sources"]["github_release"]["zip_entry_count"] = len(names)
        report["sources"]["github_release"]["pcf_entry_matches"] = matches
        if not matches:
            raise RuntimeError("513100.SH.xml not found in daily ZIP")
        xml_raw = zf.read(matches[0])
    (OUT / f"{date}_513100.SH.xml").write_bytes(xml_raw)
    third = extract_fields(xml_raw)
    report["sources"]["github_release"]["pcf_file"] = {
        "zip_entry": matches[0],
        "bytes": len(xml_raw),
        "sha256": sha256(xml_raw),
        "parsed_fields": third,
    }

    mirror_r = session.get(GTFUND.format(date=date), timeout=60)
    mirror_r.raise_for_status()
    mirror_raw = mirror_r.content
    (OUT / f"{date}_gtfund_raw.bin").write_bytes(mirror_raw)
    mirror = extract_fields(mirror_raw)
    report["sources"]["gtfund_mirror"] = {
        "url": mirror_r.url,
        "http_status": mirror_r.status_code,
        "content_type": mirror_r.headers.get("Content-Type"),
        "bytes": len(mirror_raw),
        "sha256": sha256(mirror_raw),
        "http_date": mirror_r.headers.get("Date"),
        "last_modified": mirror_r.headers.get("Last-Modified"),
        "etag": mirror_r.headers.get("ETag"),
        "parsed_fields": mirror,
    }

    keys = ["fund_code", "trading_day", "pre_trading_day", "nav", "nav_per_cu", "record_number"]
    comparison = {}
    for key in keys:
        left, right = third.get(key), mirror.get(key)
        comparison[key] = {
            "github_archive": left,
            "gtfund_mirror": right,
            "match": norm(left) == norm(right) if left is not None and right is not None else None,
        }
    report["field_comparison"] = comparison
    report["core_fields_all_match"] = all(comparison[k]["match"] is True for k in keys[:5])
    report["both_sources_identify_513100"] = (
        norm(third.get("fund_code")) == "513100" and norm(mirror.get("fund_code")) == "513100"
    )
    report["trading_day_matches_requested"] = (
        norm(third.get("trading_day")) == date and norm(mirror.get("trading_day")) == date
    )
    (OUT / "audit-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["sources"]["github_release"]["asset_digest_match"] is False:
        raise SystemExit("GitHub release asset digest mismatch")
    if not report["both_sources_identify_513100"] or not report["trading_day_matches_requested"]:
        raise SystemExit("Fund code or TradingDay validation failed")


if __name__ == "__main__":
    main()
