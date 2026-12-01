import os
import sys
import requests

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

if not SUPABASE_URL or not SUPABASE_KEY:
    print("HATA: SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY eksik.")
    sys.exit(1)

SB_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
}

WEB_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-CA,en;q=0.9",
}


def main():
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/v_product_comparison?select=product_name,store_slug,store_name,target_url",
        headers=SB_HEADERS,
        timeout=30,
    )
    r.raise_for_status()
    rows = r.json()
    print(f"=== Vitrindeki {len(rows)} Magaza Linki Kontrol Ediliyor ===\n")

    broken = []
    ok = 0
    bot_shield = 0

    for row in rows:
        url = row["target_url"]
        store = row["store_name"]
        prod = row["product_name"]

        # 1. Temel format kontrolu (ana sayfa linki mi?)
        if url.rstrip("/") in (
            "https://www.amazon.ca",
            "https://www.walmart.ca",
            "https://www.bestbuy.ca",
            "https://well.ca",
            "https://www.shoppersdrugmart.ca",
            "https://www.sephora.com/ca/en",
        ):
            broken.append((store, prod, "ANA SAYFA LINKI", url))
            continue

        try:
            resp = requests.get(url, headers=WEB_HEADERS, timeout=12, allow_redirects=True)
            code = resp.status_code
            if code == 200:
                ok += 1
            elif code in (404, 410):
                broken.append((store, prod, f"HTTP {code} (SILINMIS/KIRIK)", url))
            elif code in (403, 429, 503):
                # Buyuk magazalar sunucu IP'sine 403/503 doner ama tarayicida acilir
                bot_shield += 1
            else:
                broken.append((store, prod, f"HTTP {code}", url))
        except Exception as exc:
            broken.append((store, prod, f"BAGLANTI HATASI: {exc}", url))

    print(f"200 OK (Acilan): {ok}")
    print(f"Bot Korumali (403/429/503 - Tarayicida acilir): {bot_shield}")
    print(f"KESIN KIRIK / SUPHELI: {len(broken)}\n")

    if broken:
        print("=== DUZELTILMESI GEREKEN LINKLER ===")
        for store, prod, reason, url in broken:
            print(f"  ! [{store}] {prod} -> {reason}\n    {url}")
    else:
        print("Tebrikler! Vitrindeki hicbir linkte 404 veya ana sayfa hatasi bulunamadi.")


if __name__ == "__main__":
    main()