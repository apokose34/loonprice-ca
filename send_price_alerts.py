"""
LoonPrice.com - Otomatik Fiyat Dusus Alarmi E-Posta Motoru (Zoho Mail Canada SMTP)
==================================================================================
Supabase'deki aktif price_alerts kayitlarini canli v_product_comparison fiyatlariyla
karsilastirir. Stokta olan en dusuk CAD fiyati hedef fiyata veya altina dustugunde
info@loonprice.com uzerinden tek seferlik bildirim maili gonderir.
"""

import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import quote

import requests

raw_url = os.environ.get("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
if raw_url.endswith("/rest/v1"):
    raw_url = raw_url[:-8]
if raw_url and not raw_url.startswith(("http://", "https://")):
    raw_url = f"https://{raw_url}"

SUPABASE_URL = raw_url.rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip().strip('"').strip("'")

SMTP_HOST = os.environ.get("ZOHO_SMTP_HOST", "smtppro.zohocloud.ca").strip()
SMTP_PORT = int(os.environ.get("ZOHO_SMTP_PORT", "587"))
SMTP_USER = os.environ.get("ZOHO_SMTP_USER", "info@loonprice.com").strip()
SMTP_PASSWORD = os.environ.get("ZOHO_SMTP_PASSWORD", "").strip()


def sb_headers() -> dict[str, str]:
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    if not SUPABASE_KEY.startswith("sb_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    return headers


def fetch_active_alerts() -> list[dict]:
    resp = requests.get(
        f"{SUPABASE_URL}/rest/v1/price_alerts?is_active=eq.true&notified_at=is.null&select=*",
        headers=sb_headers(),
        timeout=25,
    )
    resp.raise_for_status()
    return resp.json() or []


def fetch_lowest_in_stock_offer(product_id: str) -> dict | None:
    resp = requests.get(
        f"{SUPABASE_URL}/rest/v1/v_product_comparison"
        f"?product_id=eq.{quote(product_id)}&in_stock=eq.true"
        f"&select=product_slug,brand,product_name,store_name,current_price_cad,target_url"
        f"&order=current_price_cad.asc&limit=1",
        headers=sb_headers(),
        timeout=20,
    )
    resp.raise_for_status()
    rows = resp.json() or []
    return rows[0] if rows else None


def mark_alert_notified(alert_id: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    resp = requests.patch(
        f"{SUPABASE_URL}/rest/v1/price_alerts?id=eq.{quote(alert_id)}",
        headers=sb_headers(),
        json={"notified_at": now_iso, "is_active": False},
        timeout=20,
    )
    resp.raise_for_status()


def build_email(alert: dict, offer: dict) -> EmailMessage:
    product_name = alert.get("product_name") or f"{offer.get('brand', '')} {offer.get('product_name', '')}".strip()
    slug = alert.get("product_slug") or offer.get("product_slug") or ""
    price = float(offer["current_price_cad"])
    target = float(alert["target_price_cad"])
    store = offer.get("store_name") or "a verified Canadian retailer"
    loonprice_url = f"https://www.loonprice.com/?product={quote(slug)}"

    msg = EmailMessage()
    msg["From"] = f"LoonPrice Alerts <{SMTP_USER}>"
    msg["To"] = alert["email"]
    msg["Subject"] = f"Price Drop: {product_name} is now ${price:.2f} CAD in Canada"

    text_body = (
        f"Good news from LoonPrice!\n\n"
        f"{product_name} just dropped to ${price:.2f} CAD at {store} "
        f"(at or below your ${target:.2f} CAD target price).\n\n"
        f"Compare live Canadian stores & view price history:\n{loonprice_url}\n\n"
        f"This was a one-time alert — you will not receive another email for this item unless you set a new alert.\n"
        f"LoonPrice • Ontario, Canada • https://www.loonprice.com\n"
    )

    html_body = f"""\
<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
  <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-top:4px solid #d9232e;border-radius:14px;padding:26px;">
    <div style="font-size:13px;font-weight:700;color:#d9232e;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:8px;">
      LoonPrice Canada • Price Drop Alert
    </div>
    <h2 style="margin:0 0 12px;font-size:20px;color:#0f172a;">{product_name}</h2>
    <div style="background:#ecfdf5;border:1px solid #a7f3d0;border-radius:10px;padding:14px 16px;margin-bottom:18px;">
      <div style="font-size:24px;font-weight:800;color:#047857;">${price:.2f} CAD</div>
      <div style="font-size:14px;color:#334155;margin-top:4px;">
        Lowest in-stock Canadian price at <strong>{store}</strong> (your target: ${target:.2f} CAD)
      </div>
    </div>
    <a href="{loonprice_url}" style="display:inline-block;background:#d9232e;color:#ffffff;text-decoration:none;font-weight:700;padding:12px 20px;border-radius:10px;font-size:14px;">
      Compare Canadian Stores &rarr;
    </a>
    <p style="margin:20px 0 0;font-size:12px;color:#64748b;line-height:1.6;">
      This is a one-time alert requested on LoonPrice.com. Prices and stock can change quickly at Canadian retailers.<br />
      LoonPrice • Ontario, Canada • <a href="mailto:info@loonprice.com" style="color:#475569;">info@loonprice.com</a>
    </p>
  </div>
</body>
</html>
"""
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def run() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY eksik; atlandi.")
        return

    alerts = fetch_active_alerts()
    print(f"Aktif fiyat alarmi sayisi: {len(alerts)}")
    if not alerts:
        return

    triggered: list[tuple[dict, dict]] = []
    for alert in alerts:
        offer = fetch_lowest_in_stock_offer(alert["product_id"])
        if not offer:
            continue
        if float(offer["current_price_cad"]) <= float(alert["target_price_cad"]):
            triggered.append((alert, offer))

    print(f"Tetiklenen alarm sayisi: {len(triggered)}")
    if not triggered:
        return

    if not SMTP_PASSWORD:
        print("ZOHO_SMTP_PASSWORD tanimli degil; e-posta gonderimi atlandi.")
        return

    sent = 0
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=25) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        for alert, offer in triggered:
            try:
                msg = build_email(alert, offer)
                server.send_message(msg)
                mark_alert_notified(alert["id"])
                sent += 1
                print(f"  [OK] Gonderildi -> {alert['email']} ({alert['product_name']})")
            except Exception as exc:
                print(f"  [!] Gonderim hatasi ({alert['email']}): {exc}")

    print(f"Toplam gonderilen fiyat dusus bildirimi: {sent}")


if __name__ == "__main__":
    run()
