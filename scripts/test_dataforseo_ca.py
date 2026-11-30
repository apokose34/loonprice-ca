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


def test_google_sellers_toronto():
    print("=== DataForSEO Google Shopping Toronto (Products -> Sellers) Testi ===")
    queries = [
        ("CeraVe Moisturizing Cream 453g", ["cerave", "moisturizing", "cream"], ["lotion", "cleanser", "85g", "50ml"]),
        ("La Roche-Posay Anthelios Ultra-Fluid SPF 50+ 50ml", ["roche-posay", "anthelios"], ["body", "mineral", "uvmune", "tinted", "ultra spf50"]),
    ]
    for query, must_words, bad_words in queries:
        print(f"\n-> Arama: {query}")
        try:
            ptask = post_and_poll(
                "merchant/google/products/task_post",
                "merchant/google/products/task_get/advanced",
                [{
                    "location_name": "Toronto,Ontario,Canada",
                    "language_name": "English",
                    "keyword": query,
                    "priority": 2,
                }],
            )
            pres = (ptask.get("result") or [{}])[0]
            items = pres.get("items") or []

            candidates = []
            for it in items:
                t = (it.get("title") or "").lower()
                pid = it.get("product_id") or it.get("data_docid")
                dom = (it.get("domain") or "").lower()
                if all(w in t for w in must_words) and not any(b in t for b in bad_words) and pid:
                    candidates.append((it.get("title"), pid, dom, it.get("price")))

            print(f"  Aday kart sayisi: {len(candidates)}")
            for ttl, pid, dom, pr in candidates[:3]:
                print(f"  [Aday] {ttl} | pid={pid} | domain={dom} | price={pr}")
                try:
                    stask = post_and_poll(
                        "merchant/google/sellers/task_post",
                        "merchant/google/sellers/task_get/advanced",
                        [{
                            "location_name": "Toronto,Ontario,Canada",
                            "language_name": "English",
                            "product_id": pid,
                            "priority": 2,
                        }],
                    )
                    sitems = ((stask.get("result") or [{}])[0]).get("items") or []
                    print(f"    -> Satici sayisi: {len(sitems)}")
                    for s in sitems[:10]:
                        print(
                            f"       * {s.get('seller_name') or s.get('shop_name')} | "
                            f"{s.get('base_price')} {s.get('currency')} | {s.get('url')}"
                        )
                    if len(sitems) >= 4:
                        break
                except Exception as inner_exc:
                    print(f"    -> Sellers hatasi: {inner_exc}")
        except Exception as exc:
            print(f"  ! Hata: {exc}")


if __name__ == "__main__":
    test_google_sellers_toronto()
