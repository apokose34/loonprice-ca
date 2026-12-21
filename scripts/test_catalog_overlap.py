"""
LoonPrice.com - Faz 3 Katalog Cesitlendirme Eslesme Testi (SADECE OKUMA / $0)
=============================================================================
Veritabanina HIC dokunmaz. Standart Python kutuphanesi kullanir.
  1. Coffee & Kitchen Appliances (9 Shopify magazasi + Best Buy Canada API)
  2. Vitamins & Supplements (4 Kanada magazasi - dozaj + adet kilidi)
  3. Outdoor & Fitness (7 Kanada magazasi - cinsiyet + beden + Pro/GTX kilidi)
  4. Pet Food & Supplies (4 Kanada magazasi - agirlik + kedi/kopek kilidi)
"""

import json
import re
import time
import urllib.parse
import urllib.request
from collections import defaultdict

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

SKIP_WORDS = re.compile(
    r"\b("
    r"refurbished|open box|used|bundle|value set|gift set|duo|trio|kit|mini|travel size|sample|warehouse sale|damaged|gift card|"
    r"refill|refills|case of|pack of|multi-?pack|2-?pack|3-?pack|4-?pack|6-?pack|12-?pack|\d+x|"
    r"part|parts|gasket|o-ring|filter pack|replacement|assembly|display assembly|burr|burrs|hopper|gearbox|motor|board|pcb|valve|switch|"
    r"screw|seal|spring|cable|hose|tube|clamp|ring|knob|lever|handle|lid|cap replacement|bracket|plate|sensor|thermostat|heating element|"
    r"drain|tray|spout|adapter|shim|washer|bushing|bearing|collar|holder|stand only|decal|sticker|manual|voucher|pre-?order"
    r")\b",
    re.I,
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

VITAMIN_BRANDS = sorted(
    [
        "natural factors", "canprev", "new roots", "aor", "webber naturals", "jamieson",
        "now foods", "now", "sisu", "thorne", "pure encapsulations", "nfh", "genestra",
        "st. francis", "st francis", "organika", "progressive", "genuine health", "vega",
        "garden of life", "nordic naturals", "nutrasea", "flora", "salus", "botanica",
        "prairie naturals", "renew life", "bio-k", "enerex", "host defense", "purica",
        "harmonic arts", "megafood", "new chapter", "nature's way", "natures way",
        "preferred nutrition", "health first", "platinum naturals", "cyto-matrix",
        "metagenics", "designs for health", "doctor's best", "doctors best", "life extension",
        "jarrow", "carlson", "barlean's", "land art", "orange naturals", "clefp",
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
        "topo athletic", "la sportiva", "oboz", "lowa", "saucony", "asics", "new balance",
        "cotopaxi", "vuori", "darn tough", "buff", "petzl", "msr", "therm-a-rest", "nemo",
    ],
    key=len,
    reverse=True,
)

PET_BRANDS = sorted(
    [
        "orijen", "acana", "royal canin", "hill's", "hills", "purina pro plan", "pro plan",
        "fromm", "go! solutions", "now fresh", "nutrience", "open farm", "stella & chewy",
        "stella and chewy", "primal", "ziwi", "ziwi peak", "farmina", "wellness",
        "natural balance", "firstmate", "first mate", "boreal", "canadian naturals",
        "oven-baked tradition", "carna4", "weruva", "tiki cat", "tiki dog", "almo nature",
        "instinct", "merrick", "blue buffalo", "taste of the wild", "earthborn", "kong",
        "ruffwear", "kurgo", "earth rated", "greenies", "whimzees", "c.e.t.", "churu",
        "inaba", "honest kitchen", "smack", "big country raw", "raw performance",
    ],
    key=len,
    reverse=True,
)


def fetch_catalog(name: str, base_url: str, endpoint: str, max_pages: int = 12):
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
        time.sleep(0.35)
    print(f"  -> {name}: {len(products)} urun indirildi")
    return products


def fetch_bestbuy_coffee():
    products = []
    queries = ("Breville", "DeLonghi", "KitchenAid", "Vitamix", "Fellow coffee")
    seen_skus = set()
    for q in queries:
        for page in (1, 2):
            url = (
                f"https://www.bestbuy.ca/api/v2/json/search?"
                f"query={urllib.parse.quote(q)}&pageSize=100&page={page}"
            )
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception as e:
                print(f"  [!] Best Buy CA '{q}' p{page}: {str(e)[:50]}")
                break
            batch = data.get("products") or []
            if not batch:
                break
            for item in batch:
                sku = item.get("sku")
                if not sku or sku in seen_skus:
                    continue
                if item.get("isMarketplace"):
                    continue
                seen_skus.add(sku)
                price = item.get("salePrice") or item.get("regularPrice") or 0
                if not price or float(price) <= 5:
                    continue
                products.append(
                    {
                        "vendor": q.split()[0],
                        "title": item.get("name") or "",
                        "variants": [
                            {
                                "title": "",
                                "price": str(price),
                                "available": bool(item.get("isOnlineOnly") or True),
                            }
                        ],
                    }
                )
            time.sleep(0.3)
    print(f"  -> Best Buy Canada (Direct): {len(products)} urun indirildi")
    return products


def detect_brand(vendor: str, title: str, brand_list):
    hay = f"{vendor} {title}".lower()
    for b in brand_list:
        if re.search(r"(?<![a-z0-9])" + re.escape(b.lower()) + r"(?![a-z0-9])", hay):
            norm = b.lower().replace("-", " ").replace("'", "").replace(".", "").replace(":", "").strip()
            aliases = {
                "de longhi": "delonghi",
                "technivorm": "moccamaster",
                "rocket espresso": "rocket",
                "arcteryx": "arc'teryx",
                "north face": "the north face",
                "natures way": "nature's way",
                "doctors best": "doctor's best",
                "st francis": "st. francis",
                "now foods": "now",
                "hills": "hill's",
                "stella and chewy": "stella & chewy",
                "ziwi peak": "ziwi",
                "first mate": "firstmate",
                "purina pro plan": "pro plan",
            }
            return aliases.get(norm, norm)
    return None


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


def extract_vit_spec(t_low: str) -> str:
    dose = re.search(r"(\d+(?:\.\d+)?)\s*(mg|mcg|iu|billion)\b", t_low)
    cnt = re.search(
        r"(\d+(?:\.\d+)?)\s*(v?caps?|capsules?|softgels?|sgels?|tablets?|tabs?|gummies|lozenges|chews|ml|g|l)\b",
        t_low,
    )
    d_str = f"{dose.group(1)}{dose.group(2)}" if dose else "nodose"
    c_str = "nocnt"
    if cnt:
        u = cnt.group(2)
        if u.startswith(("vc", "cap")):
            u = "cap"
        elif u.startswith(("soft", "sgel")):
            u = "sgel"
        elif u.startswith("tab"):
            u = "tab"
        c_str = f"{cnt.group(1)}{u}"
    return f"{d_str}|{c_str}"


def extract_outdoor_locks(t_low: str) -> str:
    if re.search(r"\b(women'?s|womens|woman|ladies|wmns)\b", t_low):
        gender = "w"
    elif re.search(r"\b(men'?s|mens|man)\b", t_low):
        gender = "m"
    elif re.search(r"\b(kids?'?|youth|junior|jr|toddler|boys?|girls?)\b", t_low):
        gender = "k"
    else:
        gender = "u"

    size = "nosize"
    shoe = re.search(r"\b(0?[5-9](?:\.5)?|1[0-5](?:\.5)?)\b", t_low)
    app = re.search(r"\b(xxs|xsmall|xs|small|medium|large|xlarge|xxl|2xl|xxxl|3xl|s|m|l|xl)\b", t_low)
    if app:
        sm = {
            "xsmall": "xs", "small": "s", "medium": "m", "large": "l",
            "xlarge": "xl", "2xl": "xxl", "3xl": "xxxl",
        }
        size = sm.get(app.group(1), app.group(1))
    elif shoe:
        size = str(float(shoe.group(1))).rstrip("0").rstrip(".")

    tiers = []
    for kw in ("pro", "gtx", "gore-tex", "goretex", "lt", "ar", "sv", "sl", "insulated", "down", "mid", "low", "wide"):
        if re.search(r"\b" + re.escape(kw) + r"\b", t_low):
            tiers.append("gtx" if kw in ("gore-tex", "goretex") else kw)
    tier_str = "+".join(sorted(set(tiers))) if tiers else "std"
    return f"{gender}|{size}|{tier_str}"


def extract_pet_locks(t_low: str) -> str:
    pet = "any"
    if re.search(r"\b(kitten|cat|feline)\b", t_low):
        pet = "cat"
    elif re.search(r"\b(puppy|dog|canine)\b", t_low):
        pet = "dog"
    wt = re.search(r"(\d+(?:\.\d+)?)\s*(kg|lb|lbs|g|oz|ml)\b", t_low)
    w_str = "nowt"
    if wt:
        val = float(wt.group(1))
        u = wt.group(2)
        if u == "lbs":
            u = "lb"
        val_s = str(int(val)) if val.is_integer() else f"{val:.1f}"
        w_str = f"{val_s}{u}"
    return f"{pet}|{w_str}"


def make_key(mode: str, vendor: str, title: str, vtitle: str):
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None
    t_low = full.lower()

    if mode == "coffee":
        brand = detect_brand(vendor, full, COFFEE_BRANDS)
        if not brand:
            return None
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

    if mode == "vitamins":
        brand = detect_brand(vendor, full, VITAMIN_BRANDS)
        if not brand:
            return None
        spec = extract_vit_spec(t_low)
        if spec == "nodose|nocnt":
            return None
        t = t_low.replace(brand, " ")
        t = re.sub(r"\d+(?:\.\d+)?\s*(mg|mcg|iu|billion|v?caps?|capsules?|softgels?|sgels?|tablets?|tabs?|ml|g|l)\b", " ", t)
        t = re.sub(r"[^a-z0-9]+", " ", t)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "default", "title", "bonus",
            "veggie", "vegetarian", "vegan", "organic", "natural", "canada", "formula",
            "extra", "strength", "daily", "supplement", "bottle",
        }
        tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        return f"{brand}|{' '.join(tokens[:5])}|{spec}"

    if mode == "outdoor":
        brand = detect_brand(vendor, full, OUTDOOR_BRANDS)
        if not brand:
            return None
        locks = extract_outdoor_locks(t_low)
        t = t_low.replace(brand, " ")
        t = re.sub(r"[^a-z0-9]+", " ", t)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "default", "title",
            "2024", "2025", "2026", "2027", "2028", "men", "mens", "women", "womens",
            "xs", "small", "medium", "large", "xl", "xxl", "xsmall", "xlarge",
            "past", "season", "sale", "new", "arrival",
        }
        tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        return f"{brand}|{' '.join(tokens[:4])}|{locks}"

    # pet
    brand = detect_brand(vendor, full, PET_BRANDS)
    if not brand:
        return None
    locks = extract_pet_locks(t_low)
    if "|nowt" in locks:
        return None
    t = t_low.replace(brand, " ")
    t = re.sub(r"\d+(?:\.\d+)?\s*(kg|lb|lbs|g|oz|ml)\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    stop = {
        "the", "and", "for", "with", "of", "in", "by", "default", "title",
        "food", "dry", "wet", "canned", "recipe", "formula", "diet", "dog", "cat",
        "dogs", "cats", "canine", "feline", "bag", "pouch", "can", "canada",
    }
    tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
    if len(tokens) < 2:
        return None
    return f"{brand}|{' '.join(tokens[:5])}|{locks}"


