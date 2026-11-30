import os
import re
import sys
import requests

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "").strip()
ENRICH_LIMIT = int(os.environ.get("ENRICH_LIMIT", "10"))

if not SUPABASE_URL or not SUPABASE_KEY or not SERPAPI_KEY:
    print("HATA: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY veya SERPAPI_KEY eksik.")
    sys.exit(1)

SB_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}

# Domain -> Supabase stores.slug eslesmesi
TRUSTED_DOMAIN_TO_SLUG = {
    "amazon.ca": "amazon-ca",
    "walmart.ca": "walmart-ca",
    "well.ca": "well-ca",
    "bestbuy.ca": "best-buy-ca",
    "shoppersdrugmart.ca": "shoppers-drug-mart",
    "pharmaprix.ca": "pharmaprix",
    "londondrugs.com": "londondrugs" if False else "london-drugs",
    "sephora.com": "sephora-ca",
    "jeancoutu.com": "jean-coutu",
    "familiprix.com": "familiprix",
    "rexall.ca": "rexall",
    "canadiantire.ca": "canadian-tire",
    "realcanadiansuperstore.ca": "real-canadian-superstore",
    "loblaws.ca": "loblaws",
    "nofrills.ca": "nofrills",
    "foodbasics.ca": "food-basics",
    "saveonfoods.com": "save-on-foods",
    "dysoncanada.ca": "dyson-canada",
    "theordinary.com": "the-ordinary",
    "staples.ca": "staples-ca",
    "costco.ca": "costco-ca",
}

ACCESSORY_BLOCKLIST = [
    "compatible with",
    "pump lid",
    "lid ",
    "cover only",
    "case only",
    "protective case",
    "travel case",
    "stand only",
    "holder",
    "replacement head",
    "brush head",
    "brush heads",
    "refill",
    "charger",
    "adapter",
    "power cord",
    "uvmune",
    "empty bottle",
    "pack of 2",
    "2 pack",
    "2-pack",
    "3 pack",
    "3-pack",
    "bundle",
    "gift set",
    "value set",
]

STOPWORDS = {
    "the", "and", "for", "with", "with", "all", "skin", "types", "face",
    "body", "cream", "lotion", "serum", "facial", "electric", "toothbrush",
    "hair", "styler", "shaver", "wet", "dry", "new", "tub", "bottle",
    "pack", "oz", "ml", "g", "mg", "spf", "plus", "oil", "control",
}


