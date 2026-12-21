"""
LoonPrice.com - Otomatik Sitemap Olusturucu (1000+ Urun Sayfalamali)
====================================================================
Supabase'deki v_product_comparison gorunumunden 1000'erli sayfalarla
tum canli urun slug'larini ceker ve sitemap.xml dosyasini gunceller.
"""

import os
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


def build_sitemap() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL ve SUPABASE_SERVICE_ROLE_KEY tanimli olmalidir.")

    seen = set()
    products = []
    page_size = 1000

    for offset in range(0, 50000, page_size):
        resp = requests.get(
            f"{SUPABASE_URL}/rest/v1/v_product_comparison?select=product_slug&order=product_slug.asc",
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
            if s and s not in seen:
                seen.add(s)
                products.append({"slug": s})
        if len(batch) < page_size:
            break

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = [
        f"""  <url>
    <loc>https://www.loonprice.com/</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>"""
    ]

    for p in products:
        slug = escape(p["slug"])
        urls.append(
            f"""  <url>
    <loc>https://www.loonprice.com/?product={slug}</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.8</priority>
  </url>"""
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )

    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"sitemap.xml guncellendi: toplam {len(urls)} URL.")


if __name__ == "__main__":
    build_sitemap()
