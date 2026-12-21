import json
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = (
    "Mozilla/5.0 (compatible; LoonPriceBot/1.0; +https://www.loonprice.com)"
)

SHOPIFY_CANDIDATES = [
    ("Healthy Planet Canada", "beauty-wellness", "https://www.healthyplanetcanada.com/products.json?limit=5"),
    ("NaturaMarket", "beauty-wellness", "https://naturamarket.ca/products.json?limit=5"),
    ("Mikaela Beauty", "beauty-skincare", "https://www.mikaela-beauty.com/products.json?limit=5"),
    ("Sukoshi Mart", "beauty-skincare", "https://sukoshimart.com/products.json?limit=5"),
    ("The Detox Market CA", "beauty-skincare", "https://www.thedetoxmarket.ca/products.json?limit=5"),
    ("Kiyoko Beauty", "beauty-skincare", "https://kiyokobeauty.com/products.json?limit=5"),
    ("BeautySense CA", "beauty-skincare", "https://www.beautysense.ca/products.json?limit=5"),
    ("Socialite Beauty", "beauty-skincare", "https://www.socialitebeauty.ca/products.json?limit=5"),
    ("iDrinkCoffee.com", "coffee-appliances", "https://idrinkcoffee.com/products.json?limit=5"),
    ("ECS Coffee", "coffee-appliances", "https://ecscoffee.com/products.json?limit=5"),
    ("Eight Ounce Coffee", "coffee-appliances", "https://eightouncecoffee.ca/products.json?limit=5"),
    ("Whole Latte Love CA", "coffee-appliances", "https://www.wholelattelove.ca/products.json?limit=5"),
    ("Kitchen Stuff Plus", "coffee-appliances", "https://www.kitchenstuffplus.com/products.json?limit=5"),
    ("Running Room CA", "outdoor-fitness", "https://ca.shop.runningroom.com/products.json?limit=5"),
    ("Valhalla Pure (VPO)", "outdoor-fitness", "https://vpo.ca/products.json?limit=5"),
    ("Altitude Sports", "outdoor-fitness", "https://www.altitude-sports.com/products.json?limit=5"),
    ("MEC", "outdoor-fitness", "https://www.mec.ca/products.json?limit=5"),
]


def fetch_json(url, timeout=15, extra_headers=None):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "en-CA,en;q=0.9",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = resp.getcode()
        raw = resp.read().decode("utf-8", errors="replace")
        return status, json.loads(raw)


def test_shopify_store(name, category, url):
    result = {
        "name": name,
        "category": category,
        "url": url,
        "status": None,
        "ok": False,
        "count": 0,
        "has_price": False,
        "has_sku": False,
        "has_barcode": False,
        "has_availability": False,
        "has_image": False,
        "sample_title": "",
        "sample_vendor": "",
        "sample_price": "",
        "error": "",
    }
    try:
        status, data = fetch_json(url)
        result["status"] = status
        products = data.get("products") if isinstance(data, dict) else None
        if not isinstance(products, list) or len(products) == 0:
            result["error"] = "JSON valid ama 'products' listesi bos"
            return result

        result["count"] = len(products)
        p0 = products[0]
        variants = p0.get("variants") or []
        v0 = variants[0] if variants else {}

        result["has_price"] = any(
            (v.get("price") not in (None, "", "0.00"))
            for p in products
            for v in (p.get("variants") or [])
        )
        result["has_sku"] = any(
            bool((v.get("sku") or "").strip())
            for p in products
            for v in (p.get("variants") or [])
        )
        result["has_barcode"] = any(
            bool((v.get("barcode") or "").strip())
            for p in products
            for v in (p.get("variants") or [])
        )
        result["has_availability"] = any(
            isinstance(v.get("available"), bool)
            for p in products
            for v in (p.get("variants") or [])
        )
        result["has_image"] = any(bool(p.get("images")) for p in products)
        result["sample_title"] = str(p0.get("title") or "")[:65]
        result["sample_vendor"] = str(p0.get("vendor") or "")[:30]
        result["sample_price"] = str(v0.get("price") or "")
        result["ok"] = result["has_price"]
        return result
    except urllib.error.HTTPError as e:
        result["status"] = e.code
        result["error"] = f"HTTP {e.code}"
    except Exception as e:
        result["error"] = str(e)[:80]
    return result


def test_bestbuy_coffee_api():
    query = urllib.parse.quote("Breville espresso")
    url = f"https://www.bestbuy.ca/api/v2/json/search?categoryid=&currentRegion=ON&include=facets%2C%20redirects&lang=en-CA&page=1&pageSize=5&path=&query={query}&exp=&sortBy=relevance&sortDir=desc"
    try:
        status, data = fetch_json(
            url,
            extra_headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.bestbuy.ca/en-ca",
            },
        )
        prods = data.get("products") or []
        print("\n=== BEST BUY CANADA (COFFEE API KONTROL) ===")
        print(f"HTTP {status} | Bulunan: {len(prods)} / Toplam eslesme: {data.get('total', '?')}")
        for p in prods[:3]:
            print(
                f"  - {p.get('name', '')[:60]} | ${p.get('salePrice')} CAD | "
                f"SKU: {p.get('sku')} | Model: {p.get('modelNumber') or 'yok'}"
            )
    except Exception as e:
        print(f"\n=== BEST BUY CANADA (COFFEE API KONTROL) HATA: {e} ===")


def main():
    print("=== LOONPRICE ACIK KANADA MAGAZA KESIF TESTI (SADECE OKUMA / DB DEGISIKLIGI YOK) ===")
    results = []
    for name, category, url in SHOPIFY_CANDIDATES:
        r = test_shopify_store(name, category, url)
        results.append(r)
        badge = "ACIK [OK]" if r["ok"] else "KAPALI/YOK"
        print(
            f"[{badge}] {r['name']} ({r['category']}) | HTTP {r['status']} | "
            f"price={r['has_price']} sku={r['has_sku']} barcode={r['has_barcode']} "
            f"avail={r['has_availability']} img={r['has_image']} | "
            f"{('ornek: ' + r['sample_vendor'] + ' - ' + r['sample_title'] + ' ($' + r['sample_price'] + ')') if r['ok'] else r['error']}"
        )
        time.sleep(0.5)

    ok_stores = [r for r in results if r["ok"]]
    print("\n=== OZET ===")
    print(f"Test edilen Shopify/JSON aday magaza: {len(results)}")
    print(f"100% acik ve fiyat donen ($0 API): {len(ok_stores)}")
    for r in ok_stores:
        flags = []
        if r["has_sku"]:
            flags.append("SKU")
        if r["has_barcode"]:
            flags.append("BARCODE")
        if r["has_availability"]:
            flags.append("STOK")
        print(f"  + {r['name']} [{r['category']}] ({', '.join(flags) or 'sadece fiyat'})")

    test_bestbuy_coffee_api()


if __name__ == "__main__":
    main()
