import json
import re
import time
import urllib.request
from collections import defaultdict

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

KBEAUTY_STORES = [
    ("Mikaela Beauty", "https://www.mikaela-beauty.com", "/products.json"),
    ("Sukoshi Mart", "https://sukoshimart.com", "/products.json"),
    ("Kiyoko Beauty", "https://kiyokobeauty.com", "/collections/all/products.json"),
]

COFFEE_STORES = [
    ("Eight Ounce Coffee", "https://eightouncecoffee.ca", "/products.json"),
    ("Whole Latte Love CA", "https://www.wholelattelove.ca", "/products.json"),
    ("ECS Coffee", "https://ecscoffee.com", "/collections/all/products.json"),
]

SKIP_WORDS = re.compile(
    r"\b("
    r"refurbished|open box|used|bundle|value set|gift set|duo|trio|kit|mini|travel size|sample|warehouse sale|damaged|gift card|"
    r"part|parts|gasket|o-ring|filter pack|replacement|assembly|display assembly|burr|burrs|hopper|gearbox|motor|board|pcb|valve|switch|"
    r"screw|seal|spring|cable|hose|tube|clamp|ring|knob|lever|handle|lid|cap replacement|bracket|plate|sensor|thermostat|heating element|"
    r"drain|tray|spout|adapter|shim|washer|bushing|bearing|collar|holder|stand only|decal|sticker|manual|voucher"
    r")\b",
    re.I,
)

KBEAUTY_BRANDS = sorted([
    "beauty of joseon", "la roche-posay", "la roche posay", "haruharu wonder",
    "skin1004", "skin 1004", "round lab", "isntree", "dr. g", "dr.g", "dr. althea",
    "dr. jart", "dr.jart", "goodal", "rom&nd", "romand", "peripera", "clio", "etude",
    "innisfree", "laneige", "sulwhasoo", "mediheal", "medicube", "cosrx", "torriden",
    "anua", "mixsoon", "numbuzin", "tocobo", "ma:nyo", "manyo", "klairs", "dear klairs",
    "pyunkang yul", "some by mi", "heimish", "banila co", "i'm from", "im from",
    "axis-y", "axis y", "purito", "illiyoon", "aestura", "biodance", "d'alba", "dalba",
    "tirtir", "abib", "kose", "shiseido", "hada labo", "biore", "rohto", "melano cc",
    "canmake", "anessa", "vt", "vt cosmetics", "fino", "tsubaki", "cerave", "cetaphil",
    "neutrogena", "bioderma", "the ordinary", "aveeno", "vichy", "garnier",
], key=len, reverse=True)

COFFEE_BRANDS = sorted([
    "technivorm", "moccamaster", "la marzocco", "rancilio", "rocket espresso", "rocket",
    "profitec", "ecm", "lelit", "gaggia", "breville", "de'longhi", "delonghi", "baratza",
    "fellow", "eureka", "acaia", "timemore", "hario", "chemex", "aeropress", "kalita",
    "kinto", "origami", "ceado", "df64", "turin", "varia", "flair", "cafelat", "bambino",
    "zassenhaus", "comandante", "1zpresso", "normcore", "ikape", "stagg", "bonavita",
    "oxo", "bodum", "bialetti", "ember", "espro", "kruve", "boon",
], key=len, reverse=True)


def fetch_shopify_catalog(name, base_url, endpoint="/products.json", max_pages=15):
    products = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}{endpoint}?limit=250&page={page}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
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
        time.sleep(0.9)
    print(f"  -> {name}: {len(products)} urun indirildi (yalnizca bellege)")
    return products


def detect_brand(vendor, title, brand_list):
    hay = f"{vendor} {title}".lower()
    for b in brand_list:
        if re.search(r"(?<![a-z0-9])" + re.escape(b.lower()) + r"(?![a-z0-9])", hay):
            norm = b.lower().replace("-", " ").replace("'", "").replace(".", "").replace(":", "").strip()
            aliases = {
                "skin 1004": "skin1004",
                "romand": "rom&nd",
                "dear klairs": "klairs",
                "vt cosmetics": "vt",
                "de longhi": "delonghi",
                "technivorm": "moccamaster",
                "rocket espresso": "rocket",
                "im from": "i'm from",
                "axis y": "axis-y",
                "la roche posay": "la roche-posay",
            }
            return aliases.get(norm, norm)
    return None


def extract_size_key(text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|g|oz|l|pcs|pc|sheets|pads|ea)\b", text.lower())
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "l":
        val *= 1000
        unit = "ml"
    elif unit in ("pc", "ea"):
        unit = "pcs"
    val_str = str(int(val)) if val.is_integer() else f"{val:.1f}"
    return f"{val_str}{unit}"


