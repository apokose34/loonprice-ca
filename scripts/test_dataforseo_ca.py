import os
import sys
import time
import requests

DFS_LOGIN = os.environ.get("DATAFORSEO_LOGIN", "").strip()
DFS_PASSWORD = os.environ.get("DATAFORSEO_PASSWORD", "").strip()

if not DFS_LOGIN or not DFS_PASSWORD:
    print("HATA: DATAFORSEO_LOGIN veya DATAFORSEO_PASSWORD eksik.")
    sys.exit(1)

AUTH = (DFS_LOGIN, DFS_PASSWORD)
BASE = "https://api.dataforseo.com/v3"


def post_and_poll(post_endpoint: str, get_prefix: str, payload: list[dict], max_wait: int = 90) -> dict:
    r = requests.post(f"{BASE}/{post_endpoint}", auth=AUTH, json=payload, timeout=30)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text}")
    data = r.json()
    tasks = data.get("tasks", [])
    if not tasks or tasks[0].get("status_code") != 20100:
        raise RuntimeError(f"Task olusturulamadi: {data}")

    task_id = tasks[0]["id"]
    deadline = time.time() + max_wait
    while time.time() < deadline:
        time.sleep(4)
        gr = requests.get(f"{BASE}/{get_prefix}/{task_id}", auth=AUTH, timeout=30)
        gr.raise_for_status()
        gdata = gr.json()
        gtasks = gdata.get("tasks", [])
        if gtasks:
            st = gtasks[0].get("status_code")
            if st == 20000:
                return gtasks[0]
            if st not in (40602, 20100):
                raise RuntimeError(f"Task hatasi ({st}): {gtasks[0].get('status_message')}")
    raise TimeoutError(f"Task zaman asimi: {task_id}")


def detect_amazon_ca_language_code() -> str:
    # DataForSEO'nun Amazon Kanada icin kabul ettigi dil kodunu ucretsiz sorgula
    r = requests.get(f"{BASE}/merchant/amazon/languages", auth=AUTH, timeout=20)
    if r.ok:
        tasks = r.json().get("tasks", [])
        if tasks and tasks[0].get("result"):
            for lang in tasks[0]["result"]:
                code = lang.get("language_code", "")
                name = (lang.get("language_name") or "").lower()
                if "canada" in name or code == "en_CA":
                    return code
            for lang in tasks[0]["result"]:
                if lang.get("language_code") == "en_US":
                    return "en_US"
    return "en_CA"


def test_amazon_asins():
    print("=== 1. DataForSEO Amazon.ca Kilitli ASIN Testi ===")
    lang_code = detect_amazon_ca_language_code()
    print(f"(Kullanilan Amazon dil kodu: {lang_code})")
    asins = [
        ("The Ordinary Niacinamide 30ml", "B01MDTVZTZ"),
        ("Shark FlexStyle HD430C", "B0BDT66J9Y"),
    ]
    for label, asin in asins:
        print(f"\n-> {label} (ASIN: {asin})")
        try:
            task = post_and_poll(
                "merchant/amazon/asin/task_post",
                "merchant/amazon/asin/task_get/advanced",
                [{
                    "location_name": "Canada",
                    "language_code": lang_code,
                    "se_domain": "amazon.ca",
                    "asin": asin,
                    "priority": 2,
                }],
            )
            cost = task.get("cost", 0)
            res = (task.get("result") or [{}])[0]
            items = res.get("items") or []
            if not items:
                print(f"  ! Bos dondu (cost: ${cost})")
                continue
            it = items[0]
            print(f"  Baslik: {it.get('title')}")
            print(f"  Fiyat:  {it.get('price_from')} {it.get('currency')} | Stokta mi: {it.get('is_available')} | Maliyet: ${cost}")
        except Exception as exc:
            print(f"  ! Hata: {exc}")


def test_google_sellers():
    print("\n=== 2. DataForSEO Google Shopping Canada (Products -> Sellers) Testi ===")
    queries = [
        ("CeraVe Moisturizing Cream 453g", ["cerave", "moisturizing", "cream"], ["lotion", "cleanser", "85g", "50ml"]),
        ("La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml", ["roche-posay", "anthelios"], ["body", "mineral", "uvmune", "tinted"]),
    ]
    for query, must_words, bad_words in queries:
        print(f"\n-> Arama: {query}")
        try:
            ptask = post_and_poll(
                "merchant/google/products/task_post",
                "merchant/google/products/task_get/advanced",
                [{
                    "location_name": "Canada",
                    "language_name": "English",
                    "keyword": query,
                    "priority": 2,
                }],
            )
            pres = (ptask.get("result") or [{}])[0]
            items = pres.get("items") or []

            chosen = None
            for it in items:
                t = (it.get("title") or "").lower()
                pid = it.get("product_id") or it.get("data_docid")
                if all(w in t for w in must_words) and not any(b in t for b in bad_words) and pid:
                    chosen = it
                    chosen["_pid"] = pid
                    break

            if not chosen:
                print(f"  ! Uygun product_id bulunamadi (ham sonuc: {len(items)}).")
                for sample in items[:5]:
                    print(f"    [Ornek] {sample.get('title')} | product_id={sample.get('product_id')} | price={sample.get('price')}")
                continue

            pid = chosen["_pid"]
            print(f"  Eslesen Kart: {chosen.get('title')} (product_id: {pid})")

            stask = post_and_poll(
                "merchant/google/sellers/task_post",
                "merchant/google/sellers/task_get/advanced",
                [{
                    "location_name": "Canada",
                    "language_name": "English",
                    "product_id": pid,
                    "priority": 2,
                }],
            )
            sres = (stask.get("result") or [{}])[0]
            sitems = sres.get("items") or []
            print(f"  Bulunan Satici Sayisi: {len(sitems)} | Sellers Maliyeti: ${stask.get('cost', 0)}")
            for s in sitems[:12]:
                print(
                    f"    * {s.get('seller_name') or s.get('shop_name')} | "
                    f"Fiyat: {s.get('base_price')} {s.get('currency')} | "
                    f"Toplam: {s.get('total_price')} | URL: {s.get('url')}"
                )
        except Exception as exc:
            print(f"  ! Hata: {exc}")


if __name__ == "__main__":
    test_amazon_asins()
    test_google_sellers()
