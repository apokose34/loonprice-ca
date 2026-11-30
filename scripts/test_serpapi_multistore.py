import os
import sys
import requests

SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "").strip()
if not SERPAPI_KEY:
    print("HATA: SERPAPI_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

# Her urun icin zorunlu marka ve anahtar kelimelerle eslesme dogrulamasi
TEST_PRODUCTS = [
    {
        "query": "CeraVe Moisturizing Cream 453g",
        "must_include": ["cerave", "moisturizing", "cream"],
        "must_exclude": ["lotion", "cleanser", "sa ", "healing"],
    },
    {
        "query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "must_include": ["roche-posay", "anthelios", "50"],
        "must_exclude": ["tinted", "body"],
    },
    {
        "query": "The Ordinary Niacinamide 10% + Zinc 1% 30ml",
        "must_include": ["ordinary", "niacinamide"],
        "must_exclude": ["60ml", "60 ml", "120ml"],
    },
    {
        "query": "Philips Sonicare 5100 Electric Toothbrush",
        "must_include": ["philips", "sonicare", "5100"],
        "must_exclude": ["brush head", "replacement", "heads"],
    },
    {
        "query": "Dyson Airwrap Multi-Styler Complete Long",
        "must_include": ["dyson", "airwrap"],
        "must_exclude": ["case", "stand", "bag", "holder", "filter"],
    },
]

BLOCKED_DOMAINS = (
    "desertcart.",
    "ebay.",
    "ubereats.com",
    "doordash.com",
    ".co.uk",
    "veehabeauty.com",
)


def is_clean_canadian_offer(store: dict) -> bool:
    link = (store.get("link") or "").lower()
    if not link or "currency=usd" in link or "currency=gbp" in link:
        return False
    if any(bad in link for bad in BLOCKED_DOMAINS):
        return False
    # Fransizca kopya linkleri ele (ornek: /fr/ varsa ingilizcesi genelde gelir)
    if "/-/fr/" in link or "/fr/products/" in link or "lang=fr" in link:
        return False
    return True


def title_matches(title: str, must_include: list[str], must_exclude: list[str]) -> bool:
    t = (title or "").lower()
    if not all(word in t for word in must_include):
        return False
    if any(bad in t for bad in must_exclude):
        return False
    return True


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
    print("=== LoonPrice SerpApi Canada (gl=ca) Dogrulanmis Coklu Magaza Testi v2 ===")
    for idx, item_cfg in enumerate(TEST_PRODUCTS, start=1):
        query = item_cfg["query"]
        print(f"\n[{idx}/{len(TEST_PRODUCTS)}] Urun: {query}")

        try:
            shopping_data = search_google_shopping_ca(query)
        except Exception as exc:
            print(f"  ! Google Shopping hatasi: {exc}")
            continue

        results = shopping_data.get("shopping_results", [])
        if not results:
            print("  ! shopping_results bos dondu.")
            continue

        page_token = None
        matched_title = None
        fallback_matches = []

        for item in results:
            title = item.get("title", "")
            if title_matches(title, item_cfg["must_include"], item_cfg["must_exclude"]):
                token = item.get("immersive_product_page_token")
                if token:
                    page_token = token
                    matched_title = title
                    break
                else:
                    fallback_matches.append(item)

        if not page_token:
            print("  ! Birebir eslesen immersive_product_page_token bulunamadi.")
            if fallback_matches:
                print(f"  -> Tekil eslesen ilanlar ({len(fallback_matches)} adet):")
                for m in fallback_matches[:6]:
                    print(f"     * {m.get('source')} | {m.get('price')} | {m.get('title')} | {m.get('link')}")
            else:
                print("  -> Ilk 5 ham Google Shopping basligi:")
                for r in results[:5]:
                    print(f"     - {r.get('title')} ({r.get('source')} - {r.get('price')})")
            continue

        print(f"  Eslesen Urun: {matched_title}")
        try:
            immersive_data = fetch_immersive_stores(page_token)
        except Exception as exc:
            print(f"  ! Immersive Product hatasi: {exc}")
            continue

        stores = immersive_data.get("product_results", {}).get("stores", [])
        clean_stores = [s for s in stores if is_clean_canadian_offer(s)]
        print(f"  Ham Magaza: {len(stores)} | Temiz Kanada Magazasi: {len(clean_stores)}")

        for s in clean_stores:
            name = s.get("name", "Bilinmiyor")
            price = s.get("price", "-")
            shipping = s.get("shipping", "-")
            total = s.get("total", "-")
            link = s.get("link", "-")
            print(f"    * {name} | Fiyat: {price} | Kargo: {shipping} | Toplam: {total}")
            print(f"      Link: {link}")


if __name__ == "__main__":
    main()
