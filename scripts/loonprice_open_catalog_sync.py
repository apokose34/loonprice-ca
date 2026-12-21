"""
LoonPrice.com - Open Canadian Catalog & Daily Price Sync ($0 API, Phase 2)
==========================================================================
Downloads live catalogs from 13 verified open Canadian Shopify stores:
  - K-Beauty / Skincare (7): Mikaela Beauty, Sukoshi Mart, Kiyoko Beauty,
    PinknBlossom, The KShop, Skin.to, Oceanbuy
  - Coffee & Appliances (6): Eight Ounce Coffee, Whole Latte Love CA,
    ECS Coffee, Coffee Addicts CA, Consiglio's Kitchenware, Espresso Planet

Strict quality guards:
  - Rejects refurbished, bundles, kits, minis, samples, refills, and spare parts
  - Detects canonical brand from vendor + title (handles internal vendor codes like VC-B001)
  - Extracts normalized size (mL / g / unit)
  - Enforces exact color matching on coffee machines/appliances (no Black vs Stainless mixups)
  - Preserves exact Shopify ?variant=<id> URLs for multi-variant products
  - Rejects any cross-store match where max_price / min_price > 1.85
  - Upserts only 2+ store verified matches and records 1 daily price_history row per listing
"""

import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

import requests

raw_url = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
if raw_url.endswith("/rest/v1"):
    raw_url = raw_url[:-8]
if raw_url and not raw_url.startswith(("http://", "https://")):
    raw_url = f"https://{raw_url}"

SUPABASE_URL = raw_url.rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip().strip('"').strip("'")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

CLUSTERS = [
    {
        "label": "K-Beauty & Skincare",
        "category_slug": "beauty-skincare",
        "mode": "kbeauty",
        "stores": [
            ("mikaela-beauty", "Mikaela Beauty", "https://www.mikaela-beauty.com", "/products.json"),
            ("sukoshi-mart", "Sukoshi Mart", "https://sukoshimart.com", "/products.json"),
            ("kiyoko-beauty", "Kiyoko Beauty", "https://kiyokobeauty.com", "/collections/all/products.json"),
            ("pinknblossom", "PinknBlossom", "https://pinknblossom.com", "/products.json"),
            ("the-kshop", "The KShop", "https://thekshop.ca", "/products.json"),
            ("skin-to", "Skin.to", "https://skin.to", "/products.json"),
            ("oceanbuy", "Oceanbuy", "https://oceanbuy.ca", "/products.json"),
        ],
    },
    {
        "label": "Coffee & Home Appliances",
        "category_slug": "home-coffee-appliances",
        "mode": "coffee",
        "stores": [
            ("eight-ounce-coffee", "Eight Ounce Coffee", "https://eightouncecoffee.ca", "/products.json"),
            ("whole-latte-love-ca", "Whole Latte Love CA", "https://www.wholelattelove.ca", "/products.json"),
            ("ecs-coffee", "ECS Coffee", "https://ecscoffee.com", "/collections/all/products.json"),
            ("coffee-addicts-ca", "Coffee Addicts CA", "https://coffeeaddicts.ca", "/products.json"),
            ("consiglios-kitchenware", "Consiglio's Kitchenware", "https://www.consiglioskitchenware.com", "/products.json"),
            ("espresso-planet", "Espresso Planet", "https://www.espressoplanet.com", "/products.json"),
        ],
    },
]

SKIP_WORDS = re.compile(
    r"\b("
    r"refurbished|open box|used|bundle|value set|gift set|duo|trio|kit|mini|travel size|sample|warehouse sale|damaged|gift card|"
    r"refill|refills|"
    r"part|parts|gasket|o-ring|filter pack|replacement|assembly|display assembly|burr|burrs|hopper|gearbox|motor|board|pcb|valve|switch|"
    r"screw|seal|spring|cable|hose|tube|clamp|ring|knob|lever|handle|lid|cap replacement|bracket|plate|sensor|thermostat|heating element|"
    r"drain|tray|spout|adapter|shim|washer|bushing|bearing|collar|holder|stand only|decal|sticker|manual|voucher"
    r")\b",
    re.I,
)

