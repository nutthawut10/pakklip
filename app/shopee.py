"""Shopee Affiliate Open API client, with a public-page fallback for images."""

import hashlib
import json
import time
from urllib.parse import quote

import httpx

from app.catalog import opportunity_score, search_catalog
from app.security import decrypt_text

GRAPHQL_URL = "https://open-api.affiliate.shopee.co.th/graphql"
QUERY = """
query ProductOffer($keyword: String, $limit: Int) {
  productOfferV2(keyword: $keyword, limit: $limit, sortType: 2) {
    nodes {
      itemId
      shopId
      productName
      priceMin
      commissionRate
      sales
      ratingStar
      imageUrl
      productLink
      offerLink
      shopName
    }
  }
}
"""


def sign(app_id: str, secret: str, payload: str, timestamp: int) -> str:
    factor = f"{app_id}{timestamp}{payload}{secret}"
    return hashlib.sha256(factor.encode("utf-8")).hexdigest()


def _keys(user_keys: dict) -> tuple[str, str] | None:
    row = user_keys.get("shopee")
    if not row:
        return None
    try:
        app_id = decrypt_text(row["encrypted_key"])
        secret = decrypt_text(row["encrypted_secret"] or "")
    except Exception:
        return None
    if not app_id or not secret:
        return None
    return app_id, secret


def search_products(keyword: str, min_rate: float, min_sales: int, user_keys: dict) -> dict:
    creds = _keys(user_keys)
    if not creds:
        return {
            "source": "catalog",
            "notice": "ยังไม่ได้เชื่อม Shopee Affiliate App ID ระบบจึงค้นจากคลังสินค้าตัวอย่างในเครื่อง",
            "items": search_catalog(keyword, min_rate, min_sales),
        }
    app_id, secret = creds
    payload = json.dumps(
        {"query": QUERY, "variables": {"keyword": keyword or "", "limit": 20}},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    timestamp = int(time.time())
    signature = sign(app_id, secret, payload, timestamp)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"SHA256 Credential={app_id}, Timestamp={timestamp}, Signature={signature}",
    }
    try:
        response = httpx.post(GRAPHQL_URL, content=payload.encode("utf-8"), headers=headers, timeout=20)
        body = response.json()
    except Exception as exc:
        return {
            "source": "catalog",
            "notice": f"เรียก Shopee API ไม่สำเร็จ ({exc.__class__.__name__}) จึงใช้คลังตัวอย่างแทน",
            "items": search_catalog(keyword, min_rate, min_sales),
        }
    nodes = (((body.get("data") or {}).get("productOfferV2") or {}).get("nodes")) or []
    if body.get("errors") or not nodes:
        message = ""
        if body.get("errors"):
            message = body["errors"][0].get("message", "API error")
        return {
            "source": "catalog",
            "notice": f"Shopee API ตอบกลับไม่สมบูรณ์{': ' + message if message else ''} จึงใช้คลังตัวอย่างแทน",
            "items": search_catalog(keyword, min_rate, min_sales),
        }
    items = []
    for node in nodes:
        price = _money(node.get("priceMin"))
        rate = _percent(node.get("commissionRate"))
        sales = int(node.get("sales") or 0)
        rating = float(node.get("ratingStar") or 0)
        if rate < float(min_rate or 0) or sales < int(min_sales or 0):
            continue
        image = node.get("imageUrl") or ""
        items.append(
            {
                "item_id": str(node.get("itemId") or ""),
                "shop_id": str(node.get("shopId") or ""),
                "title": node.get("productName") or "สินค้า Shopee",
                "price": price,
                "commission_rate": rate,
                "estimated_commission": round(price * rate / 100, 2),
                "sales_volume": sales,
                "rating": rating,
                "opportunity_score": opportunity_score(price, rate, sales, rating),
                "image": image,
                "source_url": node.get("offerLink") or node.get("productLink") or "",
                "reviews": [],
                "shop_name": node.get("shopName") or "",
            }
        )
    items.sort(key=lambda row: row["opportunity_score"], reverse=True)
    return {"source": "shopee", "notice": "", "items": items}


def _money(value) -> float:
    if value is None:
        return 0
    text = str(value).replace(",", "")
    try:
        number = float(text)
    except ValueError:
        return 0
    # Some payloads send satang as an integer.
    if number > 100000:
        number = number / 100000
    return round(number, 2)


def _percent(value) -> float:
    try:
        number = float(str(value).replace("%", "") or 0)
    except ValueError:
        return 0
    if number > 0 and number < 1:
        number *= 100
    return round(number, 2)


def public_preview(url: str) -> dict:
    """Read Open Graph tags from a public Shopee product page."""
    host = ""
    try:
        from urllib.parse import urlparse
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return {}
    if host not in {"shopee.co.th", "www.shopee.co.th", "shopee.com", "www.shopee.com"}:
        return {}
    try:
        response = httpx.get(
            url,
            timeout=12,
            follow_redirects=True,
            headers={"User-Agent": "Pakklip/1.0 (+https://affiliate.nutthawut.dev)"},
        )
        html = response.text[:200000]
    except Exception:
        return {}
    return {
        "title": _meta(html, "og:title"),
        "image": _meta(html, "og:image"),
        "description": _meta(html, "og:description"),
    }


def _meta(html: str, prop: str) -> str:
    needle = f'property="{prop}"'
    idx = html.find(needle)
    if idx < 0:
        needle = f"property='{prop}'"
        idx = html.find(needle)
    if idx < 0:
        return ""
    chunk = html[idx: idx + 400]
    for key in ('content="', "content='"):
        start = chunk.find(key)
        if start >= 0:
            start += len(key)
            end = chunk.find(key[-1], start)
            if end > start:
                return chunk[start:end].strip()
    return ""


def shopee_search_url(keyword: str) -> str:
    return "https://shopee.co.th/search?keyword=" + quote(keyword)
