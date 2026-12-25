#!/usr/bin/env python3
"""Audit 513100 rows in the daily INFO.parquet assets of a public GitHub Release archive.

The Release publication timestamp is treated only as a third-party archive-public
timestamp, never as the source exchange/manager's original publication time.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

REPO = "y1han/china_etf_pcf"
API = f"https://api.github.com/repos/{REPO}/releases"
TARGET = "513100"
OUT = Path("third-party-pcf-info-audit")
OUT.mkdir(parents=True, exist_ok=True)
SESSION = requests.Session()
SESSION.headers.update({
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "513100-historical-pcf-audit",
})
if os.getenv("GITHUB_TOKEN"):
    SESSION.headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"


def get(url: str, *, stream: bool = False) -> requests.Response:
    last = None
    for attempt in range(5):
        try:
            response = SESSION.get(url, timeout=(15, 90), stream=stream)
            if response.status_code in (403, 429, 500, 502, 503, 504):
                last = RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
                time.sleep(min(2 ** attempt, 20))
                continue
            response.raise_for_status()
            return response
        except Exception as exc:
            last = exc
            if attempt < 4:
                time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(f"GET failed after retries: {url}: {last}")


def release_list() -> list[dict]:
    all_releases: list[dict] = []
    page = 1
    while True:
        response = get(f"{API}?per_page=100&page={page}")
        batch = response.json()
        if not batch:
            break
        all_releases.extend(batch)
        print(f"Fetched release metadata page {page}: {len(batch)}; total={len(all_releases)}", flush=True)
        if len(batch) < 100:
            break
        page += 1
    return all_releases


def normalize_code(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text.zfill(6) if text.isdigit() else text


def main() -> None:
    releases = release_list()
    records: list[dict] = []
    failures: list[dict] = []
    for index, release in enumerate(releases, 1):
        tag = release.get("tag_name", "")
        assets = release.get("assets") or []
        candidates = [a for a in assets if a.get("name", "").endswith("_INFO.parquet")]
        if not candidates:
            records.append({
                "tag_name": tag,
                "published_at": release.get("published_at"),
                "status": "missing_info_parquet_asset",
            })
            continue
        if len(candidates) != 1:
            failures.append({"tag_name": tag, "error": f"expected one INFO parquet, found {len(candidates)}"})
            continue
        asset = candidates[0]
        row = {
            "tag_name": tag,
            "release_created_at": release.get("created_at"),
            "release_published_at": release.get("published_at"),
            "asset_name": asset.get("name"),
            "asset_created_at": asset.get("created_at"),
            "asset_updated_at": asset.get("updated_at"),
            "asset_size": asset.get("size"),
            "asset_digest_github": asset.get("digest"),
            "asset_download_count": asset.get("download_count"),
        }
        try:
            raw = get(asset["browser_download_url"]).content
            row["downloaded_bytes"] = len(raw)
            row["sha256_downloaded"] = hashlib.sha256(raw).hexdigest()
            if len(raw) != asset.get("size"):
                raise ValueError(f"download size mismatch: got {len(raw)}, API says {asset.get('size')}")
            frame = pd.read_parquet(io.BytesIO(raw), engine="pyarrow")
            row["parquet_rows"] = int(len(frame))
            row["parquet_columns"] = [str(c) for c in frame.columns]
            code_col = next((c for c in frame.columns if str(c).lower() in ("fund_code", "fundcode", "fundid", "fund_id")), None)
            if code_col is None:
                raise ValueError(f"fund code column not found; columns={list(frame.columns)}")
            codes = frame[code_col].map(normalize_code)
            matches = frame.loc[codes == TARGET]
            row["target_fund_rows"] = int(len(matches))
            row["target_rows"] = matches.astype(object).where(pd.notna(matches), None).to_dict(orient="records")
            row["status"] = "verified_target_present" if len(matches) else "verified_target_absent"
        except Exception as exc:
            row["status"] = "error"
            row["error"] = repr(exc)
            failures.append({"tag_name": tag, "error": repr(exc)})
        records.append(row)
        if index % 10 == 0 or index == len(releases):
            print(f"Processed {index}/{len(releases)} releases", flush=True)

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository": REPO,
        "target_fund_code": TARGET,
        "method": "Download each release's INFO.parquet asset, verify byte size and SHA-256, parse Parquet, and inspect fund_code rows.",
        "timestamp_interpretation": "GitHub Release published_at / asset created_at are third-party archive timestamps only; they do not prove original exchange/manager publication time.",
        "release_count": len(releases),
        "info_assets_found": sum(1 for x in records if x.get("asset_name")),
        "target_present_count": sum(1 for x in records if x.get("status") == "verified_target_present"),
        "target_absent_count": sum(1 for x in records if x.get("status") == "verified_target_absent"),
        "error_count": len(failures),
        "failures": failures,
        "records": records,
    }
    (OUT / "audit-report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    pd.DataFrame([{k: v for k, v in x.items() if k != "target_rows" and k != "parquet_columns"} for x in records]).to_csv(
        OUT / "daily-coverage.csv", index=False, encoding="utf-8-sig"
    )
    print(json.dumps({k: result[k] for k in ("release_count", "info_assets_found", "target_present_count", "target_absent_count", "error_count")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