KBEAUTY_BRANDS = sorted(
    [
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
        "mary&may", "mary & may", "sungboon editor", "k-secret", "ksecret", "skin&lab",
        "benton", "neogen", "etude house", "missha", "holika holika", "nature republic",
        "the face shop", "tony moly", "tonymoly", "celimax", "eqqualberry", "centellian24",
        "ongredients", "beplain", "s.nature", "snature", "dr. ceuracle", "dr ceuracle",
        "rovectin", "real barrier", "zeroid", "pcalm",
    ],
    key=len,
    reverse=True,
)

COFFEE_BRANDS = sorted(
    [
        "technivorm", "moccamaster", "la marzocco", "rancilio", "rocket espresso", "rocket",
        "profitec", "ecm", "lelit", "gaggia", "breville", "de'longhi", "delonghi", "baratza",
        "fellow", "eureka", "acaia", "timemore", "hario", "chemex", "aeropress", "kalita",
        "kinto", "origami", "ceado", "df64", "turin", "varia", "flair", "cafelat", "bambino",
        "zassenhaus", "comandante", "1zpresso", "normcore", "ikape", "stagg", "bonavita",
        "oxo", "bodum", "bialetti", "ember", "espro", "kruve", "boon", "jura", "saeco",
        "philips", "smeg", "kitchenaid", "le creuset", "staub", "zwilling", "vitamix",
        "mazzer", "bezzera", "quick mill", "ascaso", "la pavoni", "mahlkonig", "anfim",
        "urnex", "cafiza", "puly", "brita", "bwt", "miicoffee",
    ],
    key=len,
    reverse=True,
)

BRAND_DISPLAY = {
    "skin1004": "SKIN1004",
    "cosrx": "COSRX",
    "dr althea": "Dr. Althea",
    "dr jart": "Dr. Jart+",
    "dr g": "Dr. G",
    "dr. ceuracle": "Dr. Ceuracle",
    "i'm from": "I'm From",
    "axis-y": "AXIS-Y",
    "la roche-posay": "La Roche-Posay",
    "rom&nd": "rom&nd",
    "vt": "VT Cosmetics",
    "d'alba": "d'Alba",
    "mary&may": "Mary&May",
    "k-secret": "K-SECRET",
    "skin&lab": "SKIN&LAB",
    "s.nature": "S.NATURE",
    "tirtir": "TIRTIR",
    "delonghi": "De'Longhi",
    "aeropress": "AeroPress",
    "moccamaster": "Moccamaster",
    "df64": "DF64",
    "1zpresso": "1Zpresso",
    "oxo": "OXO",
    "ecm": "ECM",
    "bwt": "BWT",
    "kitchenaid": "KitchenAid",
    "le creuset": "Le Creuset",
    "miicoffee": "MiiCoffee",
}


def sb_headers(prefer: str = "return=minimal") -> dict[str, str]:
    h = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    if not SUPABASE_KEY.startswith("sb_"):
        h["Authorization"] = f"Bearer {SUPABASE_KEY}"
    return h


def sb_get(path: str) -> Any:
    resp = requests.get(f"{SUPABASE_URL}/rest/v1/{path}", headers=sb_headers("return=representation"), timeout=25)
    resp.raise_for_status()
    return resp.json()


