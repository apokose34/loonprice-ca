import os
import sys
import requests

SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "").strip()
if not SERPAPI_KEY:
    print("HATA: SERPAPI_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

TEST_PRODUCTS = [
    "CeraVe Moisturizing Cream 453g",
    "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
    "The Ordinary Niacinamide 10% + Zinc 1% 30ml",
    "Philips Sonicare 5100 Electric Toothbrush",
    "Dyson Airwrap Multi-Styler Complete Long",
]


def search_google_shopping_ca(query: str) -> dict:
    resp = requests.get(
        "https://serpapi.com/search.json",
        params={
            "engine": "google_shopping",
            "q": query,
            "gl": "ca",
            "hl": "en",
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
    print("=== LoonPrice SerpApi Canada (gl=ca) Coklu Magaza Testi ===")
    for idx, query in enumerate(TEST_PRODUCTS, start=1):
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
        for item in results:
            token = item.get("immersive_product_page_token")
            if token:
                page_token = token
                matched_title = item.get("title")
                break

        if not page_token:
            print(f"  ! immersive_product_page_token bulunamadi. Ilk {len(results)} sonuc sadece tekil ilan:")
            for item in results[:5]:
                print(f"    - {item.get('source')} | {item.get('price')} | {item.get('link')}")
            continue

        print(f"  Eslesen Urun: {matched_title}")
        try:
            immersive_data = fetch_immersive_stores(page_token)
        except Exception as exc:
            print(f"  ! Immersive Product hatasi: {exc}")
            continue

        product_results = immersive_data.get("product_results", {})
        stores = product_results.get("stores", [])
        print(f"  Bulunan Magaza Sayisi: {len(stores)}")

        for s in stores:
            name = s.get("name", "Bilinmiyor")
            price = s.get("price", "-")
            shipping = s.get("shipping", "-")
            total = s.get("total", "-")
            link = s.get("link", "-")
            details = ", ".join(s.get("details_and_offers", [])[:3])
            print(f"    * {name} | Fiyat: {price} | Kargo: {shipping} | Toplam: {total}")
            if details:
                print(f"      Detay: {details}")
            print(f"      Link: {link}")


if __name__ == "__main__":
    main()