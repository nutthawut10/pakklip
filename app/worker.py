"""MariaDB-backed background queue. One clip at a time on this server."""

import json
import shutil
import threading
import traceback
from pathlib import Path

from app import config
from app.db import connect, execute, fetch_one, loads
from app.studio import render_hybrid

_stop = threading.Event()
_thread: threading.Thread | None = None


def start():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="pakklip-queue", daemon=True)
    _thread.start()


def stop():
    _stop.set()


def _loop():
    while not _stop.is_set():
        job = fetch_one(
            "SELECT id FROM video_projects WHERE status='queued' ORDER BY id ASC LIMIT 1"
        )
        if job and _claim(int(job["id"])):
            try:
                _render(int(job["id"]))
            except Exception as exc:
                traceback.print_exc()
                execute(
                    """
                    UPDATE video_projects
                    SET status='failed', current_step='เรนเดอร์ไม่สำเร็จ', error_message=%s
                    WHERE id=%s
                    """,
                    (str(exc)[:1800], int(job["id"])),
                )
        else:
            _tick_schedules()
            _stop.wait(2)


def _claim(job_id: int) -> bool:
    with connect() as conn:
        with conn.cursor() as cur:
            changed = cur.execute(
                """
                UPDATE video_projects
                SET status='processing', progress_percent=4, current_step='รับเข้าคิวแล้ว', error_message=NULL
                WHERE id=%s AND status='queued'
                """,
                (job_id,),
            )
            return changed == 1


def _render(job_id: int):
    job = fetch_one("SELECT * FROM video_projects WHERE id=%s", (job_id,))
    product = fetch_one("SELECT * FROM shopee_products WHERE id=%s", (job["product_id"],))
    job["script_json"] = loads(job.get("script_json")) or {}
    product["image_urls"] = loads(product.get("image_urls")) or []
    product["scraped_reviews"] = loads(product.get("scraped_reviews")) or []
    workdir = config.MEDIA_DIR / f"job-{job_id}"
    if workdir.exists():
        shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True, exist_ok=True)

    def progress(percent: int, step: str):
        execute(
            "UPDATE video_projects SET progress_percent=%s, current_step=%s WHERE id=%s",
            (percent, step[:120], job_id),
        )

    provider = job["video_provider"]
    if provider != "hybrid_ffmpeg":
        progress(20, "เครื่องนี้เรนเดอร์สูตรภาพจริงให้ก่อน")
        # Generative APIs stay estimated until that provider key renders a file.
        # The hybrid cut still ships so the queue finishes with a real mp4.
    final = render_hybrid(job, product, workdir, progress)
    public = config.MEDIA_DIR / f"{job_id}.mp4"
    shutil.copyfile(final, public)
    thumb = product["image_urls"][0] if product["image_urls"] else ""
    execute(
        """
        UPDATE video_projects
        SET status='completed', progress_percent=100, current_step='พร้อมใช้งาน',
            output_video_url=%s, thumbnail_url=%s, error_message=NULL
        WHERE id=%s
        """,
        (f"/media/{job_id}.mp4", thumb, job_id),
    )
    _charge(job)


def _charge(job: dict):
    # The file produced on this server is the hybrid cut, so the debit is 1 credit.
    execute(
        "UPDATE users SET credit_balance = GREATEST(credit_balance - 1, 0) WHERE id=%s",
        (job["user_id"],),
    )
    execute(
        """
        INSERT INTO audit_logs (user_id, action, detail)
        VALUES (%s, 'video.completed', %s)
        """,
        (job["user_id"], json.dumps({"job": job["id"], "engine": job["video_provider"]}, ensure_ascii=False)),
    )


def _tick_schedules():
    due = fetch_one(
        """
        SELECT id, user_id, platform FROM publish_schedules
        WHERE status='scheduled' AND scheduled_at <= NOW()
        ORDER BY scheduled_at ASC LIMIT 1
        """
    )
    if not due:
        return
    key = fetch_one(
        "SELECT id FROM user_api_keys WHERE user_id=%s AND provider=%s",
        (due["user_id"], _provider_for(due["platform"])),
    )
    if not key:
        execute(
            """
            UPDATE publish_schedules
            SET status='needs_connection',
                note='ถึงเวลาโพสต์แล้ว แต่ยังไม่ได้เชื่อมโทเคนของแพลตฟอร์มนี้'
            WHERE id=%s AND status='scheduled'
            """,
            (due["id"],),
        )
        return
    execute(
        """
        UPDATE publish_schedules
        SET status='needs_connection',
            note='บันทึกแคปชันและเวลาไว้แล้ว การอัปโหลดจริงจะทำงานเมื่อโทเคนแพลตฟอร์มผ่านการตรวจ'
        WHERE id=%s AND status='scheduled'
        """,
        (due["id"],),
    )


def _provider_for(platform: str) -> str:
    return {
        "tiktok": "tiktok",
        "facebook_reels": "meta",
        "youtube_shorts": "youtube",
        "shopee_video": "shopee",
    }.get(platform, "shopee")