def sb_upsert(table: str, rows: list[dict[str, Any]], on_conflict: str, returning: bool = False) -> list[dict[str, Any]]:
    if not rows:
        return []
    prefer = (
        f"resolution=merge-duplicates,return={'representation' if returning else 'minimal'}"
    )
    out: list[dict[str, Any]] = []
    chunk_size = 100
    for i in range(0, len(rows), chunk_size):
        chunk = rows[i : i + chunk_size]
        resp = requests.post(
            f"{SUPABASE_URL}/rest/v1/{table}?on_conflict={on_conflict}",
            headers=sb_headers(prefer),
            json=chunk,
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(f"Supabase upsert {table} failed ({resp.status_code}): {resp.text[:400]}")
        if returning:
            out.extend(resp.json())
    return out


def fetch_shopify_catalog(name: str, base_url: str, endpoint: str, max_pages: int = 16) -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for page in range(1, max_pages + 1):
        url = f"{base_url}{endpoint}?limit=250&page={page}"
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            if not resp.ok:
                print(f"  [!] {name} page {page} HTTP {resp.status_code}")
                break
            data = resp.json()
        except Exception as e:
            print(f"  [!] {name} page {page} hata: {e}")
            break
        batch = data.get("products") or []
        if not batch:
            break
        products.extend(batch)
        if len(batch) < 250:
            break
        time.sleep(0.5)
    print(f"  -> {name}: {len(products)} urun indirildi")
    return products


def detect_brand(vendor: str, title: str, brand_list: list[str]) -> Optional[str]:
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
                "mary & may": "mary&may",
                "ksecret": "k-secret",
                "tonymoly": "tony moly",
                "snature": "s.nature",
                "dr ceuracle": "dr. ceuracle",
            }
            return aliases.get(norm, norm)
    return None


def extract_size(text: str) -> tuple[Optional[float], str, str]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|g|oz|l)\b", text.lower())
    if not m:
        return None, "unit", "nosize"
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "l":
        val *= 1000.0
        unit_db = "mL"
    elif unit == "ml":
        unit_db = "mL"
    elif unit == "g":
        unit_db = "g"
    else:
        return val, "unit", f"{val:g}oz"
    val_str = str(int(val)) if val.is_integer() else f"{val:.1f}"
    return val, unit_db, f"{val_str}{unit_db.lower()}"


def slugify(text: str, max_len: int = 85) -> str:
    s = text.lower()
    s = s.replace("&", "and").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:max_len].strip("-")


def clean_display_name(brand_key: str, raw_title: str) -> str:
    t = re.sub(r"\s+", " ", (raw_title or "").strip())
    t = re.sub(r"^[A-Za-z0-9&'.\-\s]{2,25}\s*-\s+", "", t)
    t = re.sub(r"\bDefault Title\b", "", t, flags=re.I).strip(" -|/")
    if not t:
        t = raw_title.strip()
    return t[:140]


def make_match_key(mode: str, vendor: str, title: str, vtitle: str) -> Optional[tuple[str, str, Optional[float], str]]:
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None

    if mode == "kbeauty":
        brand = detect_brand(vendor, full, KBEAUTY_BRANDS)
        if not brand:
            return None
        size_val, size_unit, size_key = extract_size(full)
        t = full.lower().replace(brand, " ")
        t = re.sub(r"\d+(?:\.\d+)?\s*(ml|g|oz|l|pcs|pc|sheets|pads|ea)\b", " ", t)
        t = re.sub(r"[^a-z0-9]+", " ", t)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "new", "edition", "limited",
            "spf", "pa", "free", "korea", "korean", "japan", "japanese", "skincare",
            "cosmetics", "default", "title", "size", "single", "box", "tube", "jar",
            "bottle", "pump", "version", "ver", "renewal", "upgraded", "formula",
        }
        tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        key = f"{brand}|{' '.join(tokens[:6])}|{size_key}"
        return key, brand, size_val, size_unit

    brand = detect_brand(vendor, full, COFFEE_BRANDS)
    if not brand:
        return None
    t_low = full.lower()
    color_patterns = [
        ("stainless", r"\b(stainless\s*steel|brushed\s*steel|stainless|silver|chrome|inox)\b"),
        ("black", r"\b(matte\s*black|thunder\s*black|black|noir)\b"),
        ("white", r"\b(matte\s*white|polar\s*white|white|blanc)\b"),
        ("red", r"\b(cherry\s*red|red|crimson|burgundy|flame)\b"),
        ("grey", r"\b(industrial\s*gr[ae]y|gr[ae]y|charcoal|slate|graphite)\b"),
        ("blue", r"\b(blue|navy|cobalt|teal|turquoise|indigo)\b"),
        ("green", r"\b(green|olive|forest|sage|mint)\b"),
        ("yellow", r"\b(yellow|gold|brass|copper|bronze)\b"),
        ("pink", r"\b(pink|rose|coral)\b"),
        ("brown", r"\b(chocolate|brown|espresso\s*brown|walnut|oak|wood|tan|cocoa)\b"),
        ("beige", r"\b(beige|cream|sand|ivory)\b"),
    ]
    color_key = "nocolor"
    for cname, pat in color_patterns:
        if re.search(pat, t_low):
            color_key = cname
            break
    t = t_low.replace(brand, " ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {
        "the", "and", "for", "with", "of", "in", "by", "coffee", "espresso",
        "machine", "electric", "black", "white", "silver", "stainless", "steel",
        "chrome", "inox", "red", "cherry", "grey", "gray", "industrial", "blue",
        "green", "yellow", "pink", "beige", "cream", "thunder", "polar", "chocolate",
        "brown", "matte", "gloss", "brushed", "edition", "default", "title", "120v", "110v", "ca",
    }
    tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
    if len(tokens) < 2:
        return None
    key = f"{brand}|{' '.join(tokens[:5])}|{color_key}"
    return key, brand, 1.0, "unit"


