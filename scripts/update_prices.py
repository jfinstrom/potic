#!/usr/bin/env python3
"""
PTIC — Price of Tea in China Daily Updater (stdlib-only Python 3).

Fetches:
  1. Daily FX rates (USD -> CNY, EUR, GBP, JPY) from Frankfurter API
     with CDN JSON and cached-rate fallbacks.
  2. Direct-from-China tea catalog spot prices from Yunnan Sourcing's
     public Shopify JSON collections, parsing NET tea weights strictly
     from variant/product titles (never Shopify shipping `grams`).

Outputs:
  - data/history.json (rolling 365-day daily ledger)
  - data/latest.json  (snapshot with stats, FX, sparklines, provenance)
  - index.html        (updates meta description / og:description / twitter:description)
  - assets/og-card.svg (updates live composite price & date readout)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import math
import random
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LATEST_PATH = DATA_DIR / "latest.json"
HISTORY_PATH = DATA_DIR / "history.json"
INDEX_PATH = ROOT / "index.html"
OG_CARD_PATH = ROOT / "assets" / "og-card.svg"

MAX_HISTORY_DAYS = 365
SEED_DAYS = 90
TARGET_CURRENCIES = ("CNY", "EUR", "GBP", "JPY")
DEFAULT_FX = {"CNY": 6.70, "EUR": 0.94, "GBP": 0.78, "JPY": 162.0}

USER_AGENT = (
    "Mozilla/5.0 (compatible; PTIC-TeaPriceIndex/1.0; "
    "+https://github.com/price-of-tea-in-china)"
)

EXCLUDED_WORDS = (
    "sampler",
    "tasting",
    "assortment",
    "gift set",
    "tea set",
    "teaware",
    "gaiwan",
    "teapot",
    "tea pot",
    "tea cup",
    "teacup",
    "pitcher",
    "cha hai",
    "strainer",
    "infuser",
    "scoop",
    "knife",
    "pick",
    "tray",
    "caddy",
    "jar",
    "scale",
    "kettle",
    "coaster",
    "pet",
    "cloth",
    "towel",
    "book",
    "sticker",
    "bag",
    "wrapper",
    "gift box",
    "subscription",
)

VARIETIES: list[dict[str, Any]] = [
    {
        "ticker": "XHLJ",
        "name": "West Lake Longjing",
        "chinese": "西湖龙井",
        "category": "Green",
        "origin": "Hangzhou, Zhejiang",
        "region_desk": "HANGZHOU DESK",
        "handle": "green-tea",
        "keywords": ["long jing", "longjing", "dragon well"],
        "weight": 0.18,
        "fallback_usd_kg": 220.0,
        "volatility": 0.012,
        "description": "Pan-fired Chinese green tea benchmark. Classic springtime price anchor.",
    },
    {
        "ticker": "YNPS",
        "name": "Yunnan Raw Pu-erh",
        "chinese": "云南生普",
        "category": "Pu-erh",
        "origin": "Xishuangbanna, Yunnan",
        "region_desk": "KUNMING DESK",
        "handle": "raw-pu-erh-tea",
        "keywords": [],
        "weight": 0.16,
        "fallback_usd_kg": 185.0,
        "volatility": 0.015,
        "description": "Sun-dried Sheng Pu-erh cakes & mao cha; collector-grade aging exposure.",
    },
    {
        "ticker": "YNPR",
        "name": "Yunnan Ripe Pu-erh",
        "chinese": "云南熟普",
        "category": "Pu-erh",
        "origin": "Menghai, Yunnan",
        "region_desk": "MENGHAI DESK",
        "handle": "ripe-pu-erh-hei-cha",
        "keywords": ["ripe", "shu"],
        "weight": 0.13,
        "fallback_usd_kg": 125.0,
        "volatility": 0.009,
        "description": "Pile-fermented Shu Pu-erh; steady, earthy commodity baseline.",
    },
    {
        "ticker": "AXTG",
        "name": "Anxi Tieguanyin",
        "chinese": "安溪铁观音",
        "category": "Oolong",
        "origin": "Anxi, Fujian",
        "region_desk": "XIAMEN DESK",
        "handle": "anxi-oolong-tea-tie-guan-yin",
        "keywords": [],
        "weight": 0.13,
        "fallback_usd_kg": 165.0,
        "volatility": 0.011,
        "description": "Rolled Iron Goddess of Mercy oolong; floral aroma, firm spring/autumn trade.",
    },
    {
        "ticker": "WYDH",
        "name": "Wuyi Da Hong Pao",
        "chinese": "武夷大红袍",
        "category": "Oolong",
        "origin": "Wuyishan, Fujian",
        "region_desk": "WUYISHAN DESK",
        "handle": "wu-yi-rock-oolong-tea",
        "keywords": ["da hong pao", "big red robe", "rock"],
        "weight": 0.11,
        "fallback_usd_kg": 260.0,
        "volatility": 0.014,
        "description": "Charcoal-roasted Wuyi rock oolong (Yancha); mineral-heavy luxury tier.",
    },
    {
        "ticker": "FDBH",
        "name": "Fuding Silver Needle",
        "chinese": "福鼎白毫银针",
        "category": "White",
        "origin": "Fuding, Fujian",
        "region_desk": "FUDING DESK",
        "handle": "white-tea",
        "keywords": ["silver needle", "yin zhen", "bai hao"],
        "weight": 0.11,
        "fallback_usd_kg": 240.0,
        "volatility": 0.013,
        "description": "Hand-plucked downy white tea buds; high labor intensity per kilogram.",
    },
    {
        "ticker": "DNHG",
        "name": "Yunnan Dian Hong",
        "chinese": "云南滇红",
        "category": "Black",
        "origin": "Fengqing, Yunnan",
        "region_desk": "FENGQING DESK",
        "handle": "black-tea",
        "keywords": ["dian hong", "golden", "black"],
        "weight": 0.10,
        "fallback_usd_kg": 135.0,
        "volatility": 0.010,
        "description": "Malted golden-bud Yunnan black tea; benchmark domestic export leaf.",
    },
    {
        "ticker": "MLHC",
        "name": "Fuzhou Jasmine Pearls",
        "chinese": "福州茉莉花茶",
        "category": "Scented",
        "origin": "Fuzhou, Fujian",
        "region_desk": "FUZHOU DESK",
        "handle": "jasmine-green-tea",
        "keywords": [],
        "weight": 0.08,
        "fallback_usd_kg": 145.0,
        "volatility": 0.008,
        "description": "Blossom-scented green tea; seasonal summer jasmine harvest pricing.",
    },
]

COMPOSITE_META = {
    "ticker": "PTIC",
    "name": "Price of Tea in China Composite",
    "chinese": "中国茶叶综合指数",
    "category": "Index",
    "origin": "National Benchmark (8 Varieties)",
    "region_desk": "SHANGHAI COMPOSITE DESK",
    "description": (
        "Weighted composite benchmark across 8 Chinese tea varieties "
        "(Green, Raw & Ripe Pu-erh, Oolong, White, Black, and Scented)."
    ),
}


def http_get_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read().decode(charset, errors="replace")
        return json.loads(raw)


def load_json_if_exists(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def fetch_fx_rates(previous_latest: dict[str, Any] | None) -> tuple[dict[str, float], str, str]:
    today_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    # Primary: Frankfurter v1
    try:
        url = "https://api.frankfurter.dev/v1/latest?base=USD&symbols=CNY,EUR,GBP,JPY"
        data = http_get_json(url, timeout=12)
        rates_raw = data.get("rates", {})
        rates = {code: round(float(rates_raw[code]), 6) for code in TARGET_CURRENCIES}
        if all(v > 0 for v in rates.values()):
            fx_date = str(data.get("date") or today_iso)
            return rates, "Frankfurter API (central bank reference)", fx_date
    except Exception as exc:
        print(f"[FX] Frankfurter primary failed: {exc}", file=sys.stderr)

    # Fallback 1: jsDelivr currency-api
    try:
        url = "https://cdn.jsdelivr.net/gh/irfanokr/currency-api@main/v1/currencies/usd.json"
        data = http_get_json(url, timeout=12)
        usd_map = data.get("usd", {})
        rates = {code: round(float(usd_map[code.lower()]), 6) for code in TARGET_CURRENCIES}
        if all(v > 0 for v in rates.values()):
            fx_date = str(data.get("date") or today_iso)
            return rates, "currency-api CDN fallback", fx_date
    except Exception as exc:
        print(f"[FX] CDN fallback failed: {exc}", file=sys.stderr)

    # Fallback 2: previous cached latest.json
    if previous_latest and isinstance(previous_latest.get("fx"), dict):
        prev_rates = previous_latest["fx"].get("rates", {})
        if all(isinstance(prev_rates.get(c), (int, float)) and prev_rates[c] > 0 for c in TARGET_CURRENCIES):
            rates = {c: round(float(prev_rates[c]), 6) for c in TARGET_CURRENCIES}
            fx_date = str(previous_latest["fx"].get("date") or today_iso)
            return rates, "cached_fx_rate", fx_date

    # Fallback 3: hardcoded defaults
    return dict(DEFAULT_FX), "default_fx_fallback", today_iso


# Regexes for NET weight parsing strictly from variant/product title.
RE_MULTIPACK_G = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(?:grams?|g)\b",
    re.IGNORECASE,
)
RE_KG = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:kg|kilos?|kilograms?)\b", re.IGNORECASE)
RE_G = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:grams?|gram\s+cake|g)\b", re.IGNORECASE)


def parse_net_weight_grams(text: str) -> float | None:
    """Extract net tea weight in grams strictly from human-readable title text."""
    if not text:
        return None

    m = RE_MULTIPACK_G.search(text)
    if m:
        try:
            count = float(m.group(1))
            per_unit = float(m.group(2))
            total = count * per_unit
            if 5.0 <= total <= 25000.0:
                return total
        except ValueError:
            pass

    m = RE_KG.search(text)
    if m:
        try:
            val = float(m.group(1)) * 1000.0
            if 100.0 <= val <= 25000.0:
                return val
        except ValueError:
            pass

    # Find all gram mentions; pick the first sensible tea weight (>= 5g)
    matches = RE_G.findall(text)
    for raw in matches:
        try:
            val = float(raw)
            if 5.0 <= val <= 25000.0:
                return val
        except ValueError:
            continue

    return None


def is_excluded_product(product: dict[str, Any]) -> bool:
    title = str(product.get("title") or "").lower()
    ptype = str(product.get("product_type") or "").lower()
    combined = f"{title} {ptype}"
    return any(word in combined for word in EXCLUDED_WORDS)


def extract_usd_per_kg_samples(
    products: list[dict[str, Any]],
    keywords: list[str],
    min_grams: float,
) -> list[float]:
    filtered = [p for p in products if not is_excluded_product(p)]
    if keywords:
        kw_matches = [
            p
            for p in filtered
            if any(kw in str(p.get("title") or "").lower() for kw in keywords)
        ]
        if len(kw_matches) >= 3:
            target_products = kw_matches
        else:
            target_products = filtered
    else:
        target_products = filtered

    # Deduplicate per product+weight so one SKU with 10 harvest years doesn't dominate excessively
    samples: list[float] = []
    for prod in target_products:
        prod_title = str(prod.get("title") or "")
        variants = prod.get("variants") or []
        prod_samples: list[float] = []
        for var in variants:
            if not var.get("available", False):
                continue
            try:
                price_usd = float(var.get("price") or 0)
            except (TypeError, ValueError):
                continue
            if price_usd <= 0:
                continue

            var_title = str(var.get("title") or "")
            if var_title.strip().lower() == "default title":
                grams = parse_net_weight_grams(prod_title)
            else:
                grams = parse_net_weight_grams(var_title)
                if grams is None:
                    grams = parse_net_weight_grams(prod_title)

            if grams is None or grams < min_grams:
                continue

            usd_per_kg = price_usd * (1000.0 / grams)
            if 15.0 <= usd_per_kg <= 3000.0:
                prod_samples.append(usd_per_kg)

        if prod_samples:
            # One representative median per product keeps the basket balanced
            samples.append(statistics.median(prod_samples))

    return samples


def trimmed_mean_or_median(values: list[float]) -> float:
    if not values:
        raise ValueError("Cannot aggregate empty list")
    s = sorted(values)
    n = len(s)
    if n < 5:
        return float(statistics.median(s))
    lo = int(math.floor(n * 0.20))
    hi = int(math.ceil(n * 0.80))
    trimmed = s[lo:hi]
    if not trimmed:
        return float(statistics.median(s))
    return float(statistics.mean(trimmed))


def fetch_variety_price(
    variety: dict[str, Any],
    fx_cny: float,
    prev_varieties: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    ticker = variety["ticker"]
    handle = variety["handle"]
    url = f"https://yunnansourcing.com/collections/{handle}/products.json?limit=250"

    try:
        payload = http_get_json(url, timeout=12)
        products = payload.get("products") or []
        samples = extract_usd_per_kg_samples(products, variety["keywords"], min_grams=50.0)
        if len(samples) < 5:
            samples = extract_usd_per_kg_samples(products, variety["keywords"], min_grams=25.0)
        if not samples:
            raise ValueError(f"No valid net-weight samples parsed from {handle}")

        price_usd_kg = round(trimmed_mean_or_median(samples), 2)
        return {
            "price_usd_kg": price_usd_kg,
            "price_cny_kg": round(price_usd_kg * fx_cny, 2),
            "sample_count": len(samples),
            "source_status": "live_basket",
            "source_detail": f"yunnansourcing.com ({handle})",
            "collection_url": f"https://yunnansourcing.com/collections/{handle}",
            "sample_range_usd_kg": [round(min(samples), 2), round(max(samples), 2)],
        }
    except Exception as exc:
        print(f"[{ticker}] Live fetch failed ({handle}): {exc}", file=sys.stderr)
        prev = prev_varieties.get(ticker)
        if prev and isinstance(prev.get("price_cny_kg"), (int, float)) and prev["price_cny_kg"] > 0:
            cny_kg = float(prev["price_cny_kg"])
            usd_kg = round(cny_kg / fx_cny, 2)
            return {
                "price_usd_kg": usd_kg,
                "price_cny_kg": round(cny_kg, 2),
                "sample_count": int(prev.get("sample_count") or 0),
                "source_status": "fx_adjusted_cache",
                "source_detail": f"Cached CNY spot adjusted to live FX ({handle})",
                "collection_url": f"https://yunnansourcing.com/collections/{handle}",
                "sample_range_usd_kg": prev.get("sample_range_usd_kg") or [usd_kg, usd_kg],
            }

        usd_kg = round(float(variety["fallback_usd_kg"]), 2)
        return {
            "price_usd_kg": usd_kg,
            "price_cny_kg": round(usd_kg * fx_cny, 2),
            "sample_count": 0,
            "source_status": "reference_benchmark",
            "source_detail": f"Reference benchmark fallback ({handle})",
            "collection_url": f"https://yunnansourcing.com/collections/{handle}",
            "sample_range_usd_kg": [usd_kg, usd_kg],
        }


def compute_composite(prices_usd_kg: dict[str, float]) -> float:
    total_w = sum(v["weight"] for v in VARIETIES)
    weighted = sum(prices_usd_kg[v["ticker"]] * v["weight"] for v in VARIETIES)
    return round(weighted / total_w, 2)


def generate_seeded_history(
    today_date: dt.date,
    today_prices: dict[str, float],
    today_fx_cny: float,
    total_days: int = SEED_DAYS,
) -> list[dict[str, Any]]:
    """
    Build deterministic historical series ending yesterday that converges
    smoothly onto today's real live spot prices (marked seeded=True).
    """
    past_days = total_days - 1
    seed_int = int(hashlib.sha256(f"PTIC-SEED-{today_date.isoformat()}".encode()).hexdigest()[:12], 16)
    rng = random.Random(seed_int)

    # Generate Brownian-bridge-like mean-reverting offsets so endpoint hits 0.0 cleanly
    series_by_ticker: dict[str, list[float]] = {}
    for v in VARIETIES:
        t = v["ticker"]
        spot = today_prices[t]
        vol = v["volatility"]
        raw_walk = [0.0]
        for _ in range(past_days - 1):
            step = rng.gauss(0.0, vol)
            # Gentle mean reversion
            nxt = raw_walk[-1] * 0.94 + step
            raw_walk.append(nxt)
        # Bridge adjustment: converge toward today's spot (index past_days),
        # so yesterday still retains a realistic single-day delta vs. today.
        raw_walk.append(raw_walk[-1] * 0.94 + rng.gauss(0.0, vol))
        end_val = raw_walk[-1]
        prices = []
        for idx, val in enumerate(raw_walk[:-1]):
            frac = idx / past_days
            adj = val - end_val * frac
            adj = max(-0.14, min(0.14, adj))
            prices.append(round(spot * (1.0 + adj), 2))
        series_by_ticker[t] = prices

    # Smooth FX bridge
    fx_walk = [0.0]
    for _ in range(past_days - 1):
        fx_walk.append(fx_walk[-1] * 0.93 + rng.gauss(0.0, 0.0025))
    fx_end = fx_walk[-1]

    entries: list[dict[str, Any]] = []
    for idx in range(past_days):
        d = today_date - dt.timedelta(days=(past_days - idx))
        day_prices = {v["ticker"]: series_by_ticker[v["ticker"]][idx] for v in VARIETIES}
        day_prices["PTIC"] = compute_composite(day_prices)
        frac = (idx + 1) / past_days
        fx_adj = max(-0.04, min(0.04, fx_walk[idx] - fx_end * frac))
        entries.append(
            {
                "date": d.isoformat(),
                "fx_cny": round(today_fx_cny * (1.0 + fx_adj), 4),
                "prices_usd_kg": day_prices,
                "seeded": True,
            }
        )
    return entries


def pct_change(current: float, previous: float | None) -> float:
    if previous is None or previous <= 0:
        return 0.0
    return round(((current - previous) / previous) * 100.0, 2)


def compute_ticker_stats(
    ticker: str,
    current_usd_kg: float,
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    series = [
        float(row["prices_usd_kg"][ticker])
        for row in history
        if isinstance(row.get("prices_usd_kg"), dict) and ticker in row["prices_usd_kg"]
    ]
    if not series:
        series = [current_usd_kg]

    prev_1d = series[-2] if len(series) >= 2 else series[0]
    prev_7d = series[-8] if len(series) >= 8 else series[0]
    prev_30d = series[-31] if len(series) >= 31 else series[0]

    spark = [round(x, 2) for x in series[-30:]]
    return {
        "change_1d_pct": pct_change(current_usd_kg, prev_1d),
        "change_7d_pct": pct_change(current_usd_kg, prev_7d),
        "change_30d_pct": pct_change(current_usd_kg, prev_30d),
        "high_52w_usd_kg": round(max(series), 2),
        "low_52w_usd_kg": round(min(series), 2),
        "sparkline_usd_kg": spark,
    }


def update_index_html_meta(
    usd_kg: float,
    cny_kg: float,
    change_1d_pct: float,
    date_str: str,
) -> None:
    if not INDEX_PATH.exists():
        print("[META] index.html not found, skipping meta update.", file=sys.stderr)
        return

    sign = "+" if change_1d_pct >= 0 else ""
    desc = (
        f"Today's Price of Tea in China (PTIC): ${usd_kg:,.2f}/kg "
        f"(¥{cny_kg:,.2f}/kg, {sign}{change_1d_pct:.2f}% 24h) as of {date_str}. "
        f"Live daily Chinese tea varieties by weight — drop this link whenever someone posts off-topic nonsense."
    )
    escaped = html.escape(desc, quote=True)
    text = INDEX_PATH.read_text(encoding="utf-8")

    patterns = [
        (r'(<meta\s+name="description"\s+content=")[^"]*(")', rf"\g<1>{escaped}\g<2>"),
        (r'(<meta\s+property="og:description"\s+content=")[^"]*(")', rf"\g<1>{escaped}\g<2>"),
        (r'(<meta\s+name="twitter:description"\s+content=")[^"]*(")', rf"\g<1>{escaped}\g<2>"),
    ]
    updated = text
    for pat, repl in patterns:
        updated, count = re.subn(pat, repl, updated, count=1, flags=re.IGNORECASE)
        if count == 0:
            print(f"[META] Pattern not matched in index.html: {pat}", file=sys.stderr)

    if updated != text:
        INDEX_PATH.write_text(updated, encoding="utf-8")


def update_og_card_svg(
    usd_kg: float,
    cny_kg: float,
    change_1d_pct: float,
    date_str: str,
) -> None:
    if not OG_CARD_PATH.exists():
        return

    sign = "▲ +" if change_1d_pct >= 0 else "▼ "
    delta_color = "#10b981" if change_1d_pct >= 0 else "#ef4444"
    text = OG_CARD_PATH.read_text(encoding="utf-8")

    replacements = [
        (r'(<text[^>]*id="og-price-usd"[^>]*>)[^<]*(</text>)', rf"\g<1>${usd_kg:,.2f} / kg\g<2>"),
        (r'(<text[^>]*id="og-price-cny"[^>]*>)[^<]*(</text>)', rf"\g<1>¥{cny_kg:,.2f} / kg CNY\g<2>"),
        (
            r'(<text[^>]*id="og-delta"[^>]*fill=")[^"]+("[^>]*>)[^<]*(</text>)',
            rf"\g<1>{delta_color}\g<2>{sign}{change_1d_pct:.2f}% (24H)\g<3>",
        ),
        (r'(<text[^>]*id="og-date"[^>]*>)[^<]*(</text>)', rf"\g<1>UPDATED {date_str} UTC\g<2>"),
    ]
    updated = text
    for pat, repl in replacements:
        updated = re.sub(pat, repl, updated, count=1)

    if updated != text:
        OG_CARD_PATH.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Update PTIC tea prices and daily history.")
    parser.add_argument(
        "--seed-history",
        action="store_true",
        help="Backfill 89 prior days ending yesterday if history has fewer than 90 entries.",
    )
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now_utc = dt.datetime.now(dt.timezone.utc)
    today_date = now_utc.date()
    today_iso = today_date.isoformat()

    previous_latest = load_json_if_exists(LATEST_PATH)
    prev_varieties: dict[str, dict[str, Any]] = {}
    if isinstance(previous_latest, dict):
        for item in previous_latest.get("varieties") or []:
            if isinstance(item, dict) and "ticker" in item:
                prev_varieties[item["ticker"]] = item

    # 1. FX rates
    fx_rates, fx_source, fx_date = fetch_fx_rates(previous_latest)
    fx_cny = fx_rates["CNY"]
    print(f"[FX] USD/CNY={fx_cny} EUR={fx_rates['EUR']} GBP={fx_rates['GBP']} JPY={fx_rates['JPY']} ({fx_source})")

    # 2. Tea varieties
    fetched_map: dict[str, dict[str, Any]] = {}
    live_count = 0
    for idx, v in enumerate(VARIETIES):
        if idx > 0:
            time.sleep(0.4)
        res = fetch_variety_price(v, fx_cny, prev_varieties)
        fetched_map[v["ticker"]] = res
        if res["source_status"] == "live_basket":
            live_count += 1
        print(
            f"[{v['ticker']}] ${res['price_usd_kg']:,.2f}/kg | "
            f"¥{res['price_cny_kg']:,.2f}/kg | "
            f"n={res['sample_count']} | {res['source_status']}"
        )

    today_prices_usd_kg = {v["ticker"]: fetched_map[v["ticker"]]["price_usd_kg"] for v in VARIETIES}
    composite_usd_kg = compute_composite(today_prices_usd_kg)
    composite_cny_kg = round(composite_usd_kg * fx_cny, 2)
    today_prices_usd_kg["PTIC"] = composite_usd_kg
    print(f"[PTIC] Composite: ${composite_usd_kg:,.2f}/kg | ¥{composite_cny_kg:,.2f}/kg ({live_count}/{len(VARIETIES)} live)")

    # 3. History ledger
    history: list[dict[str, Any]] = load_json_if_exists(HISTORY_PATH) or []
    if not isinstance(history, list):
        history = []

    if args.seed_history and len(history) < SEED_DAYS:
        print(f"[HIST] Seeding {SEED_DAYS - 1} prior days converging to today's spot prices...")
        history = generate_seeded_history(today_date, today_prices_usd_kg, fx_cny, total_days=SEED_DAYS)

    today_entry = {
        "date": today_iso,
        "fx_cny": round(fx_cny, 4),
        "prices_usd_kg": {k: round(val, 2) for k, val in today_prices_usd_kg.items()},
        "seeded": False,
    }

    # Replace existing entry for today (idempotent), otherwise append
    replaced = False
    for i, row in enumerate(history):
        if row.get("date") == today_iso:
            history[i] = today_entry
            replaced = True
            break
    if not replaced:
        history.append(today_entry)

    history.sort(key=lambda r: str(r.get("date") or ""))
    if len(history) > MAX_HISTORY_DAYS:
        history = history[-MAX_HISTORY_DAYS:]

    HISTORY_PATH.write_text(json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 4. Assemble latest.json
    composite_stats = compute_ticker_stats("PTIC", composite_usd_kg, history)
    composite_obj = {
        **COMPOSITE_META,
        "price_usd_kg": composite_usd_kg,
        "price_cny_kg": composite_cny_kg,
        "sample_count": sum(fetched_map[v["ticker"]]["sample_count"] for v in VARIETIES),
        "live_components": live_count,
        "total_components": len(VARIETIES),
        "source_status": "live_basket" if live_count >= 5 else "mixed_cache",
        "source_detail": f"Weighted composite of {live_count}/{len(VARIETIES)} live export baskets",
        **composite_stats,
    }

    varieties_out: list[dict[str, Any]] = []
    for v in VARIETIES:
        t = v["ticker"]
        info = fetched_map[t]
        stats = compute_ticker_stats(t, info["price_usd_kg"], history)
        varieties_out.append(
            {
                "ticker": t,
                "name": v["name"],
                "chinese": v["chinese"],
                "category": v["category"],
                "origin": v["origin"],
                "region_desk": v["region_desk"],
                "weight": v["weight"],
                "description": v["description"],
                **info,
                **stats,
            }
        )

    seeded_days_count = sum(1 for row in history if row.get("seeded"))
    latest_payload = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": today_iso,
        "fx": {
            "base": "USD",
            "date": fx_date,
            "source": fx_source,
            "rates": fx_rates,
        },
        "meta": {
            "live_varieties": live_count,
            "total_varieties": len(VARIETIES),
            "total_samples": composite_obj["sample_count"],
            "history_days": len(history),
            "seeded_history_days": seeded_days_count,
            "unit_basis": "USD/kg (net leaf weight parsed from product titles)",
        },
        "composite": composite_obj,
        "varieties": varieties_out,
    }

    LATEST_PATH.write_text(
        json.dumps(latest_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 5. Update Open Graph tags in index.html & SVG card
    update_index_html_meta(
        usd_kg=composite_usd_kg,
        cny_kg=composite_cny_kg,
        change_1d_pct=composite_stats["change_1d_pct"],
        date_str=today_iso,
    )
    update_og_card_svg(
        usd_kg=composite_usd_kg,
        cny_kg=composite_cny_kg,
        change_1d_pct=composite_stats["change_1d_pct"],
        date_str=today_iso,
    )

    print(f"[DONE] Wrote {LATEST_PATH.name} and {HISTORY_PATH.name} ({len(history)} days).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
