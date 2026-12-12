import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import config, worker
from app.catalog import opportunity_score
from app.db import audit, execute, fetch_all, fetch_one, init_db, loads, user_by_email, user_by_id
from app.security import decrypt_text, dump_session, encrypt_text, load_session, verify_password
from app.security import hash_password
from app.shopee import public_preview, search_products
from app.studio import blocked, clip_cost_usd, gemini_script, recommend, write_script

templates = Jinja2Templates(directory=str(config.APP_DIR / "templates"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    worker.start()
    yield
    worker.stop()


app = FastAPI(title="Pakklip", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(config.APP_DIR / "static")), name="static")
app.mount("/media", StaticFiles(directory=str(config.MEDIA_DIR)), name="media")


def _user(request: Request):
    token = request.cookies.get("pk_session")
    if not token:
        return None
    uid = load_session(token)
    if not uid:
        return None
    user = user_by_id(uid)
    if not user or not user["is_active"]:
        return None
    return user


def _redirect(url: str, token: str | None = None):
    response = RedirectResponse(url, status_code=303)
    if token:
        response.set_cookie(
            "pk_session",
            token,
            httponly=True,
            samesite="lax",
            secure=config.APP_BASE_URL.startswith("https"),
            max_age=60 * 60 * 24 * 14,
        )
    return response


def _guard(request: Request):
    user = _user(request)
    if not user:
        return None, _redirect("/login")
    return user, None


def _keys(user_id: int) -> dict:
    rows = fetch_all("SELECT * FROM user_api_keys WHERE user_id=%s", (user_id,))
    return {row["provider"]: row for row in rows}


def _engines():
    return fetch_all("SELECT * FROM video_engines WHERE enabled=1 ORDER BY sort_order, id")


def _month_count(user_id: int) -> int:
    row = fetch_one(
        """
        SELECT COUNT(*) AS n FROM video_projects
        WHERE user_id=%s AND status IN ('queued','processing','completed')
          AND created_at >= DATE_FORMAT(NOW(), '%%Y-%%m-01')
        """,
        (user_id,),
    )
    return int(row["n"]) if row else 0


def _view(request: Request, name: str, user, **extra):
    return templates.TemplateResponse(
        request,
        name,
        {
            "user": user,
            "active": extra.get("active", ""),
            "msg": request.query_params.get("msg", ""),
            "plan_label": config.PLAN_LABEL,
            "quota": config.PLAN_QUOTA.get(user["plan_tier"], 8) if user else 0,
            "used": _month_count(user["id"]) if user else 0,
            **extra,
        },
    )


@app.get("/health")
def health():
    return {"ok": True, "service": "pakklip"}


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return templates.TemplateResponse(request, "landing.html", {"user": _user(request)})


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"user": _user(request), "mode": "login", "error": ""})


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"user": _user(request), "mode": "register", "error": ""})


@app.post("/login", response_class=HTMLResponse)
def login(request: Request, email: str = Form(...), password: str = Form(...)):
    user = user_by_email(email.strip().lower())
    if not user or not verify_password(password, user["password_hash"]) or not user["is_active"]:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"user": None, "mode": "login", "error": "อีเมลหรือรหัสผ่านไม่ถูกต้อง"},
            status_code=400,
        )
    audit(user["id"], "auth.login", email)
    return _redirect("/app", dump_session(user["id"]))


@app.post("/register", response_class=HTMLResponse)
def register(request: Request, full_name: str = Form(...), email: str = Form(...), password: str = Form(...)):
    email = email.strip().lower()
    if len(password) < 8:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"user": None, "mode": "register", "error": "รหัสผ่านต้องยาวอย่างน้อย 8 ตัว"},
            status_code=400,
        )
    if user_by_email(email):
        return templates.TemplateResponse(
            request,
            "login.html",
            {"user": None, "mode": "register", "error": "อีเมลนี้มีบัญชีแล้ว"},
            status_code=400,
        )
    uid = execute(
        """
        INSERT INTO users (email, password_hash, full_name, credit_balance)
        VALUES (%s, %s, %s, 12)
        """,
        (email, hash_password(password), full_name.strip()[:150]),
    )
    audit(uid, "auth.register", email)
    return _redirect("/app", dump_session(uid))