def run_cluster(label: str, mode: str, stores, include_bestbuy: bool = False):
    print(f"\n=== {label} ({len(stores) + (1 if include_bestbuy else 0)} MAGAZA) ===")
    by_key = defaultdict(dict)

    all_sources = []
    for sname, base_url, ep in stores:
        all_sources.append((sname, fetch_catalog(sname, base_url, ep)))
    if include_bestbuy:
        all_sources.append(("Best Buy Canada", fetch_bestbuy_coffee()))

    for sname, cat in all_sources:
        for p in cat:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            for v in (p.get("variants") or []):
                try:
                    price = float(v.get("price") or "0")
                except ValueError:
                    continue
                if price <= 2.0:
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
    sample = sorted(
        m2,
        key=lambda x: (
            -len(x[1]),
            -(max(e["price"] for e in x[1].values()) - min(e["price"] for e in x[1].values())),
        ),
    )[:5]
    for k, smap in sample:
        ps = [e["price"] for e in smap.values()]
        print(f"  ORNEK ({len(smap)} magaza, fark ${max(ps)-min(ps):.2f}): {k}")
        for sn, e in sorted(smap.items(), key=lambda x: x[1]["price"]):
            print(f"    - {sn}: ${e['price']:.2f} [{'STOKTA' if e['avail'] else 'YOK'}] | {e['title'][:70]}")


