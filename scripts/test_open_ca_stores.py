"""
LoonPrice.com - Faz 3 Katalog Cesitlendirme Kesif Testi (SADECE OKUMA / $0)
==========================================================================
Sadece Python standart kutuphanesini kullanir (ek paket gerekmez).
Veritabanina HIC dokunmaz.
K-Beauty disindaki 4 kategori icin acik Kanada magazalarini ve
Best Buy Canada API kapsamini test eder.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

CANDIDATES = [
    # 1. Coffee & Kitchen Appliances (Mevcut 6 kahve magazasina ek)
    ("Espresso Dolce CA", "home-coffee-appliances", "https://espressodolce.ca"),
    ("Espresso Canada", "home-coffee-appliances", "https://espressocanada.com"),
    ("Coffee Warehouse CA", "home-coffee-appliances", "https://coffeewarehouse.ca"),
    # 2. Vitamins & Supplements (Kanada yuksek hacimli yeni dikey)
    ("Lifestyle Markets CA", "vitamins-supplements", "https://lifestylemarkets.com"),
    ("Village Vitamin Store CA", "vitamins-supplements", "https://villagevitaminstore.ca"),
    ("Top Nutrition & Fitness CA", "vitamins-supplements", "https://topnutritionandfitness.com"),
    ("Webber Naturals CA", "vitamins-supplements", "https://webbernaturals.com"),
    ("Natural Vitamin Direct CA", "vitamins-supplements", "https://natvd.myshopify.com"),
    # 3. Outdoor & Fitness (Skiis & Biikes + Monod Sports yanina ek)
    ("Chateau Mountain Sports CA", "outdoor-fitness", "https://chateaumountainsports.com"),
    ("Sunshine & Ski CA", "outdoor-fitness", "https://sunshineandski.com"),
    ("The Outfitters CA", "outdoor-fitness", "https://theoutfitters.nf.ca"),
    ("The Trail Runner Store CA", "outdoor-fitness", "https://www.trailrunnerstore.com"),
    ("Sojourn Outdoors CA", "outdoor-fitness", "https://sojournoutdoors.com"),
    # 4. Pet Food & Supplies (Orijen, Acana, Royal Canin - yuksek sepet)
    ("PetMax CA", "pet-supplies", "https://www.petmax.ca"),
    ("Juicy Pet CA", "pet-supplies", "https://juicypet.ca"),
    ("Pet Cuisine CA", "pet-supplies", "https://petcuisine.ca"),
    ("Pawparazzi Pet CA", "pet-supplies", "https://pawparazzipet.ca"),
]


def fetch_json(url: str, timeout: int = 12):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))


def test_shopify(name: str, cat: str, base_url: str) -> None:
    last_err = "bilinmiyor"
    for ep in ("/products.json?limit=5", "/collections/all/products.json?limit=5"):
        url = f"{base_url}{ep}"
        try:
            status, data = fetch_json(url)
            if status != 200:
                last_err = f"HTTP {status}"
                continue
            prods = data.get("products") or []
            if not prods:
                last_err = "bos liste"
                continue
            p0 = prods[0]
            v0 = (p0.get("variants") or [{}])[0]
            price = v0.get("price")
            avail = "available" in v0
            img = bool(p0.get("images"))
            title = (p0.get("title") or "")[:50]
            print(
                f"[ACIK [OK]] {name} ({cat}) | {ep.split('?')[0]} | "
                f"price={bool(price)} avail={avail} img={img} | ornek: {title} (${price})"
            )
            return
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
        except Exception as e:
            last_err = str(e)[:60]
    print(f"[KAPALI/YOK] {name} ({cat}) | {last_err}")


def test_bestbuy_queries() -> None:
    print("\n=== BEST BUY CANADA API CESITLENDIRME TESTI ($0) ===")
    queries = (
        "Breville",
        "DeLonghi",
        "Fellow",
        "KitchenAid",
        "Vitamix",
        "Oral-B",
        "Braun",
        "Philips Sonicare",
    )
    for q in queries:
        url = f"https://www.bestbuy.ca/api/v2/json/search?query={urllib.parse.quote(q)}&pageSize=10"
        try:
            status, data = fetch_json(url)
            if status == 200:
                total = data.get("total", 0)
                print(f"[ACIK [OK]] Best Buy CA '{q}' -> {total} urun")
            else:
                print(f"[KAPALI] Best Buy CA '{q}' -> HTTP {status}")
        except urllib.error.HTTPError as e:
            print(f"[KAPALI] Best Buy CA '{q}' -> HTTP {e.code}")
        except Exception as e:
            print(f"[HATA] Best Buy CA '{q}' -> {str(e)[:60]}")


if __name__ == "__main__":
    print("=== LOONPRICE FAZ 3 KATALOG CESITLENDIRME KESIF TESTI ($0 / DB YOK) ===")
    for name, cat, base_url in CANDIDATES:
        test_shopify(name, cat, base_url)
    test_bestbuy_queries()
