import os
import sys
import requests

SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "").strip()
if not SERPER_API_KEY:
    print("HATA: SERPER_API_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

# Serper.dev 'source' (Magaza adi) -> Bizim veritabani store slug eslesmesi
TRUSTED_SOURCE_MAP = {
    "amazon ca": "amazon-ca",
    "amazon.ca": "amazon-ca",
    "amazon": "amazon-ca",
    "walmart.ca": "walmart-ca",
    "walmart canada": "walmart-ca",
    "walmart": "walmart-ca",
    "well.ca": "well-ca",
    "best buy canada": "best-buy-ca",
    "bestbuy.ca": "best-buy-ca",
    "shoppers drug mart": "shoppers-drug-mart",
    "pharmaprix.ca": "pharmaprix",
    "pharmaprix": "pharmaprix",
    "london drugs": "london-drugs",
    "sephora canada": "sephora-ca",
    "sephora": "sephora-ca",
    "jean coutu": "jean-coutu",
    "familiprix": "familiprix",
    "rexall": "rexall",
    "canadian tire": "canadian-tire",
    "real canadian superstore": "real-canadian-superstore",
    "loblaws": "loblaws",
    "food basics": "food-basics",
    "save-on-foods": "save-on-foods",
    "dyson canada": "dyson-canada",
    "the ordinary": "the-ordinary",
    "costco canada": "costco-ca",
}

TEST_CASES = [
    {
        "name": "CeraVe Moisturizing Cream 453g",
        "query": "CeraVe Moisturizing Cream 453g",
        "must_include": ["cerave", "moisturizing", "cream"],
        "must_exclude": ["lotion", "cleanser", "healing", "85g", "50ml", "lid", "pump", "compatible", "pack of 2", " + "],
        "min_price": 18.0,
        "max_price": 45.0,
    },
    {
        "name": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "must_include": ["roche-posay", "anthelios"],
        "must_exclude": ["uvmune", "tinted", "body", "spray", "150ml", "pack of 2", " + "],
        "min_price": 22.0,
        "max_price": 55.0,
    },
    {
        "name": "Neutrogena Hydro Boost Gel Cream 50ml",
        "query": "Neutrogena Hydro Boost Gel Cream 50ml",
        "must_include": ["neutrogena", "hydro", "boost"],
        "must_exclude": ["cleanser", "body", "refill", "eye", "spf", "pack of 2", " + "],
        "min_price": 14.0,
        "max_price": 40.0,
    },
    {
        "name": "Dyson Airwrap i.d. Multi-Styler",
        "query": "Dyson Airwrap i.d. multi-styler",
        "must_include": ["dyson", "airwrap"],
        "must_exclude": ["case", "stand", "holder", "filter", "brush only", "attachment", " + "],
        "min_price": 450.0,
        "max_price": 950.0,
    },
    {
        "name": "Shark FlexStyle HD430C",
        "query": "Shark FlexStyle HD430C",
        "must_include": ["shark", "flexstyle"],
        "must_exclude": ["case", "bag", "diffuser only", "attachment", "brush only", " + "],
        "min_price": 180.0,
        "max_price": 450.0,
    },
]


def parse_price(raw) -> float | None:
    if not raw:
        return None
    s = str(raw).replace(",", "")
    digits = "".join(ch for ch in s if ch.isdigit() or ch == ".")
    try:
        return float(digits) if digits else None
    except ValueError:
        return None


def map_source_to_slug(source: str) -> str | None:
    s = (source or "").strip().lower()
    if s in TRUSTED_SOURCE_MAP:
        return TRUSTED_SOURCE_MAP[s]
    for k, slug in TRUSTED_SOURCE_MAP.items():
        if k in s and "seller" not in s:
            return slug
    return None


def main():
    print("=== LoonPrice Serper.dev Canada (Source + Fiyat) Testi v2 ===")
    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json",
    }

    for idx, cfg in enumerate(TEST_CASES, start=1):
        print(f"\n[{idx}/{len(TEST_CASES)}] {cfg['name']}")
        resp = requests.post(
            "https://google.serper.dev/shopping",
            headers=headers,
            json={
                "q": cfg["query"],
                "gl": "ca",
                "hl": "en",
                "location": "Toronto, Ontario, Canada",
                "num": 40,
            },
            timeout=25,
        )
        resp.raise_for_status()
        items = resp.json().get("shopping", [])

        matched = []
        seen_slugs = set()
        for it in items:
            title = (it.get("title") or "").lower()
            source = it.get("source") or ""
            slug = map_source_to_slug(source)
            price_val = parse_price(it.get("price"))

            if not slug or slug in seen_slugs:
                continue
            if not all(w in title for w in cfg["must_include"]):
                continue
            if any(b in title for b in cfg["must_exclude"]):
                continue
            if price_val is None or not (cfg["min_price"] <= price_val <= cfg["max_price"]):
                continue

            seen_slugs.add(slug)
            matched.append((slug, source, price_val, it.get("delivery", "-"), it.get("title")))

        print(f"  Eslesen Onayli Kanada Magazasi: {len(matched)}")
        for slug, src, pr, dlv, ttl in sorted(matched, key=lambda x: x[2]):
            print(f"    * [{slug}] ({src}) | ${pr:.2f} CAD | Kargo: {dlv} | {ttl}")


if __name__ == "__main__":
    main()