import json
from pathlib import Path

import pymysql
from pymysql.cursors import DictCursor

from app import config
from app.catalog import CATALOG, opportunity_score
from app.security import hash_password

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"

ENGINES = [
    ("hybrid_ffmpeg", "Hybrid FFmpeg", "แนะนำ: ปักตะกร้าตรงปก", "ภาพสินค้าจริง ซูมช้า ซับไตเติล และเสียงพากย์ไทย", 0.0040, 0, 1, 0, None),
    ("veo_3_1_lite", "Veo 3.1 Lite", "คุ้มค่าสุด", "B-roll จำนวนมาก จ่ายเฉพาะวินาทีที่เรนเดอร์สำเร็จ", 0.0500, 15, 8, 1, "veo"),
    ("luma_ray_3", "Luma Ray 3", "สินค้าไม่เพี้ยน", "คงรูปทรงและฉลากจากภาพนิ่งได้ดี", 0.0700, 15, 12, 2, "luma"),
    ("kling_3_0", "Kling 3.0", "คนรีวิวสมจริง", "คลิปแนวคนถือสินค้า", 0.1200, 15, 16, 3, "kling"),
    ("veo_3_1_fast", "Veo 3.1 Fast", "พรีเมียมพร้อมเสียง", "แนวตั้ง 9:16 สำหรับสินค้าค่าคอมสูง", 0.1100, 15, 18, 4, "veo"),
    ("veo_3_1_standard", "Veo 3.1 Standard", "ภาพยนตร์โฆษณา", "ใช้เมื่อค่าคอมต่อชิ้นสูงพอ", 0.2000, 20, 28, 5, "veo"),
]


def connect(database: str | None = None):
    return pymysql.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        database=database if database is not None else config.DB_NAME,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=8,
    )


def fetch_all(sql: str, args=()):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return list(cur.fetchall())


def fetch_one(sql: str, args=()):
    rows = fetch_all(sql, args)
    return rows[0] if rows else None


def execute(sql: str, args=()) -> int:
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return int(cur.lastrowid or 0)


def audit(user_id: int | None, action: str, detail: str = ""):
    execute(
        "INSERT INTO audit_logs (user_id, action, detail) VALUES (%s, %s, %s)",
        (user_id, action[:80], detail[:2000]),
    )


def init_db():
    statements = []
    buffer = []
    for line in SCHEMA_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("--"):
            continue
        buffer.append(line)
        if line.rstrip().endswith(";"):
            statements.append("\n".join(buffer))
            buffer = []
    with connect() as conn:
        with conn.cursor() as cur:
            for statement in statements:
                cur.execute(statement)
    _seed()


def _seed():
    for row in ENGINES:
        execute(
            """
            INSERT INTO video_engines
                (code, name, badge, blurb, cost_per_sec_usd, markup_pct, credits_per_clip, sort_order, needs_key)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                name=VALUES(name), badge=VALUES(badge), blurb=VALUES(blurb)
            """,
            row,
        )
    if config.ADMIN_PASSWORD:
        _ensure_user(
            config.ADMIN_EMAIL,
            config.ADMIN_PASSWORD,
            config.ADMIN_NAME,
            role="admin",
            plan="agency",
            credits=500,
        )
    demo_id = _ensure_user(
        config.DEMO_EMAIL,
        config.DEMO_PASSWORD,
        "บัญชีทดลอง",
        role="user",
        plan="free",
        credits=20,
    )
    _seed_demo_catalog(demo_id)


def _ensure_user(email, password, name, role, plan, credits) -> int:
    found = fetch_one("SELECT id FROM users WHERE email=%s", (email,))
    if found:
        return int(found["id"])
    return execute(
        """
        INSERT INTO users (email, password_hash, full_name, role, plan_tier, credit_balance)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (email, hash_password(password), name, role, plan, credits),
    )


def _seed_demo_catalog(user_id: int):
    existing = fetch_one("SELECT id FROM shopee_products WHERE user_id=%s LIMIT 1", (user_id,))
    if existing:
        return
    for item in CATALOG:
        commission = round(item["price"] * item["commission_rate"] / 100, 2)
        score = opportunity_score(item["price"], item["commission_rate"], item["sales_volume"], item["rating"])
        execute(
            """
            INSERT INTO shopee_products
                (user_id, item_id, shop_id, title, price, commission_rate, estimated_commission,
                 sales_volume, rating, opportunity_score, image_urls, scraped_reviews, source_url)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                item["item_id"],
                item["shop_id"],
                item["title"],
                item["price"],
                item["commission_rate"],
                commission,
                item["sales_volume"],
                item["rating"],
                score,
                json.dumps([item["image"]], ensure_ascii=False),
                json.dumps(item["reviews"], ensure_ascii=False),
                item["source_url"],
            ),
        )
    # Sample performance so the first chart is readable. Marked origin=sample.
    from datetime import date, timedelta

    today = date.today()
    samples = [
        ("tiktok", 1200, 86, 7, 640, 18),
        ("facebook_reels", 640, 31, 2, 210, 12),
        ("youtube_shorts", 410, 22, 1, 90, 9),
    ]
    for offset in range(14, 0, -1):
        day = today - timedelta(days=offset)
        wobble = 1 + ((offset % 4) - 1.5) * 0.08
        for platform, views, clicks, orders, commission, cost in samples:
            execute(
                """
                INSERT INTO analytics_daily
                    (user_id, record_date, platform, views, clicks, orders, commission_thb, api_cost_thb, origin)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'sample')
                ON DUPLICATE KEY UPDATE origin=origin
                """,
                (
                    user_id,
                    day.isoformat(),
                    platform,
                    int(views * wobble),
                    int(clicks * wobble),
                    orders,
                    round(commission * wobble, 2),
                    round(cost * wobble, 2),
                ),
            )


def user_by_id(user_id: int):
    return fetch_one("SELECT * FROM users WHERE id=%s", (user_id,))


def user_by_email(email: str):
    return fetch_one("SELECT * FROM users WHERE email=%s", (email,))


def loads(value):
    if value is None or value == "":
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return None
