"""
LoonPrice.com - Faz 2 Katalog Eslesme & Buyukluk Testi (SADECE OKUMA / $0)
=========================================================================
Veritabanina HIC dokunmaz. Standart Python kutuphanesi kullanir.
  - K-Beauty (7 Kanada magazasi)
  - Coffee & Home Appliances (6 Kanada magazasi, renk kilidi dahil)
  - Outdoor & Fitness (2 Kanada magazasi)
"""

import json
import re
import time
import urllib.request
from collections import defaultdict

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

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
        "the face shop", "tony moly", "tonymoly", "elizabeth", "banila", "celimax",
        "eqqualberry", "centellian24", "ongredients", "beplain", "s.nature", "snature",
        "dr. ceuracle", "dr ceuracle", "rovectin", "real barrier", "zeroid", "pcalm",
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

OUTDOOR_BRANDS = sorted(
    [
        "burton", "arc'teryx", "arcteryx", "patagonia", "the north face", "north face",
        "salomon", "atomic", "rossignol", "k2", "volkl", "blizzard", "nordica", "head",
        "oakley", "smith", "giro", "poc", "anon", "hestra", "smartwool", "icebreaker",
        "helly hansen", "columbia", "marmot", "outdoor research", "black diamond",
        "osprey", "garmin", "hoka", "on running", "brooks", "altra", "merrell", "keen",
        "yeti", "hydro flask", "stanley", "thule", "dakine", "spyder", "obermeyer",
        "descente", "kuhl", "fjallraven", "rab", "mammut", "norrona", "flylow",
    ],
    key=len,
    reverse=True,
)


def fetch_catalog(name: str, base_url: str, endpoint: str, max_pages: int = 16):
    products = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}{endpoint}?limit=250&page={page}"
        req = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as e:
            print(f"  [!] {name} page {page}: {str(e)[:60]}")
            break
        batch = data.get("products") or []
        if not batch:
            break
        products.extend(batch)
        if len(batch) < 250:
            break
        time.sleep(0.4)
    print(f"  -> {name}: {len(products)} urun indirildi")
    return products


def detect_brand(vendor: str, title: str, brand_list):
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
                "arcteryx": "arc'teryx",
                "north face": "the north face",
            }
            return aliases.get(norm, norm)
    return None


def extract_size(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|g|oz|l)\b", text.lower())
    if not m:
        return "nosize"
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "l":
        val *= 1000.0
        unit = "ml"
    val_str = str(int(val)) if val.is_integer() else f"{val:.1f}"
    return f"{val_str}{unit}"


def extract_color(t_low: str) -> str:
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
    for cname, pat in color_patterns:
        if re.search(pat, t_low):
            return cname
    return "nocolor"


def make_key(mode: str, vendor: str, title: str, vtitle: str):
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None
    if mode == "kbeauty":
        brand = detect_brand(vendor, full, KBEAUTY_BRANDS)
        if not brand:
            return None
        size_key = extract_size(full)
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
        return f"{brand}|{' '.join(tokens[:6])}|{size_key}"

    if mode == "coffee":
        brand = detect_brand(vendor, full, COFFEE_BRANDS)
        if not brand:
            return None
        t_low = full.lower()
        color_key = extract_color(t_low)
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
        return f"{brand}|{' '.join(tokens[:5])}|{color_key}"

    # outdoor
    brand = detect_brand(vendor, full, OUTDOOR_BRANDS)
    if not brand:
        return None
    t_low = full.lower()
    t = t_low.replace(brand, " ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {"the", "and", "for", "with", "of", "in", "by", "default", "title", "2025", "2026", "2027", "2028"}
    tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
    if len(tokens) < 3:
        return None
    return f"{brand}|{' '.join(tokens[:5])}"


def run_cluster(label: str, mode: str, stores):
    print(f"\n=== {label} ({len(stores)} MAGAZA) ===")
    by_key = defaultdict(dict)
    for sname, base_url, ep in stores:
        cat = fetch_catalog(sname, base_url, ep)
        for p in cat:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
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
                key = make_key(mode, vendor, title, vtitle)
                if not key:
                    continue
                prev = by_key[key].get(sname)
                if prev is None or (avail and not prev["avail"]) or (avail == prev["avail"] and price < prev["price"]):
                    by_key[key][sname] = {
                        "price": round(price, 2),
                        "avail": avail,
                        "title": f"{title}" + (f" ({vtitle})" if vtitle else ""),
                    }

    m2, m3, m4, rejected = [], [], [], 0
    for k, smap in by_key.items():
        if len(smap) < 2:
            continue
        prices = [e["price"] for e in smap.values()]
        if max(prices) / max(min(prices), 0.01) > 1.85:
            rejected += 1
            continue
        m2.append((k, smap))
        if len(smap) >= 3:
            m3.append((k, smap))
        if len(smap) >= 4:
            m4.append((k, smap))

    print(f"  Temiz eslesen (2+ magaza): {len(m2)} (fiyat farkiyla elenen: {rejected})")
    print(f"  Temiz eslesen (3+ magaza): {len(m3)}")
    print(f"  Temiz eslesen (4+ magaza): {len(m4)}")
    sample = sorted(m2, key=lambda x: (-len(x[1]), -(max(e["price"] for e in x[1].values()) - min(e["price"] for e in x[1].values()))))[:5]
    for k, smap in sample:
        ps = [e["price"] for e in smap.values()]
        print(f"  ORNEK ({len(smap)} magaza, fark ${max(ps)-min(ps):.2f}): {k}")
        for sn, e in sorted(smap.items(), key=lambda x: x[1]["price"]):
            print(f"    - {sn}: ${e['price']:.2f} [{'STOKTA' if e['avail'] else 'YOK'}] | {e['title'][:70]}")


if __name__ == "__main__":
    print("=== LOONPRICE FAZ 2 KATALOG ESLESME TESTI ($0 / DB DEGISIKLIGI YOK) ===")
    run_cluster(
        "K-BEAUTY & SKINCARE",
        "kbeauty",
        [
            ("Mikaela Beauty", "https://www.mikaela-beauty.com", "/products.json"),
            ("Sukoshi Mart", "https://sukoshimart.com", "/products.json"),
            ("Kiyoko Beauty", "https://kiyokobeauty.com", "/collections/all/products.json"),
            ("PinknBlossom CA", "https://pinknblossom.com", "/products.json"),
            ("The KShop CA", "https://thekshop.ca", "/products.json"),
            ("Skin.to CA", "https://skin.to", "/products.json"),
            ("Oceanbuy CA", "https://oceanbuy.ca", "/products.json"),
        ],
    )
    run_cluster(
        "COFFEE & HOME APPLIANCES",
        "coffee",
        [
            ("Eight Ounce Coffee", "https://eightouncecoffee.ca", "/products.json"),
            ("Whole Latte Love CA", "https://www.wholelattelove.ca", "/products.json"),
            ("ECS Coffee", "https://ecscoffee.com", "/collections/all/products.json"),
            ("Coffee Addicts CA", "https://coffeeaddicts.ca", "/products.json"),
            ("Consiglios Kitchenware CA", "https://www.consiglioskitchenware.com", "/products.json"),
            ("Espresso Planet CA", "https://www.espressoplanet.com", "/products.json"),
        ],
    )
    run_cluster(
        "OUTDOOR & FITNESS",
        "outdoor",
        [
            ("Skiis & Biikes CA", "https://skiisandbiikes.com", "/products.json"),
            ("Monod Sports CA", "https://www.monodsports.com", "/products.json"),
        ],
    )
