import os
import sys
import requests

SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "").strip()
if not SERPAPI_KEY:
    print("HATA: SERPAPI_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

# Sadece onayli, guvenilir Kanada perakendecileri (Whitelist)
TRUSTED_CA_DOMAINS = {
    "amazon.ca": "Amazon.ca",
    "walmart.ca": "Walmart Canada",
    "well.ca": "Well.ca",
    "bestbuy.ca": "Best Buy Canada",
    "shoppersdrugmart.ca": "Shoppers Drug Mart",
    "pharmaprix.ca": "Pharmaprix",
    "londondrugs.com": "London Drugs",
    "sephora.com": "Sephora Canada",
    "jeancoutu.com": "Jean Coutu",
    "familiprix.com": "Familiprix",
    "rexall.ca": "Rexall",
    "canadiantire.ca": "Canadian Tire",
    "realcanadiansuperstore.ca": "Real Canadian Superstore",
    "loblaws.ca": "Loblaws",
    "nofrills.ca": "No Frills",
    "foodbasics.ca": "Food Basics",
    "saveonfoods.com": "Save-On-Foods",
    "dysoncanada.ca": "Dyson Canada",
    "theordinary.com": "The Ordinary",
    "staples.ca": "Staples Canada",
    "costco.ca": "Costco Canada",
}

TEST_PRODUCTS = [
    {
        "name": "CeraVe Moisturizing Cream (453g Tub)",
        "query": "3606000537422",
        "fallback_query": "CeraVe Moisturizing Cream 453g",
        "must_include": ["cerave", "moisturizing", "cream"],
        "min_price": 15.0,  # 50ml/85g kucuk tupleri ($7-$11) otomatik eler
        "max_price": 45.0,
    },
    {
        "name": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ (50mL)",
        "query": "3337875709361",
        "fallback_query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "must_include": ["roche-posay", "anthelios"],
        "min_price": 22.0,
        "max_price": 55.0,
    },
    {
        "name": "Philips Sonicare 5100 Electric Toothbrush (HX6850/60)",
        "query": "HX6850/60",
        "fallback_query": "Philips Sonicare 5100 HX6850/60",
        "must_include": ["philips", "sonicare"],
        "min_price": 60.0,  # Yedek basliklari ($20-$40) otomatik eler
        "max_price": 180.0,
    },
]


def get_trusted_store_name(link: str) -> str | None:
    low = (link or "").lower()
    if not low:
        return None
    if "/-/fr/" in low or "/fr-ca/" in low or "/fr/" in low or "lang=fr" in low:
        return None
    for domain, label in TRUSTED_CA_DOMAINS.items():
        if domain in low:
            # Sephora ABD linklerini ayikla, sadece /ca/ olanlari al
            if domain == "sephora.com" and "/ca/" not in low:
                return None
            return label
    return None


def search_google_shopping_ca(query: str) -> dict:
    resp = requests.get(
        "https://serpapi.com/search.json",
        params={
            "engine": "google_shopping",
            "q": query,
            "gl": "ca",
            "hl": "en",
            "location": "Toronto, Ontario, Canada",
            "google_domain": "google.ca",
            "api_key": SERPAPI_KEY,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def fetch_immersive_stores(page_token: str) -> dict:
    resp = requests.get(
        "https://serpapi.com/search.json",
        params={
            "engine": "google_immersive_product",
            "page_token": page_token,
            "more_stores": "true",
            "api_key": SERPAPI_KEY,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def main():
    print("=== LoonPrice UPC + Whitelist Kanada Testi v3 ===")
    for idx, cfg in enumerate(TEST_PRODUCTS, start=1):
        print(f"\n[{idx}/{len(TEST_PRODUCTS)}] {cfg['name']} (Arama: {cfg['query']})")

        shopping_data = search_google_shopping_ca(cfg["query"])
        results = shopping_data.get("shopping_results", [])

        if not results and cfg.get("fallback_query"):
            print(f"  -> UPC ile sonuc bos, fallback arama: {cfg['fallback_query']}")
            shopping_data = search_google_shopping_ca(cfg["fallback_query"])
            results = shopping_data.get("shopping_results", [])

        page_token = None
        matched_title = None
        for item in results:
            t = (item.get("title") or "").lower()
            if all(w in t for w in cfg["must_include"]) and item.get("immersive_product_page_token"):
                page_token = item["immersive_product_page_token"]
                matched_title = item.get("title")
                break

        if not page_token:
            print("  ! Immersive product karti bulunamadi. Tekil Whitelist sonuclari:")
            seen_stores = set()
            for item in results:
                t = (item.get("title") or "").lower()
                if not all(w in t for w in cfg["must_include"]):
                    continue
                store_label = get_trusted_store_name(item.get("link", ""))
                price_val = item.get("extracted_price")
                if store_label and store_label not in seen_stores and price_val:
                    if cfg["min_price"] <= price_val <= cfg["max_price"]:
                        seen_stores.add(store_label)
                        print(f"    * {store_label} | ${price_val:.2f} CAD | {item.get('link')}")
            continue

        print(f"  Eslesen Kart: {matched_title}")
        immersive_data = fetch_immersive_stores(page_token)
        stores = immersive_data.get("product_results", {}).get("stores", [])

        verified_offers = []
        seen_domains = set()
        for s in stores:
            link = s.get("link", "")
            store_label = get_trusted_store_name(link)
            if not store_label or store_label in seen_domains:
                continue

            price_val = s.get("extracted_price")
            if price_val is None or not (cfg["min_price"] <= float(price_val) <= cfg["max_price"]):
                continue

            seen_domains.add(store_label)
            verified_offers.append({
                "store": store_label,
                "price": float(price_val),
                "shipping": s.get("shipping", "-"),
                "total": s.get("extracted_total", price_val),
                "link": link,
            })

        print(f"  Dogrulanmis Whitelist Kanada Magaza Sayisi: {len(verified_offers)}")
        for o in sorted(verified_offers, key=lambda x: x["price"]):
            print(f"    * {o['store']} | Fiyat: ${o['price']:.2f} CAD | Kargo: {o['shipping']} | Link: {o['link']}")


if __name__ == "__main__":
    main()