@app.post("/logout")
def logout():
    response = _redirect("/")
    response.delete_cookie("pk_session")
    return response


@app.get("/go/{code}")
def go(code: str):
    row = fetch_one("SELECT id, target_url FROM short_links WHERE code=%s", (code,))
    if not row:
        return RedirectResponse("/", status_code=302)
    execute("UPDATE short_links SET clicks=clicks+1 WHERE id=%s", (row["id"],))
    return RedirectResponse(row["target_url"], status_code=302)


@app.get("/app", response_class=HTMLResponse)
def dashboard(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    jobs = fetch_all(
        """
        SELECT v.*, p.title AS product_title FROM video_projects v
        JOIN shopee_products p ON p.id=v.product_id
        WHERE v.user_id=%s ORDER BY v.id DESC LIMIT 6
        """,
        (user["id"],),
    )
    stats = fetch_one(
        """
        SELECT COALESCE(SUM(commission_thb),0) AS commission,
               COALESCE(SUM(api_cost_thb),0) AS cost,
               COALESCE(SUM(CASE WHEN origin='sample' THEN 1 ELSE 0 END),0) AS sample_rows,
               COUNT(*) AS row_count
        FROM analytics_daily
        WHERE user_id=%s AND record_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
        """,
        (user["id"],),
    )
    running = fetch_one(
        "SELECT COUNT(*) AS n FROM video_projects WHERE user_id=%s AND status IN ('queued','processing')",
        (user["id"],),
    )
    return _view(
        request, "dashboard.html", user, active="home", jobs=jobs, stats=stats, running=int(running["n"])
    )


@app.get("/app/products", response_class=HTMLResponse)
def products_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    saved = _saved_products(user["id"])
    return _view(request, "products.html", user, active="products", saved=saved, results=None, notice="")


@app.post("/app/products/search", response_class=HTMLResponse)
def products_search(
    request: Request,
    keyword: str = Form(""),
    min_rate: float = Form(0),
    min_sales: int = Form(0),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    found = search_products(keyword, min_rate, min_sales, _keys(user["id"]))
    return _view(
        request,
        "products.html",
        user,
        active="products",
        saved=_saved_products(user["id"]),
        results=found["items"],
        notice=found["notice"],
        source=found["source"],
        keyword=keyword,
    )


@app.post("/app/products/use")
def products_use(
    request: Request,
    item_id: str = Form(...),
    shop_id: str = Form(...),
    title: str = Form(...),
    price: float = Form(0),
    commission_rate: float = Form(0),
    sales_volume: int = Form(0),
    rating: float = Form(0),
    image: str = Form(""),
    source_url: str = Form(""),
    reviews: str = Form("[]"),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    if source_url.startswith("http") and "shopee." in source_url and not image:
        preview = public_preview(source_url)
        image = preview.get("image") or image
        if preview.get("title") and title == source_url:
            title = preview["title"]
    try:
        review_list = json.loads(reviews) if reviews else []
    except json.JSONDecodeError:
        review_list = []
    commission = round(price * commission_rate / 100, 2)
    score = opportunity_score(price, commission_rate, sales_volume, rating)
    product_id = execute(
        """
        INSERT INTO shopee_products
            (user_id, item_id, shop_id, title, price, commission_rate, estimated_commission,
             sales_volume, rating, opportunity_score, image_urls, scraped_reviews, source_url)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            user["id"], item_id[:64], shop_id[:64], title[:500], price, commission_rate, commission,
            sales_volume, rating, score,
            json.dumps([image] if image else [], ensure_ascii=False),
            json.dumps(review_list, ensure_ascii=False),
            source_url[:800],
        ),
    )
    code = secrets.token_hex(4)
    target = source_url or ("https://shopee.co.th/search?keyword=" + quote(title))
    execute(
        "INSERT INTO short_links (code, user_id, product_id, target_url) VALUES (%s,%s,%s,%s)",
        (code, user["id"], product_id, target),
    )
    short = f"{config.APP_BASE_URL}/go/{code}"
    execute("UPDATE shopee_products SET affiliate_short_link=%s WHERE id=%s", (short, product_id))
    project_id = _create_project(user, product_id, title)
    audit(user["id"], "product.save", title[:180])
    return _redirect(f"/app/projects/{project_id}")


@app.post("/app/products/{product_id}/clip")
def clip_from_saved(request: Request, product_id: int):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    product = fetch_one(
        "SELECT * FROM shopee_products WHERE id=%s AND user_id=%s", (product_id, user["id"])
    )
    if not product:
        return _redirect("/app/products?msg=ไม่พบสินค้า")
    project_id = _create_project(user, product_id, product["title"])
    return _redirect(f"/app/projects/{project_id}")


def _create_project(user, product_id: int, title: str) -> int:
    product = fetch_one("SELECT * FROM shopee_products WHERE id=%s", (product_id,))
    product["scraped_reviews"] = loads(product.get("scraped_reviews")) or []
    engines = _engines()
    connected = set()
    for provider, row in _keys(user["id"]).items():
        if row.get("encrypted_key"):
            connected.add(provider)
    code, reason = recommend(product, engines, connected)
    script = write_script(product)
    script["reason"] = reason
    engine = next((row for row in engines if row["code"] == code), engines[0])
    return execute(
        """
        INSERT INTO video_projects
            (user_id, product_id, title, llm_provider, video_provider, script_json, visual_prompts, estimated_cost_usd, current_step)
        VALUES (%s,%s,%s,'template',%s,%s,%s,%s,%s)
        """,
        (
            user["id"], product_id, title[:255], code,
            json.dumps(script, ensure_ascii=False),
            json.dumps(script["scenes"], ensure_ascii=False),
            clip_cost_usd(engine),
            reason[:120],
        ),
    )


def _saved_products(user_id: int):
    rows = fetch_all(
        "SELECT * FROM shopee_products WHERE user_id=%s ORDER BY id DESC LIMIT 24", (user_id,)
    )
    for row in rows:
        images = loads(row.get("image_urls")) or []
        row["image"] = images[0] if images else ""
    return rows


@app.get("/app/projects/{project_id}", response_class=HTMLResponse)
def project_page(request: Request, project_id: int):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    project, product = _owned_project(user["id"], project_id)
    if not project:
        return _redirect("/app?msg=ไม่พบคลิป")
    return _view(
        request, "project.html", user, active="studio",
        project=project, product=product, engines=_engines(), aspects=list(config.ASPECTS),
    )


def _save_editor(user, project, product, project_id, hook, pain, proof, cta, video_provider, aspect_ratio, voice, llm_provider):
    script = {
        "hook": hook.strip(),
        "pain": pain.strip(),
        "proof": proof.strip(),
        "cta": cta.strip(),
        "scenes": (project.get("script_json") or {}).get("scenes") or [],
        "provider": llm_provider,
    }
    if blocked(script):
        return "สคริปต์มีคำที่ระบบไม่เรนเดอร์"
    if llm_provider == "gemini":
        gemini = _gemini_key(user["id"])
        if gemini:
            generated = gemini_script(product, gemini)
            if generated:
                script = generated
    engine = fetch_one("SELECT * FROM video_engines WHERE code=%s AND enabled=1", (video_provider,))
    if not engine:
        video_provider = "hybrid_ffmpeg"
        engine = fetch_one("SELECT * FROM video_engines WHERE code='hybrid_ffmpeg'")
    if aspect_ratio not in config.ASPECTS:
        aspect_ratio = "9:16"
    if voice not in ("female", "male", "teen"):
        voice = "female"
    execute(
        """
        UPDATE video_projects
        SET script_json=%s, video_provider=%s, aspect_ratio=%s, voice=%s,
            llm_provider=%s, estimated_cost_usd=%s, title=%s
        WHERE id=%s AND user_id=%s
        """,
        (
            json.dumps(script, ensure_ascii=False),
            video_provider, aspect_ratio, voice, script.get("provider") or llm_provider,
            clip_cost_usd(engine),
            (product["title"] or "")[:255],
            project_id, user["id"],
        ),
    )
    return ""


@app.post("/app/projects/{project_id}/save")
def project_save(
    request: Request,
    project_id: int,
    hook: str = Form(""),
    pain: str = Form(""),
    proof: str = Form(""),
    cta: str = Form(""),
    video_provider: str = Form("hybrid_ffmpeg"),
    aspect_ratio: str = Form("9:16"),
    voice: str = Form("female"),
    llm_provider: str = Form("template"),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    project, product = _owned_project(user["id"], project_id)
    if not project:
        return _redirect("/app")
    message = _save_editor(
        user, project, product, project_id, hook, pain, proof, cta,
        video_provider, aspect_ratio, voice, llm_provider,
    )
    return _redirect(f"/app/projects/{project_id}?msg={quote(message or 'บันทึกสคริปต์แล้ว')}")


@app.post("/app/projects/{project_id}/render")
def project_render(
    request: Request,
    project_id: int,
    hook: str = Form(""),
    pain: str = Form(""),
    proof: str = Form(""),
    cta: str = Form(""),
    video_provider: str = Form("hybrid_ffmpeg"),
    aspect_ratio: str = Form("9:16"),
    voice: str = Form("female"),
    llm_provider: str = Form("template"),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    project, product = _owned_project(user["id"], project_id)
    if not project:
        return _redirect("/app")
    message = _save_editor(
        user, project, product, project_id, hook, pain, proof, cta,
        video_provider, aspect_ratio, voice, llm_provider,
    )
    if message:
        return _redirect(f"/app/projects/{project_id}?msg={quote(message)}")
    project, _product = _owned_project(user["id"], project_id)
    if project["status"] in ("queued", "processing"):
        return _redirect(f"/app/projects/{project_id}?msg=คลิปนี้กำลังเรนเดอร์อยู่")
    fresh = user_by_id(user["id"])
    if float(fresh["credit_balance"]) < 1:
        return _redirect(f"/app/projects/{project_id}?msg=เครดิตไม่พอสำหรับคลิปนี้")
    if _month_count(user["id"]) >= config.PLAN_QUOTA.get(user["plan_tier"], 8):
        return _redirect(f"/app/projects/{project_id}?msg=ใช้โควตาเดือนนี้ครบแล้ว")
    term = blocked(project.get("script_json") or {})
    if term:
        return _redirect(f"/app/projects/{project_id}?msg=สคริปต์มีคำที่ระบบไม่เรนเดอร์")
    execute(
        """
        UPDATE video_projects
        SET status='queued', progress_percent=0, current_step='รอคิว', error_message=NULL
        WHERE id=%s AND user_id=%s
        """,
        (project_id, user["id"]),
    )
    audit(user["id"], "video.queue", str(project_id))
    return _redirect(f"/app/projects/{project_id}?msg=เข้าคิวแล้ว")


def _gemini_key(user_id: int) -> str:
    row = _keys(user_id).get("gemini")
    if not row:
        return ""
    try:
        return decrypt_text(row["encrypted_key"])
    except Exception:
        return ""


def _owned_project(user_id: int, project_id: int):
    project = fetch_one(
        "SELECT * FROM video_projects WHERE id=%s AND user_id=%s", (project_id, user_id)
    )
    if not project:
        return None, None
    project["script_json"] = loads(project.get("script_json")) or {}
    product = fetch_one("SELECT * FROM shopee_products WHERE id=%s", (project["product_id"],))
    product["image_urls"] = loads(product.get("image_urls")) or []
    product["image"] = product["image_urls"][0] if product["image_urls"] else ""
    product["scraped_reviews"] = loads(product.get("scraped_reviews")) or []
    return project, product


@app.get("/api/jobs/{project_id}")
def job_json(request: Request, project_id: int):
    user = _user(request)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    project = fetch_one(
        "SELECT id, status, progress_percent, current_step, output_video_url, error_message FROM video_projects WHERE id=%s AND user_id=%s",
        (project_id, user["id"]),
    )
    if not project:
        return JSONResponse({"error": "missing"}, status_code=404)
    return project


@app.get("/api/jobs/{project_id}/events")
def job_events(request: Request, project_id: int):
    user = _user(request)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)

    def stream():
        for _ in range(120):
            project = fetch_one(
                "SELECT status, progress_percent, current_step, output_video_url, error_message FROM video_projects WHERE id=%s AND user_id=%s",
                (project_id, user["id"]),
            )
            if not project:
                break
            payload = {
                "status": project["status"],
                "progress": int(project["progress_percent"] or 0),
                "step": project["current_step"] or "",
                "video": project["output_video_url"] or "",
                "error": project["error_message"] or "",
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            if project["status"] in ("completed", "failed", "draft"):
                break
            time.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/app/queue", response_class=HTMLResponse)
def queue_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    jobs = fetch_all(
        """
        SELECT v.*, p.title AS product_title FROM video_projects v
        JOIN shopee_products p ON p.id=v.product_id
        WHERE v.user_id=%s ORDER BY v.id DESC LIMIT 40
        """,
        (user["id"],),
    )
    live = any(job["status"] in ("queued", "processing") for job in jobs)
    return _view(request, "queue.html", user, active="queue", jobs=jobs, live=live)


@app.get("/app/calendar", response_class=HTMLResponse)
def calendar_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    videos = fetch_all(
        "SELECT id, title FROM video_projects WHERE user_id=%s AND status='completed' ORDER BY id DESC",
        (user["id"],),
    )
    rows = fetch_all(
        """
        SELECT s.*, v.title FROM publish_schedules s
        JOIN video_projects v ON v.id=s.video_id
        WHERE s.user_id=%s ORDER BY s.scheduled_at DESC LIMIT 40
        """,
        (user["id"],),
    )
    return _view(request, "calendar.html", user, active="calendar", videos=videos, rows=rows)


@app.post("/app/calendar")
def calendar_add(
    request: Request,
    video_id: int = Form(...),
    platform: str = Form(...),
    scheduled_at: str = Form(...),
    caption: str = Form(""),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    video = fetch_one(
        "SELECT id, title FROM video_projects WHERE id=%s AND user_id=%s AND status='completed'",
        (video_id, user["id"]),
    )
    if not video or platform not in ("tiktok", "facebook_reels", "youtube_shorts", "shopee_video"):
        return _redirect("/app/calendar?msg=เลือกคลิปที่เรนเดอร์เสร็จแล้ว")
    try:
        when = datetime.fromisoformat(scheduled_at)
    except ValueError:
        return _redirect("/app/calendar?msg=เวลาไม่ถูกต้อง")
    product = fetch_one(
        """
        SELECT affiliate_short_link FROM shopee_products p
        JOIN video_projects v ON v.product_id=p.id WHERE v.id=%s
        """,
        (video_id,),
    )
    execute(
        """
        INSERT INTO publish_schedules
            (user_id, video_id, platform, caption, first_comment_link, scheduled_at)
        VALUES (%s,%s,%s,%s,%s,%s)
        """,
        (
            user["id"], video_id, platform, caption.strip()[:2000],
            (product or {}).get("affiliate_short_link") or "",
            when.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    audit(user["id"], "schedule.create", platform)
    return _redirect("/app/calendar?msg=ตั้งเวลาแล้ว")


@app.get("/app/analytics", response_class=HTMLResponse)
def analytics_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    rows = fetch_all(
        """
        SELECT record_date, platform, views, clicks, orders, commission_thb, api_cost_thb, origin
        FROM analytics_daily WHERE user_id=%s AND record_date >= DATE_SUB(CURDATE(), INTERVAL 30 DAY)
        ORDER BY record_date
        """,
        (user["id"],),
    )
    for row in rows:
        row["record_date"] = row["record_date"].isoformat()
        row["commission_thb"] = float(row["commission_thb"])
        row["api_cost_thb"] = float(row["api_cost_thb"])
    top = fetch_all(
        """
        SELECT v.id, v.title, v.output_video_url, p.estimated_commission, p.opportunity_score
        FROM video_projects v JOIN shopee_products p ON p.id=v.product_id
        WHERE v.user_id=%s AND v.status='completed'
        ORDER BY p.estimated_commission DESC LIMIT 5
        """,
        (user["id"],),
    )
    sample_only = bool(rows) and all(row["origin"] == "sample" for row in rows)
    return _view(
        request, "analytics.html", user, active="analytics",
        chart=rows, top=top, sample_only=sample_only,
    )


@app.post("/app/analytics")
def analytics_add(
    request: Request,
    record_date: str = Form(...),
    platform: str = Form(...),
    views: int = Form(0),
    clicks: int = Form(0),
    orders: int = Form(0),
    commission_thb: float = Form(0),
    api_cost_thb: float = Form(0),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    if platform not in ("tiktok", "facebook_reels", "youtube_shorts", "shopee_video"):
        return _redirect("/app/analytics?msg=แพลตฟอร์มไม่ถูกต้อง")
    execute(
        """
        INSERT INTO analytics_daily
            (user_id, record_date, platform, views, clicks, orders, commission_thb, api_cost_thb, origin)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'manual')
        ON DUPLICATE KEY UPDATE
            views=VALUES(views), clicks=VALUES(clicks), orders=VALUES(orders),
            commission_thb=VALUES(commission_thb), api_cost_thb=VALUES(api_cost_thb), origin='manual'
        """,
        (user["id"], record_date, platform, views, clicks, orders, commission_thb, api_cost_thb),
    )
    return _redirect("/app/analytics?msg=บันทึกยอดแล้ว")


@app.get("/app/keys", response_class=HTMLResponse)
def keys_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    stored = _keys(user["id"])
    providers = [
        ("shopee", "Shopee Affiliate", "App ID และ Secret"),
        ("gemini", "Google Gemini", "AI Studio API key"),
        ("claude", "Claude", "API key"),
        ("veo", "Google Veo", "ใช้คีย์เดียวกับ Gemini ได้"),
        ("luma", "Luma", "API key"),
        ("kling", "Kling", "API key"),
        ("tiktok", "TikTok", "Content Posting token"),
        ("meta", "Meta", "Page token"),
        ("youtube", "YouTube", "Data API token"),
    ]
    return _view(
        request, "keys.html", user, active="keys", providers=providers,
        connected={key: True for key in stored},
    )


@app.post("/app/keys")
def keys_save(
    request: Request,
    provider: str = Form(...),
    api_key: str = Form(""),
    api_secret: str = Form(""),
    clear: str = Form(""),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    allowed = {"shopee", "gemini", "claude", "veo", "luma", "kling", "runway", "tiktok", "meta", "youtube"}
    if provider not in allowed:
        return _redirect("/app/keys?msg=ผู้ให้บริการไม่ถูกต้อง")
    if clear == "1":
        execute("DELETE FROM user_api_keys WHERE user_id=%s AND provider=%s", (user["id"], provider))
        audit(user["id"], "keys.clear", provider)
        return _redirect("/app/keys?msg=ลบคีย์แล้ว")
    if not api_key.strip():
        return _redirect("/app/keys?msg=ยังไม่ได้ใส่คีย์")
    execute(
        """
        INSERT INTO user_api_keys (user_id, provider, encrypted_key, encrypted_secret)
        VALUES (%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE encrypted_key=VALUES(encrypted_key), encrypted_secret=VALUES(encrypted_secret), is_valid=1
        """,
        (
            user["id"], provider, encrypt_text(api_key.strip()),
            encrypt_text(api_secret.strip()) if api_secret.strip() else None,
        ),
    )
    audit(user["id"], "keys.save", provider)
    return _redirect("/app/keys?msg=เก็บคีย์แบบเข้ารหัสแล้ว")


@app.get("/app/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    if user["role"] != "admin":
        return _redirect("/app?msg=หน้านี้สำหรับแอดมิน")
    users = fetch_all("SELECT id, email, full_name, role, plan_tier, credit_balance, is_active, created_at FROM users ORDER BY id DESC LIMIT 50")
    engines = fetch_all("SELECT * FROM video_engines ORDER BY sort_order")
    logs = fetch_all(
        """
        SELECT a.created_at, a.action, a.detail, u.email
        FROM audit_logs a LEFT JOIN users u ON u.id=a.user_id
        ORDER BY a.id DESC LIMIT 20
        """
    )
    depth = fetch_one("SELECT COUNT(*) AS n FROM video_projects WHERE status IN ('queued','processing')")
    return _view(
        request, "admin.html", user, active="admin",
        users=users, engines=engines, logs=logs, depth=int(depth["n"]),
    )


@app.post("/app/admin/user")
def admin_user(
    request: Request,
    user_id: int = Form(...),
    plan_tier: str = Form(...),
    role: str = Form(...),
    credit_balance: float = Form(0),
    is_active: int = Form(1),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    if user["role"] != "admin":
        return _redirect("/app")
    if plan_tier not in config.PLAN_LABEL or role not in ("user", "agency", "admin"):
        return _redirect("/app/admin?msg=ค่าไม่ถูกต้อง")
    execute(
        """
        UPDATE users SET plan_tier=%s, role=%s, credit_balance=%s, is_active=%s WHERE id=%s
        """,
        (plan_tier, role, credit_balance, 1 if is_active else 0, user_id),
    )
    audit(user["id"], "admin.user", str(user_id))
    return _redirect("/app/admin?msg=อัปเดตสมาชิกแล้ว")


@app.post("/app/admin/engine")
def admin_engine(
    request: Request,
    code: str = Form(...),
    cost_per_sec_usd: float = Form(...),
    markup_pct: float = Form(0),
    credits_per_clip: float = Form(...),
    enabled: int = Form(1),
):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    if user["role"] != "admin":
        return _redirect("/app")
    execute(
        """
        UPDATE video_engines
        SET cost_per_sec_usd=%s, markup_pct=%s, credits_per_clip=%s, enabled=%s
        WHERE code=%s
        """,
        (cost_per_sec_usd, markup_pct, credits_per_clip, 1 if enabled else 0, code),
    )
    audit(user["id"], "admin.engine", code)
    return _redirect("/app/admin?msg=อัปเดตราคาแล้ว")


@app.post("/app/products/link", response_class=HTMLResponse)
def products_link(request: Request, url: str = Form(...)):
    user, bounce = _guard(request)
    if bounce:
        return bounce
    preview = public_preview(url.strip())
    item = {
        "item_id": "link",
        "shop_id": "link",
        "title": preview.get("title") or "สินค้าจากลิงก์ที่วาง",
        "price": 0,
        "commission_rate": 0,
        "estimated_commission": 0,
        "sales_volume": 0,
        "rating": 0,
        "opportunity_score": 0,
        "image": preview.get("image") or "",
        "source_url": url.strip(),
        "reviews": [preview["description"]] if preview.get("description") else [],
    }
    notice = "" if preview else "อ่านข้อมูลสาธารณะจากหน้านี้ไม่ได้ ยังบันทึกลิงก์ไว้ทำคลิปได้"
    return _view(
        request, "products.html", user, active="products",
        saved=_saved_products(user["id"]), results=[item], notice=notice, source="link", keyword="",
    )
