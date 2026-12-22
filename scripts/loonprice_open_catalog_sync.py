"""
LoonPrice.com - Open Canadian Catalog & Daily Price Sync ($0 API, Phase 4)
==========================================================================
Downloads live catalogs from 49 verified open Canadian Shopify stores + Best Buy Canada Direct (50 total):
  1. K-Beauty / Skincare (7): Mikaela Beauty, Sukoshi Mart, Kiyoko Beauty,
     PinknBlossom, The KShop, Skin.to, Oceanbuy
  2. Coffee & Home Appliances (10 + Best Buy CA Direct): Eight Ounce Coffee,
     Whole Latte Love CA, ECS Coffee, Coffee Addicts CA, Consiglio's Kitchenware,
     Espresso Planet, Espresso Dolce, Espresso Canada, Coffee Warehouse,
     Faema Canada + Best Buy Canada Direct
  3. Outdoor & Fitness (7): Skiis & Biikes, Monod Sports, Chateau Mountain Sports,
     Sunshine & Ski, The Outfitters, The Trail Runner Store, Sojourn Outdoors
  4. Vitamins & Supplements (9): Lifestyle Markets, Village Vitamin Store,
     Top Nutrition & Fitness, Natural Vitamin Direct, Vitamart, VitaminTree,
     Nutrition House, Goodness Me, Supplement Source
  5. Pet Food & Supplies (9): PetMax, Juicy Pet, Pet Cuisine, Pawparazzi Pet,
     Pet Planet, Shop Peluche, PawPawDear, The Dog Bowl, Evolution Raw
  6. Baby Gear & Strollers (7): Snuggle Bugz, baby enRoute, Active Baby,
     Juniorbaby, Macklem's Baby, Dear-Born Baby, Little Canadian

Strict quality guards:
  - Rejects refurbished, bundles, multi-packs (2x/6x), kits, minis, samples, refills, spare parts
  - Category-specific locks: size (K-Beauty), color+model (Coffee/Best Buy), gender+size+LS/SS+Pro/GTX (Outdoor),
    dosage+count (Vitamins), pet+weight (Pet), product-type+version (Baby Gear)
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
from urllib.parse import quote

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
        "prefix": "kb",
        "max_pages": 16,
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
        "prefix": "cf",
        "max_pages": 12,
        "include_bestbuy": True,
        "stores": [
            ("eight-ounce-coffee", "Eight Ounce Coffee", "https://eightouncecoffee.ca", "/products.json"),
            ("whole-latte-love-ca", "Whole Latte Love CA", "https://www.wholelattelove.ca", "/products.json"),
            ("ecs-coffee", "ECS Coffee", "https://ecscoffee.com", "/collections/all/products.json"),
            ("coffee-addicts-ca", "Coffee Addicts CA", "https://coffeeaddicts.ca", "/products.json"),
            ("consiglios-kitchenware", "Consiglio's Kitchenware", "https://www.consiglioskitchenware.com", "/products.json"),
            ("espresso-planet", "Espresso Planet", "https://www.espressoplanet.com", "/products.json"),
            ("espresso-dolce", "Espresso Dolce", "https://espressodolce.ca", "/products.json"),
            ("espresso-canada", "Espresso Canada", "https://espressocanada.com", "/products.json"),
            ("coffee-warehouse-ca", "Coffee Warehouse", "https://coffeewarehouse.ca", "/products.json"),
            ("faema-canada", "Faema Canada", "https://www.faemacanada.com", "/products.json"),
        ],
    },
    {
        "label": "Outdoor & Fitness",
        "category_slug": "outdoor-fitness",
        "mode": "outdoor",
        "prefix": "od",
        "max_pages": 12,
        "stores": [
            ("skiis-and-biikes", "Skiis & Biikes", "https://skiisandbiikes.com", "/products.json"),
            ("monod-sports", "Monod Sports", "https://www.monodsports.com", "/products.json"),
            ("chateau-mountain-sports", "Chateau Mountain Sports", "https://chateaumountainsports.com", "/products.json"),
            ("sunshine-and-ski", "Sunshine & Ski", "https://sunshineandski.com", "/products.json"),
            ("the-outfitters-ca", "The Outfitters", "https://theoutfitters.nf.ca", "/products.json"),
            ("trail-runner-store", "The Trail Runner Store", "https://www.trailrunnerstore.com", "/products.json"),
            ("sojourn-outdoors", "Sojourn Outdoors", "https://sojournoutdoors.com", "/products.json"),
        ],
    },
    {
        "label": "Vitamins & Supplements",
        "category_slug": "vitamins-supplements",
        "mode": "vitamins",
        "prefix": "vt",
        "max_pages": 12,
        "stores": [
            ("lifestyle-markets", "Lifestyle Markets", "https://lifestylemarkets.com", "/products.json"),
            ("village-vitamin-store", "Village Vitamin Store", "https://villagevitaminstore.ca", "/products.json"),
            ("top-nutrition-ca", "Top Nutrition & Fitness", "https://topnutritionandfitness.com", "/products.json"),
            ("natural-vitamin-direct", "Natural Vitamin Direct", "https://natvd.myshopify.com", "/products.json"),
            ("vitamart", "Vitamart", "https://www.vitamart.ca", "/products.json"),
            ("vitamintree", "VitaminTree", "https://www.vitamintree.ca", "/products.json"),
            ("nutrition-house", "Nutrition House", "https://nutritionhouse.com", "/products.json"),
            ("goodness-me", "Goodness Me", "https://goodnessme.ca", "/products.json"),
            ("supplement-source", "Supplement Source", "https://www.supplementsource.ca", "/products.json"),
        ],
    },
    {
        "label": "Pet Food & Supplies",
        "category_slug": "pet-supplies",
        "mode": "pet",
        "prefix": "pt",
        "max_pages": 12,
        "stores": [
            ("petmax-ca", "PetMax", "https://www.petmax.ca", "/products.json"),
            ("juicy-pet-ca", "Juicy Pet", "https://juicypet.ca", "/products.json"),
            ("pet-cuisine-ca", "Pet Cuisine", "https://petcuisine.ca", "/products.json"),
            ("pawparazzi-pet-ca", "Pawparazzi Pet", "https://pawparazzipet.ca", "/products.json"),
            ("pet-planet", "Pet Planet", "https://petplanet.ca", "/products.json"),
            ("shop-peluche", "Shop Peluche", "https://www.shoppeluche.ca", "/products.json"),
            ("pawpawdear", "PawPawDear", "https://www.pawpawdear.com", "/products.json"),
            ("the-dog-bowl", "The Dog Bowl", "https://thedogbowl.ca", "/products.json"),
            ("evolution-raw", "Evolution Raw", "https://evolutionraw.ca", "/products.json"),
        ],
    },
    {
        "label": "Baby Gear & Strollers",
        "category_slug": "baby-gear",
        "mode": "baby",
        "prefix": "bg",
        "max_pages": 12,
        "stores": [
            ("snuggle-bugz", "Snuggle Bugz", "https://snugglebugz.ca", "/products.json"),
            ("baby-enroute", "baby enRoute", "https://www.babyenroute.com", "/products.json"),
            ("active-baby", "Active Baby", "https://www.activebaby.ca", "/products.json"),
            ("juniorbaby", "Juniorbaby", "https://www.juniorbaby.com", "/products.json"),
            ("macklems-baby", "Macklem's Baby", "https://www.macklems.com", "/products.json"),
            ("dear-born-baby", "Dear-Born Baby", "https://www.dearbornbaby.com", "/products.json"),
            ("little-canadian", "Little Canadian", "https://www.littlecanadian.ca", "/products.json"),
        ],
    },
]

SKIP_WORDS = re.compile(
    r"\b("
    r"refurbished|open box|used|bundle|value set|gift set|duo|trio|kit|mini|travel size|sample|warehouse sale|damaged|gift card|"
    r"refill|refills|case of|pack of|multi-?pack|2-?pack|3-?pack|4-?pack|6-?pack|12-?pack|\d+x|"
    r"part|parts|gasket|o-ring|filter pack|replacement|assembly|display assembly|burr|burrs|hopper|gearbox|motor|board|pcb|valve|switch|"
    r"screw|seal|spring|cable|hose|tube|clamp|ring|knob|lever|handle|lid|cap replacement|bracket|plate|sensor|thermostat|heating element|"
    r"drain|tray|spout|adapter|shim|washer|bushing|bearing|collar|holder|stand only|decal|sticker|manual|voucher|pre-?order|rental|demo"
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
        "urnex", "cafiza", "puly", "brita", "bwt", "miicoffee", "nespresso", "ninja", "dyson",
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
        "jarrow", "carlson", "barlean's", "land art", "orange naturals",
        "nutridom", "provita", "hubner", "allmax", "pvl", "mutant", "optimum nutrition",
        "ghost", "kaizen", "vital proteins", "sports research", "ancient nutrition",
        "naka", "herbaland", "smartypants", "bell lifestyle", "a.vogel", "avogel",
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
        "k9 natural", "feline natural", "eukanuba", "rocky mountain dog", "redbarn",
        "northwest naturals", "vital essentials", "hurtta", "west paw", "chuckit",
        "benebone", "nylabone", "zesty paws", "naturvet", "petcurean",
    ],
    key=len,
    reverse=True,
)

BABY_BRANDS = sorted(
    [
        "uppababy", "bugaboo", "nuna", "cybex", "clek", "maxi-cosi", "maxi cosi",
        "stokke", "babybjorn", "baby bjorn", "thule", "veer", "silver cross",
        "peg perego", "joolz", "babyzen", "britax", "graco", "chicco", "evenflo",
        "diono", "ergobaby", "moby", "tula", "skip hop", "nanit", "owlet",
        "happiest baby", "halo", "4moms", "baby brezza", "dr. brown's", "dr browns",
        "medela", "spectra", "elvie", "haakaa", "frida baby", "fridababy",
        "kyte baby", "loulou lollipop", "snuggle me", "keekaroo", "bumbo",
        "oxo tot", "ezpz", "beaba", "bumbleride", "valco baby", "mountain buggy",
        "joovy", "wonderfold", "lalo", "dadada", "babyletto", "naturepedic",
        "newton baby", "hatch", "yoto", "tonies", "micro kickboard", "woom", "strider",
        "petunia pickle bottom", "beluga baby", "boppy", "tommee tippee", "philips avent",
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
    "arc'teryx": "Arc'teryx",
    "the north face": "The North Face",
    "k2": "K2",
    "poc": "POC",
    "msr": "MSR",
    "yeti": "YETI",
    "hoka": "HOKA",
    "asics": "ASICS",
    "aor": "AOR",
    "nfh": "NFH",
    "now": "NOW Foods",
    "canprev": "CanPrev",
    "sisu": "SISU",
    "bio-k": "Bio-K+",
    "nature's way": "Nature's Way",
    "doctor's best": "Doctor's Best",
    "st. francis": "St. Francis Herb Farm",
    "pvl": "PVL",
    "allmax": "ALLMAX",
    "a.vogel": "A.Vogel",
    "hill's": "Hill's",
    "stella & chewy": "Stella & Chewy's",
    "ziwi": "ZIWI Peak",
    "firstmate": "FirstMate",
    "pro plan": "Purina Pro Plan",
    "kong": "KONG",
    "k9 natural": "K9 Natural",
    "uppababy": "UPPAbaby",
    "maxi-cosi": "Maxi-Cosi",
    "babybjorn": "BabyBjörn",
    "4moms": "4moms",
    "dr. brown's": "Dr. Brown's",
    "oxo tot": "OXO Tot",
    "ezpz": "ezpz",
    "frida baby": "Frida Baby",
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
    prefer = f"resolution=merge-duplicates,return={'representation' if returning else 'minimal'}"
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


def fetch_shopify_catalog(name: str, base_url: str, endpoint: str, max_pages: int = 12) -> list[dict[str, Any]]:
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
        time.sleep(0.35)
    print(f"  -> {name}: {len(products)} urun indirildi")
    return products


def fetch_bestbuy_coffee() -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    queries = (
        "Breville",
        "DeLonghi",
        "KitchenAid",
        "Vitamix",
        "Fellow",
        "Smeg",
        "Jura",
        "Philips espresso",
        "Moccamaster",
        "Zwilling",
    )
    seen_skus: set[str] = set()
    for q in queries:
        for page in (1, 2):
            url = f"https://www.bestbuy.ca/api/v2/json/search?query={quote(q)}&pageSize=100&page={page}"
            try:
                resp = requests.get(url, headers=headers, timeout=15)
                if not resp.ok:
                    break
                data = resp.json()
            except Exception as e:
                print(f"  [!] Best Buy CA '{q}' p{page}: {e}")
                break
            batch = data.get("products") or []
            if not batch:
                break
            for item in batch:
                sku = str(item.get("sku") or "").strip()
                if not sku or sku in seen_skus or item.get("isMarketplace"):
                    continue
                seen_skus.add(sku)
                price = item.get("salePrice") or item.get("regularPrice") or 0
                try:
                    price_f = float(price)
                except (TypeError, ValueError):
                    continue
                if price_f <= 15.0:
                    continue
                img = item.get("highResImage") or item.get("thumbnailImage")
                products.append(
                    {
                        "vendor": q.split()[0],
                        "title": item.get("name") or "",
                        "handle": sku,
                        "images": [{"src": img}] if img else [],
                        "direct_url": f"https://www.bestbuy.ca/en-ca/product/{sku}",
                        "variants": [
                            {
                                "id": sku,
                                "sku": sku,
                                "title": "",
                                "price": str(round(price_f, 2)),
                                "available": bool(item.get("isOnlineOnly") or True),
                            }
                        ],
                    }
                )
            time.sleep(0.25)
    print(f"  -> Best Buy Canada (Direct): {len(products)} urun indirildi")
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
                "arcteryx": "arc'teryx",
                "north face": "the north face",
                "natures way": "nature's way",
                "doctors best": "doctor's best",
                "st francis": "st. francis",
                "now foods": "now",
                "avogel": "a.vogel",
                "hills": "hill's",
                "stella and chewy": "stella & chewy",
                "ziwi peak": "ziwi",
                "first mate": "firstmate",
                "purina pro plan": "pro plan",
                "maxi cosi": "maxi-cosi",
                "baby bjorn": "babybjorn",
                "dr browns": "dr. brown's",
                "fridababy": "frida baby",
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


def extract_outdoor_size_strict(vtitle: str, title: str) -> str:
    vt = re.sub(r"['’]s\b", "", (vtitle or "").lower())
    t_clean = re.sub(r"['’]s\b", "", (title or "").lower())

    app_pat = r"\b(xxs|x-?small|xsmall|xs|small|sml|medium|med|large|lrg|x-?large|xlarge|xxl|2xl|xxxl|3xl|one\s*size|os|s|m|l|xl)\b"
    sm = {
        "x-small": "xs", "xsmall": "xs", "small": "s", "sml": "s",
        "medium": "m", "med": "m", "large": "l", "lrg": "l",
        "x-large": "xl", "xlarge": "xl", "2xl": "xxl", "3xl": "xxxl",
        "one size": "os",
    }
    m = re.search(app_pat, vt)
    if m:
        return sm.get(m.group(1), m.group(1))

    shoe = re.search(r"(?<![a-z0-9])(0?[5-9](?:\.5)?|1[0-5](?:\.5)?)(?![a-z0-9])", vt)
    if shoe:
        return str(float(shoe.group(1))).rstrip("0").rstrip(".")

    vol = re.search(r"\b(\d+(?:\.\d+)?)\s*(l|ml|oz)\b", f"{t_clean} {vt}")
    if vol:
        v = float(vol.group(1))
        vs = str(int(v)) if v.is_integer() else f"{v:.1f}"
        return f"{vs}{vol.group(2)}"

    return "nosize"


def extract_vit_spec(t_low: str) -> tuple[str, Optional[float], str]:
    dose = re.search(r"(\d+(?:\.\d+)?)\s*(mg|mcg|iu|billion)\b", t_low)
    cnt = re.search(
        r"(\d+(?:\.\d+)?)\s*(v?caps?|capsules?|softgels?|sgels?|tablets?|tabs?|gummies|lozenges|chews|ml|g|l)\b",
        t_low,
    )
    d_str = f"{dose.group(1)}{dose.group(2)}" if dose else "nodose"
    c_str = "nocnt"
    sval: Optional[float] = 1.0
    sunit = "unit"
    if cnt:
        val = float(cnt.group(1))
        u = cnt.group(2)
        if u.startswith(("vc", "cap")):
            u = "cap"
        elif u.startswith(("soft", "sgel")):
            u = "sgel"
        elif u.startswith("tab"):
            u = "tab"
        elif u == "ml":
            sval, sunit = val, "mL"
        elif u == "g":
            sval, sunit = val, "g"
        c_str = f"{cnt.group(1)}{u}"
    return f"{d_str}|{c_str}", sval, sunit


def extract_pet_locks(t_low: str) -> tuple[str, Optional[float], str]:
    pet = "any"
    if re.search(r"\b(kitten|cat|feline)\b", t_low):
        pet = "cat"
    elif re.search(r"\b(puppy|dog|canine)\b", t_low):
        pet = "dog"
    wt = re.search(r"(\d+(?:\.\d+)?)\s*(kg|lb|lbs|g|oz|ml)\b", t_low)
    w_str = "nowt"
    sval: Optional[float] = 1.0
    sunit = "unit"
    if wt:
        val = float(wt.group(1))
        u = wt.group(2)
        if u == "lbs":
            u = "lb"
        if u == "kg":
            sval, sunit = val * 1000.0, "g"
        elif u == "g":
            sval, sunit = val, "g"
        elif u == "ml":
            sval, sunit = val, "mL"
        val_s = str(int(val)) if val.is_integer() else f"{val:.1f}"
        w_str = f"{val_s}{u}"
    return f"{pet}|{w_str}", sval, sunit


def detect_baby_ptype(t_low: str) -> str:
    if re.search(r"\b(rain\s*cover|rain\s*shield|footmuff|cup\s*holder|snack\s*tray|organizer|bumper\s*bar|sun\s*canopy|wheel|wheels|seat\s*liner|piggyback|glider\s*board|wheeled\s*board)\b", t_low):
        return "accessory"
    if re.search(r"\b(car\s*seat|booster|infant\s*seat|convertible\s*seat)\b", t_low):
        return "carseat"
    if re.search(r"\b(travel\s*system)\b", t_low):
        return "travelsystem"
    if re.search(r"\b(stroller|jogger|buggy)\b", t_low):
        return "stroller"
    if re.search(r"\b(wagon|cruiser)\b", t_low):
        return "wagon"
    if re.search(r"\b(bassinet|crib|playard|play\s*yard|pack\s*n\s*play)\b", t_low):
        return "sleep"
    if re.search(r"\b(high\s*chair|highchair|tripp\s*trapp)\b", t_low):
        return "highchair"
    if re.search(r"\b(carrier|wrap|sling)\b", t_low):
        return "carrier"
    if re.search(r"\b(bouncer|swing|rocker)\b", t_low):
        return "bouncer"
    if re.search(r"\b(monitor|camera|sock)\b", t_low):
        return "monitor"
    if re.search(r"\b(pump|sterilizer|warmer|formula\s*pro)\b", t_low):
        return "feeding"
    return "other"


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
    t_low = full.lower()

    if mode == "kbeauty":
        brand = detect_brand(vendor, full, KBEAUTY_BRANDS)
        if not brand:
            return None
        size_val, size_unit, size_key = extract_size(full)
        t = t_low.replace(brand, " ")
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
        return f"{brand}|{' '.join(tokens[:6])}|{size_key}", brand, size_val, size_unit

    if mode == "coffee":
        brand = detect_brand(vendor, full, COFFEE_BRANDS)
        if not brand:
            return None
        color_patterns = [
            ("stainless", r"\b(stainless\s*steel|brushed\s*steel|stainless|silver|chrome|inox|damson\s*silver)\b"),
            ("black", r"\b(matte\s*black|thunder\s*black|black\s*truffle|black\s*sesame|black|noir|onyx)\b"),
            ("white", r"\b(matte\s*white|polar\s*white|sea\s*salt|white|blanc)\b"),
            ("red", r"\b(cherry\s*red|red|crimson|burgundy|flame|empire\s*red)\b"),
            ("grey", r"\b(industrial\s*gr[ae]y|gr[ae]y|charcoal|slate|graphite|cast\s*iron)\b"),
            ("blue", r"\b(blue|navy|cobalt|teal|turquoise|indigo|damson\s*blue)\b"),
            ("green", r"\b(green|olive|forest|sage|mint|pistachio|matcha)\b"),
            ("yellow", r"\b(yellow|gold|brass|copper|bronze)\b"),
            ("pink", r"\b(pink|rose|coral|blush)\b"),
            ("brown", r"\b(chocolate|brown|espresso\s*brown|walnut|oak|wood|tan|cocoa)\b"),
            ("beige", r"\b(beige|cream|sand|ivory|almond)\b"),
        ]
        color_key = "nocolor"
        for cname, pat in color_patterns:
            if re.search(pat, t_low):
                color_key = cname
                break
        t = t_low.replace(brand, " ")
        # Best Buy CA & Shopify model-code normalization: strip parenthetical/trailing SKU codes
        # when descriptive model words already exist (e.g. BES870XL, ECAM35020B, KSM150PS)
        t_no_sku = re.sub(r"\b(?:bes|bcg|bov|bta|bke|ecam|ec|ep|ksm|khm|kfp|ksb|vm)\d{3,5}[a-z0-9]{0,5}\b", " ", t)
        t_clean = re.sub(r"[^a-z0-9]+", " ", t_no_sku)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "coffee", "espresso",
            "machine", "maker", "brewer", "electric", "automatic", "semi", "super",
            "built", "conical", "burr", "grinder", "frother", "steam", "wand", "pump",
            "bar", "15", "19", "20", "watt", "watts", "countertop", "digital",
            "programmable", "system", "series", "kitchen", "home", "commercial",
            "black", "truffle", "sesame", "white", "sea", "salt", "silver", "stainless",
            "steel", "chrome", "inox", "red", "cherry", "empire", "grey", "gray",
            "industrial", "blue", "damson", "green", "yellow", "pink", "beige", "cream",
            "thunder", "polar", "chocolate", "brown", "matte", "gloss", "brushed",
            "polished", "satin", "edition", "default", "title", "120v", "110v", "ca",
            "canada", "new", "model", "version", "colour", "color", "onyx", "almond",
        }
        tokens = sorted(set(w for w in t_clean.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            # Fallback: include SKU/model code if title was short (e.g. "Breville BES870XL")
            t_fallback = re.sub(r"[^a-z0-9]+", " ", t)
            tokens = sorted(set(w for w in t_fallback.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        return f"{brand}|{' '.join(tokens[:5])}|{color_key}", brand, 1.0, "unit"

    if mode == "outdoor":
        brand = detect_brand(vendor, full, OUTDOOR_BRANDS)
        if not brand:
            return None
        clean_full = re.sub(r"['’]s\b", "", t_low)
        if re.search(r"\b(women|womens|woman|ladies|wmns)\b", clean_full):
            gender = "w"
        elif re.search(r"\b(men|mens|man)\b", clean_full):
            gender = "m"
        elif re.search(r"\b(kids|kid|youth|junior|jr|toddler|boys|girls)\b", clean_full):
            gender = "k"
        else:
            gender = "u"
        size = extract_outdoor_size_strict(vtitle, title)
        tiers = []
        if re.search(r"\b(long\s*sleeve|ls)\b", clean_full):
            tiers.append("ls")
        if re.search(r"\b(short\s*sleeve|ss)\b", clean_full):
            tiers.append("ss")
        for kw in ("pro", "gtx", "gore-tex", "goretex", "lt", "ar", "sv", "sl", "insulated", "down", "hoody", "hoodie", "vest", "mid", "low", "wide"):
            if re.search(r"\b" + re.escape(kw) + r"\b", clean_full):
                tiers.append("gtx" if kw in ("gore-tex", "goretex") else ("hoody" if kw == "hoodie" else kw))
        tier_str = "+".join(sorted(set(tiers))) if tiers else "std"

        t_base = re.sub(r"['’]s\b", "", title.lower())
        t_base = re.sub(r"\bx\d{7,}\b", " ", t_base)
        t_base = t_base.replace(brand, " ")
        t_base = re.sub(r"[^a-z0-9]+", " ", t_base)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "default", "title",
            "2024", "2025", "2026", "2027", "2028", "men", "mens", "women", "womens",
            "kids", "youth", "past", "season", "sale", "new", "arrival",
            "long", "short", "sleeve", "ls", "ss",
        }
        tokens = sorted(set(w for w in t_base.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        return f"{brand}|{' '.join(tokens[:4])}|{gender}|{size}|{tier_str}", brand, 1.0, "unit"

    if mode == "vitamins":
        brand = detect_brand(vendor, full, VITAMIN_BRANDS)
        if not brand:
            return None
        spec, sval, sunit = extract_vit_spec(t_low)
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
        return f"{brand}|{' '.join(tokens[:5])}|{spec}", brand, sval, sunit

    if mode == "baby":
        brand = detect_brand(vendor, full, BABY_BRANDS)
        if not brand:
            return None
        ptype = detect_baby_ptype(t_low)
        t = t_low.replace(brand, " ")
        t = re.sub(r"\bsingle[\s-]+to[\s-]+double\b", " ", t)
        t = re.sub(r"[^a-z0-9]+", " ", t)
        stop = {
            "the", "and", "for", "with", "of", "in", "by", "to", "default", "title",
            "baby", "infant", "toddler", "canada", "new", "2024", "2025", "2026", "2027",
            "complete", "convertible", "single", "full", "size", "sized", "modular",
            "luxury", "all", "terrain", "seat", "frame", "edition", "collection",
            "stroller", "jogger", "car", "high", "chair", "highchair", "carrier",
            "bouncer", "wagon", "monitor", "crib", "bassinet", "system", "travel",
        }
        tokens = sorted(set(w for w in t.split() if len(w) > 1 and w not in stop and w != brand))
        if len(tokens) < 2:
            return None
        return f"{brand}|{ptype}|{' '.join(tokens[:5])}", brand, 1.0, "unit"

    # pet
    brand = detect_brand(vendor, full, PET_BRANDS)
    if not brand:
        return None
    locks, sval, sunit = extract_pet_locks(t_low)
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
    return f"{brand}|{' '.join(tokens[:5])}|{locks}", brand, sval, sunit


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
    max_pages = int(cluster.get("max_pages", 12))

    sources: list[tuple[str, str, str, list[dict[str, Any]]]] = []
    for store_slug, store_name, base_url, endpoint in cluster["stores"]:
        if store_slug not in store_map_db:
            print(f"  [!] Magaza Supabase'de yok: {store_slug} — atlaniyor.")
            continue
        catalog = fetch_shopify_catalog(store_name, base_url, endpoint, max_pages=max_pages)
        sources.append((store_slug, store_name, base_url, catalog))

    if cluster.get("include_bestbuy") and "best-buy-ca" in store_map_db:
        sources.append(("best-buy-ca", "Best Buy Canada", "https://www.bestbuy.ca", fetch_bestbuy_coffee()))

    if cluster["mode"] == "baby":
        min_price = 15.0
    elif cluster["mode"] == "outdoor":
        min_price = 5.0
    else:
        min_price = 2.0

    for store_slug, store_name, base_url, catalog in sources:
        for p in catalog:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            handle = p.get("handle") or ""
            images = p.get("images") or []
            img_url = images[0].get("src") if images else None
            direct_url = p.get("direct_url")
            for v in (p.get("variants") or []):
                try:
                    price = float(v.get("price") or "0")
                except ValueError:
                    continue
                if price <= min_price:
                    continue
                avail = bool(v.get("available"))
                vtitle = v.get("title") or ""
                if vtitle == "Default Title":
                    vtitle = ""
                parsed = make_match_key(cluster["mode"], vendor, title, vtitle)
                if not parsed:
                    continue
                key, brand_key, size_val, size_unit = parsed
                if direct_url:
                    prod_url = direct_url
                else:
                    public_base = (
                        "https://natvd.com"
                        if store_slug == "natural-vitamin-direct"
                        else base_url
                    )
                    prod_url = (
                        f"{public_base}/products/{handle}?variant={v['id']}"
                        if v.get("id") and vtitle
                        else f"{public_base}/products/{handle}"
                    )
                entry = {
                    "store_slug": store_slug,
                    "store_name": store_name,
                    "brand_key": brand_key,
                    "brand_display": BRAND_DISPLAY.get(brand_key, brand_key.title()),
                    "title": f"{title}" + (f" ({vtitle})" if vtitle else ""),
                    "price": round(price, 2),
                    "in_stock": avail,
                    "sku": (v.get("sku") or "").strip()[:80] or None,
                    "url": prod_url,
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
    prefix = cluster["prefix"]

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
    print("=== LOONPRICE $0 ACIK KATALOG & GUNLUK SENKRONIZASYON (FAZ 4 - 49 SHOPIFY + BEST BUY CA) ===")
    stores = sb_get("stores?select=id,slug,name,free_shipping_threshold_cad")
    cats = sb_get("categories?select=id,slug")
    store_map_db = {s["slug"]: s for s in stores}
    cat_map_db = {c["slug"]: c["id"] for c in cats}

    for cluster in CLUSTERS:
        sync_cluster(cluster, store_map_db, cat_map_db)

    print("\n=== TAMAMLANDI ($0 MALIYET) ===")


if __name__ == "__main__":
    main()
