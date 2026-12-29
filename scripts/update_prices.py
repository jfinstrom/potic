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
OG_PNG_PATH = ROOT / "assets" / "og-card.png"
SITE_URL = "https://tpotic.xyz"

MAX_HISTORY_DAYS = 365
SEED_DAYS = 90
TARGET_CURRENCIES = ("CNY", "EUR", "GBP", "JPY")
DEFAULT_FX = {"CNY": 6.70, "EUR": 0.94, "GBP": 0.78, "JPY": 162.0}

USER_AGENT = (
    "Mozilla/5.0 (compatible; PTIC-TeaPriceIndex/1.0; "
    "+https://tpotic.xyz)"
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


def _escape_attr(text: str) -> str:
    """Escape HTML attribute value delimited by double quotes without turning apostrophes into &#x27;."""
    return (
        text.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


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
    title_str = f"Price of Tea in China: ${usd_kg:,.2f}/kg — PTIC Terminal"
    desc = (
        f"Today's Price of Tea in China (PTIC): ${usd_kg:,.2f}/kg "
        f"(¥{cny_kg:,.2f}/kg, {sign}{change_1d_pct:.2f}% 24h) as of {date_str}. "
        f"Live daily Chinese tea varieties by weight — drop this link whenever someone posts off-topic nonsense."
    )
    img_url = f"{SITE_URL}/assets/og-card.png?v={date_str}"
    img_alt = (
        f"PTIC Terminal live chart showing today's Price of Tea in China "
        f"(${usd_kg:,.2f}/kg, {sign}{change_1d_pct:.2f}% 24h as of {date_str})."
    )

    esc_title = _escape_attr(title_str)
    esc_desc = _escape_attr(desc)
    esc_img = _escape_attr(img_url)
    esc_alt = _escape_attr(img_alt)

    text = INDEX_PATH.read_text(encoding="utf-8")

    patterns = [
        (r'(<meta\s+name="description"\s+content=")[^"]*(")', rf"\g<1>{esc_desc}\g<2>"),
        (r'(<meta\s+property="og:title"\s+content=")[^"]*(")', rf"\g<1>{esc_title}\g<2>"),
        (r'(<meta\s+property="og:description"\s+content=")[^"]*(")', rf"\g<1>{esc_desc}\g<2>"),
        (r'(<meta\s+property="og:image"\s+content=")[^"]*(")', rf"\g<1>{esc_img}\g<2>"),
        (r'(<meta\s+property="og:image:secure_url"\s+content=")[^"]*(")', rf"\g<1>{esc_img}\g<2>"),
        (r'(<meta\s+property="og:image:alt"\s+content=")[^"]*(")', rf"\g<1>{esc_alt}\g<2>"),
        (r'(<meta\s+name="twitter:title"\s+content=")[^"]*(")', rf"\g<1>{esc_title}\g<2>"),
        (r'(<meta\s+name="twitter:description"\s+content=")[^"]*(")', rf"\g<1>{esc_desc}\g<2>"),
        (r'(<meta\s+name="twitter:image"\s+content=")[^"]*(")', rf"\g<1>{esc_img}\g<2>"),
        (r'(<meta\s+name="twitter:image:alt"\s+content=")[^"]*(")', rf"\g<1>{esc_alt}\g<2>"),
    ]
    updated = text
    for pat, repl in patterns:
        updated, count = re.subn(pat, repl, updated, count=1, flags=re.IGNORECASE)
        if count == 0:
            print(f"[META] Pattern not matched in index.html: {pat}", file=sys.stderr)

    if updated != text:
        INDEX_PATH.write_text(updated, encoding="utf-8")


def _load_font(candidates: list[str], size: int) -> Any:
    from PIL import ImageFont

    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_og_card_png(
    composite_obj: dict[str, Any],
    varieties_out: list[dict[str, Any]],
    fx_cny: float,
    date_str: str,
) -> None:
    """Render a crisp 2x supersampled 1200x630 PNG Open Graph preview card."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("[OG-PNG] Pillow not installed; skipping og-card.png generation.", file=sys.stderr)
        return

    S = 2  # 2x supersampling for crisp edges
    W, H = 1200 * S, 630 * S

    mono_bold_paths = [
        "C:/Windows/Fonts/consolab.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ]
    mono_reg_paths = [
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ]
    sans_bold_paths = [
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    sans_reg_paths = [
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]

    f_badge = _load_font(mono_bold_paths, 18 * S)
    f_hdr = _load_font(mono_bold_paths, 17 * S)
    f_hdr_dim = _load_font(mono_reg_paths, 15 * S)
    f_kicker = _load_font(mono_bold_paths, 15 * S)
    f_price = _load_font(mono_bold_paths, 76 * S)
    f_unit = _load_font(mono_reg_paths, 30 * S)
    f_cny = _load_font(mono_reg_paths, 22 * S)
    f_delta = _load_font(mono_bold_paths, 19 * S)
    f_tile_tk = _load_font(mono_bold_paths, 15 * S)
    f_tile_nm = _load_font(sans_reg_paths, 13 * S)
    f_tile_pr = _load_font(mono_bold_paths, 21 * S)
    f_tile_dl = _load_font(mono_bold_paths, 14 * S)
    f_chart_lbl = _load_font(mono_bold_paths, 13 * S)
    f_chart_ax = _load_font(mono_reg_paths, 13 * S)
    f_alert = _load_font(mono_bold_paths, 17 * S)
    f_alert_dim = _load_font(mono_reg_paths, 17 * S)
    f_brand_sm = _load_font(sans_bold_paths, 13 * S)
    _ = f_brand_sm

    # Palette (opaque colors for direct draw; alpha gradients use alpha_composite)
    bg = (9, 13, 18, 255)
    card_bg = (14, 20, 30, 255)
    hdr_bg = (11, 16, 24, 255)
    panel_bg = (10, 15, 23, 255)
    tile_bg = (18, 26, 39, 255)
    border = (43, 58, 80, 255)
    border_sub = (32, 45, 64, 255)
    grid_col = (24, 34, 49, 255)
    text = (248, 250, 252, 255)
    muted = (148, 163, 184, 255)
    dim = (100, 116, 139, 255)
    amber = (245, 158, 11, 255)
    amber_hi = (252, 211, 77, 255)
    amber_bg = (30, 20, 6, 255)
    green = (16, 185, 129, 255)
    red = (239, 68, 68, 255)

    img = Image.new("RGBA", (W, H), bg)
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle background grid
    step = 60 * S
    for gx in range(0, W, step):
        draw.line([(gx, 0), (gx, H)], fill=grid_col, width=1 * S)
    for gy in range(0, H, step):
        draw.line([(0, gy), (W, gy)], fill=grid_col, width=1 * S)

    # Outer terminal frame
    mx, my = 32 * S, 30 * S
    draw.rounded_rectangle(
        [mx, my, W - mx, H - my],
        radius=16 * S,
        fill=card_bg,
        outline=border,
        width=2 * S,
    )

    # Header bar
    hdr_h = 66 * S
    draw.rounded_rectangle(
        [mx, my, W - mx, my + hdr_h],
        radius=16 * S,
        fill=hdr_bg,
    )
    draw.rectangle([mx, my + hdr_h - 18 * S, W - mx, my + hdr_h], fill=hdr_bg)
    draw.line([(mx, my + hdr_h), (W - mx, my + hdr_h)], fill=border, width=2 * S)
    # Amber top-left accent strip
    draw.rounded_rectangle(
        [mx + 22 * S, my + 18 * S, mx + 92 * S, my + 48 * S],
        radius=6 * S,
        fill=amber,
    )
    draw.text((mx + 34 * S, my + 22 * S), "PTIC", font=f_badge, fill=(10, 12, 16, 255))
    draw.text(
        (mx + 108 * S, my + 23 * S),
        "TPOTIC.XYZ  //  PRICE OF TEA IN CHINA EXCHANGE",
        font=f_hdr,
        fill=text,
    )

    # Live status pill (top right)
    pill_text = f"LIVE  {date_str} UTC"
    pb = draw.textbbox((0, 0), pill_text, font=f_hdr_dim)
    pw = (pb[2] - pb[0]) + 44 * S
    px2 = W - mx - 22 * S
    px1 = px2 - pw
    py1 = my + 18 * S
    py2 = my + 48 * S
    draw.rounded_rectangle(
        [px1, py1, px2, py2],
        radius=15 * S,
        fill=(14, 34, 28, 255),
        outline=(16, 185, 129, 140),
        width=2 * S,
    )
    draw.ellipse([px1 + 13 * S, py1 + 10 * S, px1 + 23 * S, py1 + 20 * S], fill=green)
    draw.text((px1 + 31 * S, py1 + 7 * S), pill_text, font=f_hdr_dim, fill=(167, 243, 208, 255))

    # Extract composite data
    usd_kg = float(composite_obj["price_usd_kg"])
    cny_kg = float(composite_obj["price_cny_kg"])
    chg_1d = float(composite_obj["change_1d_pct"])
    is_up = chg_1d >= 0
    delta_col = green if is_up else red
    sign = "+" if is_up else ""

    # Left column layout
    lx = mx + 36 * S
    content_top = my + hdr_h + 36 * S

    draw.text(
        (lx, content_top),
        "CHINA TEA COMPOSITE INDEX (PTIC)",
        font=f_kicker,
        fill=amber,
    )

    price_str = f"${usd_kg:,.2f}"
    p_y = content_top + 32 * S
    draw.text((lx, p_y), price_str, font=f_price, fill=text)
    pbox = draw.textbbox((lx, p_y), price_str, font=f_price)
    draw.text((pbox[2] + 12 * S, p_y + 38 * S), "/ kg", font=f_unit, fill=muted)

    # Secondary row: CNY price + delta pill with vector triangle
    sub_y = p_y + 96 * S
    cny_str = f"¥{cny_kg:,.2f} / kg CNY"
    draw.text((lx, sub_y + 5 * S), cny_str, font=f_cny, fill=muted)
    cbox = draw.textbbox((lx, sub_y + 5 * S), cny_str, font=f_cny)

    d_text = f"{sign}{chg_1d:.2f}% 24H"
    dbox = draw.textbbox((0, 0), d_text, font=f_delta)
    dp_x1 = cbox[2] + 22 * S
    dp_w = (dbox[2] - dbox[0]) + 46 * S
    dp_x2 = dp_x1 + dp_w
    dp_y1 = sub_y
    dp_y2 = sub_y + 38 * S

    # Alpha-composite translucent delta pill properly
    dp_fill = (16, 42, 34, 255) if is_up else (44, 18, 22, 255)
    dp_outline = (16, 185, 129, 255) if is_up else (239, 68, 68, 255)
    dp_text_col = (110, 231, 183, 255) if is_up else (252, 165, 165, 255)
    draw.rounded_rectangle(
        [dp_x1, dp_y1, dp_x2, dp_y2],
        radius=8 * S,
        fill=dp_fill,
        outline=dp_outline,
        width=2 * S,
    )
    # Vector triangle arrow
    ax = dp_x1 + 17 * S
    ay_mid = (dp_y1 + dp_y2) // 2
    if is_up:
        tri = [(ax, ay_mid - 6 * S), (ax - 6 * S, ay_mid + 5 * S), (ax + 6 * S, ay_mid + 5 * S)]
    else:
        tri = [(ax, ay_mid + 6 * S), (ax - 6 * S, ay_mid - 5 * S), (ax + 6 * S, ay_mid - 5 * S)]
    draw.polygon(tri, fill=delta_col)
    draw.text((dp_x1 + 31 * S, dp_y1 + 8 * S), d_text, font=f_delta, fill=dp_text_col)

    # FX note line
    draw.text(
        (lx, sub_y + 52 * S),
        f"SPOT FX: 1 USD = {fx_cny:.4f} CNY  |  8 VARIETIES  |  UPDATED DAILY",
        font=f_chart_ax,
        fill=dim,
    )

    # 3 Mini Ticker Tiles on Left Bottom
    featured_tickers = [
        ("XHLJ", "Longjing Green"),
        ("YNPS", "Raw Pu-erh"),
        ("WYDH", "Da Hong Pao"),
    ]
    vmap = {v["ticker"]: v for v in varieties_out}
    tile_y1 = content_top + 228 * S
    tile_y2 = tile_y1 + 114 * S
    tile_gap = 14 * S
    left_col_w = 626 * S
    tile_w = (left_col_w - tile_gap * 2) // 3

    for idx, (tk, short_name) in enumerate(featured_tickers):
        v = vmap.get(tk)
        if not v:
            continue
        tx1 = lx + idx * (tile_w + tile_gap)
        tx2 = tx1 + tile_w
        draw.rounded_rectangle(
            [tx1, tile_y1, tx2, tile_y2],
            radius=10 * S,
            fill=tile_bg,
            outline=border_sub,
            width=2 * S,
        )
        draw.text((tx1 + 14 * S, tile_y1 + 12 * S), tk, font=f_tile_tk, fill=amber_hi)
        draw.text((tx1 + 14 * S, tile_y1 + 32 * S), short_name, font=f_tile_nm, fill=muted)
        draw.text(
            (tx1 + 14 * S, tile_y1 + 56 * S),
            f"${float(v['price_usd_kg']):,.2f}",
            font=f_tile_pr,
            fill=text,
        )
        vd = float(v["change_1d_pct"])
        vcol = green if vd >= 0 else red
        vs = "+" if vd >= 0 else ""
        # Small inline triangle
        tax = tx1 + 19 * S
        tay = tile_y1 + 92 * S
        if vd >= 0:
            vtri = [(tax, tay - 5 * S), (tax - 5 * S, tay + 4 * S), (tax + 5 * S, tay + 4 * S)]
        else:
            vtri = [(tax, tay + 5 * S), (tax - 5 * S, tay - 4 * S), (tax + 5 * S, tay - 4 * S)]
        draw.polygon(vtri, fill=vcol)
        draw.text(
            (tx1 + 30 * S, tile_y1 + 83 * S),
            f"{vs}{vd:.2f}%",
            font=f_tile_dl,
            fill=vcol,
        )

    # Right column: Framed 30D Spot Chart Panel
    rx1 = lx + left_col_w + 30 * S
    rx2 = W - mx - 32 * S
    ry1 = content_top - 4 * S
    ry2 = tile_y2

    draw.rounded_rectangle(
        [rx1, ry1, rx2, ry2],
        radius=12 * S,
        fill=panel_bg,
        outline=border_sub,
        width=2 * S,
    )
    draw.text(
        (rx1 + 18 * S, ry1 + 16 * S),
        "30D SPOT TREND (USD/KG)",
        font=f_chart_lbl,
        fill=muted,
    )

    spark = [float(x) for x in (composite_obj.get("sparkline_usd_kg") or [])]
    if len(spark) < 2:
        spark = [usd_kg, usd_kg]

    s_min = min(spark)
    s_max = max(spark)
    s_pad = (s_max - s_min) * 0.16 or max(1.0, usd_kg * 0.02)
    y_lo = s_min - s_pad
    y_hi = s_max + s_pad
    trend_up = spark[-1] >= spark[0]
    line_col = green if trend_up else red
    area_col = (16, 185, 129, 55) if trend_up else (239, 68, 68, 55)

    # High/Low readout top right of chart panel
    hl_text = f"H ${s_max:,.2f}  L ${s_min:,.2f}"
    hlb = draw.textbbox((0, 0), hl_text, font=f_chart_ax)
    draw.text((rx2 - 18 * S - (hlb[2] - hlb[0]), ry1 + 16 * S), hl_text, font=f_chart_ax, fill=dim)

    cp_x1 = rx1 + 20 * S
    cp_x2 = rx2 - 22 * S
    cp_y1 = ry1 + 52 * S
    cp_y2 = ry2 - 28 * S
    cp_w = cp_x2 - cp_x1
    cp_h = cp_y2 - cp_y1

    # Horizontal grid lines inside chart
    for i in range(4):
        gy = cp_y1 + int((i / 3) * cp_h)
        draw.line([(cp_x1, gy), (cp_x2, gy)], fill=grid_col, width=1 * S)

    pts = []
    n = len(spark)
    for i, val in enumerate(spark):
        px = cp_x1 + (i / (n - 1)) * cp_w
        py = cp_y2 - ((val - y_lo) / (y_hi - y_lo)) * cp_h
        pts.append((px, py))

    # Translucent vertical-gradient area fill via separate RGBA layer
    area_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    area_mask = Image.new("L", (W, H), 0)
    mask_draw = ImageDraw.Draw(area_mask)
    poly = [(pts[0][0], cp_y2)] + pts + [(pts[-1][0], cp_y2)]
    mask_draw.polygon(poly, fill=255)

    grad_strip = Image.new("RGBA", (1, max(1, cp_h)), (0, 0, 0, 0))
    base_rgb = (16, 185, 129) if trend_up else (239, 68, 68)
    for gy_off in range(max(1, cp_h)):
        frac = 1.0 - (gy_off / max(1, cp_h - 1))
        alpha = int(85 * (frac ** 1.35))
        grad_strip.putpixel((0, gy_off), (base_rgb[0], base_rgb[1], base_rgb[2], alpha))
    grad_full = grad_strip.resize((max(1, cp_w + 1), max(1, cp_h)), Image.Resampling.NEAREST)
    area_layer.paste(grad_full, (cp_x1, cp_y1))
    masked_area = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    masked_area.paste(area_layer, (0, 0), area_mask)
    img = Image.alpha_composite(img, masked_area)

    # Re-create draw after alpha_composite
    draw = ImageDraw.Draw(img, "RGBA")

    # Line stroke
    draw.line(pts, fill=line_col, width=4 * S, joint="curve")

    # Glowing endpoint dot (properly alpha-composited)
    ex, ey = pts[-1]
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse([ex - 13 * S, ey - 13 * S, ex + 13 * S, ey + 13 * S], fill=(base_rgb[0], base_rgb[1], base_rgb[2], 95))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.ellipse([ex - 5 * S, ey - 5 * S, ex + 5 * S, ey + 5 * S], fill=line_col, outline=text, width=2 * S)

    # Subtle bottom axis labels inside chart
    draw.text((cp_x1, cp_y2 + 6 * S), "-30D", font=f_chart_ax, fill=dim)
    tb = draw.textbbox((0, 0), "TODAY", font=f_chart_ax)
    draw.text((cp_x2 - (tb[2] - tb[0]), cp_y2 + 6 * S), "TODAY", font=f_chart_ax, fill=muted)

    # Bottom Compliance Alert Bar
    ay1 = tile_y2 + 30 * S
    ay2 = H - my - 26 * S
    ax1 = lx
    ax2 = rx2
    draw.rounded_rectangle(
        [ax1, ay1, ax2, ay2],
        radius=10 * S,
        fill=amber_bg,
        outline=amber,
        width=2 * S,
    )
    draw.rounded_rectangle(
        [ax1, ay1, ax1 + 10 * S, ay2],
        radius=4 * S,
        fill=amber,
    )
    mid_y = (ay1 + ay2) // 2 - 11 * S
    part1 = "RELEVANCE AUDIT"
    part2 = "  |  CORRELATION WITH THEIR POINT: "
    part3 = "r = 0.0000"
    part4 = "  |  VERDICT: "
    part5 = "UNRELATED"

    cx = ax1 + 28 * S
    for txt, fnt, col in [
        (part1, f_alert, amber),
        (part2, f_alert_dim, amber_hi),
        (part3, f_alert, text),
        (part4, f_alert_dim, amber_hi),
        (part5, f_alert, red),
    ]:
        draw.text((cx, mid_y), txt, font=fnt, fill=col)
        bb = draw.textbbox((cx, mid_y), txt, font=fnt)
        cx = bb[2]

    # Downsample to crisp 1200x630 RGB PNG
    final = img.convert("RGB").resize((1200, 630), Image.Resampling.LANCZOS)
    final.save(OG_PNG_PATH, format="PNG", optimize=True)
    print(f"[OG-PNG] Generated {OG_PNG_PATH.name} (1200x630).")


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

    # 5. Update Open Graph tags in index.html, SVG card, and raster PNG card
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
    render_og_card_png(
        composite_obj=composite_obj,
        varieties_out=varieties_out,
        fx_cny=fx_cny,
        date_str=today_iso,
    )

    print(f"[DONE] Wrote {LATEST_PATH.name} and {HISTORY_PATH.name} ({len(history)} days).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
