"""
LoonPrice.com - Outdoor & Fitness Siki Beden/Kol Kilidi Testi ($0 / DB YOK)
===========================================================================
Onceki testte "Men's" icindeki "'s" harfinin S beden sanilmasi ve
LS (Long Sleeve) / SS (Short Sleeve) karismasi hatasini duzeltir.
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
    r"\b(refurbished|open box|used|bundle|gift card|sample|damaged|pre-?order|rental|demo)\b",
    re.I,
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


def fetch_catalog(name: str, base_url: str, max_pages: int = 12):
    products = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}/products.json?limit=250&page={page}"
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


def detect_brand(vendor: str, title: str):
    hay = f"{vendor} {title}".lower()
    for b in OUTDOOR_BRANDS:
        if re.search(r"(?<![a-z0-9])" + re.escape(b) + r"(?![a-z0-9])", hay):
            norm = b.replace("'", "").replace("-", " ").strip()
            return {"arcteryx": "arc'teryx", "north face": "the north face"}.get(norm, norm)
    return None


def extract_size_strict(vtitle: str, title: str) -> str:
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


def extract_outdoor_key(vendor: str, title: str, vtitle: str):
    full = f"{title} {vtitle or ''}"
    if SKIP_WORDS.search(full):
        return None
    brand = detect_brand(vendor, full)
    if not brand:
        return None

    clean_full = re.sub(r"['’]s\b", "", full.lower())
    if re.search(r"\b(women|womens|woman|ladies|wmns)\b", clean_full):
        gender = "w"
    elif re.search(r"\b(men|mens|man)\b", clean_full):
        gender = "m"
    elif re.search(r"\b(kids|kid|youth|junior|jr|toddler|boys|girls)\b", clean_full):
        gender = "k"
    else:
        gender = "u"

    size = extract_size_strict(vtitle, title)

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
    return f"{brand}|{' '.join(tokens[:4])}|{gender}|{size}|{tier_str}"


if __name__ == "__main__":
    print("=== OUTDOOR & FITNESS SIKI KILIT DOGRULAMA TESTI ($0 / DB YOK) ===")
    stores = [
        ("Skiis & Biikes CA", "https://skiisandbiikes.com"),
        ("Monod Sports CA", "https://www.monodsports.com"),
        ("Chateau Mountain Sports CA", "https://chateaumountainsports.com"),
        ("Sunshine & Ski CA", "https://sunshineandski.com"),
        ("The Outfitters CA", "https://theoutfitters.nf.ca"),
        ("The Trail Runner Store CA", "https://www.trailrunnerstore.com"),
        ("Sojourn Outdoors CA", "https://sojournoutdoors.com"),
    ]
    by_key = defaultdict(dict)
    for sname, base_url in stores:
        cat = fetch_catalog(sname, base_url)
        for p in cat:
            vendor = p.get("vendor") or ""
            title = p.get("title") or ""
            for v in (p.get("variants") or []):
                try:
                    price = float(v.get("price") or "0")
                except ValueError:
                    continue
                if price <= 5.0:
                    continue
                avail = bool(v.get("available"))
                vtitle = v.get("title") or ""
                if vtitle == "Default Title":
                    vtitle = ""
                key = extract_outdoor_key(vendor, title, vtitle)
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

    print(f"\n  Temiz eslesen (2+ magaza): {len(m2)} (fiyat farkiyla elenen: {rejected})")
    print(f"  Temiz eslesen (3+ magaza): {len(m3)}")
    print(f"  Temiz eslesen (4+ magaza): {len(m4)}")
    sample = sorted(
        m2,
        key=lambda x: (
            -len(x[1]),
            -(max(e["price"] for e in x[1].values()) - min(e["price"] for e in x[1].values())),
        ),
    )[:6]
    for k, smap in sample:
        ps = [e["price"] for e in smap.values()]
        print(f"  ORNEK ({len(smap)} magaza, fark ${max(ps)-min(ps):.2f}): {k}")
        for sn, e in sorted(smap.items(), key=lambda x: x[1]["price"]):
            print(f"    - {sn}: ${e['price']:.2f} [{'STOKTA' if e['avail'] else 'YOK'}] | {e['title'][:75]}")
