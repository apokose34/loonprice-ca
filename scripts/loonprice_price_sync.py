"""
LoonPrice.com - Hibrit Kanada Fiyat ve Stok Senkronizasyon Motoru (v5)
================================================================================
1) Best Buy Canada: Resmi JSON API ($0).
2) Well.ca, Familiprix, The Ordinary, Dyson Canada: JSON-LD / Playwright ($0).
3) Amazon.ca (Sadece vitrindeki 3+ magazali urunler): DataForSEO kilitli ASIN API.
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
DFS_LOGIN = os.environ.get("DATAFORSEO_LOGIN", "").strip()
DFS_PASSWORD = os.environ.get("DATAFORSEO_PASSWORD", "").strip()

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
        "?select=id,product_id,store_id,store_sku,product_url,current_price_cad,in_stock,"
        "stores(slug,name),products(name,size_value,size_unit,amazon_ca_asin)"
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


def extract_asin(item: dict[str, Any]) -> Optional[str]:
    prod = item.get("products") or {}
    for candidate in (item.get("store_sku"), prod.get("amazon_ca_asin")):
        if candidate and re.fullmatch(r"B0[A-Z0-9]{8}", str(candidate).strip()):
            return str(candidate).strip()
    m = re.search(r"/(?:dp|gp/product)/(B0[A-Z0-9]{8})", item.get("product_url", ""))
    return m.group(1) if m else None


def fetch_amazon_prices_dataforseo(amazon_items: list[dict[str, Any]]) -> dict[str, tuple[Optional[float], bool]]:
    """Vitrindeki Amazon.ca ASIN'lerini DataForSEO ile toplu olarak günceller."""
    results: dict[str, tuple[Optional[float], bool]] = {}
    if not DFS_LOGIN or not DFS_PASSWORD or not amazon_items:
        return results

    auth = (DFS_LOGIN, DFS_PASSWORD)
    base = "https://api.dataforseo.com/v3"

    # Kanada dil kodunu belirle
    lang_code = "en_CA"
    try:
        lr = requests.get(f"{base}/merchant/amazon/languages", auth=auth, timeout=15)
        if lr.ok:
            for l in (lr.json().get("tasks") or [{}])[0].get("result") or []:
                if "canada" in (l.get("language_name") or "").lower() or l.get("language_code") == "en_CA":
                    lang_code = l["language_code"]
                    break
    except Exception:
        pass

    task_map: dict[str, str] = {}
    payloads = []
    for it in amazon_items:
        asin = extract_asin(it)
        if not asin:
            continue
        payloads.append({
            "location_name": "Canada",
            "language_code": lang_code,
            "se_domain": "amazon.ca",
            "asin": asin,
            "priority": 2,
            "tag": it["id"],
        })

    if not payloads:
        return results

    try:
        post_r = requests.post(
            f"{base}/merchant/amazon/asin/task_post",
            auth=auth,
            json=payloads,
            timeout=30,
        )
        if not post_r.ok:
            print(f"[DataForSEO] POST hatasi: {post_r.status_code} {post_r.text[:200]}")
            return results
        for t in post_r.json().get("tasks", []):
            if t.get("status_code") == 20100 and t.get("id"):
                listing_id = (t.get("data") or {}).get("tag")
                if listing_id:
                    task_map[t["id"]] = listing_id
    except Exception as exc:
        print(f"[DataForSEO] Istek hatasi: {exc}")
        return results

    if not task_map:
        return results

    # Standard kuyruk sonuclarini bekle (en fazla ~4 dakika)
    pending = dict(task_map)
    deadline = time.time() + 480
    while pending and time.time() < deadline:
        time.sleep(10)
        done_ids = []
        for task_id, listing_id in pending.items():
            try:
                gr = requests.get(f"{base}/merchant/amazon/asin/task_get/advanced/{task_id}", auth=auth, timeout=20)
                if not gr.ok:
                    continue
                t = (gr.json().get("tasks") or [{}])[0]
                st = t.get("status_code")
                if st == 20000:
                    items = ((t.get("result") or [{}])[0]).get("items") or []
                    if items:
                        it0 = items[0]
                        curr = str(it0.get("currency", "CAD")).upper()
                        price = parse_price_value(it0.get("price_from")) if curr in ("CAD", "") else None
                        avail = bool(it0.get("is_available", True))
                        results[listing_id] = (price, avail)
                    done_ids.append(task_id)
                elif st not in (40601, 40602, 20100):
                    print(f"  [DataForSEO Task Hatasi] {listing_id}: {st} {t.get('status_message')}")
                    done_ids.append(task_id)
            except Exception:
                continue
        for did in done_ids:
            pending.pop(did, None)

    return results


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

    today_start_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
    should_record_daily = abs(new_price - old_price) >= 0.01
    if not should_record_daily:
        check_url = (
            f"{SUPABASE_URL}/rest/v1/price_history"
            f"?select=id&listing_id=eq.{listing_id}&recorded_at=gte.{today_start_iso}&limit=1"
        )
        chk = requests.get(check_url, headers=supabase_headers(), timeout=15)
        if chk.ok and len(chk.json()) == 0:
            should_record_daily = True

    if should_record_daily:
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

    if abs(new_price - old_price) >= 0.01:
        print(f"  [Fiyat Güncellendi] {old_price:.2f} -> {new_price:.2f} CAD")
    else:
        print(f"  [Doğrulandı] {new_price:.2f} CAD")


def run_sync() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL ve SUPABASE_SERVICE_ROLE_KEY tanımlı olmalıdır.")

    listings = fetch_active_listings()
    print(f"Toplam {len(listings)} mağaza kaydı canlı doğrulanıyor...")

    # Vitrindeki (3+ magazali) urunleri belirle (DataForSEO kredisi sadece vitrine harcansin)
    counts_by_product: dict[str, set[str]] = {}
    for l in listings:
        counts_by_product.setdefault(l["product_id"], set()).add(l["store_id"])
    showcase_product_ids = {pid for pid, sids in counts_by_product.items() if len(sids) >= 3}

    amazon_showcase_items = [
        l for l in listings
        if (l.get("stores") or {}).get("slug") == "amazon-ca" and l["product_id"] in showcase_product_ids
    ]
    print(f"DataForSEO Amazon.ca vitrin ASIN sorgusu hazırlanıyor ({len(amazon_showcase_items)} ürün)...")
    dfs_amazon_map = fetch_amazon_prices_dataforseo(amazon_showcase_items)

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
                elif store_slug == "amazon-ca":
                    if item["id"] in dfs_amazon_map:
                        new_price, in_stock = dfs_amazon_map[item["id"]]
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

            time.sleep(0.2)
    finally:
        if browser:
            browser.close()
        if pw_context:
            pw_context.stop()

    print(f"\nÖZET: {ok_count} kayıt canlı doğrulandı, {skip_count} kayıt doğrulanamadı.")
    print("\n=== MAĞAZA BAZLI GÜNLÜK GÜNCELLEME RAPORU ===")
    for slug, st in sorted(store_stats.items()):
        total = st["ok"] + st["fail"]
        print(f"  * {slug}: {st['ok']}/{total} canlı doğrulandı")


if __name__ == "__main__":
    run_sync()
