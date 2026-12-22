"""
LoonPrice.com - Otomatik Sitemap Olusturucu (Anasayfa + Kategori + Marka + Urun + Yasal)
========================================================================================
Supabase'deki v_product_comparison gorunumunden 1000'erli sayfalarla
tum canli urun, kategori ve marka sayfalarini ceker ve sitemap.xml dosyasini gunceller.
"""

import os
import re
from collections import Counter
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import requests

raw_url = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
if raw_url.endswith("/rest/v1"):
    raw_url = raw_url[:-8]
if raw_url and not raw_url.startswith(("http://", "https://")):
    raw_url = f"https://{raw_url}"

SUPABASE_URL = raw_url.rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip().strip('"').strip("'")


def supabase_headers(range_from: int, range_to: int) -> dict[str, str]:
    headers = {
        "apikey": SUPABASE_KEY,
        "Range-Unit": "items",
        "Range": f"{range_from}-{range_to}",
    }
    if not SUPABASE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    return headers


def brand_to_slug(brand: str) -> str:
    clean = str(brand or "").strip().lower()
    clean = clean.replace("'", "").replace("\u2019", "").replace("&", "and")
    clean = re.sub(r"[^a-z0-9]+", "-", clean).strip("-")
    return clean


def url_entry(loc: str, lastmod: str, changefreq: str, priority: str) -> str:
    return (
        f"  <url>\n"
        f"    <loc>{escape(loc)}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        f"    <changefreq>{changefreq}</changefreq>\n"
        f"    <priority>{priority}</priority>\n"
        f"  </url>"
    )


def build_sitemap() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL ve SUPABASE_SERVICE_ROLE_KEY tanimli olmalidir.")

    seen_products = set()
    products = []
    categories = set()
    brand_product_counts: Counter[str] = Counter()
    page_size = 1000

    for offset in range(0, 50000, page_size):
        resp = requests.get(
            f"{SUPABASE_URL}/rest/v1/v_product_comparison?select=product_slug,category_slug,brand&order=product_slug.asc",
            headers=supabase_headers(offset, offset + page_size - 1),
            timeout=25,
        )
        if resp.status_code == 416:
            break
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        for row in batch:
            s = row.get("product_slug")
            cat = row.get("category_slug")
            br = row.get("brand")
            if cat:
                categories.add(cat)
            if s and s not in seen_products:
                seen_products.add(s)
                products.append({"slug": s})
                if br:
                    b_slug = brand_to_slug(br)
                    if b_slug:
                        brand_product_counts[b_slug] += 1
        if len(batch) < page_size:
            break

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = [
        url_entry("https://www.loonprice.com/", today, "daily", "1.0"),
        url_entry("https://www.loonprice.com/about", today, "monthly", "0.6"),
        url_entry("https://www.loonprice.com/privacy", today, "monthly", "0.5"),
        url_entry("https://www.loonprice.com/terms", today, "monthly", "0.5"),
    ]

    for cat_slug in sorted(categories):
        urls.append(
            url_entry(
                f"https://www.loonprice.com/category/{cat_slug}",
                today,
                "daily",
                "0.95",
            )
        )

    brand_slugs = sorted(b for b, cnt in brand_product_counts.items() if cnt >= 3)
    for b_slug in brand_slugs:
        urls.append(
            url_entry(
                f"https://www.loonprice.com/brand/{b_slug}",
                today,
                "daily",
                "0.9",
            )
        )

    for p in products:
        urls.append(
            url_entry(
                f"https://www.loonprice.com/?product={p['slug']}",
                today,
                "daily",
                "0.8",
            )
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )

    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write(xml)
    print(
        f"sitemap.xml guncellendi: toplam {len(urls)} URL "
        f"({len(categories)} kategori, {len(brand_slugs)} marka, {len(products)} urun)."
    )


if __name__ == "__main__":
    build_sitemap()