def normalize_kbeauty_key(vendor, title, vtitle):
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None
    brand = detect_brand(vendor, full, KBEAUTY_BRANDS)
    if not brand:
        return None
    size_key = extract_size_key(full)
    t = full.lower().replace(brand, " ")
    t = re.sub(r"\d+(?:\.\d+)?\s*(ml|g|oz|l|pcs|pc|sheets|pads|ea)\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {
        "the", "and", "for", "with", "of", "in", "by", "new", "edition", "limited",
        "spf", "pa", "free", "korea", "korean", "japan", "japanese", "skincare",
        "cosmetics", "default", "title", "refill", "size", "single", "box", "tube",
        "jar", "bottle", "pump", "version", "ver", "renewal", "upgraded", "formula",
    }
    tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
    if len(tokens) < 2:
        return None
    return f"{brand}|{' '.join(tokens[:6])}|{size_key or 'nosize'}"


def normalize_coffee_key(vendor, title, vtitle):
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None
    brand = detect_brand(vendor, full, COFFEE_BRANDS)
    if not brand:
        return None
    t = full.lower().replace(brand, " ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {
        "the", "and", "for", "with", "of", "in", "by", "coffee", "espresso",
        "machine", "electric", "black", "white", "silver", "stainless", "steel",
        "matte", "gloss", "brushed", "edition", "default", "title", "120v", "110v", "ca",
    }
    tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
    if len(tokens) < 2:
        return None
    return f"{brand}|{' '.join(tokens[:5])}"


def analyze_cluster(label, stores, key_fn):
    print(f"\n=== {label} ===")
    by_key = defaultdict(dict)
    for store_name, base_url, endpoint in stores:
        catalog = fetch_shopify_catalog(store_name, base_url, endpoint)
        for p in catalog:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            handle = p.get("handle") or ""
            for v in (p.get("variants") or []):
                try:
                    price = float(v.get("price") or "0")
                except ValueError:
                    continue
                if price <= 1.5:
                    continue
                avail = bool(v.get("available"))
                vtitle = v.get("title") or ""
                if vtitle == "Default Title":
                    vtitle = ""
                key = key_fn(vendor, title, vtitle)
                if not key:
                    continue
                entry = {
                    "store": store_name,
                    "title": f"{title}" + (f" ({vtitle})" if vtitle else ""),
                    "brand": vendor,
                    "price": price,
                    "in_stock": avail,
                    "url": f"{base_url}/products/{handle}",
                }
                prev = by_key[key].get(store_name)
                if prev is None or (avail and not prev["in_stock"]) or (avail == prev["in_stock"] and price < prev["price"]):
                    by_key[key][store_name] = entry

    clean_2 = {}
    clean_3 = {}
    rejected_ratio = 0
    for k, store_map in by_key.items():
        if len(store_map) < 2:
            continue
        prices = [e["price"] for e in store_map.values()]
        if max(prices) / max(min(prices), 0.01) > 1.85:
            rejected_ratio += 1
            continue
        clean_2[k] = store_map
        if len(store_map) >= 3:
            clean_3[k] = store_map

    print(f"Temiz eslesen urun (2+ magaza): {len(clean_2)}  (fiyat farki guvenlik filtresiyle elenen: {rejected_ratio})")
    print(f"Temiz eslesen urun (3 magaza):  {len(clean_3)}")

    print("\n--- ORNEK 12 TEMIZ ESLESME (MANUEL DOGRULAMA ICIN) ---")
    shown = 0
    pool = list(clean_3.items()) + [kv for kv in clean_2.items() if kv[0] not in clean_3]
    for k, store_map in sorted(pool, key=lambda kv: (-len(kv[1]), -(max(e["price"] for e in kv[1].values()) - min(e["price"] for e in kv[1].values())))):
        if shown >= 12:
            break
        prices = [e["price"] for e in store_map.values()]
        spread = max(prices) - min(prices)
        print(f"KEY: {k} (Fark: ${spread:.2f} CAD)")
        for s_name, e in sorted(store_map.items(), key=lambda kv: kv[1]["price"]):
            st = "STOKTA" if e["in_stock"] else "YOK"
            print(f"  - {s_name}: ${e['price']:.2f} CAD [{st}] | {e['title'][:70]}")
        shown += 1


def main():
    print("=== LOONPRICE URUN ESLESME TESTI v2 ($0 / DB DEGISIKLIGI YOK) ===")
    analyze_cluster("K-BEAUTY / SKINCARE CLUSTER (3 MAGAZA)", KBEAUTY_STORES, normalize_kbeauty_key)
    analyze_cluster("COFFEE & APPLIANCES CLUSTER (3 MAGAZA)", COFFEE_STORES, normalize_coffee_key)


if __name__ == "__main__":
    main()
