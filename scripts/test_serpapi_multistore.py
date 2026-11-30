import os
import sys
import requests

SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "").strip()
if not SERPAPI_KEY:
    print("HATA: SERPAPI_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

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
        "upc_query": "3606000537422",
        "google_query": "CeraVe Moisturizing Cream 453g",
        "amazon_query": "CeraVe Moisturizing Cream 453g",
        "must_include": ["cerave", "moisturizing", "cream"],
        "size_tokens": ["453g", "453 g", "454g", "16 oz", "16oz", "tub"],
        "must_exclude": ["lotion", "cleanser", "healing", "85g", "85 g", "50ml", "50 ml", "57g", "sa ", "pack of 2", "2 pack"],
        "min_price": 18.0,
        "max_price": 45.0,
    },
    {
        "name": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ (50mL)",
        "upc_query": "3337875709361",
        "google_query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "amazon_query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "must_include": ["roche-posay", "anthelios"],
        "size_tokens": ["50ml", "50 ml", "ultra-fluid", "ultra fluid"],
        "must_exclude": ["uvmune", "tinted", "body", "spray", "lotion", "150ml", "125ml", "pack of 2"],
        "min_price": 22.0,
        "max_price": 55.0,
    },
    {
        "name": "Philips Sonicare 5100 Electric Toothbrush (HX6850/60)",
        "upc_query": "HX6850/60",
        "google_query": "Philips Sonicare 5100 HX6850/60",
        "amazon_query": "Philips Sonicare 5100 HX6850/60",
        "must_include": ["philips", "sonicare"],
        "size_tokens": ["5100", "hx6850"],
        "must_exclude": ["brush head", "replacement", "heads", "charger", "case only", "2 pack"],
        "min_price": 60.0,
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
            if domain == "sephora.com" and "/ca/" not in low:
                return None
            return label
    return None


def title_passes_strict(title: str, cfg: dict, require_size: bool = False) -> bool:
    t = (title or "").lower()
    if not all(w in t for w in cfg["must_include"]):
        return False
    if any(bad in t for bad in cfg["must_exclude"]):
        return False
    if require_size and not any(sz in t for sz in cfg["size_tokens"]):
        return False
    return True


def serpapi_get(params: dict) -> dict:
    params["api_key"] = SERPAPI_KEY
    resp = requests.get("https://serpapi.com/search.json", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def search_google_shopping_ca(query: str) -> dict:
    return serpapi_get({
        "engine": "google_shopping",
        "q": query,
        "gl": "ca",
        "hl": "en",
        "location": "Toronto, Ontario, Canada",
        "google_domain": "google.ca",
    })


def search_amazon_ca(cfg: dict) -> dict | None:
    data = serpapi_get({
        "engine": "amazon",
        "amazon_domain": "amazon.ca",
        "k": cfg["amazon_query"],
    })
    for item in data.get("organic_results", []):
        if item.get("sponsored"):
            continue
        title = item.get("title", "")
        if not title_passes_strict(title, cfg, require_size=True):
            continue
        price_val = item.get("extracted_price")
        if price_val is None or not (cfg["min_price"] <= float(price_val) <= cfg["max_price"]):
            continue
        asin = item.get("asin")
        if asin:
            return {
                "store": "Amazon.ca",
                "asin": asin,
                "title": title,
                "price": float(price_val),
                "link": f"https://www.amazon.ca/dp/{asin}",
            }
    return None


def main():
    print("=== LoonPrice Nokta Atisi UPC + Whitelist + Amazon.ca Testi v4 ===")
    for idx, cfg in enumerate(TEST_PRODUCTS, start=1):
        print(f"\n[{idx}/{len(TEST_PRODUCTS)}] {cfg['name']}")

        # 1. Google Shopping: Once UPC dene, kart yoksa sıkı filtreli ana sorguya gec
        page_token = None
        matched_title = None
        for q in [cfg["upc_query"], cfg["google_query"]]:
            shopping_data = search_google_shopping_ca(q)
            for item in shopping_data.get("shopping_results", []):
                t = item.get("title", "")
                if title_passes_strict(t, cfg, require_size=False) and item.get("immersive_product_page_token"):
                    page_token = item["immersive_product_page_token"]
                    matched_title = t
                    break
            if page_token:
                break

        verified_offers = []
        seen_stores = set()

        if page_token:
            print(f"  Google Kart: {matched_title}")
            immersive = serpapi_get({
                "engine": "google_immersive_product",
                "page_token": page_token,
                "more_stores": "true",
            })
            for s in immersive.get("product_results", {}).get("stores", []):
                link = s.get("link", "")
                store_label = get_trusted_store_name(link)
                if not store_label or store_label in seen_stores:
                    continue
                store_title = s.get("title") or matched_title
                if not title_passes_strict(store_title, cfg, require_size=False):
                    continue
                price_val = s.get("extracted_price")
                if price_val is None or not (cfg["min_price"] <= float(price_val) <= cfg["max_price"]):
                    continue
                seen_stores.add(store_label)
                verified_offers.append({
                    "store": store_label,
                    "price": float(price_val),
                    "shipping": s.get("shipping", "-"),
                    "title": store_title,
                    "link": link,
                })
        else:
            print("  ! Google Immersive karti bulunamadi.")

        # 2. Amazon.ca (Whitelist icinde yoksa dogrudan Amazon.ca motorundan cek)
        if "Amazon.ca" not in seen_stores:
            amz = search_amazon_ca(cfg)
            if amz:
                seen_stores.add("Amazon.ca")
                verified_offers.append({
                    "store": f"Amazon.ca (ASIN: {amz['asin']})",
                    "price": amz["price"],
                    "shipping": "Prime/Standard",
                    "title": amz["title"],
                    "link": amz["link"],
                })

        print(f"  Toplam Dogrulanmis Temiz Kanada Magazasi: {len(verified_offers)}")
        for o in sorted(verified_offers, key=lambda x: x["price"]):
            print(f"    * {o['store']} | ${o['price']:.2f} CAD | Kargo: {o['shipping']}")
            print(f"      Baslik: {o['title']}")
            print(f"      Link:   {o['link']}")


if __name__ == "__main__":
    main()