if __name__ == "__main__":
    print("=== LOONPRICE FAZ 3 KATALOG CESITLENDIRME ESLESME TESTI ($0 / DB YOK) ===")
    run_cluster(
        "COFFEE & KITCHEN APPLIANCES",
        "coffee",
        [
            ("Eight Ounce Coffee", "https://eightouncecoffee.ca", "/products.json"),
            ("Whole Latte Love CA", "https://www.wholelattelove.ca", "/products.json"),
            ("ECS Coffee", "https://ecscoffee.com", "/collections/all/products.json"),
            ("Coffee Addicts CA", "https://coffeeaddicts.ca", "/products.json"),
            ("Consiglios Kitchenware CA", "https://www.consiglioskitchenware.com", "/products.json"),
            ("Espresso Planet CA", "https://www.espressoplanet.com", "/products.json"),
            ("Espresso Dolce CA", "https://espressodolce.ca", "/products.json"),
            ("Espresso Canada", "https://espressocanada.com", "/products.json"),
            ("Coffee Warehouse CA", "https://coffeewarehouse.ca", "/products.json"),
        ],
        include_bestbuy=True,
    )
    run_cluster(
        "VITAMINS & SUPPLEMENTS",
        "vitamins",
        [
            ("Lifestyle Markets CA", "https://lifestylemarkets.com", "/products.json"),
            ("Village Vitamin Store CA", "https://villagevitaminstore.ca", "/products.json"),
            ("Top Nutrition & Fitness CA", "https://topnutritionandfitness.com", "/products.json"),
            ("Natural Vitamin Direct CA", "https://natvd.myshopify.com", "/products.json"),
        ],
    )
    run_cluster(
        "OUTDOOR & FITNESS",
        "outdoor",
        [
            ("Skiis & Biikes CA", "https://skiisandbiikes.com", "/products.json"),
            ("Monod Sports CA", "https://www.monodsports.com", "/products.json"),
            ("Chateau Mountain Sports CA", "https://chateaumountainsports.com", "/products.json"),
            ("Sunshine & Ski CA", "https://sunshineandski.com", "/products.json"),
            ("The Outfitters CA", "https://theoutfitters.nf.ca", "/products.json"),
            ("The Trail Runner Store CA", "https://www.trailrunnerstore.com", "/products.json"),
            ("Sojourn Outdoors CA", "https://sojournoutdoors.com", "/products.json"),
        ],
    )
    run_cluster(
        "PET FOOD & SUPPLIES",
        "pet",
        [
            ("PetMax CA", "https://www.petmax.ca", "/products.json"),
            ("Juicy Pet CA", "https://juicypet.ca", "/products.json"),
            ("Pet Cuisine CA", "https://petcuisine.ca", "/products.json"),
            ("Pawparazzi Pet CA", "https://pawparazzipet.ca", "/products.json"),
        ],
    )