def sb_get(path: str, params: dict | None = None) -> list[dict]:
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{path}", headers=SB_HEADERS, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def sb_upsert_listing(payload: dict) -> dict:
    headers = {**SB_HEADERS, "Prefer": "resolution=merge-duplicates,return=representation"}
    r = requests.post(
        f"{SUPABASE_URL}/rest/v1/product_listings?on_conflict=product_id,store_id",
        headers=headers,
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    rows = r.json()
    return rows[0] if rows else {}


def sb_insert_history(listing_id: str, price_cad: float) -> None:
    requests.post(
        f"{SUPABASE_URL}/rest/v1/price_history",
        headers=SB_HEADERS,
        json={"listing_id": listing_id, "price_cad": price_cad},
        timeout=20,
    )


def sb_patch_product_asin(product_id: str, asin: str) -> None:
    requests.patch(
        f"{SUPABASE_URL}/rest/v1/products?id=eq.{product_id}",
        headers=SB_HEADERS,
        json={"amazon_ca_asin": asin},
        timeout=20,
    )


def serpapi_get(params: dict) -> dict:
    params["api_key"] = SERPAPI_KEY
    r = requests.get("https://serpapi.com/search.json", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def extract_store_slug(link: str) -> str | None:
    low = (link or "").lower()
    if not low:
        return None
    if "/-/fr/" in low or "/fr-ca/" in low or "/fr/" in low or "lang=fr" in low:
        return None
    for domain, slug in TRUSTED_DOMAIN_TO_SLUG.items():
        if domain in low:
            if domain == "sephora.com" and "/ca/" not in low:
                return None
            return slug
    return None


def extract_core_tokens(brand: str, name: str) -> list[str]:
    tokens = []
    for raw in re.findall(r"[a-z0-9]+", f"{brand} {name}".lower()):
        if len(raw) >= 3 and raw not in STOPWORDS and raw not in tokens:
            tokens.append(raw)
    return tokens


def build_size_tokens(size_val, size_unit: str) -> list[str]:
    if not size_val or size_unit not in ("mL", "g"):
        return []
    val_int = int(float(size_val)) if float(size_val).is_integer() else float(size_val)
    u = size_unit.lower()
    tokens = [f"{val_int}{u}", f"{val_int} {u}"]
    if val_int == 453 and u == "g":
        tokens.extend(["454g", "454 g", "16 oz", "16oz"])
    return tokens


def title_is_safe(title: str, product_name: str, brand: str, require_brand: bool = False, size_tokens: list[str] | None = None) -> bool:
    t = (title or "").lower()
    pn = (product_name or "").lower()
    if not t:
        return False

    # Urun adinin kendisinde gecmeyen tum aksesuar/set kelimelerini engelle
    for bad in ACCESSORY_BLOCKLIST:
        if bad in t and bad not in pn:
            return False

    if require_brand:
        b_words = [w for w in re.findall(r"[a-z0-9]+", brand.lower()) if len(w) >= 3]
        if b_words and not any(bw in t for bw in b_words):
            return False

    if size_tokens and not any(sz in t for sz in size_tokens):
        return False

    return True


def parse_shipping(shipping_text: str) -> float:
    if not shipping_text or "free" in shipping_text.lower() or shipping_text.strip() == "-":
        return 0.0
    m = re.search(r"(\d+(?:\.\d+)?)", shipping_text.replace(",", ""))
    return float(m.group(1)) if m else 0.0


def find_google_immersive_offers(product: dict, min_p: float, max_p: float) -> list[dict]:
    brand = product["brand"]
    name = product["name"]
    size_val = product.get("size_value")
    size_unit = product.get("size_unit", "unit")
    size_str = f" {int(float(size_val))}{size_unit}" if size_val and size_unit in ("mL", "g") else ""
    short_name = " ".join(name.split()[:7])
    text_query = f"{brand} {short_name}{size_str}".strip()

    queries = []
    upc = (product.get("upc_barcode") or "").strip()
    if upc and len(upc) >= 8:
        queries.append(upc)
    queries.append(text_query)

    core_tokens = extract_core_tokens(brand, name)
    # En az ilk 2 anlamli kelime (orn. marka + ana urun) kartta gecmeli
    required_card_tokens = core_tokens[:2]

    page_token = None
    matched_title = None
    for q in queries:
        data = serpapi_get({
            "engine": "google_shopping",
            "q": q,
            "gl": "ca",
            "hl": "en",
            "location": "Toronto, Ontario, Canada",
            "google_domain": "google.ca",
        })
        for item in data.get("shopping_results", []):
            t = (item.get("title") or "").lower()
            token = item.get("immersive_product_page_token")
            if not token:
                continue
            if all(tok in t for tok in required_card_tokens) and title_is_safe(t, name, brand, require_brand=True):
                page_token = token
                matched_title = item.get("title")
                break
        if page_token:
            break

    if not page_token:
        return []

    immersive = serpapi_get({
        "engine": "google_immersive_product",
        "page_token": page_token,
        "more_stores": "true",
    })
    stores = immersive.get("product_results", {}).get("stores", [])
    offers = []
    for s in stores:
        link = s.get("link", "")
        slug = extract_store_slug(link)
        if not slug:
            continue
        store_title = s.get("title") or matched_title
        if not title_is_safe(store_title, name, brand, require_brand=False):
            continue
        price = s.get("extracted_price")
        if price is None:
            continue
        price_f = float(price)
        if not (min_p <= price_f <= max_p):
            continue
        offers.append({
            "store_slug": slug,
            "price_cad": round(price_f, 2),
            "shipping_cad": round(parse_shipping(s.get("shipping", "")), 2),
            "url": link,
            "title": store_title,
        })
    return offers


def find_amazon_ca_offer(product: dict, min_p: float, max_p: float) -> dict | None:
    brand = product["brand"]
    name = product["name"]
    size_tokens = build_size_tokens(product.get("size_value"), product.get("size_unit", "unit"))
    short_name = " ".join(name.split()[:6])
    size_str = f" {size_tokens[0]}" if size_tokens else ""
    query = f"{brand} {short_name}{size_str}".strip()

    data = serpapi_get({
        "engine": "amazon",
        "amazon_domain": "amazon.ca",
        "k": query,
    })
    core_tokens = extract_core_tokens(brand, name)[:2]
    for item in data.get("organic_results", []):
        if item.get("sponsored"):
            continue
        title = item.get("title", "")
        if not all(tok in title.lower() for tok in core_tokens):
            continue
        if not title_is_safe(title, name, brand, require_brand=True, size_tokens=size_tokens):
            continue
        price = item.get("extracted_price")
        if price is None:
            continue
        price_f = float(price)
        if not (min_p <= price_f <= max_p):
            continue
        asin = item.get("asin")
        if asin:
            return {
                "store_slug": "amazon-ca",
                "asin": asin,
                "price_cad": round(price_f, 2),
                "shipping_cad": 0.0,
                "url": f"https://www.amazon.ca/dp/{asin}",
                "title": title,
            }
    return None


def main():
    print(f"=== LoonPrice Coklu Magaza Zenginlestirme (Limit: {ENRICH_LIMIT}) ===")
    stores = sb_get("stores", {"select": "id,slug,name"})
    slug_to_store = {s["slug"]: s for s in stores}

    products = sb_get("products", {"select": "*", "order": "is_featured.desc,created_at.asc"})
    listings = sb_get("product_listings", {"select": "id,product_id,store_id,current_price_cad"})

    listings_by_product: dict[str, list[dict]] = {}
    for l in listings:
        listings_by_product.setdefault(l["product_id"], []).append(l)

    candidates = [p for p in products if len(listings_by_product.get(p["id"], [])) < 3]
    print(f"Toplam urun: {len(products)} | 3'ten az magazali urun: {len(candidates)} | Islenecek: {min(len(candidates), ENRICH_LIMIT)}")

    processed = 0
    total_added = 0

    for p in candidates[:ENRICH_LIMIT]:
        processed += 1
        existing = listings_by_product.get(p["id"], [])
        if not existing:
            print(f"\n[{processed}] {p['brand']} - {p['name']} -> Referans fiyat yok, atlandi.")
            continue

        anchor_price = min(float(x["current_price_cad"]) for x in existing)
        min_p = max(4.0, round(anchor_price * 0.55, 2))
        max_p = round(anchor_price * 1.65, 2)

        print(f"\n[{processed}] {p['brand']} - {p['name']} (Referans: ${anchor_price:.2f} | Band: ${min_p:.2f}-${max_p:.2f})")

        existing_store_ids = {x["store_id"] for x in existing}
        offers = find_google_immersive_offers(p, min_p, max_p)

        # Amazon.ca eksikse dogrudan amazon.ca uzerinden dene
        amz_store = slug_to_store.get("amazon-ca")
        has_amazon_already = amz_store and amz_store["id"] in existing_store_ids
        has_amazon_in_offers = any(o["store_slug"] == "amazon-ca" for o in offers)
        if not has_amazon_already and not has_amazon_in_offers:
            amz = find_amazon_ca_offer(p, min_p, max_p)
            if amz:
                offers.append(amz)
                sb_patch_product_asin(p["id"], amz["asin"])

        seen_slugs = set()
        added_here = 0
        for o in offers:
            slug = o["store_slug"]
            if slug in seen_slugs or slug not in slug_to_store:
                continue
            store_obj = slug_to_store[slug]
            if store_obj["id"] in existing_store_ids:
                # Zaten Well.ca / Best Buy'dan canli gelen magazalari ezme
                continue
            seen_slugs.add(slug)

            saved = sb_upsert_listing({
                "product_id": p["id"],
                "store_id": store_obj["id"],
                "store_sku": o.get("asin"),
                "product_url": o["url"],
                "current_price_cad": o["price_cad"],
                "shipping_cost_cad": o["shipping_cad"],
                "in_stock": True,
            })
            if saved.get("id"):
                sb_insert_history(saved["id"], o["price_cad"])
            added_here += 1
            total_added += 1
            print(f"  + [{store_obj['name']}] ${o['price_cad']:.2f} CAD | {o['title'][:65]} -> {o['url']}")

        print(f"  => Bu urune eklenen yeni magaza: {added_here} | Toplam magaza: {len(existing) + added_here}")

    print(f"\nOZET: {processed} urun islendi, toplam {total_added} yeni dogrulanmis Kanada magazasi eklendi.")


if __name__ == "__main__":
    main()