"""
LoonPrice.com - Evrensel Kanada Fiyat ve Stok Senkronizasyon Motoru (v4)
================================================================================
- Best Buy Canada: Resmi JSON API üzerinden canlı CAD fiyat + stok ($0).
- Well.ca & Tüm Yeni Kanada Mağazaları: Önce hızlı requests + JSON-LD/Meta dener,
  gerekirse Playwright Chromium ile sayfayı açıp canlı CAD fiyat + stok doğrular ($0).
- Sonda mağaza bazlı başarı raporu üretir (hangileri $0'a güncelleniyor net görülür).
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional

import requests
from bs4 import BeautifulSoup

raw_url = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
if raw_url.endswith("/rest/v1"):
    raw_url = raw_url[:-8]
if raw_url and not raw_url.startswith(("http://", "https://")):
    raw_url = f"https://{raw_url}"

SUPABASE_URL = raw_url.rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip().strip('"').strip("'")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-CA,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def supabase_headers() -> dict[str, str]:
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    if not SUPABASE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    return headers


def fetch_active_listings() -> list[dict[str, Any]]:
    url = (
        f"{SUPABASE_URL}/rest/v1/product_listings"
        "?select=id,product_id,store_id,product_url,current_price_cad,in_stock,"
        "stores(slug,name),products(name,size_value,size_unit)"
    )
    resp = requests.get(url, headers=supabase_headers(), timeout=20)
    resp.raise_for_status()
    return resp.json()


def parse_price_value(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = round(float(raw), 2)
        return val if val > 0 else None
    cleaned = re.sub(r"[^\d.]", "", str(raw).replace(",", ""))
    try:
        val = round(float(cleaned), 2)
        return val if val > 0 else None
    except ValueError:
        return None


def extract_size_from_text(text: str) -> tuple[Optional[float], Optional[str]]:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(ml|mL|g|gr)\b", text, re.IGNORECASE)
    if not match:
        return None, None
    val = float(match.group(1))
    unit_raw = match.group(2).lower()
    if unit_raw == "ml":
        return val, "mL"
    if unit_raw in ("g", "gr"):
        return val, "g"
    return None, None


def _walk_jsonld_offers(node: Any) -> tuple[Optional[float], Optional[bool], Optional[str]]:
    """JSON-LD ağacından Product offer fiyatını ve stok bilgisini çıkarır."""
    if isinstance(node, list):
        for item in node:
            p, stk, nm = _walk_jsonld_offers(item)
            if p is not None:
                return p, stk, nm
        return None, None, None

    if not isinstance(node, dict):
        return None, None, None

    if "@graph" in node and isinstance(node["@graph"], list):
        p, stk, nm = _walk_jsonld_offers(node["@graph"])
        if p is not None:
            return p, stk, nm

    offers = node.get("offers")
    if offers:
        offer_list = offers if isinstance(offers, list) else [offers]
        for offer in offer_list:
            if not isinstance(offer, dict):
                continue
            curr = str(offer.get("priceCurrency", "CAD")).upper()
            if curr not in ("CAD", ""):
                continue
            p = parse_price_value(offer.get("price") or offer.get("lowPrice"))
            if p is not None:
                avail = str(offer.get("availability", "")).lower()
                in_stock = "outofstock" not in avail
                return p, in_stock, str(node.get("name", ""))

    return None, None, None


def extract_generic_from_html(
    html: str, is_well_ca: bool = False
) -> tuple[Optional[float], bool, Optional[float], Optional[str]]:
    soup = BeautifulSoup(html, "html.parser")
    text_low = soup.get_text(" ").lower()
    in_stock = (
        "notify me - sold out" not in text_low
        and "currently unavailable" not in text_low
        and "out of stock" not in text_low[:4000]
    )
    price = None
    detected_size, detected_unit = None, None

    # 1) Yapısal JSON-LD verisi (en güvenilir katman)
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "{}")
        except json.JSONDecodeError:
            continue
        p, stk, nm = _walk_jsonld_offers(data)
        if p is not None:
            price = p
            if stk is not None:
                in_stock = stk
            if is_well_ca and nm and detected_size is None:
                detected_size, detected_unit = extract_size_from_text(nm)
            break

    # 2) OpenGraph / Microdata meta etiketleri
    if price is None:
        for prop in ("product:price:amount", "og:price:amount"):
            meta_p = soup.find("meta", property=prop)
            if meta_p and meta_p.get("content"):
                price = parse_price_value(meta_p["content"])
                if price is not None:
                    break
        if price is None:
            meta_item = soup.find("meta", attrs={"itemprop": "price"})
            if meta_item and meta_item.get("content"):
                price = parse_price_value(meta_item["content"])

    # 3) Well.ca için ek CSS seçicileri
    if price is None and is_well_ca:
        for sel in (".product_price", ".price", "[itemprop='price']", ".sale_price"):
            el = soup.select_one(sel)
            if el:
                p = parse_price_value(el.get_text(" "))
                if p is not None and p < 500:
                    price = p
                    break

    if is_well_ca and detected_size is None:
        for sel in (".product_size", "h1", "title"):
            el = soup.select_one(sel)
            if el:
                detected_size, detected_unit = extract_size_from_text(el.get_text(" "))
                if detected_size is not None:
                    break

    return price, in_stock, detected_size, detected_unit


def scrape_bestbuy_ca(url: str) -> tuple[Optional[float], bool, Optional[float], Optional[str]]:
    match = re.search(r"/(\d{7,9})(?:$|\?)", url)
    if not match:
        return None, True, None, None
    sku = match.group(1)
    api_url = f"https://www.bestbuy.ca/api/v2/json/product/{sku}?lang=en-CA"
    resp = requests.get(api_url, headers=HEADERS, timeout=15)
    if resp.status_code != 200:
        return None, True, None, None
    data = resp.json()
    price = parse_price_value(data.get("salePrice") or data.get("regularPrice"))
    in_stock = bool(data.get("isAvailableOnline", True))
    return price, in_stock, None, None


def update_product_size_if_needed(
    product_id: str,
    product_info: dict[str, Any],
    detected_size: Optional[float],
    detected_unit: Optional[str],
) -> None:
    if detected_size is None or detected_unit is None:
        return
    old_size = product_info.get("size_value")
    old_unit = product_info.get("size_unit")
    if old_size is not None and abs(float(old_size) - detected_size) < 0.01 and old_unit == detected_unit:
        return

    url = f"{SUPABASE_URL}/rest/v1/products?id=eq.{product_id}"
    payload = {"size_value": detected_size, "size_unit": detected_unit}
    resp = requests.patch(url, headers=supabase_headers(), json=payload, timeout=15)
    resp.raise_for_status()
    print(f"  [Gramaj Düzeltildi] {old_size} {old_unit} -> {detected_size} {detected_unit}")


def update_listing_and_history(
    listing: dict[str, Any], new_price: float, in_stock: bool
) -> None:
    listing_id = listing["id"]
    old_price = float(listing["current_price_cad"])
    now_iso = datetime.now(timezone.utc).isoformat()

    patch_url = f"{SUPABASE_URL}/rest/v1/product_listings?id=eq.{listing_id}"
    patch_payload = {
        "current_price_cad": new_price,
        "in_stock": in_stock,
        "last_checked_at": now_iso,
    }
    resp = requests.patch(patch_url, headers=supabase_headers(), json=patch_payload, timeout=15)
    resp.raise_for_status()

    if abs(new_price - old_price) >= 0.01:
        history_url = f"{SUPABASE_URL}/rest/v1/price_history"
        history_payload = {
            "listing_id": listing_id,
            "price_cad": new_price,
            "recorded_at": now_iso,
        }
        h_resp = requests.post(
            history_url, headers=supabase_headers(), json=history_payload, timeout=15
        )
        h_resp.raise_for_status()
        print(f"  [Fiyat Güncellendi] {old_price:.2f} -> {new_price:.2f} CAD")
    else:
        print(f"  [Doğrulandı] {new_price:.2f} CAD")


def run_sync() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL ve SUPABASE_SERVICE_ROLE_KEY tanımlı olmalıdır.")

    listings = fetch_active_listings()
    print(f"Toplam {len(listings)} mağaza kaydı canlı doğrulanıyor...")

    ok_count = 0
    skip_count = 0
    store_stats: dict[str, dict[str, int]] = {}

    pw_context = None
    browser = None
    page = None
    try:
        from playwright.sync_api import sync_playwright

        pw_context = sync_playwright().start()
        browser = pw_context.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="en-CA",
        )
        page = context.new_page()
    except Exception as exc:
        print(f"[Bilgi] Playwright başlatılamadı, sadece requests kullanılacak: {exc}")

    try:
        for item in listings:
            store = item.get("stores") or {}
            store_slug = store.get("slug", "unknown")
            store_stats.setdefault(store_slug, {"ok": 0, "fail": 0})
            product_info = item.get("products") or {}
            url = item["product_url"]
            old_price = float(item["current_price_cad"])
            print(f"- [{store_slug}] {product_info.get('name', '')} -> {url}")

            new_price, in_stock, det_size, det_unit = None, True, None, None

            try:
                if store_slug == "best-buy-ca":
                    new_price, in_stock, det_size, det_unit = scrape_bestbuy_ca(url)
                else:
                    is_well = store_slug == "well-ca"
                    try:
                        resp = requests.get(url, headers=HEADERS, timeout=12)
                        if resp.status_code == 200:
                            new_price, in_stock, det_size, det_unit = extract_generic_from_html(
                                resp.text, is_well_ca=is_well
                            )
                    except Exception:
                        pass

                    if new_price is None and page is not None:
                        page.goto(url, wait_until="domcontentloaded", timeout=20000)
                        page.wait_for_timeout(1500)
                        new_price, in_stock, det_size, det_unit = extract_generic_from_html(
                            page.content(), is_well_ca=is_well
                        )
            except Exception as exc:
                print(f"  [Hata] {exc}")

            # Fiyat sapma korumasi: eski fiyatin %40 alti veya %220 ustu hatali secimdir
            if new_price is not None and old_price > 0:
                if not (old_price * 0.40 <= new_price <= old_price * 2.20):
                    print(f"  [Reddedildi / Fiyat Sapmasi] {old_price:.2f} -> {new_price:.2f} CAD")
                    new_price = None

            if new_price is not None:
                if store_slug == "well-ca":
                    update_product_size_if_needed(item["product_id"], product_info, det_size, det_unit)
                update_listing_and_history(item, new_price, in_stock)
                ok_count += 1
                store_stats[store_slug]["ok"] += 1
            else:
                print("  [Doğrulanamadı / Bot Koruması]")
                skip_count += 1
                store_stats[store_slug]["fail"] += 1

            time.sleep(0.3)
    finally:
        if browser:
            browser.close()
        if pw_context:
            pw_context.stop()

    print(f"\nÖZET: {ok_count} kayıt canlı doğrulandı, {skip_count} kayıt doğrulanamadı.")
    print("\n=== MAĞAZA BAZLI $0 GÜNCELLEME RAPORU ===")
    for slug, st in sorted(store_stats.items()):
        total = st["ok"] + st["fail"]
        print(f"  * {slug}: {st['ok']}/{total} canlı doğrulandı")


if __name__ == "__main__":
    run_sync()
