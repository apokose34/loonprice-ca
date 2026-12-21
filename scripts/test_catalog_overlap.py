import json
import re
import time
import urllib.request
from collections import defaultdict

USER_AGENT = "Mozilla/5.0 (compatible; LoonPriceBot/1.0; +https://www.loonprice.com)"

KBEAUTY_STORES = [
    ("Mikaela Beauty", "https://www.mikaela-beauty.com"),
    ("Sukoshi Mart", "https://sukoshimart.com"),
    ("Kiyoko Beauty", "https://kiyokobeauty.com"),
]

COFFEE_STORES = [
    ("ECS Coffee", "https://ecscoffee.com"),
    ("Eight Ounce Coffee", "https://eightouncecoffee.ca"),
    ("Whole Latte Love CA", "https://www.wholelattelove.ca"),
]


def fetch_shopify_catalog(name, base_url, max_pages=15):
    products = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}/products.json?limit=250&page={page}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as e:
            print(f"  [!] {name} page {page} hata: {e}")
            break
        batch = data.get("products") or []
        if not batch:
            break
        products.extend(batch)
        if len(batch) < 250:
            break
        time.sleep(0.35)
    print(f"  -> {name}: {len(products)} urun indirildi (yalnizca bellege)")
    return products


def normalize_brand(b):
    b = (b or "").lower().strip()
    b = re.sub(r"[^a-z0-9]+", " ", b).strip()
    aliases = {
        "beauty of joseon": "beauty of joseon",
        "boj": "beauty of joseon",
        "round lab": "round lab",
        "skin1004": "skin1004",
        "skin 1004": "skin1004",
        "cosrx": "cosrx",
        "torriden": "torriden",
        "anua": "anua",
        "haruharu wonder": "haruharu wonder",
        "haruharu": "haruharu wonder",
        "breville": "breville",
        "sage": "breville",
        "fellow": "fellow",
        "baratza": "baratza",
        "de longhi": "delonghi",
        "delonghi": "delonghi",
        "gaggia": "gaggia",
        "rancilio": "rancilio",
        "lelit": "lelit",
        "eureka": "eureka",
        "acaia": "acaia",
        "hario": "hario",
        "chemex": "chemex",
        "aeropress": "aeropress",
        "moccamaster": "moccamaster",
        "technivorm": "moccamaster",
    }
    return aliases.get(b, b)


SKIP_WORDS = re.compile(
    r"\b(refurbished|open box|used|bundle|set|duo|kit|mini|travel size|sample|warehouse sale|damaged|gift card|part|gasket|o-ring|filter pack|replacement)\b",
    re.I,
)


def extract_size_key(text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|g|oz|l)\b", text.lower())
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "l":
        val *= 1000
        unit = "ml"
    val_str = str(int(val)) if val.is_integer() else f"{val:.1f}"
    return f"{val_str}{unit}"


def normalize_kbeauty_key(vendor, title, variant_title):
    full = f"{title} {variant_title or ''}"
    if SKIP_WORDS.search(full):
        return None
    brand = normalize_brand(vendor)
    if not brand:
        return None
    size_key = extract_size_key(full)
    t = title.lower().replace(brand, " ")
    t = re.sub(r"\d+(?:\.\d+)?\s*(ml|g|oz|l)\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {"the", "and", "for", "with", "of", "in", "by", "new", "edition", "limited", "pcs", "pc", "pack"}
    tokens = [w for w in t.split() if len(w) > 1 and w not in stop]
    if len(tokens) < 2:
        return None
    core = " ".join(sorted(set(tokens))[:5])
    return f"{brand}|{core}|{size_key or 'nosize'}"


def normalize_coffee_key(vendor, title, sku):
    if SKIP_WORDS.search(title):
        return None
    brand = normalize_brand(vendor)
    candidates = re.findall(r"\b([A-Z]{2,6}[- ]?\d{2,5}[A-Z0-9]{0,4})\b", (sku or "") + " " + title.upper())
    model_hits = [re.sub(r"[- ]", "", c) for c in candidates if len(re.sub(r"[- ]", "", c)) >= 5]
    if model_hits and brand:
        return f"MODEL|{brand}|{model_hits[0]}"
    t = title.lower().replace(brand, " ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {"the", "and", "for", "with", "coffee", "espresso", "machine", "electric", "black", "white", "silver", "stainless", "steel"}
    tokens = [w for w in t.split() if len(w) > 1 and w not in stop]
    if len(tokens) < 2:
        return None
    return f"TITLE|{brand}|{' '.join(sorted(set(tokens))[:4])}"


def analyze_cluster(label, stores, key_fn):
    print(f"\n=== {label} ===")
    by_key = defaultdict(dict)
    for store_name, base_url in stores:
        catalog = fetch_shopify_catalog(store_name, base_url)
        for p in catalog:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            handle = p.get("handle") or ""
            for v in (p.get("variants") or []):
                try:
                    price = float(v.get("price") or "0")
                except ValueError:
                    continue
                if price <= 1:
                    continue
                avail = bool(v.get("available"))
                vtitle = v.get("title") or ""
                if vtitle == "Default Title":
                    vtitle = ""
                if label.startswith("K-BEAUTY"):
                    key = key_fn(vendor, title, vtitle)
                else:
                    key = key_fn(vendor, title, v.get("sku") or "")
                if not key:
                    continue
                entry = {
                    "store": store_name,
                    "title": f"{title}" + (f" ({vtitle})" if vtitle else ""),
                    "brand": vendor,
                    "price": price,
                    "in_stock": avail,
                    "sku": v.get("sku") or "",
                    "url": f"{base_url}/products/{handle}",
                }
                prev = by_key[key].get(store_name)
                if prev is None or (avail and not prev["in_stock"]) or (avail == prev["in_stock"] and price < prev["price"]):
                    by_key[key][store_name] = entry

    multi_2 = {k: v for k, v in by_key.items() if len(v) >= 2}
    multi_3 = {k: v for k, v in by_key.items() if len(v) >= 3}
    print(f"Eslesen urun (2+ magaza): {len(multi_2)}")
    print(f"Eslesen urun (3 magaza):  {len(multi_3)}")

    print("\n--- ORNEK 8 ESLESME (MANUEL DOGRULAMA ICIN) ---")
    shown = 0
    for k, store_map in sorted((multi_3 or multi_2).items(), key=lambda kv: -len(kv[1])):
        if shown >= 8:
            break
        prices = [e["price"] for e in store_map.values()]
        spread = max(prices) - min(prices)
        print(f"KEY: {k} (Fark: ${spread:.2f} CAD)")
        for s_name, e in sorted(store_map.items(), key=lambda kv: kv[1]["price"]):
            st = "STOKTA" if e["in_stock"] else "YOK"
            print(f"  - {s_name}: ${e['price']:.2f} CAD [{st}] | {e['title'][:65]}")
        shown += 1


def main():
    print("=== LOONPRICE URUN ESLESME & KATALOG BUYUKLUGU ANALIZI ($0 / DB DEGISIKLIGI YOK) ===")
    analyze_cluster("K-BEAUTY / SKINCARE CLUSTER (3 MAGAZA)", KBEAUTY_STORES, normalize_kbeauty_key)
    analyze_cluster("COFFEE & APPLIANCES CLUSTER (3 MAGAZA)", COFFEE_STORES, normalize_coffee_key)


if __name__ == "__main__":
    main()
