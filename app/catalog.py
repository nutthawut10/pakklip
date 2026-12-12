"""Starter catalog used when a Shopee Affiliate key is not connected yet."""

CATALOG = [
    {
        "item_id": "PK-TUM-450",
        "shop_id": "88011",
        "title": "แก้วเก็บอุณหภูมิฝาสไลด์ 450 มล. สีทราย",
        "price": 259,
        "commission_rate": 18.0,
        "sales_volume": 4280,
        "rating": 4.9,
        "image": "/static/products/product-tumbler.jpg",
        "category": "บ้านและของใช้",
        "source_url": "https://shopee.co.th/search?keyword=แก้วเก็บอุณหภูมิ",
        "reviews": [
            "ใส่น้ำแข็งตอนเช้า เย็นถึงเลิกงานจริง",
            "ฝาแน่น ใส่กระเป๋าไปออฟฟิศได้ ไม่รั่ว",
            "สีทรายถ่ายคลิปแล้วดูแพงกว่าใบละสองร้อย",
        ],
    },
    {
        "item_id": "PK-SRM-30",
        "shop_id": "88024",
        "title": "เซรั่มขวดฝ้า 30 มล. เนื้อบาง ไม่เหนอะ",
        "price": 349,
        "commission_rate": 22.0,
        "sales_volume": 1860,
        "rating": 4.8,
        "image": "/static/products/product-serum.jpg",
        "category": "ความงาม",
        "source_url": "https://shopee.co.th/search?keyword=เซรั่ม",
        "reviews": [
            "ทาแล้วไม่เหนียว ลงเครื่องสำอางต่อได้",
            "ใช้ครบขวดแล้วผิวดูเรียบขึ้นตอนเช้า",
            "ขวดสวย ถือถ่ายคลิปแล้วอ่านฉลากชัด",
        ],
    },
    {
        "item_id": "PK-EAR-01",
        "shop_id": "88040",
        "title": "หูฟังไร้สายเคสสีครีม แบตอึด พกง่าย",
        "price": 499,
        "commission_rate": 12.5,
        "sales_volume": 6400,
        "rating": 4.7,
        "image": "/static/products/product-earbuds.jpg",
        "category": "แกดเจ็ต",
        "source_url": "https://shopee.co.th/search?keyword=หูฟังไร้สาย",
        "reviews": [
            "ใส่ฟังเพลงบนรถไฟฟ้าแล้วเสียงไม่แตก",
            "เคสเล็ก ใส่กระเป๋ากางเกงได้",
            "เชื่อมมือถือครั้งเดียว เปิดฝาแล้วติดเอง",
        ],
    },
    {
        "item_id": "PK-LAMP-01",
        "shop_id": "88058",
        "title": "โคมไฟตั้งโต๊ะแสงอุ่น ปรับองศาได้",
        "price": 429,
        "commission_rate": 15.0,
        "sales_volume": 980,
        "rating": 4.8,
        "image": "/static/products/product-lamp.jpg",
        "category": "บ้านและของใช้",
        "source_url": "https://shopee.co.th/search?keyword=โคมไฟตั้งโต๊ะ",
        "reviews": [
            "แสงอุ่น อ่านหนังสือดึกแล้วตาไม่ล้า",
            "ข้อต่อแน่น ปรับเข้าหากล้องถ่ายคลิปได้",
            "กินที่น้อย วางข้างจอพอดี",
        ],
    },
]


def opportunity_score(price, commission_rate, sales_volume, rating) -> int:
    price = float(price or 0)
    rate = float(commission_rate or 0)
    sales = int(sales_volume or 0)
    stars = float(rating or 0)
    commission_value = price * rate / 100
    score = (
        min(rate, 40) / 40 * 30
        + min(sales, 8000) / 8000 * 30
        + min(stars, 5) / 5 * 20
        + min(commission_value, 120) / 120 * 20
    )
    return max(0, min(100, int(round(score))))


def search_catalog(keyword: str = "", min_rate: float = 0, min_sales: int = 0) -> list[dict]:
    needle = (keyword or "").strip().lower()
    rows = []
    for item in CATALOG:
        if needle and needle not in item["title"].lower() and needle not in item["category"].lower():
            continue
        if float(item["commission_rate"]) < float(min_rate or 0):
            continue
        if int(item["sales_volume"]) < int(min_sales or 0):
            continue
        row = dict(item)
        row["estimated_commission"] = round(item["price"] * item["commission_rate"] / 100, 2)
        row["opportunity_score"] = opportunity_score(
            item["price"], item["commission_rate"], item["sales_volume"], item["rating"]
        )
        rows.append(row)
    rows.sort(key=lambda r: r["opportunity_score"], reverse=True)
    return rows