def record_daily_history(listing_ids_and_prices: list[tuple[str, float]]) -> int:
    if not listing_ids_and_prices:
        return 0
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
    existing_ids: set[str] = set()
    all_ids = [lid for lid, _ in listing_ids_and_prices]
    for i in range(0, len(all_ids), 80):
        chunk = ",".join(all_ids[i : i + 80])
        rows = sb_get(
            f"price_history?select=listing_id&recorded_at=eq.{today_iso}&listing_id=in.({chunk})"
        )
        for r in rows:
            existing_ids.add(r["listing_id"])

    to_insert = [
        {"listing_id": lid, "price_cad": round(price, 2), "recorded_at": today_iso}
        for lid, price in listing_ids_and_prices
        if lid not in existing_ids
    ]
    if not to_insert:
        return 0
    for i in range(0, len(to_insert), 100):
        resp = requests.post(
            f"{SUPABASE_URL}/rest/v1/price_history",
            headers=sb_headers("return=minimal"),
            json=to_insert[i : i + 100],
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(f"price_history insert failed ({resp.status_code}): {resp.text[:300]}")
    return len(to_insert)


def sync_cluster(cluster: dict[str, Any], store_map_db: dict[str, dict[str, Any]], cat_map_db: dict[str, str]) -> None:
    print(f"\n=== {cluster['label']} ===")
    cat_id = cat_map_db.get(cluster["category_slug"])
    if not cat_id:
        print(f"  [!] Kategori bulunamadi: {cluster['category_slug']} — atlaniyor.")
        return

    by_key: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for store_slug, store_name, base_url, endpoint in cluster["stores"]:
        if store_slug not in store_map_db:
            print(f"  [!] Magaza Supabase'de yok: {store_slug} — atlaniyor.")
            continue
        catalog = fetch_shopify_catalog(store_name, base_url, endpoint)
        for p in catalog:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            handle = p.get("handle") or ""
            images = p.get("images") or []
            img_url = images[0].get("src") if images else None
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
                parsed = make_match_key(cluster["mode"], vendor, title, vtitle)
                if not parsed:
                    continue
                key, brand_key, size_val, size_unit = parsed
                entry = {
                    "store_slug": store_slug,
                    "store_name": store_name,
                    "brand_key": brand_key,
                    "brand_display": BRAND_DISPLAY.get(brand_key, brand_key.title()),
                    "title": f"{title}" + (f" ({vtitle})" if vtitle else ""),
                    "price": round(price, 2),
                    "in_stock": avail,
                    "sku": (v.get("sku") or "").strip()[:80] or None,
                    "url": (
                        f"{base_url}/products/{handle}?variant={v['id']}"
                        if v.get("id") and vtitle
                        else f"{base_url}/products/{handle}"
                    ),
                    "image_url": img_url,
                    "size_val": size_val,
                    "size_unit": size_unit,
                }
                prev = by_key[key].get(store_slug)
                if prev is None or (avail and not prev["in_stock"]) or (avail == prev["in_stock"] and price < prev["price"]):
                    by_key[key][store_slug] = entry

    matched: list[tuple[str, dict[str, dict[str, Any]]]] = []
    rejected_ratio = 0
    for k, smap in by_key.items():
        if len(smap) < 2:
            continue
        prices = [e["price"] for e in smap.values()]
        if max(prices) / max(min(prices), 0.01) > 1.85:
            rejected_ratio += 1
            continue
        matched.append((k, smap))

    print(f"  Temiz eslesen (2+ magaza): {len(matched)} (fiyat farki guvenlik filtresiyle elenen: {rejected_ratio})")
    if not matched:
        return

    product_rows: list[dict[str, Any]] = []
    key_to_slug: dict[str, str] = {}
    used_slugs: set[str] = set()
    prefix = "kb" if cluster["mode"] == "kbeauty" else "cf"

    for k, smap in matched:
        entries = list(smap.values())
        best_meta = sorted(entries, key=lambda e: (not bool(e["image_url"]), len(e["title"])))[0]
        clean_name = clean_display_name(best_meta["brand_key"], best_meta["title"])
        base_slug = slugify(f"{prefix}-{best_meta['brand_key']}-{k.split('|', 1)[1]}")
        slug = base_slug
        n = 2
        while slug in used_slugs:
            slug = f"{base_slug}-{n}"
            n += 1
        used_slugs.add(slug)
        key_to_slug[k] = slug

        product_rows.append(
            {
                "brand": best_meta["brand_display"],
                "name": clean_name,
                "slug": slug,
                "category_id": cat_id,
                "size_value": best_meta["size_val"] if best_meta["size_val"] is not None else 1.0,
                "size_unit": best_meta["size_unit"],
                "condition": "new",
                "image_url": best_meta["image_url"],
                "is_featured": len(smap) >= 3,
            }
        )

    upserted_products = sb_upsert("products", product_rows, on_conflict="slug", returning=True)
    slug_to_id = {p["slug"]: p["id"] for p in upserted_products}
    print(f"  Supabase products upsert: {len(upserted_products)}")

    now_iso = datetime.now(timezone.utc).isoformat()
    listing_rows: list[dict[str, Any]] = []
    for k, smap in matched:
        pid = slug_to_id.get(key_to_slug[k])
        if not pid:
            continue
        for store_slug, e in smap.items():
            smeta = store_map_db[store_slug]
            listing_rows.append(
                {
                    "product_id": pid,
                    "store_id": smeta["id"],
                    "store_sku": e["sku"],
                    "product_url": e["url"],
                    "current_price_cad": e["price"],
                    "shipping_cost_cad": 0.0,
                    "in_stock": e["in_stock"],
                    "last_checked_at": now_iso,
                }
            )

    upserted_listings = sb_upsert("product_listings", listing_rows, on_conflict="product_id,store_id", returning=True)
    print(f"  Supabase product_listings upsert: {len(upserted_listings)}")

    hist_added = record_daily_history(
        [(l["id"], float(l["current_price_cad"])) for l in upserted_listings]
    )
    print(f"  Yeni gunluk price_history kaydi: {hist_added}")


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise SystemExit("HATA: SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY tanimli degil.")
    print("=== LOONPRICE $0 ACIK KATALOG & GUNLUK SENKRONIZASYON (FAZ 2 - 13 MAGAZA) ===")
    stores = sb_get("stores?select=id,slug,name,free_shipping_threshold_cad,flat_shipping_cad")
    cats = sb_get("categories?select=id,slug")
    store_map_db = {s["slug"]: s for s in stores}
    cat_map_db = {c["slug"]: c["id"] for c in cats}

    for cluster in CLUSTERS:
        sync_cluster(cluster, store_map_db, cat_map_db)

    print("\n=== TAMAMLANDI ($0 MALIYET) ===")


if __name__ == "__main__":
    main()
