#!/usr/bin/env python3
"""
Automated Mainline (Mainboard) Indian IPO & Public GMP Updater.
Fetches strictly Mainboard IPOs from multiple public sources:
  1. gmptoday.in public JSON API (median-of-trackers GMP)
  2. Spectrumz00/india-ipo-gmp-data open hourly GitHub JSON
  3. ipo4u.in public GMP table (Mainboard rows only)
  4. theipolist.in public GMP table (Mainboard rows only)

Merges into data/ipos.json while preserving existing curated financials,
peer valuations, day-wise subscription histories, and registrar links.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "ipos.json"

IST = timezone(timedelta(hours=5, minutes=30))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


def norm_name(name: str) -> str:
    s = name.lower()
    s = re.sub(r"\b(gmp|ipo|limited|ltd|india|mainboard|sme|nse|bse|trend|full|compare|details|invit|trust)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return base[:42] or "ipo"


def parse_float(text: Any) -> float | None:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text).replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def parse_price_band(text: str) -> tuple[float | None, float | None]:
    if not text:
        return None, None
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    if len(nums) >= 2:
        return nums[0], nums[1]
    if len(nums) == 1:
        return nums[0], nums[0]
    return None, None


def parse_iso_date(val: Any) -> str | None:
    if not val:
        return None
    s = str(val).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})\s*(\d{4})?", s)
    if m:
        day = int(m.group(1))
        mon = MONTH_MAP.get(m.group(2).lower()[:3])
        year = int(m.group(3)) if m.group(3) else datetime.now(IST).year
        if mon and 1 <= day <= 31:
            return f"{year:04d}-{mon:02d}-{day:02d}"
    return None


def clean_company_name(raw: str) -> str:
    s = raw
    for noise in [
        "GMP Trend", "Full IPO", "Compare", "InvIT Details", "Mainboard",
        "NSE/BSE", "NSE", "BSE", "upcoming", "closed", "listed", "open",
        "GMP",
    ]:
        s = re.sub(rf"\b{re.escape(noise)}\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" ·-|")
    return s


def load_existing() -> dict[str, Any]:
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("ipos"), list):
                return data
        except Exception as exc:
            print(f"[warn] Failed reading existing {DATA_FILE}: {exc}", file=sys.stderr)
    return {"schemaVersion": 1, "ipos": []}


def fetch_json_source(url: str, label: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"[warn] {label} returned HTTP {r.status_code}")
            return []
        payload = r.json()
        raw_list = []
        if isinstance(payload, list):
            raw_list = payload
        elif isinstance(payload, dict):
            for key in ("ipos", "data", "items", "board", "results"):
                if isinstance(payload.get(key), list):
                    raw_list = payload[key]
                    break
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            seg = str(row.get("segment") or row.get("type") or row.get("category") or row.get("market") or "").lower()
            if "sme" in seg:
                continue
            name = clean_company_name(str(row.get("name") or row.get("company") or row.get("title") or ""))
            if not name or len(name) < 3:
                continue
            gmp = parse_float(row.get("gmp") if row.get("gmp") is not None else row.get("median_gmp") or row.get("gmp_value"))
            price_low = parse_float(row.get("priceLow") or row.get("price_low") or row.get("min_price"))
            price_high = parse_float(row.get("priceHigh") or row.get("price_high") or row.get("issue_price") or row.get("max_price") or row.get("price"))
            if price_low is None and isinstance(row.get("price_band"), str):
                price_low, price_high = parse_price_band(row["price_band"])
            records.append({
                "source": label,
                "name": name,
                "gmp": gmp,
                "priceLow": price_low,
                "priceHigh": price_high or price_low,
                "issueSizeCr": parse_float(row.get("issueSizeCr") or row.get("issue_size_cr") or row.get("issue_size")),
                "listingPrice": parse_float(row.get("listingPrice") or row.get("listing_price")),
                "openDate": parse_iso_date(row.get("openDate") or row.get("open_date")),
                "closeDate": parse_iso_date(row.get("closeDate") or row.get("close_date")),
                "allotmentDate": parse_iso_date(row.get("allotmentDate") or row.get("allotment_date")),
                "listingDate": parse_iso_date(row.get("listingDate") or row.get("listing_date")),
                "subTotal": parse_float(row.get("subTotal") or row.get("subscription") or row.get("sub_total")),
                "subQib": parse_float(row.get("subQib") or row.get("qib")),
                "subNii": parse_float(row.get("subNii") or row.get("nii")),
                "subRetail": parse_float(row.get("subRetail") or row.get("retail")),
                "gmpUpdated": str(row.get("updated_at") or row.get("updated") or ""),
            })
        print(f"[ok] {label}: {len(records)} mainboard records")
    except Exception as exc:
        print(f"[warn] {label} failed: {exc}")
    return records


def fetch_ipo4u_gmp() -> list[dict[str, Any]]:
    url = "https://www.ipo4u.in/ipo-grey-market"
    records: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"[warn] ipo4u.in returned HTTP {r.status_code}")
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        for tr in soup.select("table tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
            if len(tds) < 6:
                continue
            raw_name = tds[0]
            if re.search(r"\bSME\b", raw_name, re.IGNORECASE) and "Mainboard" not in raw_name:
                continue
            if "Mainboard" not in raw_name:
                continue
            name = clean_company_name(raw_name)
            if not name or len(name) < 3:
                continue
            gmp = parse_float(tds[1])
            actual_listing = parse_float(tds[4]) if len(tds) > 4 else None
            price_low, price_high = parse_price_band(tds[5] if len(tds) > 5 else "")
            issue_size = parse_float(tds[6]) if len(tds) > 6 else None
            updated = tds[8] if len(tds) > 8 else ""
            records.append({
                "source": "ipo4u.in",
                "name": name,
                "gmp": gmp,
                "actualListing": actual_listing,
                "priceLow": price_low,
                "priceHigh": price_high,
                "issueSizeCr": issue_size,
                "gmpUpdated": updated,
            })
        print(f"[ok] ipo4u.in: {len(records)} mainboard records")
    except Exception as exc:
        print(f"[warn] ipo4u.in failed: {exc}")
    return records


def fetch_theipolist_gmp() -> list[dict[str, Any]]:
    url = "https://theipolist.in/ipo-gmp"
    records: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"[warn] theipolist.in returned HTTP {r.status_code}")
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        for tr in soup.select("table tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
            if len(tds) < 3:
                continue
            row_text = " ".join(tds)
            if re.search(r"\bSME\b", row_text, re.IGNORECASE):
                continue
            name = clean_company_name(tds[0])
            if not name or len(name) < 3:
                continue
            gmp = None
            for cell in tds[1:]:
                if "₹" in cell:
                    gmp = parse_float(cell)
                    break
            if gmp is None:
                continue
            records.append({
                "source": "theipolist.in",
                "name": name,
                "gmp": gmp,
                "gmpUpdated": "theipolist.in live",
            })
        print(f"[ok] theipolist.in: {len(records)} mainboard records")
    except Exception as exc:
        print(f"[warn] theipolist.in failed: {exc}")
    return records


def merge_records(existing_items: list[dict[str, Any]], incoming: list[dict[str, Any]], today_label: str) -> list[dict[str, Any]]:
    # Keep strictly Mainboard only
    items = [it for it in existing_items if it.get("segment", "mainboard") == "mainboard"]
    index: dict[str, dict[str, Any]] = {norm_name(it["name"]): it for it in items}

    # Build fuzzy lookup helper
    def find_match(name: str) -> dict[str, Any] | None:
        key = norm_name(name)
        if key in index:
            return index[key]
        for k, it in index.items():
            if len(key) >= 5 and len(k) >= 5 and (key in k or k in key):
                return it
        return None

    for rec in incoming:
        if rec.get("gmp") is None and rec.get("priceHigh") is None and rec.get("openDate") is None:
            continue
        target = find_match(rec["name"])
        if target is None:
            # Skip unconfirmed zero-price placeholder rows without dates
            if rec.get("priceHigh") is None and rec.get("openDate") is None and not rec.get("issueSizeCr"):
                continue
            # Skip stale historical IPOs that listed more than 30 days ago
            if rec.get("listingDate"):
                try:
                    ld = datetime.strptime(rec["listingDate"], "%Y-%m-%d").replace(tzinfo=IST)
                    if (datetime.now(IST) - ld).days > 30:
                        continue
                except ValueError:
                    pass
            # Skip rows with no price band AND no upcoming open date
            if rec.get("priceHigh") is None and rec.get("openDate") is None:
                continue
            new_id = f"{slugify(rec['name'])}-{datetime.now(IST).year}"
            target = {
                "id": new_id,
                "name": rec["name"],
                "symbol": re.sub(r"[^A-Z0-9]", "", rec["name"].split()[0].upper())[:10] or "IPO",
                "sector": "Mainboard Equity",
                "exchange": "NSE, BSE",
                "segment": "mainboard",
                "pipelineStage": "Auto-fetched • Public Feed" if not rec.get("openDate") else None,
                "datesConfirmed": bool(rec.get("openDate") and rec.get("closeDate")),
                "openDate": rec.get("openDate"),
                "closeDate": rec.get("closeDate"),
                "allotmentDate": rec.get("allotmentDate"),
                "refundDate": None,
                "listingDate": rec.get("listingDate"),
                "priceLow": rec.get("priceLow"),
                "priceHigh": rec.get("priceHigh"),
                "faceValue": 10,
                "lotSize": 0,
                "minLots": 1,
                "issueSizeCr": rec.get("issueSizeCr"),
                "freshIssueCr": None,
                "ofsCr": None,
                "listingPrice": rec.get("actualListing") or rec.get("listingPrice"),
                "gmp": rec.get("gmp"),
                "gmpUpdatedLabel": today_label,
                "gmpNote": f"Auto-fetched from {rec['source']} (unofficial GMP).",
                "gmpHistory": [],
                "subQib": rec.get("subQib"),
                "subNii": rec.get("subNii"),
                "subRetail": rec.get("subRetail"),
                "subTotal": rec.get("subTotal"),
                "subscriptionHistory": [],
                "registrar": "TBA",
                "registrarUrl": "https://in.mpms.mufg.com/Initial_Offer/public-issues.html",
                "infoUrl": "https://www.ipo4u.in/ipo-grey-market",
                "leadManagers": "TBA",
                "about": "",
                "strengths": [],
                "risks": [],
                "financials": [],
                "peers": [],
                "isWatchlisted": False,
                "isCustom": False,
            }
            items.insert(0, target)
            index[norm_name(target["name"])] = target

        # Update fields cleanly without erasing richer curated data
        if rec.get("priceLow") is not None and target.get("priceLow") is None:
            target["priceLow"] = rec["priceLow"]
        if rec.get("priceHigh") is not None and target.get("priceHigh") is None:
            target["priceHigh"] = rec["priceHigh"]
        if rec.get("issueSizeCr") is not None and target.get("issueSizeCr") is None:
            target["issueSizeCr"] = rec["issueSizeCr"]
        for dkey in ("openDate", "closeDate", "allotmentDate", "listingDate"):
            if rec.get(dkey) and not target.get(dkey):
                target[dkey] = rec[dkey]
        if target.get("openDate") and target.get("closeDate"):
            target["datesConfirmed"] = True

        actual_list = rec.get("actualListing") or rec.get("listingPrice")
        if actual_list is not None and actual_list > 0 and target.get("listingPrice") is None:
            target["listingPrice"] = actual_list

        # Update GMP (only if not already listed)
        if rec.get("gmp") is not None and target.get("listingPrice") is None:
            new_gmp = round(float(rec["gmp"]), 2)
            # Only overwrite non-zero curated GMP with a fetched zero if source explicitly says same day
            if new_gmp != 0 or target.get("gmp") in (None, 0):
                target["gmp"] = new_gmp
                target["gmpUpdatedLabel"] = f"{today_label} ({rec['source']})"
                hist = target.setdefault("gmpHistory", [])
                short_day = datetime.now(IST).strftime("%-d %b")
                if not hist or hist[-1].get("gmp") != new_gmp:
                    if hist and hist[-1].get("dateLabel") == short_day:
                        hist[-1]["gmp"] = new_gmp
                    else:
                        hist.append({"dateLabel": short_day, "gmp": new_gmp})
                    if len(hist) > 14:
                        target["gmpHistory"] = hist[-14:]

        # Update subscription figures
        sub_changed = False
        for skey in ("subQib", "subNii", "subRetail", "subTotal"):
            if rec.get(skey) is not None:
                val = float(rec[skey])
                if target.get(skey) is None or val > float(target[skey]):
                    target[skey] = val
                    sub_changed = True
        if sub_changed and target.get("subTotal") is not None and target.get("listingPrice") is None:
            shist = target.setdefault("subscriptionHistory", [])
            short_day = datetime.now(IST).strftime("%-d %b")
            existing_day = next((d for d in shist if d.get("dateLabel") == short_day), None)
            if existing_day:
                existing_day["total"] = max(float(existing_day.get("total", 0)), float(target["subTotal"]))
                if target.get("subQib") is not None:
                    existing_day["qib"] = target["subQib"]
                if target.get("subNii") is not None:
                    existing_day["nii"] = target["subNii"]
                if target.get("subRetail") is not None:
                    existing_day["retail"] = target["subRetail"]
            elif len(shist) < 5:
                shist.append({
                    "dayLabel": f"Day {len(shist) + 1}",
                    "dateLabel": short_day,
                    "qib": target.get("subQib"),
                    "nii": target.get("subNii"),
                    "retail": target.get("subRetail"),
                    "total": target["subTotal"],
                })

    return items


def main() -> None:
    now_ist = datetime.now(IST)
    today_label = now_ist.strftime("%-d %b %Y, %I:%M %p IST")

    payload = load_existing()
    existing_items = payload.get("ipos", [])

    incoming: list[dict[str, Any]] = []
    sources_used: list[str] = []

    for label, url in [
        ("gmptoday.in", "https://gmptoday.in/api/gmp.json"),
        ("spectrumz00-open-gmp", "https://raw.githubusercontent.com/Spectrumz00/india-ipo-gmp-data/main/data/gmp-latest.json"),
    ]:
        rows = fetch_json_source(url, label)
        if rows:
            incoming.extend(rows)
            sources_used.append(label)

    for fn, label in [(fetch_ipo4u_gmp, "ipo4u.in"), (fetch_theipolist_gmp, "theipolist.in")]:
        rows = fn()
        if rows:
            incoming.extend(rows)
            sources_used.append(label)

    merged = merge_records(existing_items, incoming, now_ist.strftime("%-d %b, %I:%M %p IST"))

    out = {
        "schemaVersion": 1,
        "segmentFilter": "mainboard",
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updatedLabel": today_label,
        "sources": sources_used or payload.get("sources", ["curated-seed"]),
        "totalCount": len(merged),
        "ipos": merged,
    }

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[done] Wrote {len(merged)} Mainline IPOs to {DATA_FILE} (sources: {out['sources']})")


if __name__ == "__main__":
    main()
