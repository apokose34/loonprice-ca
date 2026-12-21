"""
LoonPrice.com - Faz 2 Acik Kanada Magaza Kesif Testi (SADECE OKUMA / $0)
========================================================================
Veritabanina HIC dokunmaz. Yeni Kanada Shopify magazalarinin /products.json
(ve /collections/all/products.json) acikligini ve Best Buy Canada API
kapsamini test eder.
"""

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

CANDIDATES = [
    # K-Beauty / Skincare / Clean Beauty (Kanada)
    ("Chuusi CA", "beauty-skincare", "https://www.chuusi.ca"),
    ("PinknBlossom CA", "beauty-skincare", "https://pinknblossom.com"),
    ("The KShop CA", "beauty-skincare", "https://thekshop.ca"),
    ("Skin.to CA", "beauty-skincare", "https://skin.to"),
    ("Oceanbuy CA", "beauty-skincare", "https://oceanbuy.ca"),
    ("Etiket CA", "beauty-skincare", "https://etiket.ca"),
    ("The Detox Market CA", "beauty-skincare", "https://www.thedetoxmarket.ca"),
    ("Gee Beauty CA", "beauty-skincare", "https://geebeauty.ca"),
    # Coffee & Kitchen Appliances (Kanada)
    ("Coffee Addicts CA", "home-coffee-appliances", "https://coffeeaddicts.ca"),
    ("Cafe Fabrique CA", "home-coffee-appliances", "https://cafefabrique.com"),
    ("Kitchen Barista CA", "home-coffee-appliances", "https://kitchenbarista.com"),
    ("Consiglios Kitchenware CA", "home-coffee-appliances", "https://www.consiglioskitchenware.com"),
    ("Espresso Planet CA", "home-coffee-appliances", "https://www.espressoplanet.com"),
    # Outdoor & Fitness (Kanada - 4. kategori adayi)
    ("The Last Hunt CA", "outdoor-fitness", "https://www.thelasthunt.com"),
    ("Breathe Outdoors CA", "outdoor-fitness", "https://breatheoutdoors.ca"),
    ("Skiis & Biikes CA", "outdoor-fitness", "https://skiisandbiikes.com"),
    ("Monod Sports CA", "outdoor-fitness", "https://www.monodsports.com"),
    ("Wilderness Supply CA", "outdoor-fitness", "https://www.wildernesssupply.ca"),
]


def test_shopify(name: str, cat: str, base_url: str) -> None:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    last_err = "bilinmiyor"
    for ep in ("/products.json?limit=5", "/collections/all/products.json?limit=5"):
        url = f"{base_url}{ep}"
        try:
            r = requests.get(url, headers=headers, timeout=12)
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code}"
                continue
            data = r.json()
            prods = data.get("products") or []
            if not prods:
                last_err = "bos liste"
                continue
            p0 = prods[0]
            v0 = (p0.get("variants") or [{}])[0]
            price = v0.get("price")
            avail = "available" in v0
            img = bool(p0.get("images"))
            title = (p0.get("title") or "")[:55]
            print(
                f"[ACIK [OK]] {name} ({cat}) | {ep.split('?')[0]} | "
                f"price={bool(price)} avail={avail} img={img} | ornek: {title} (${price})"
            )
            return
        except Exception as e:
            last_err = str(e)[:60]
    print(f"[KAPALI/YOK] {name} ({cat}) | {last_err}")


def test_bestbuy_queries() -> None:
    print("\n=== BEST BUY CANADA API KAPSAM TESTI ($0) ===")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for q in ("Breville espresso", "DeLonghi espresso", "Fellow coffee", "Dyson", "Shark", "Garmin"):
        url = f"https://www.bestbuy.ca/api/v2/json/search?query={requests.utils.quote(q)}&pageSize=10"
        try:
            r = requests.get(url, headers=headers, timeout=12)
            if r.status_code == 200:
                data = r.json()
                total = data.get("total", 0)
                print(f"[ACIK [OK]] Best Buy CA '{q}' -> {total} urun")
            else:
                print(f"[KAPALI] Best Buy CA '{q}' -> HTTP {r.status_code}")
        except Exception as e:
            print(f"[HATA] Best Buy CA '{q}' -> {str(e)[:60]}")


if __name__ == "__main__":
    print("=== LOONPRICE FAZ 2 ACIK KANADA MAGAZA KESIF TESTI (SADECE OKUMA / $0) ===")
    for name, cat, base_url in CANDIDATES:
        test_shopify(name, cat, base_url)
    test_bestbuy_queries()
