import os
import sys
import requests

SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "").strip()
if not SERPER_API_KEY:
    print("HATA: SERPER_API_KEY ortam degiskeni tanimli degil.")
    sys.exit(1)

TRUSTED_CA_DOMAINS = (
    "amazon.ca",
    "walmart.ca",
    "well.ca",
    "bestbuy.ca",
    "shoppersdrugmart.ca",
    "pharmaprix.ca",
    "londondrugs.com",
    "sephora.com/ca",
    "jeancoutu.com",
    "familiprix.com",
    "rexall.ca",
    "canadiantire.ca",
    "realcanadiansuperstore.ca",
    "loblaws.ca",
    "foodbasics.ca",
    "saveonfoods.com",
    "dysoncanada.ca",
    "theordinary.com",
)

# En zorlu 5 vitrin urunu
TEST_CASES = [
    {
        "name": "CeraVe Moisturizing Cream 453g",
        "query": "CeraVe Moisturizing Cream 453g",
        "must_include": ["cerave", "moisturizing", "cream"],
        "must_exclude": ["lotion", "cleanser", "healing", "85g", "50ml", "lid", "pump", "compatible", "pack of 2"],
        "min_price": 18.0,
        "max_price": 45.0,
    },
    {
        "name": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "query": "La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml",
        "must_include": ["roche-posay", "anthelios"],
        "must_exclude": ["uvmune", "tinted", "body", "spray", "150ml", "pack of 2"],
        "min_price": 22.0,
        "max_price": 55.0,
    },
    {
        "name": "Neutrogena Hydro Boost Gel Cream 50ml",
        "query": "Neutrogena Hydro Boost Gel Cream 50ml",
        "must_include": ["neutrogena", "hydro", "boost"],
        "must_exclude": ["cleanser", "body", "refill", "eye", "spf", "pack of 2"],
        "min_price": 14.0,
        "max_price": 40.0,
    },
    {
        "name": "Dyson Airwrap i.d. Multi-Styler",
        "query": "Dyson Airwrap i.d. multi-styler",
        "must_include": ["dyson", "airwrap"],
        "must_exclude": ["case", "stand", "holder", "filter", "brush only", "attachment"],
        "min_price": 450.0,
        "max_price": 950.0,
    },
    {
        "name": "Shark FlexStyle HD430C",
        "query": "Shark FlexStyle HD430C",
        "must_include": ["shark", "flexstyle"],
        "must_exclude": ["case", "bag", "diffuser only", "attachment", "brush only"],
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


def main():
    print("=== LoonPrice Serper.dev Canada (/shopping) Kalite Testi ===")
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
        data = resp.json()
        items = data.get("shopping", [])
        print(f"  Ham sonuc sayisi: {len(items)}")

        # Ilk 3 ham sonucu goster (link formatini gormek icin)
        for sample in items[:3]:
            print(f"    [Ham Ornek] {sample.get('source')} | {sample.get('price')} | {sample.get('link')}")

        matched = []
        seen_sources = set()
        for it in items:
            title = (it.get("title") or "").lower()
            link = (it.get("link") or "").lower()
            source = it.get("source") or ""
            price_val = parse_price(it.get("price"))

            if not all(w in title for w in cfg["must_include"]):
                continue
            if any(b in title for b in cfg["must_exclude"]):
                continue
            if price_val is None or not (cfg["min_price"] <= price_val <= cfg["max_price"]):
                continue
            if not any(dom in link for dom in TRUSTED_CA_DOMAINS):
                continue
            if "/fr/" in link or "/-/fr/" in link or "lang=fr" in link:
                continue

            key = source.lower()
            if key in seen_sources:
                continue
            seen_sources.add(key)
            matched.append((source, price_val, it.get("delivery", "-"), it.get("title"), it.get("link")))

        print(f"  Temiz Whitelist Kanada Magaza Sayisi: {len(matched)}")
        for src, pr, dlv, ttl, lnk in sorted(matched, key=lambda x: x[1]):
            print(f"    * {src} | ${pr:.2f} CAD | Kargo: {dlv}")
            print(f"      Baslik: {ttl}")
            print(f"      Link:   {lnk}")


if __name__ == "__main__":
    main()